"""Python resource assertions and PyTorch/Warp adapters for the shared C++ library."""

import argparse
import ctypes
import json
import re
from threading import Lock
import sys
import tempfile
from contextlib import ExitStack, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from functools import cache, wraps
from importlib import import_module
from pathlib import Path

MIB = 1 << 20
ALLOCATION_ERROR_EXIT_CODE = 3
_CUDA_TRANSFER = "Tensor.to(cuda)"
_CUDA_INPUT_OWNER = "CUDA input allocation"
_WARP_TRANSFER = "Warp输入转移"
_input_ledger = ContextVar("resource_input_ledger", default=None)
_module_device = ContextVar("resource_module_device", default=None)


@contextmanager
def resource_test_session():
    """Lazily reuse a verified private MPS server; each capped trial still starts a fresh client."""
    with ExitStack() as stack:
        device = None
        lock = Lock()

        @contextmanager
        def acquire():
            nonlocal device
            with lock:
                if device is None:
                    device = stack.enter_context(_CudaSession())
                yield device

        token = _module_device.set(acquire)
        try:
            yield
        finally:
            _module_device.reset(token)


def cuda_input_arguments(*positions):
    """Declare positional CPU tensors that belong on the tested device."""
    if not positions or any(type(i) is not int or i < 0 for i in positions) or len(set(positions)) != len(positions):
        raise ValueError("expected distinct nonnegative tensor argument positions")

    def decorate(factory):
        factory._cuda_input_arguments = positions
        return factory

    return decorate


def cuda_warmup(load_modules):
    """Load the entry's actual device modules before measuring input and output allocations."""
    def decorate(factory):
        factory._cuda_warmup = load_modules
        return factory

    return decorate


def warm_cuda_runtime(factory):
    """Prepare lazy modules before constructing any budgeted device owners."""
    warmup = getattr(factory, "_cuda_warmup", None)
    if warmup is not None:
        warmup()


@contextmanager
def cuda_input_allocation():
    """Attribute a CUDA owner allocation inside a declared input constructor."""
    ledger = _input_ledger.get()
    if ledger is None:
        yield
        return
    direct = "_direct" in ledger
    mode = _torch_owner_mode(ledger) if not direct or sys.modules.get("torch") is not None else nullcontext()
    try:
        with mode:
            yield
    except RuntimeError as error:
        native = _native_warp_allocation(error) if direct else None
        if native:
            ledger["_warp_owner_oom"] = error
            ledger["warp_allocator_oom"] = native
        raise


def _torch_owner_mode(ledger):
    import torch
    from torch.overrides import TorchFunctionMode

    constructors = (torch.empty, torch.full, torch.zeros)

    class ObserveOwner(TorchFunctionMode):
        def __torch_function__(self, func, types, args=(), kwargs=None):
            kwargs = kwargs or {}
            device = kwargs.get("device")
            if func not in constructors or device is None or torch.device(device).type != "cuda":
                return func(*args, **kwargs)
            try:
                return func(*args, **kwargs)
            except torch.OutOfMemoryError as error:
                ledger["_owner_oom"] = error
                raise

    return ObserveOwner()


def cuda_input_fields(argument, *fields):
    """Declare CPU tensor fields of one dataclass input to upload in the capped child."""
    if (type(argument) not in (int, str) or isinstance(argument, int) and argument < 0
            or not fields or not all(isinstance(name, str) and name.isidentifier() for name in fields)
            or len(set(fields)) != len(fields)):
        raise ValueError("specify a positional index or keyword and distinct tensor fields")

    def decorate(factory):
        if hasattr(factory, "_cuda_input_fields"):
            raise ValueError("input transfer already declared")
        factory._cuda_input_fields = argument, fields
        return factory

    return decorate


def cuda_direct_allocations(factory=None, *, sample=None):
    """Optionally read (live, free) at the peak of a workspace freed before entry returns."""
    def decorate(inputs):
        inputs._cuda_direct_allocations = True
        inputs._cuda_workspace_sample = sample
        return inputs

    return decorate if factory is None else decorate(factory)


def _upload_warp_input(source):
    import warp as wp
    device = wp.get_device("cuda:0")
    if not source.device.is_cpu or not source.is_contiguous:
        raise TypeError("expected a contiguous CPU Warp array for CUDA input transfer")
    # Input preparation runs serially in a fresh client; restore its allocator before the algorithm.
    with wp.ScopedAllocator(device, device.default_allocator):
        dest = wp.empty(source.shape, dtype=source.dtype, device=device)
    wp.copy(dest, source)
    wp.synchronize_stream(wp.get_stream(device))
    return dest


def prepare_cuda_inputs(factory, values, *, _ledger=None, _initialize_torch=False):
    """Upload only the declared fields, keeping all other inputs as supplied by the factory."""
    spec = getattr(factory, "_cuda_input_fields", None)
    positions = getattr(factory, "_cuda_input_arguments", ())
    if spec is None and not positions:
        return values
    def upload(tensor):
        warp = sys.modules.get("warp")
        if warp is not None and isinstance(getattr(warp, "array", None), type) and isinstance(tensor, warp.array):
            try:
                return _upload_warp_input(tensor)
            except RuntimeError as error:
                native = _native_warp_allocation(error)
                if _ledger is not None and native:
                    _ledger["_warp_input_oom"] = error
                    _ledger["warp_allocator_oom"] = native
                raise
        import torch
        if type(tensor) is not torch.Tensor or tensor.device.type != "cpu":
            raise TypeError("expected a CPU tensor for CUDA input transfer")
        if _initialize_torch:
            torch.cuda.init()
        try:
            return tensor.to("cuda:0")
        except torch.OutOfMemoryError as error:
            if _ledger is not None:
                _ledger["_transfer_oom"] = error
            raise
    if positions:
        if not isinstance(values, tuple) or max(positions) >= len(values):
            raise TypeError("declared tensor position is missing from input tuple")
        values = tuple(upload(value) if i in positions else value for i, value in enumerate(values))
    if spec is None:
        return values
    argument, fields = spec
    source = values[argument]
    target = replace(source, **{name: upload(getattr(source, name)) for name in fields})
    if isinstance(values, tuple):
        return (*values[:argument], target, *values[argument + 1:])
    return {**values, argument: target}

@dataclass(frozen=True)
class ExceptionEvidence:
    """One structured cause or context emitted by the child."""

    exception_type: str
    code: int | None = None


@dataclass(frozen=True)
class ErrorEvidence:
    """Child exception and exact stage, with outermost cause first in chain."""

    exception_type: str | None
    stage: str
    code: int | None = None
    chain: tuple[ExceptionEvidence, ...] = ()
    native_diagnostic: str | None = None


@dataclass(frozen=True)
class ResourceResult:
    """Decoded child record, with process fields supplied by the parent."""

    exit_code: int | None
    status: str
    entry_calls: int
    peak_bytes: int | None = None
    error: ErrorEvidence | None = None
    timed_out: bool = False
    raw_stderr: str = ""


class CudaResourceUnavailable(RuntimeError):
    """The process cannot run the Linux CUDA/MPS example."""


_U64, _Int, _String, _Handle = ctypes.c_uint64, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p


class _Process(ctypes.Structure):
    _fields_ = [("returncode", _Int), ("timed_out", _Int), ("out", _String), ("err", _String)]

    @property
    def stdout(self):
        return self.out.decode("utf-8", errors="replace")

    @property
    def stderr(self):
        return self.err.decode("utf-8", errors="replace")


class _Result(ctypes.Structure):
    _fields_ = [(key, _Int) for key in (
        "exit_code", "status", "entry_calls", "timed_out", "has_peak", "has_error", "matches_error", "input_oom",
    )] + [("peak", _U64)]


@cache
def _native():
    """Load the adjacent native library or the repository's installed build."""
    suffix = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")
    directory = Path(__file__).resolve().parent
    path = directory / "native" / f"resource_touchstone.{suffix}"
    if not path.is_file():
        path = directory.parent.parent / "tmp/resource-dist/native" / path.name
    lib = ctypes.CDLL(str(path))
    ptr = ctypes.POINTER
    out = ptr(_U64)
    for name, args in {
        "check_budget": [_U64, _U64],
        "check_compute": [out, out],
        "check_result": [_Int, _U64, ptr(_Result)],
        "live_headroom": [_U64] * 4 + [out],
        "round_headroom": [_U64, out],
        "cap_mib": [_U64, _U64, _Int, out],
        "observed_peak": [_U64] * 6 + [out],
        "session_open": [ptr(_Handle)],
        "spawn": [_Handle, _Int, ptr(_String), _U64, ptr(_Process)],
        "trace_begin": [ptr(_Handle)],
        "trace_read": [_Handle, out, out, out],
        "trace_reset": [_Handle],
        "trace_end": [_Handle],
    }.items():
        getattr(lib, "rt_" + name).argtypes = args
    lib.rt_session_close.argtypes, lib.rt_session_close.restype = [_Handle], None
    lib.rt_session_uuid.argtypes, lib.rt_session_uuid.restype = [_Handle], _String
    lib.rt_error.argtypes, lib.rt_error.restype = [], _String
    lib.rt_trace_error.argtypes, lib.rt_trace_error.restype = [], _String
    return lib


def _check(status, *, trace=False, exception=AssertionError):
    if status:
        msg = (_native().rt_trace_error if trace else _native().rt_error)().decode(errors="replace")
        if status == 2:
            raise CudaResourceUnavailable(msg)
        raise exception(msg)


def _uint(value):
    return type(value) is int and 0 <= value < 2**64


def _bytes(function, *values, exception=AssertionError):
    if not all(map(_uint, values)):
        raise exception(f"expected nonnegative integer byte counts within uint64, got {values!r}")
    result = _U64()
    _check(function(*values, ctypes.byref(result)), exception=exception)
    return result.value


def _live_headroom(cap, peak, live, free):
    return _bytes(_native().rt_live_headroom, cap, peak, live, free)


def _process_int(value):
    return value if type(value) is int and 0 <= value < 2**31 else -1


class ResourceTouchstone:
    """One algorithm's minimum, maximum and compute cases, shared by three pytest functions.

    minimum=(input_factory, bytes), maximum=(input_factory, bytes, allowed_errors),
    compute=(independent_recount, expected_counts). The factories and recount take no arguments.
    """

    def __init__(self, *, entry, budget, minimum, maximum, compute):
        self._entry = entry
        self._budget = budget
        self._minimum_input, self._minimum_bytes = minimum
        self._maximum_input, self._maximum_bytes, self._errors = maximum
        self._recount, self._counts = compute
        if not all(callable(fn) for fn in (entry, budget, self._minimum_input, self._maximum_input, self._recount)):
            raise TypeError("entry, budget, both input factories and the recount must be callable")
        if not _uint(self._minimum_bytes):
            raise ValueError("minimum bytes must be a nonnegative integer")
        if not _uint(self._maximum_bytes) or self._maximum_bytes == 0:
            raise ValueError("maximum bytes must be a positive integer")
        if not isinstance(self._errors, tuple) or not self._errors or not all(type(e) is str and e for e in self._errors):
            raise ValueError("maximum requires the proposal's nonempty tuple of allowed errors")
        if not self._valid_counts(self._counts):
            raise ValueError("compute requires three nonnegative integer counts")
        self._budgets = {}
        self._headroom_by_device = {}
        self._lock = Lock()

    def assert_minimum_budget(self):
        self._reserve("minimum")

    def assert_minimum(self):
        self._trial("minimum", 100)

    def assert_maximum_budget(self):
        self._reserve("maximum")

    def assert_upper(self):
        self._trial("maximum", 105)

    def assert_lower(self):
        self._trial("maximum", 95)

    def assert_compute(self):
        actual = self._recount()
        if not self._valid_counts(actual):
            raise AssertionError(f"expected (D,F,I) {self._counts!r}, got {actual!r}")
        counts = _U64 * 3
        _check(_native().rt_check_compute(counts(*self._counts), counts(*actual)))

    @staticmethod
    def _valid_counts(value):
        return type(value) is tuple and len(value) == 3 and all(map(_uint, value))

    def _reserve(self, role):
        factory, expected = (self._minimum_input, self._minimum_bytes) if role == "minimum" else (
            self._maximum_input, self._maximum_bytes
        )
        with self._lock:
            if role not in self._budgets:
                inputs = factory()
                if isinstance(inputs, dict):
                    actual = self._budget(**inputs)
                elif isinstance(inputs, tuple):
                    actual = self._budget(*inputs)
                else:
                    raise TypeError("input factory must return a tuple or dictionary")
                self._budgets[role] = actual
            value = self._budgets[role]
        if not _uint(value):
            raise AssertionError(f"{role}: expected budget {expected} integer bytes, got {value!r}")
        _check(_native().rt_check_budget(expected, value))
        return value

    def _headroom(self, device):
        with self._lock:
            if device.gpu_uuid not in self._headroom_by_device:
                sample = device.sample(self._entry, self._minimum_input)
                headroom = _bytes(_native().rt_round_headroom, sample)
                runtime_pool = getattr(device, "runtime_pool_bytes", None)
                device.record(phase="headroom_frozen", sample_bytes=sample, headroom_bytes=headroom,
                              runtime_pool_bytes=runtime_pool)
                self._headroom_by_device[device.gpu_uuid] = headroom, runtime_pool
            return self._headroom_by_device[device.gpu_uuid]

    def _trial(self, role, percent):
        reserve = self._reserve(role)
        factory = self._minimum_input if role == "minimum" else self._maximum_input
        session = _module_device.get() or _CudaSession
        with session() as device:
            headroom, calibrated_pool = self._headroom(device)
            cap = _bytes(_native().rt_cap_mib, headroom, reserve, percent)
            result = device.run(self._entry, factory, cap)
            if (calibrated_pool is not None and isinstance(result, ResourceResult)
                    and result.status in {"success", "allocation_error"} and device.runtime_pool_bytes != calibrated_pool):
                raise AssertionError(f"runtime pool differs from calibration at {cap} MiB. Child result: {result!r}")
        if not isinstance(result, ResourceResult):
            raise AssertionError("backend did not return a ResourceResult")
        staged = hasattr(factory, "_cuda_input_fields") or hasattr(factory, "_cuda_input_arguments")
        direct_inputs = getattr(factory, "_cuda_direct_allocations", False)
        input_oom = (percent == 95 and result.entry_calls == 0 and result.status == "allocation_error"
                     and (result.error == ErrorEvidence("torch.OutOfMemoryError", _CUDA_INPUT_OWNER)
                          or staged and result.error == ErrorEvidence("torch.OutOfMemoryError", _CUDA_TRANSFER)
                          or result.error is not None and (
                              staged and result.error.stage == _WARP_TRANSFER
                              or direct_inputs and result.error.stage == _CUDA_INPUT_OWNER)
                          and result.error.exception_type == "builtins.RuntimeError" and result.error.code == 2
                          and _WARP_DIRECT_OOM.fullmatch(result.error.native_diagnostic or "")))
        matches = isinstance(result.error, ErrorEvidence) and any(_matches_error(r, result.error) for r in self._errors)
        measured = _uint(result.peak_bytes)
        record = _Result(_process_int(result.exit_code), {"success": 1, "allocation_error": 2}.get(result.status, 0),
                         _process_int(result.entry_calls), bool(result.timed_out), measured, result.error is not None,
                         matches, bool(input_oom), result.peak_bytes if measured else 0)
        try:
            _check(_native().rt_check_result(percent, reserve, record))
        except AssertionError as failure:
            raise AssertionError(f"{failure} at {cap} MiB. Child result: {result!r}") from failure


def _matches_error(rule, error):
    if rule == _WARP_OOM:
        return type(error.code) is int and error.code == 2 and bool(_WARP_OOM_LINE.fullmatch(error.native_diagnostic or ""))
    if rule == "本次设备分配失败并返回 CUDA 错误 2":
        return error.stage in {"Warp分配", "cuMemAllocAsync", "cuMemAllocFromPoolAsync", "cuMemAlloc_v2"} and (
            type(error.code) is int and error.code == 2
        )
    if rule == "CUDA错误2":
        return error.code == 2 and type(error.code) is int
    name, _, detail = rule.replace("(", "（").replace(")", "）").partition("（")
    qualified = name if "." in name else "builtins." + name
    if error.exception_type != qualified:
        return False
    if not detail:
        return True
    if not detail.endswith("）"):
        return False
    parts = re.split("[,，]", detail[:-1])
    for condition in map(str.strip, parts):
        code = re.fullmatch(r"CUDA\s*(?:错误)?\s*(\d+)", condition)
        if code:
            if type(error.code) is not int or error.code != int(code[1]):
                return False
        else:
            stages = condition.split("/")
            if error.stage not in stages and not ("输入" in stages and error.stage in {
                _CUDA_TRANSFER, _CUDA_INPUT_OWNER, _WARP_TRANSFER,
            }):
                return False
    return True


_PREFIX = "CUDA_RESOURCE_RESULT="


class CudaAllocationError(RuntimeError):
    """CUDA Driver allocation failure with its original stage and result code."""

    def __init__(self, stage, code):
        super().__init__(f"{stage} returned CUDA error {code}")
        self.stage = stage
        self.code = code


class _Driver:
    def __init__(self):
        self.lib = ctypes.CDLL("libcuda.so.1")
        self.call("cuInit", 0)
        self.device = ctypes.c_int()
        self.call("cuDeviceGet", ctypes.byref(self.device), 0)

    def call(self, name, *args):
        code = getattr(self.lib, name)(*args)
        if code == 2 and name == "cuMemAllocAsync":
            raise CudaAllocationError(name, code)
        if code:
            raise RuntimeError(f"{name} returned CUDA error {code}")


class _PoolProperties(ctypes.Structure):
    # CUmemPoolProps v1. The trailing extension fields use their default (zero) values.
    _fields_ = [("alloc_type", ctypes.c_int), ("handle_types", ctypes.c_int),
                ("location_type", ctypes.c_int), ("location_id", ctypes.c_int),
                ("win32_security", ctypes.c_void_p), ("reserved", ctypes.c_ubyte * 64)]


@contextmanager
def _warp_runtime_pool(ledger):
    """Keep Warp's stream bootstrap reserve separate from the allocator used by the entry."""
    try:
        import warp
    except ModuleNotFoundError as error:
        if error.name != "warp":
            raise
        warp = None
    if warp is None:
        ledger["runtime_pool_bytes"] = 0
        yield
        return
    driver = _Driver()
    previous, pool = ctypes.c_void_p(), ctypes.c_void_p()
    driver.call("cuDeviceGetMemPool", ctypes.byref(previous), driver.device)
    props = _PoolProperties(alloc_type=1, location_type=1, location_id=driver.device.value)
    driver.call("cuMemPoolCreate", ctypes.byref(pool), ctypes.byref(props))
    try:
        threshold = ctypes.c_uint64(2**64 - 1)
        driver.call("cuMemPoolSetAttribute", pool, 4, ctypes.byref(threshold))
        driver.call("cuDeviceSetMemPool", driver.device, pool)
        try:
            warp.init()
            warp.synchronize_device("cuda:0")
        finally:
            driver.call("cuDeviceSetMemPool", driver.device, previous)
        current = ctypes.c_uint64()
        driver.call("cuMemPoolGetAttribute", pool, 5, ctypes.byref(current))
        ledger["runtime_pool_bytes"] = current.value
        # CUDA may lend an idle pool's backing to another allocator even with its release
        # threshold set. Keep exactly the storage already acquired by Warp unavailable to
        # the workload under pressure, so calibrated H stays a physical, fixed overhead.
        pin = ctypes.c_uint64()
        try:
            if current.value:
                with warp.ScopedDevice("cuda:0"):
                    driver.call("cuMemAllocFromPoolAsync", ctypes.byref(pin), ctypes.c_size_t(current.value),
                                pool, ctypes.c_void_p())
                    driver.call("cuCtxSynchronize")
                driver.call("cuMemPoolGetAttribute", pool, 5, ctypes.byref(current))
                if current.value != ledger["runtime_pool_bytes"]:
                    raise RuntimeError("holding the runtime reserve grew its pool")
            yield
        finally:
            if pin.value:
                with warp.ScopedDevice("cuda:0"):
                    driver.call("cuMemFreeAsync", pin, ctypes.c_void_p())
                    driver.call("cuCtxSynchronize")
            driver.call("cuMemPoolGetAttribute", pool, 5, ctypes.byref(current))
            if current.value != ledger["runtime_pool_bytes"]:
                raise RuntimeError("CUDA runtime pool reservation changed across the measured workload")
    finally:
        driver.call("cuMemPoolDestroy", pool)


_scan_sample = ContextVar("warp_scan_return_sample", default=None)
_WARP_OOM = "Warp CUDA error 2: out of memory"
_WARP_OOM_LINE = re.compile(re.escape(_WARP_OOM) + r"(?: \(in function ([\w:]+), [^()\r\n]+:\d+\))?")
_WARP_SCAN_OOM = re.compile(re.escape(_WARP_OOM) + r" \(in function wp_alloc_device_async, [^()\r\n]+:\d+\)")
_WARP_DIRECT_OOM = re.compile(re.escape(_WARP_OOM) + r" \(in function wp_alloc_device_default, [^()\r\n]+:\d+\)")


def _native_warp_allocation(error):
    """Verify the actual allocator's null-pointer failure, including an explicitly chained wrapper."""
    context = sys.modules.get("warp._src.context")
    if context is None or type(error) is not RuntimeError:
        return None
    cause = error if error.__cause__ is None else error.__cause__
    if type(cause) is not RuntimeError or cause.__context__ is not None or cause.__cause__ is not None:
        return None
    frame = cause.__traceback__
    while frame and frame.tb_next:
        frame = frame.tb_next
    allocators = ((getattr(context, "CudaMempoolAllocator", None), _WARP_SCAN_OOM),
                  (getattr(context, "CudaDefaultAllocator", None), _WARP_DIRECT_OOM))
    signature = next((rx for cls, rx in allocators if cls is not None and frame is not None
                      and frame.tb_frame.f_code is cls.allocate.__code__), None)
    if signature is None:
        return None
    local = frame.tb_frame.f_locals
    if local.get("ptr", True):
        return None
    if str(cause) != f"Failed to allocate {local['size_in_bytes']} bytes on device '{local['self'].device}'":
        return None
    native = context.runtime.get_error_string().strip()
    if signature.fullmatch(native) and (cause is error or native in str(error)):
        return native
    return None


@contextmanager
def _watch_warp_scans(enabled, ledger):
    """Install before loading the workload so imports of the public scan also see the hook."""
    if not enabled:
        yield
        return
    try:
        from warp import utils
    except ModuleNotFoundError as error:
        if error.name != "warp":
            raise
        utils = None
    if utils is None:
        yield
        return

    scan = utils.array_scan

    @wraps(scan)
    def observed_scan(*args, **kwargs):
        sample = _scan_sample.get()
        try:
            result = scan(*args, **kwargs)
        except RuntimeError as error:
            if (sample is not None and type(error) is RuntimeError and error.__cause__ is None
                    and error.__context__ is None and _WARP_SCAN_OOM.fullmatch(str(error).strip())):
                ledger["_warp_scan_exception"] = error
            raise
        if sample is not None:
            sample()
        return result

    utils.array_scan = observed_scan
    try:
        yield
    finally:
        utils.array_scan = scan
        ledger.pop("_warp_scan_exception", None)


class _Trace:
    def __init__(self):
        self.handle = _Handle()
        _check(_native().rt_trace_begin(ctypes.byref(self.handle)), trace=True, exception=RuntimeError)

    def _read(self):
        current, peak, minimum = _U64(), _U64(), _U64()
        _check(_native().rt_trace_read(self.handle, current, peak, minimum), trace=True, exception=RuntimeError)
        return current.value, peak.value, minimum.value

    current_bytes = property(lambda self: self._read()[0])
    peak_bytes = property(lambda self: self._read()[1])
    minimum_bytes = property(lambda self: self._read()[2])

    def reset_peak(self):
        _check(_native().rt_trace_reset(self.handle), trace=True, exception=RuntimeError)


@contextmanager
def track_cuda_direct():
    """Observe direct allocations across runtime and driver calls in the worker."""
    trace = _Trace()
    try:
        yield trace
    finally:
        _check(_native().rt_trace_end(trace.handle), trace=True, exception=RuntimeError)


def _observe_device(invoke, args, kwargs, cap_bytes, ledger):
    """Require contemporaneous evidence for the combined reserve in the isolated process."""
    direct = ledger.get("_direct")
    try:
        torch = sys.modules.get("torch") if direct else import_module("torch")
    except ModuleNotFoundError as error:
        if error.name != "torch":
            raise
        torch = None
    driver = _Driver()
    context = ctypes.c_void_p()
    driver.call("cuDevicePrimaryCtxRetain", ctypes.byref(context), driver.device)
    try:
        driver.call("cuCtxSetCurrent", context)
        cuda = torch.cuda if torch is not None else None
        if cuda is not None:
            cuda.init()
            if cuda.get_allocator_backend() != "native":
                raise RuntimeError("the measured torch scope requires its native allocator")
            cuda.synchronize()
            cuda.reset_peak_memory_stats()
        pool = ctypes.c_void_p()
        driver.call("cuDeviceGetDefaultMemPool", ctypes.byref(pool), driver.device)
        current, high = 5, 6  # CU_MEMPOOL_ATTR_RESERVED_MEM_{CURRENT,HIGH}
        value = ctypes.c_uint64()
        driver.call("cuMemPoolSetAttribute", pool, high, ctypes.byref(value))
        driver.call("cuMemPoolGetAttribute", pool, current, ctypes.byref(value))
        pool_start = value.value
        torch_start = cuda.memory_reserved() if cuda else 0
        if direct:
            if torch_start > direct.current_bytes:
                raise RuntimeError("CUDA trace began after Torch reserved device memory")
            direct.reset_peak()
        raw_start = direct.current_bytes if direct else torch_start
        scan_peak = 0

        def sample_scan_return():
            nonlocal scan_peak
            torch_bytes = cuda.memory_reserved(0) if cuda else 0
            pool_bytes = ctypes.c_uint64()
            driver.call("cuMemPoolGetAttribute", pool, current, ctypes.byref(pool_bytes))
            combined = (direct.current_bytes if direct else torch_bytes) + pool_bytes.value
            ledger["scan_returns"] = ledger.get("scan_returns", 0) + 1
            if combined > scan_peak or "scan_peak_bytes" not in ledger:
                scan_peak = combined
                ledger["scan_peak_bytes"] = {"torch": torch_bytes, "cuda_pool": pool_bytes.value}
                if direct:
                    ledger["scan_peak_bytes"]["nonpool"] = direct.current_bytes

        token = _scan_sample.set(sample_scan_return)
        try:
            output = invoke(*args, **kwargs)  # Keep returned allocations live through the final observation.
        except Exception as error:
            scan_failed = ledger.pop("_warp_scan_exception", None) is error
            native = None if scan_failed else _native_warp_allocation(error)
            message = str(error).strip()
            runtime = getattr(sys.modules.get("warp._src.context"), "runtime", None)
            reported = (type(error) is RuntimeError and error.__cause__ is None and error.__context__ is None
                        and _WARP_OOM_LINE.fullmatch(message) and runtime and runtime.get_error_string().strip() == message)
            if scan_failed or native is not None or reported:
                driver.call("cuCtxSetCurrent", context)
                driver.call("cuCtxSynchronize")
                if scan_failed:
                    ledger["warp_scan_oom"] = str(error).strip()
                elif native is not None:
                    ledger["warp_allocator_oom"] = native
                else:
                    ledger["warp_reported_oom"] = message
                ledger["_target_allocation_error"] = error
            elif torch is not None and isinstance(error, torch.OutOfMemoryError):
                ledger["_target_allocation_error"] = error
                ledger["allocation_stage"] = getattr(error, "stage", "torch.cuda")
            elif (getattr(error, "code", None) == 2 and getattr(error, "stage", "") in
                  {"cuMemAllocAsync", "cuMemAllocFromPoolAsync", "cuMemAlloc_v2", "cudaMalloc", "Warp分配"}):
                ledger["_target_allocation_error"] = error
            elif isinstance(error, MemoryError) and getattr(error, "stage", None):
                ledger["_target_allocation_error"] = error
            raise
        finally:
            _scan_sample.reset(token)
        driver.call("cuCtxSetCurrent", context)
        driver.call("cuCtxSynchronize")
        driver.call("cuMemPoolGetAttribute", pool, high, ctypes.byref(value))
        pool_peak = value.value
        driver.call("cuMemPoolGetAttribute", pool, current, ctypes.byref(value))
        torch_end = cuda.memory_reserved() if cuda else 0
        torch_peak = cuda.max_memory_reserved() if cuda else 0
        if direct and torch_peak > direct.peak_bytes:
            raise RuntimeError("CUPTI did not observe all native Torch segments")
        raw_peak = direct.peak_bytes if direct else torch_peak
        raw_end = direct.current_bytes if direct else torch_end
        floor = direct.minimum_bytes if direct else 0
        end = raw_end + value.value
        peak = _bytes(_native().rt_observed_peak, raw_peak, pool_peak, pool_start + raw_start, end, floor,
                      scan_peak, exception=RuntimeError)
        if direct:
            ledger.update(direct_peak_bytes=raw_peak, direct_end_bytes=raw_end, cuda_pool_peak_bytes=pool_peak)
        free, total = ctypes.c_size_t(), ctypes.c_size_t()
        driver.call("cuMemGetInfo_v2", ctypes.byref(free), ctypes.byref(total))
        ledger["headroom_bytes"] = cap_bytes - free.value - end
        del output
        return peak
    finally:
        driver.call("cuDevicePrimaryCtxRelease_v2", driver.device)


def _name(function):
    module = function.__module__
    if module in (__name__, "__main__") and getattr(function, "__globals__", None) is globals():
        module = "__resource_helper__"
    return f"{module}:{function.__qualname__}"


def _resolve(reference):
    module, name = reference.split(":", 1)
    obj = sys.modules[__name__] if module == "__resource_helper__" else import_module(module)
    for part in name.split("."):
        obj = getattr(obj, part)
    return obj


def _type_name(cls):
    if cls is CudaAllocationError:
        return "resource_touchstone.CudaAllocationError"
    return f"{cls.__module__}.{cls.__qualname__}"


def _qualified_error(error):
    return _type_name(type(error))


def _error_chain(error):
    seen = {id(error)}
    chain = []
    while error is not None:
        error = error.__cause__ or error.__context__
        if error is None or id(error) in seen:
            break
        seen.add(id(error))
        chain.append(ExceptionEvidence(_qualified_error(error), getattr(error, "code", None)))
    return tuple(chain)


def _worker(request, *, physical=False):
    sys.path[:0] = request["search_path"]
    ledger = {}
    entry_calls = 0

    def invoke(*args, **kwargs):
        nonlocal entry_calls
        entry_calls += 1
        return entry(*args, **kwargs)

    try:
        observer = _resolve(request["observer"])
        workload = observer is _observe_device and request["factory"] is not None
        runtime_scope = _warp_runtime_pool(ledger) if physical and workload else nullcontext()
        with runtime_scope, _watch_warp_scans(workload, ledger), ExitStack() as measurement:
            entry = _resolve(request["entry"])
            factory = _resolve(request["factory"]) if request["factory"] else None
            warm_cuda_runtime(factory)
            def begin_direct():
                if workload and "_direct" not in ledger:
                    tracker = measurement.enter_context(track_cuda_direct())
                    ledger["_direct"] = tracker
                    measurement.callback(ledger.pop, "_direct")

            if getattr(factory, "_cuda_direct_allocations", False):
                begin_direct()
            token = _input_ledger.set(ledger)
            try:
                values = factory() if factory else tuple(request["args"])
            finally:
                _input_ledger.reset(token)
            if hasattr(factory, "_cuda_input_fields") or hasattr(factory, "_cuda_input_arguments"):
                warp_type = getattr(sys.modules.get("warp"), "array", None)
                if isinstance(warp_type, type):
                    positions = getattr(factory, "_cuda_input_arguments", ())
                    selected = [values[i] for i in positions]
                    fields = getattr(factory, "_cuda_input_fields", None)
                    if fields:
                        selected.extend(getattr(values[fields[0]], name) for name in fields[1])
                    if any(isinstance(t, warp_type) for t in selected):
                        begin_direct()
                values = prepare_cuda_inputs(factory, values, _ledger=ledger, _initialize_torch=True)
            if isinstance(values, dict):
                args, kwargs = (), values
            elif isinstance(values, tuple):
                args, kwargs = values, {}
            else:
                raise TypeError("input factory must return a tuple or a dictionary")
            sample = getattr(factory, "_cuda_workspace_sample", None) if workload else None
            snapshot = measurement.enter_context(sample()) if sample else None
            cap_bytes = request["cap_mib"] * MIB
            peak = observer(invoke, args, kwargs, cap_bytes, ledger)
            if snapshot is not None:
                live, free = snapshot()
                ledger["headroom_bytes"] = _live_headroom(cap_bytes, peak, live, free)
                ledger.update(workspace_live_bytes=live, workspace_free_bytes=free)
        result = ResourceResult(exit_code=0, status="success", entry_calls=entry_calls, peak_bytes=peak)
    except Exception as error:
        transfer_oom = ledger.pop("_transfer_oom", None) is error
        warp_transfer_oom = ledger.pop("_warp_input_oom", None) is error
        warp_owner_oom = ledger.pop("_warp_owner_oom", None) is error
        owner_oom = ledger.pop("_owner_oom", None) is error
        allocation = ledger.pop("_target_allocation_error", None) is error or any((
            transfer_oom, warp_transfer_oom, owner_oom, warp_owner_oom,
        ))
        code = ALLOCATION_ERROR_EXIT_CODE if allocation else 2
        evidence = ErrorEvidence(
            exception_type=_qualified_error(error), stage=getattr(error, "stage", ledger.get("allocation_stage", "observer")),
            code=getattr(error, "code", None), chain=_error_chain(error),
        )
        if allocation and ("warp_scan_oom" in ledger or "warp_allocator_oom" in ledger):
            evidence = ErrorEvidence(_qualified_error(error), "Warp分配", 2, _error_chain(error))
        elif allocation and "warp_reported_oom" in ledger:
            evidence = ErrorEvidence(_qualified_error(error), "Warp CUDA", 2)
        if transfer_oom:
            evidence = ErrorEvidence(_qualified_error(error), _CUDA_TRANSFER, chain=_error_chain(error))
        if warp_transfer_oom:
            evidence = ErrorEvidence(_qualified_error(error), _WARP_TRANSFER, 2, _error_chain(error))
        if warp_owner_oom:
            evidence = ErrorEvidence(_qualified_error(error), _CUDA_INPUT_OWNER, 2, _error_chain(error))
        if owner_oom:
            evidence = ErrorEvidence(_qualified_error(error), _CUDA_INPUT_OWNER, chain=_error_chain(error))
        result = ResourceResult(
            exit_code=code, status="allocation_error" if allocation else "operation_error",
            entry_calls=entry_calls, error=evidence, raw_stderr=str(error),
        )
    ledger.pop("_target_allocation_error", None)
    ledger.pop("_owner_oom", None)
    print(_PREFIX + json.dumps({"result": asdict(result), "ledger": ledger}), flush=True)
    return result.exit_code


class _CudaSession:
    """Invoke Python factories in isolated clients of the native MPS session."""

    def __init__(self):
        self.handle = _Handle()

    def __enter__(self):
        self._temporary = tempfile.TemporaryDirectory(prefix="algo-evidence-")
        try:
            _check(_native().rt_session_open(self.handle), exception=RuntimeError)
            self.gpu_uuid = _native().rt_session_uuid(self.handle).decode()
            self.record(phase="device", uuid=self.gpu_uuid)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        if self.handle:
            _native().rt_session_close(self.handle)
            self.handle = _Handle()
        self._temporary.cleanup()

    def _spawn(self, command, cap_mib):
        args = (_String * len(command))(*(arg.encode() for arg in command))
        child = _Process()
        _check(_native().rt_spawn(self.handle, len(args), args, cap_mib, child), exception=RuntimeError)
        return child

    def _dispatch(self, entry, args, cap_mib, *, factory=None, phase):
        request = {"entry": _name(entry), "args": list(args), "factory": _name(factory) if factory else None,
                   "helper_module": __name__, "observer": _name(_observe_device),
                   "cap_mib": cap_mib, "search_path": list(map(str, sys.path))}
        command = [sys.executable, str(Path(__file__).resolve()), "--worker", json.dumps(request)]
        child = self._spawn(command, cap_mib)
        if child.timed_out:
            result = ResourceResult(exit_code=None, status="operation_error", entry_calls=0,
                                    timed_out=True, raw_stderr=child.stderr)
            self.record(phase=phase, request=request, result=asdict(result), ledger={})
            return result, {}
        rows = [line for line in child.stdout.splitlines() if line.strip()]
        ledger = {}
        frames = [line for line in rows if line.startswith(_PREFIX)]
        if len(frames) == 1 and rows[-1] == frames[0]:
            try:
                payload = json.loads(frames[0][len(_PREFIX):])
                result_fields, ledger = payload["result"], payload["ledger"]
                if len(rows) > 1:
                    ledger["worker_stdout"] = "\n".join(rows[:-1])
                if result_fields["exit_code"] != child.returncode:
                    raise ValueError("worker result disagrees with its real exit status")
                error = result_fields.pop("error")
                if error is not None:
                    error["chain"] = tuple(ExceptionEvidence(**cause) for cause in error["chain"])
                result_fields["error"] = ErrorEvidence(**error) if error is not None else None
                result = ResourceResult(**result_fields)
                reported = ledger.get("warp_reported_oom")
                diagnostic = ledger.get("warp_scan_oom") or ledger.get("warp_allocator_oom") or reported
                if child.stderr.strip() or diagnostic is not None:
                    line = child.stderr.strip()
                    warp_oom = _WARP_OOM_LINE.fullmatch(line)
                    warp_input = (result.entry_calls == 0 and result.error is not None
                                  and result.error.stage in {_WARP_TRANSFER, _CUDA_INPUT_OWNER}
                                  and "warp_allocator_oom" in ledger and _WARP_DIRECT_OOM.fullmatch(line))
                    expected_stage = (result.error.stage if warp_input else
                                      ("Warp CUDA" if reported is not None else "Warp分配"))
                    confirmed = (
                        warp_oom and diagnostic == line
                        and (reported is not None or _WARP_SCAN_OOM.fullmatch(line) or _WARP_DIRECT_OOM.fullmatch(line))
                        and result.exit_code == ALLOCATION_ERROR_EXIT_CODE and result.status == "allocation_error"
                        and (result.entry_calls == 1 or warp_input) and result.error is not None
                        and (result.error.exception_type, result.error.stage, result.error.code)
                        == ("builtins.RuntimeError", expected_stage, 2)
                        and ("warp_allocator_oom" in ledger or diagnostic == result.raw_stderr.strip())
                    )
                    details = "\n".join(filter(None, (result.raw_stderr, child.stderr)))
                    if confirmed:
                        result = replace(result, error=replace(result.error, native_diagnostic=line), raw_stderr=details)
                    elif (warp_oom and diagnostic is None and result.exit_code == 0
                          and result.status == "success" and result.error is None):
                        evidence = ErrorEvidence(None, warp_oom.group(1) or "Warp CUDA", 2, native_diagnostic=line)
                        result = replace(result, status="allocation_error", error=evidence, raw_stderr=details)
                    elif (warp_oom and diagnostic is None and result.exit_code == ALLOCATION_ERROR_EXIT_CODE
                          and result.status == "allocation_error" and result.error is not None
                          and result.error.exception_type == "torch.OutOfMemoryError"):
                        result = replace(result, raw_stderr=details)
                    else:
                        result = replace(result, status="operation_error",
                                         raw_stderr=f"unconfirmed child diagnostics:\n{details}")
            except (KeyError, ValueError, TypeError) as error:
                result = ResourceResult(exit_code=child.returncode, status="operation_error", entry_calls=0,
                                        raw_stderr=f"invalid child evidence: {error}\n{child.stderr}")
        else:
            result = ResourceResult(exit_code=child.returncode, status="operation_error", entry_calls=0,
                                    raw_stderr=child.stdout + child.stderr)
        self.record(phase=phase, request=request, result=asdict(result), ledger=ledger)
        return result, ledger

    def record(self, **record):
        with (Path(self._temporary.name) / "evidence.jsonl").open("a", encoding="utf-8") as output:
            output.write(json.dumps(record, sort_keys=True) + "\n")

    def sample(self, entry, factory):
        result, ledger = self._dispatch(entry, (), 1024, factory=factory, phase="headroom_calibration")
        if result.exit_code != 0 or result.status != "success" or result.entry_calls != 1 or result.peak_bytes is None:
            raise RuntimeError(f"headroom calibration failed: {result!r}")
        self.runtime_pool_bytes = ledger.get("runtime_pool_bytes")
        return ledger["headroom_bytes"]

    def run(self, entry, factory, cap_mib):
        result, ledger = self._dispatch(entry, (), cap_mib, factory=factory, phase="touchstone")
        self.runtime_pool_bytes = ledger.get("runtime_pool_bytes")
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", required=True)
    options = parser.parse_args()
    request = json.loads(options.worker)
    sys.modules[request["helper_module"]] = sys.modules[__name__]
    return _worker(request, physical=True)


if __name__ == "__main__":
    raise SystemExit(main())
