"""Copy this file into a project and call the six resource assertions from parameterless tests."""

import argparse
import ctypes
import json
import os
import re
from threading import Lock
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from contextlib import ExitStack, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from functools import wraps
from importlib import import_module
from pathlib import Path

MIB = 1 << 20
ALLOCATION_ERROR_EXIT_CODE = 3
_CUDA_TRANSFER = "Tensor.to(cuda)"
_CUDA_INPUT_OWNER = "CUDA input allocation"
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

    with ObserveOwner():
        yield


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


def prepare_cuda_inputs(factory, values, *, _ledger=None):
    """Upload only the declared fields, keeping all other inputs as supplied by the factory."""
    spec = getattr(factory, "_cuda_input_fields", None)
    positions = getattr(factory, "_cuda_input_arguments", ())
    if spec is None and not positions:
        return values
    import torch

    def upload(tensor):
        if type(tensor) is not torch.Tensor or tensor.device.type != "cpu":
            raise TypeError("expected a CPU tensor for CUDA input transfer")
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
        if type(self._minimum_bytes) is not int or self._minimum_bytes < 0:
            raise ValueError("minimum bytes must be a nonnegative integer")
        if type(self._maximum_bytes) is not int or self._maximum_bytes <= 0:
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
        self._assert_success(*self._trial("minimum", 100), self._minimum_bytes)

    def assert_maximum_budget(self):
        self._reserve("maximum")

    def assert_upper(self):
        self._assert_success(*self._trial("maximum", 105), self._maximum_bytes)

    def assert_lower(self):
        result, cap = self._trial("maximum", 95)
        if result.exit_code != ALLOCATION_ERROR_EXIT_CODE or result.status != "allocation_error":
            self._fail_trial("expected a child allocation error (exit 3)", cap, result)
        if not isinstance(result.error, ErrorEvidence) or not any(
            _matches_error(rule, result.error) for rule in self._errors
        ):
            self._fail_trial(f"allocation error did not match {self._errors!r}", cap, result)

    def assert_compute(self):
        actual = self._recount()
        if not self._valid_counts(actual) or actual != self._counts:
            raise AssertionError(f"expected (D,F,I) {self._counts!r}, got {actual!r}")

    @staticmethod
    def _valid_counts(value):
        return type(value) is tuple and len(value) == 3 and all(type(n) is int and n >= 0 for n in value)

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
        if type(value) is not int or value != expected:
            raise AssertionError(f"{role}: expected budget {expected} integer bytes, got {value!r}")
        return value

    def _headroom(self, device):
        with self._lock:
            if device.gpu_uuid not in self._headroom_by_device:
                sample = device.sample(self._entry, self._minimum_input)
                if type(sample) is not int or sample < 0:
                    raise AssertionError("headroom_bytes must be a nonnegative integer")
                headroom = ((sample + MIB - 1) // MIB) * MIB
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
            denominator = 100 * MIB
            cap = (100 * headroom + percent * reserve + denominator - 1) // denominator
            if percent == 95:
                largest_strict_lower = (headroom + reserve - 1) // MIB
                cap = min(cap, largest_strict_lower)
                if cap < 1:
                    raise AssertionError(f"no positive MiB lower limit below {headroom + reserve} bytes")
            result = device.run(self._entry, factory, cap)
            if (calibrated_pool is not None and isinstance(result, ResourceResult)
                    and result.status in {"success", "allocation_error"} and device.runtime_pool_bytes != calibrated_pool):
                self._fail_trial("runtime pool differs from calibration", cap, result)
        if not isinstance(result, ResourceResult):
            raise AssertionError("backend did not return a ResourceResult")
        if result.timed_out:
            self._fail_trial("child timed out", cap, result)
        if type(result.exit_code) is not int or result.exit_code < 0:
            self._fail_trial("child has no normal process exit", cap, result)
        staged = hasattr(factory, "_cuda_input_fields") or hasattr(factory, "_cuda_input_arguments")
        input_oom = (percent == 95 and result.entry_calls == 0 and result.status == "allocation_error"
                     and (result.error == ErrorEvidence("torch.OutOfMemoryError", _CUDA_INPUT_OWNER)
                          or staged and result.error == ErrorEvidence("torch.OutOfMemoryError", _CUDA_TRANSFER)))
        if type(result.entry_calls) is not int or (result.entry_calls != 1 and not input_oom):
            self._fail_trial("child must report exactly one entry dispatch", cap, result)
        return result, cap

    def _assert_success(self, result, cap, expected):
        if result.exit_code != 0 or result.status != "success" or result.error is not None:
            self._fail_trial("expected successful entry completion (exit 0)", cap, result)
        if type(result.peak_bytes) is not int or result.peak_bytes != expected:
            self._fail_trial(f"expected measured peak {expected} integer bytes", cap, result)

    @staticmethod
    def _fail_trial(reason, cap, result):
        raise AssertionError(f"{reason} at {cap} MiB. Child result: {result!r}")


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
            if error.stage not in stages and not ("输入" in stages and error.stage in {_CUDA_TRANSFER, _CUDA_INPUT_OWNER}):
                return False
    return True


_PREFIX = "CUDA_RESOURCE_RESULT="
_SYSTEM_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE")


class CudaResourceUnavailable(RuntimeError):
    """The process cannot run the Linux CUDA/MPS example."""


@dataclass(frozen=True)
class CudaMpsAdapter:
    """Importable discovery, allocator observation and a two-cap enforcement probe."""

    discover: Callable[[], str]
    observe: Callable[..., int]
    probe_entry: Callable
    probe_args: tuple
    probe_bytes: int
    probe_oom_stage: str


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


def _device_uuid():
    driver = _Driver()
    value = ctypes.create_string_buffer(16)
    driver.call("cuDeviceGetUuid", value, driver.device)
    return "GPU-" + str(uuid.UUID(bytes=value.raw))


def _pool_allocate(size):
    driver = _Driver()
    pointer = ctypes.c_uint64()
    driver.call("cuMemAllocAsync", ctypes.byref(pointer), ctypes.c_size_t(size), ctypes.c_void_p())
    driver.call("cuMemFreeAsync", pointer, ctypes.c_void_p())
    driver.call("cuCtxSynchronize")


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


def _native_warp_allocation(error):
    """Verify the actual allocator's null-pointer failure, including an explicitly chained wrapper."""
    context = sys.modules.get("warp._src.context")
    allocator = getattr(context, "CudaMempoolAllocator", None)
    if allocator is None or type(error) is not RuntimeError:
        return None
    cause = error if error.__cause__ is None else error.__cause__
    if type(cause) is not RuntimeError or cause.__context__ is not None or cause.__cause__ is not None:
        return None
    frame = cause.__traceback__
    while frame and frame.tb_next:
        frame = frame.tb_next
    if frame is None or frame.tb_frame.f_code is not allocator.allocate.__code__:
        return None
    local = frame.tb_frame.f_locals
    if local.get("ptr", True):
        return None
    if str(cause) != f"Failed to allocate {local['size_in_bytes']} bytes on device '{local['self'].device}'":
        return None
    native = context.runtime.get_error_string().strip()
    if _WARP_SCAN_OOM.fullmatch(native) and (cause is error or native in str(error)):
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


def _observe_device(invoke, args, kwargs, cap_bytes, ledger, *, measure_torch=True):
    """Measure the CUDA default pool and, when installed, PyTorch's native allocator on device zero."""
    try:
        torch = import_module("torch") if measure_torch else None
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
        scan_peak = 0

        def sample_scan_return():
            nonlocal scan_peak
            torch_bytes = cuda.memory_reserved(0) if cuda else 0
            pool_bytes = ctypes.c_uint64()
            driver.call("cuMemPoolGetAttribute", pool, current, ctypes.byref(pool_bytes))
            combined = torch_bytes + pool_bytes.value
            ledger["scan_returns"] = ledger.get("scan_returns", 0) + 1
            if combined > scan_peak or "scan_peak_bytes" not in ledger:
                scan_peak = combined
                ledger["scan_peak_bytes"] = {"torch": torch_bytes, "cuda_pool": pool_bytes.value}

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
                  {"cuMemAllocAsync", "cuMemAllocFromPoolAsync", "cuMemAlloc_v2", "Warp分配"}):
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
        end = torch_end + value.value
        peak = torch_peak + pool_peak
        observed = max(pool_start + torch_start, end, pool_peak, torch_peak, scan_peak)
        if observed != peak:
            raise RuntimeError("simultaneous reserve of CUDA pool and torch allocator cannot be established")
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
        with runtime_scope, _watch_warp_scans(workload, ledger):
            entry = _resolve(request["entry"])
            factory = _resolve(request["factory"]) if request["factory"] else None
            warm_cuda_runtime(factory)
            token = _input_ledger.set(ledger)
            try:
                values = factory() if factory else tuple(request["args"])
            finally:
                _input_ledger.reset(token)
            if hasattr(factory, "_cuda_input_fields") or hasattr(factory, "_cuda_input_arguments"):
                import torch

                torch.cuda.init()
                values = prepare_cuda_inputs(factory, values, _ledger=ledger)
            if isinstance(values, dict):
                args, kwargs = (), values
            elif isinstance(values, tuple):
                args, kwargs = values, {}
            else:
                raise TypeError("input factory must return a tuple or a dictionary")
            options = {"measure_torch": False} if observer is _observe_device and entry is _pool_allocate else {}
            peak = observer(invoke, args, kwargs, request["cap_mib"] * MIB, ledger, **options)
        result = ResourceResult(exit_code=0, status="success", entry_calls=entry_calls, peak_bytes=peak)
    except Exception as error:
        transfer_oom = ledger.pop("_transfer_oom", None) is error
        owner_oom = ledger.pop("_owner_oom", None) is error
        allocation = ledger.pop("_target_allocation_error", None) is error or transfer_oom or owner_oom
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
    """Own a private MPS service and dispatch isolated interpreters."""

    def __init__(self):
        self.adapter = CudaMpsAdapter(_device_uuid, _observe_device, _pool_allocate, (320 * MIB,), 320 * MIB, "cuMemAllocAsync")
        self.cwd = Path.cwd()
        self._temporary = None
        self._started = False

    def __enter__(self):
        system = {key: os.environ[key] for key in _SYSTEM_ENV if key in os.environ}
        system["PYTHONNOUSERSITE"] = "1"
        self.control = shutil.which("nvidia-cuda-mps-control", path=system.get("PATH", os.defpath))
        if not sys.platform.startswith("linux") or self.control is None:
            raise CudaResourceUnavailable("the physical example requires Linux and nvidia-cuda-mps-control")
        discovery = {"function": _name(self.adapter.discover), "search_path": list(map(str, sys.path))}
        found = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--discover", json.dumps(discovery)],
                               cwd=self.cwd, env=system, capture_output=True, text=True, check=False, timeout=20)
        if found.returncode == 4:
            raise CudaResourceUnavailable(found.stderr.strip())
        found.check_returncode()
        self.gpu_uuid = gpu_uuid = found.stdout.strip()
        if not gpu_uuid.startswith("GPU-"):
            raise RuntimeError(f"CUDA discovery returned no physical GPU UUID: {gpu_uuid!r}")
        self._temporary = tempfile.TemporaryDirectory(prefix="algo-mps-")
        directory = Path(self._temporary.name)
        (directory / "pipe").mkdir()
        (directory / "log").mkdir()
        self.environment = system
        self.environment.update(CUDA_VISIBLE_DEVICES=gpu_uuid,
                                CUDA_MPS_PIPE_DIRECTORY=str(directory / "pipe"),
                                CUDA_MPS_LOG_DIRECTORY=str(directory / "log"))
        try:
            result = subprocess.run([self.control, "-d"], env=self.environment,
                                    capture_output=True, text=True, check=False, timeout=20)
            if result.returncode:
                raise RuntimeError(f"private MPS daemon start failed: {result.stderr or result.stdout}")
            self._started = True
            self._wait_for_control()
            self._verify_cap()
            return self
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise

    def __exit__(self, *exc):
        try:
            if self._started:
                stopped = self._control_command("quit")
                if stopped.returncode:
                    raise RuntimeError(f"private MPS daemon shutdown failed: {stopped.stderr or stopped.stdout}")
        finally:
            if self._temporary is not None:
                self._temporary.cleanup()
            self._started = False

    def _control_command(self, command):
        return subprocess.run([self.control], env=self.environment, input=command + "\n",
                              capture_output=True, text=True, check=False, timeout=5)

    def _wait_for_control(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            checked = self._control_command("get_server_list")
            details = (checked.stdout + checked.stderr).lower()
            if checked.returncode == 0 and "cannot" not in details and "failed" not in details:
                return
            time.sleep(0.1)
        raise RuntimeError("private MPS control socket did not become ready")

    def _dispatch(self, entry, args, cap_mib, *, factory=None, phase):
        request = {"entry": _name(entry), "args": list(args), "factory": _name(factory) if factory else None,
                   "helper_module": __name__,
                   "observer": _name(self.adapter.observe), "cap_mib": cap_mib, "search_path": list(map(str, sys.path))}
        serialized = json.dumps(request)
        environment = {**self.environment, "CUDA_MPS_PINNED_DEVICE_MEM_LIMIT": f"0={cap_mib}"}
        command = [sys.executable, str(Path(__file__).resolve()), "--worker", serialized]
        try:
            child = subprocess.run(command, cwd=self.cwd, env=environment, capture_output=True, text=True,
                                   check=False, timeout=45)
        except subprocess.TimeoutExpired as error:
            result = ResourceResult(exit_code=None, status="operation_error", entry_calls=0,
                                    timed_out=True, raw_stderr=str(error))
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
                    confirmed = (
                        warp_oom and diagnostic == line and (reported is not None or _WARP_SCAN_OOM.fullmatch(line))
                        and result.exit_code == ALLOCATION_ERROR_EXIT_CODE and result.status == "allocation_error"
                        and result.entry_calls == 1 and result.error is not None
                        and (result.error.exception_type, result.error.stage, result.error.code)
                        == ("builtins.RuntimeError", "Warp CUDA" if reported is not None else "Warp分配", 2)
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

    def _verify_cap(self):
        probe = self.adapter
        high, _ = self._dispatch(probe.probe_entry, probe.probe_args, 512, phase="cap_probe_high")
        low, _ = self._dispatch(probe.probe_entry, probe.probe_args, 256, phase="cap_probe_low")
        if not (high.status == "success" and high.entry_calls == 1 and high.peak_bytes == probe.probe_bytes
                and low.status == "allocation_error" and low.entry_calls == 1 and low.error is not None
                and (low.error.code == 2 or low.error.exception_type == "torch.OutOfMemoryError")
                and low.error.stage == probe.probe_oom_stage):
            raise RuntimeError(f"MPS limits did not admit and reject the real probe: {high!r}; {low!r}")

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
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--discover")
    modes.add_argument("--worker")
    options = parser.parse_args()
    if options.discover:
        try:
            discovery = json.loads(options.discover)
            sys.path[:0] = discovery["search_path"]
            print(_resolve(discovery["function"])())
        except CudaResourceUnavailable as error:
            print(error, file=sys.stderr)
            return 4
        return 0
    request = json.loads(options.worker)
    sys.modules[request["helper_module"]] = sys.modules[__name__]
    return _worker(request, physical=True)


if __name__ == "__main__":
    raise SystemExit(main())
