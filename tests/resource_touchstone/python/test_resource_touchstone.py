"""CPU tests of the fixed resource assertion workflow."""

import json
import sys
from dataclasses import asdict, dataclass, replace
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from resource_touchstone.python import resource_touchstone as helper
from resource_touchstone.python.resource_touchstone import (
    ALLOCATION_ERROR_EXIT_CODE,
    MIB,
    ErrorEvidence,
    ResourceResult,
    ResourceTouchstone,
)


def minimum_input():
    return (2 * MIB,)


def target_input():
    return {"size": 20 * MIB + 1}


def reserve_bytes(size):
    return size


def execute(size):
    return size


def recount():
    return 0, 2, 1


def case(**changes):
    arguments = dict(entry=execute, budget=reserve_bytes, minimum=(minimum_input, 2 * MIB),
                     maximum=(target_input, 20 * MIB + 1, ("CUDA错误2",)), compute=(recount, (0, 2, 1)))
    return ResourceTouchstone(**(arguments | changes))


OOM = ErrorEvidence("workload.Allocation", "cuMemAlloc", 2)
FAILURE = ResourceResult(ALLOCATION_ERROR_EXIT_CODE, "allocation_error", 1, error=OOM)


class Device:
    def __init__(self, result=None, sample_bytes=1, gpu_uuid="gpu-test"):
        self.gpu_uuid = gpu_uuid
        self.sample_bytes = sample_bytes
        self.result = result
        self.samples = []
        self.runs = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def _dispatch(self, entry, args, cap, *, factory, phase):
        if phase == "headroom_calibration":
            self.samples.append((entry, factory))
            peak = entry(*factory())
            result = ResourceResult(0, "success", 1, peak_bytes=peak)
            free = cap * MIB - peak - self.sample_bytes if type(self.sample_bytes) is int else self.sample_bytes
            return result, dict(live_bytes=peak, free_bytes=free, runtime_pool_bytes=getattr(self, "runtime_pool_bytes", 0))
        result = self.run(entry, factory, cap)
        return result, dict(live_bytes=0, free_bytes=0, runtime_pool_bytes=getattr(self, "runtime_pool_bytes", 0))

    def run(self, entry, factory, cap):
        self.runs.append((entry, factory, cap))
        if self.result:
            return self.result
        if cap == 21:
            return FAILURE
        values = factory()
        size = entry(**values) if isinstance(values, dict) else entry(*values)
        return ResourceResult(0, "success", 1, peak_bytes=size)


def test_public_contract():
    import inspect

    assert list(inspect.signature(ResourceTouchstone).parameters) == ["entry", "budget", "minimum", "maximum", "compute"]
    methods = {n: fn for n, fn in inspect.getmembers(ResourceTouchstone, inspect.isfunction) if not n.startswith("_")}
    assert set(methods) == {"assert_minimum_budget", "assert_minimum", "assert_maximum_budget",
                            "assert_upper", "assert_lower", "assert_compute"}
    assert all(list(inspect.signature(fn).parameters) == ["self"] for fn in methods.values())


def test_caches_each_budget_and_calibration_without_caching_trials():
    from unittest.mock import Mock

    budget = Mock(side_effect=reserve_bytes)
    resource = case(budget=budget)
    device = Device()
    with patch.object(helper, "_CudaSession", return_value=device):
        resource.assert_lower()  # Independent of pytest order, even if run alone.
        for _ in range(2):
            resource.assert_minimum_budget()
            resource.assert_minimum()
            resource.assert_maximum_budget()
            resource.assert_upper()
            resource.assert_lower()
            resource.assert_compute()
    assert budget.call_count == 2
    assert device.samples == [(execute, minimum_input)]
    assert [cap for _, _, cap in device.runs] == [21, 3, 23, 21, 3, 23, 21]


def test_cached_results_are_scoped_to_object_and_device():
    from unittest.mock import Mock

    budget = Mock(side_effect=reserve_bytes)
    first, second = case(budget=budget), case(budget=budget)
    left, right = Device(), Device(gpu_uuid="other")
    with patch.object(helper, "_CudaSession", side_effect=[left, right, left, left]):
        first.assert_minimum()
        first.assert_minimum()
        first.assert_minimum()
        second.assert_minimum()
    assert (len(left.samples), len(right.samples), budget.call_count) == (2, 1, 2)


def test_concurrent_first_use_is_computed_once():
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import Mock

    budget = Mock(side_effect=reserve_bytes)
    device = Device()
    resource = case(budget=budget)
    with patch.object(helper, "_CudaSession", return_value=device), ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda _: resource.assert_minimum(), range(12)))
    assert budget.call_count == len(device.samples) == 1
    assert len(device.runs) == 12


def test_budget_and_compute_do_not_open_cuda():
    with patch.object(helper, "_CudaSession", side_effect=AssertionError("started CUDA")):
        resource = case()
        resource.assert_minimum_budget()
        resource.assert_maximum_budget()
        resource.assert_compute()


def test_module_service_is_lazy_and_reused_but_every_trial_runs(monkeypatch):
    from unittest.mock import Mock

    device = Device()
    allocator = Mock(return_value=device)
    monkeypatch.setattr(helper, "_CudaSession", allocator)
    with helper.resource_test_session():
        case().assert_compute()
        allocator.assert_not_called()
        resource = case()
        resource.assert_minimum()
        resource.assert_upper()
        resource.assert_lower()
    allocator.assert_called_once()
    assert len(device.runs) == 3
    case().assert_minimum()
    assert allocator.call_count == 2


@pytest.mark.parametrize("failure, accepted", [
    ("transfer", True), ("factory", False), ("runtime", False), ("copy_other_error", False), ("success", False),
])
def test_capped_worker_reports_only_the_designated_input_transfer(monkeypatch, capsys, failure, accepted):
    class OutOfMemoryError(RuntimeError):
        pass

    OutOfMemoryError.__module__ = "torch"
    OutOfMemoryError.__qualname__ = "OutOfMemoryError"

    class Tensor:
        device = SimpleNamespace(type="cpu")

        def to(self, device):
            assert device == "cuda:0"
            if failure == "transfer":
                raise OutOfMemoryError()
            if failure == "copy_other_error":
                raise RuntimeError("copy failed")
            return "uploaded"

    @dataclass
    class Fields:
        data: Tensor
        untouched: Tensor

    inputs = Fields(Tensor(), Tensor())

    @helper.cuda_input_fields("arg", "data")
    def factory():
        if failure == "factory":
            raise OutOfMemoryError()
        return {"arg": inputs}

    def init():
        if failure == "runtime":
            raise OutOfMemoryError()

    def entry(arg):
        assert arg.data == "uploaded" and arg.untouched is inputs.untouched

    monkeypatch.delitem(sys.modules, "warp", raising=False)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(Tensor=Tensor, OutOfMemoryError=OutOfMemoryError,
                                                              cuda=SimpleNamespace(init=init)))
    observer = lambda invoke, args, kw, cap, ledger: invoke(*args, **kw) or 123
    monkeypatch.setattr(helper, "_resolve", {"o": observer, "f": factory, "e": entry}.__getitem__)
    code = helper._worker(dict(search_path=[], observer="o", entry="e", factory="f", cap_mib=100))
    record = json.loads(capsys.readouterr().out.removeprefix(helper._PREFIX))["result"]
    assert (code == 3) == accepted
    assert record["entry_calls"] == int(failure == "success")
    assert code == (0 if failure == "success" else 3 if accepted else 2)
    if accepted:
        assert record["error"]["stage"] == "Tensor.to(cuda)"


def test_only_lower_accepts_whitelisted_transfer_oom_before_dispatch():
    @helper.cuda_input_fields(0, "data")
    def factory():
        return (20 * MIB,)

    evidence = ErrorEvidence("torch.OutOfMemoryError", "Tensor.to(cuda)")
    result = replace(FAILURE, entry_calls=0, error=evidence)
    resource = case(maximum=(factory, 20 * MIB, ("torch.OutOfMemoryError",)))
    with patch.object(helper, "_CudaSession", return_value=Device(result)):
        resource.assert_lower()
        with pytest.raises(AssertionError, match="one entry dispatch"):
            resource.assert_upper()
        with pytest.raises(AssertionError, match="did not match"):
            case(maximum=(factory, 20 * MIB, ("CUDA错误2",))).assert_lower()
        with pytest.raises(AssertionError, match="one entry dispatch"):
            case(maximum=(target_input, 20 * MIB + 1, ("torch.OutOfMemoryError",))).assert_lower()


def test_positional_inputs_warm_modules_before_uploading_only_selected_tensors(monkeypatch):
    events = []

    class Tensor:
        device = SimpleNamespace(type="cpu")

        def to(self, device):
            events.append(("copy", device))
            return id(self)

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(Tensor=Tensor))

    @helper.cuda_warmup(lambda: events.append("load module"))
    @helper.cuda_input_arguments(0, 2)
    def factory():
        return Tensor(), object(), Tensor()

    assert not events
    helper.warm_cuda_runtime(factory)
    values = factory()
    assert helper.prepare_cuda_inputs(factory, values) == (id(values[0]), values[1], id(values[2]))
    assert events == ["load module", ("copy", "cuda:0"), ("copy", "cuda:0")]


@pytest.mark.parametrize("constructor, device, exception, attributed", [
    ("empty", "cuda:0", "oom", True), ("full", "cuda", "oom", True), ("zeros", "cuda:0", "oom", True),
    ("empty", "cpu", "oom", False), ("empty", None, "oom", False),
    ("zero_", "cuda:0", "oom", False), ("empty", "cuda:0", "runtime", False),
])
def test_input_allocation_only_attributes_the_failed_cuda_constructor(monkeypatch, constructor, device,
                                                                    exception, attributed):
    class Oom(RuntimeError):
        pass

    raised = Oom("oom") if exception == "oom" else RuntimeError("unrelated")

    def fail(*args, **kwargs):
        raise raised

    modes = []

    class Mode:
        def __enter__(self):
            modes.append(self)

        def __exit__(self, *exc):
            modes.pop()

    api = {name: (lambda *args, **kwargs: fail(*args, **kwargs)) for name in ("empty", "full", "zeros", "zero_")}
    torch = SimpleNamespace(**api, OutOfMemoryError=Oom, device=lambda name: SimpleNamespace(type=name.split(":")[0]))
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "torch.overrides", SimpleNamespace(TorchFunctionMode=Mode))
    ledger = {}
    token = helper._input_ledger.set(ledger)
    try:
        with pytest.raises(type(raised)) as caught, helper.cuda_input_allocation():
            modes[-1].__torch_function__(api[constructor], (), (1,), {"device": device})
    finally:
        helper._input_ledger.reset(token)
    assert caught.value is raised
    assert (ledger.get("_owner_oom") is raised) == attributed


def test_trial_rejects_change_in_runtime_reserve_after_calibration(monkeypatch):
    class ChangingDevice(Device):
        runtime_pool_bytes = 32 * MIB

        def run(self, entry, factory, cap):
            self.runtime_pool_bytes = 0
            return super().run(entry, factory, cap)

    monkeypatch.setattr(helper, "_CudaSession", ChangingDevice)
    with pytest.raises(AssertionError, match="runtime pool differs from calibration"):
        case().assert_minimum()


@pytest.mark.parametrize("startup_fails, shrink", [(False, False), (True, False), (False, True)])
def test_warp_startup_restores_the_workload_pool_and_checks_its_reserve(monkeypatch, startup_fails, shrink):
    import ctypes
    from contextlib import nullcontext

    events = []
    reserved = 32 * MIB

    class Driver:
        device = ctypes.c_int(0)

        def call(self, name, *args):
            if name == "cuDeviceGetMemPool":
                args[0]._obj.value = 11
            elif name == "cuMemPoolCreate":
                args[0]._obj.value = 22
            elif name == "cuDeviceSetMemPool":
                events.append(("current", args[1].value))
            elif name == "cuMemPoolGetAttribute":
                args[2]._obj.value = reserved
            elif name == "cuMemAllocFromPoolAsync":
                assert args[1].value == reserved and args[2].value == 22
                args[0]._obj.value = 42
            elif name == "cuMemPoolDestroy":
                events.append(("destroy", args[0].value))

    def sync(device):
        assert events[-1] == ("current", 22)
        if startup_fails:
            raise RuntimeError("startup failed")

    monkeypatch.setattr(helper, "_Driver", Driver)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(init=lambda: None, synchronize_device=sync,
                                                            ScopedDevice=lambda device: nullcontext()))
    ledger = {}
    expected = pytest.raises(RuntimeError) if startup_fails or shrink else nullcontext()
    with expected:
        with helper._warp_runtime_pool(ledger):
            assert ledger["runtime_pool_bytes"] == 32 * MIB and events[-1] == ("current", 11)
            if shrink:
                reserved = 0
    assert events == [("current", 22), ("current", 11), ("destroy", 22)]


@pytest.mark.parametrize("bad", [None, (0, True, 1), (0, 2.0, 1), (0, 2, 2), [0, 2, 1]])
def test_compute_rejects_mismatched_types_or_values(bad):
    with pytest.raises(AssertionError, match="expected .D,F,I."):
        case(compute=(lambda: bad, (0, 2, 1))).assert_compute()


@pytest.mark.parametrize("bad", [0, True, 2.0, -1])
def test_budget_rejects_wrong_type_and_value(bad):
    with pytest.raises(AssertionError, match="expected budget"):
        case(budget=lambda size: bad).assert_minimum_budget()


@pytest.mark.parametrize("sample", [-1, True, 1.0])
def test_invalid_headroom_does_not_launch_or_poison_cache(sample):
    device = Device(sample_bytes=sample)
    resource = case()
    with patch.object(helper, "_CudaSession", return_value=device):
        with pytest.raises(AssertionError, match="nonnegative integer|invalid free memory"):
            resource.assert_minimum()
        assert not device.runs
        device.sample_bytes = 1
        resource.assert_minimum()
    assert len(device.samples) == 2


def test_zero_minimum_requires_exact_zero_peak_under_headroom_alone():
    resource = case(minimum=(lambda: (0,), 0))
    device = Device(sample_bytes=MIB + 1)
    with patch.object(helper, "_CudaSession", return_value=device):
        resource.assert_minimum_budget()
        resource.assert_minimum()
        assert device.runs[-1][2] == 2
        device.result = ResourceResult(0, "success", 1, peak_bytes=1)
        with pytest.raises(AssertionError, match="expected measured peak 0"):
            resource.assert_minimum()


@pytest.mark.parametrize("bad", [-1, False, 0.0])
def test_minimum_requires_nonnegative_integer_bytes(bad):
    with pytest.raises(ValueError, match="minimum bytes"):
        case(minimum=(minimum_input, bad))


@pytest.mark.parametrize("bad", [0, -1, True, 1.0])
def test_maximum_requires_positive_integer_bytes(bad):
    with pytest.raises(ValueError, match="maximum bytes"):
        case(maximum=(target_input, bad, ("CUDA错误2",)))


@pytest.mark.parametrize("reserve, lower_above_headroom", [
    (1, 0), (2 * MIB - 1, 1), (2 * MIB, 1), (2 * MIB + 1, 2),
    (19 * MIB, 18), (20 * MIB, 19), (20 * MIB + 1, 20),
    (40 * MIB, 38),
])
def test_lower_uses_strict_integer_mib_cap(reserve, lower_above_headroom):
    resource = case(maximum=(lambda: (reserve,), reserve, ("CUDA错误2",)))
    device = Device(result=FAILURE, sample_bytes=4 * MIB)
    with patch.object(helper, "_CudaSession", return_value=device):
        resource.assert_lower()
    assert [cap for _, _, cap in device.runs] == [4 + lower_above_headroom]


@pytest.mark.parametrize("reserve", [1, MIB])
def test_lower_with_no_positive_representable_cap_fails_before_entry(reserve):
    device = Device(sample_bytes=0)
    resource = case(maximum=(lambda: (reserve,), reserve, ("CUDA错误2",)))
    with patch.object(helper, "_CudaSession", return_value=device), pytest.raises(AssertionError, match="no positive"):
        resource.assert_lower()
    assert not device.runs


@pytest.mark.parametrize("result, message", [
    (ResourceResult(0, "success", 1), "measured peak"),
    (ResourceResult(0, "success", 1, peak_bytes=2 * MIB + 1), "measured peak"),
    (ResourceResult(0, "success", 1, peak_bytes=float(2 * MIB)), "measured peak"),
    (ResourceResult(0, "success", 2), "exactly one"),
    (ResourceResult(0, "operation_error", 1), "successful entry"),
    (ResourceResult(0, "success", 1, error=OOM), "successful entry"),
])
def test_minimum_checks_measurement(result, message):
    with patch.object(helper, "_CudaSession", return_value=Device(result)), pytest.raises(AssertionError, match=message):
        case().assert_minimum()


@pytest.mark.parametrize("result, message", [
    (replace(FAILURE, timed_out=True), "timed out"),
    (replace(FAILURE, exit_code=-1), "normal process exit"),
    (replace(FAILURE, exit_code=1), "exit 3"),
    (replace(FAILURE, entry_calls=0), "exactly one"),
    (replace(FAILURE, status="operation_error"), "exit 3"),
    (replace(FAILURE, error=None), "did not match"),
    (replace(FAILURE, error=replace(OOM, code=700)), "did not match"),
    (replace(FAILURE, error=replace(OOM, code=2.0)), "did not match"),
])
def test_lower_checks_process_and_documented_error(result, message):
    with patch.object(helper, "_CudaSession", return_value=Device(result)), pytest.raises(AssertionError, match=message):
        case().assert_lower()


def test_typed_error_has_to_match_stage_and_cuda_code():
    rule = "RuntimeError（Warp分配，CUDA 2）"
    error = ErrorEvidence("builtins.RuntimeError", "Warp分配", 2)
    assert helper._matches_error(rule, error)
    assert not helper._matches_error(rule, replace(error, stage="setup"))
    assert not helper._matches_error(rule, replace(error, code=700))


@pytest.mark.parametrize("torch_loaded", [True, False])
def test_direct_warp_owner_attribution_is_independent_of_torch_import(monkeypatch, torch_loaded):
    from contextlib import nullcontext

    marker = RuntimeError("device allocator failed")
    mode_calls = []
    def mode(ledger):
        mode_calls.append(ledger)
        return nullcontext()

    monkeypatch.setitem(sys.modules, "torch", object() if torch_loaded else None)
    monkeypatch.setattr(helper, "_torch_owner_mode", mode)
    monkeypatch.setattr(helper, "_native_warp_allocation", lambda exc: "native diagnostic" if exc is marker else None)
    ledger = {"_direct": object()}
    token = helper._input_ledger.set(ledger)
    try:
        with pytest.raises(RuntimeError) as caught, helper.cuda_input_allocation():
            raise marker
        assert caught.value is ledger["_warp_owner_oom"] is marker
        assert ledger["warp_allocator_oom"] == "native diagnostic"
        assert mode_calls == ([ledger] if torch_loaded else [])
    finally:
        helper._input_ledger.reset(token)


def test_marked_warp_arguments_do_not_import_torch_or_move_unmarked_values(monkeypatch):
    class Array:
        pass

    @helper.cuda_input_arguments(0)
    def factory():
        first, second = Array(), Array()
        return first, second

    args = factory()
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(array=Array))
    monkeypatch.setattr(helper, "_upload_warp_input", lambda source: ("cuda", source))
    assert helper.prepare_cuda_inputs(factory, args) == (("cuda", args[0]), args[1])


def test_warp_input_transfer_requires_proven_native_oom(monkeypatch):
    class Array:
        pass

    @helper.cuda_input_arguments(0)
    def factory():
        return (Array(),)

    def fail(source):
        raise RuntimeError("copy failed")

    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(array=Array))
    monkeypatch.setattr(helper, "_upload_warp_input", fail)
    ledger = {}
    with pytest.raises(RuntimeError, match="copy failed"):
        helper.prepare_cuda_inputs(factory, factory(), _ledger=ledger)
    assert ledger == {}


@pytest.mark.parametrize("reserves, exact", [
    ([(2, 32), (2, 32)], True),
    ([(2, 0), (0, 32)], False),
    ([], False),
])
@pytest.mark.parametrize("track_direct", [False, True])
def test_scan_samples_witness_only_simultaneous_reserves(monkeypatch, reserves, exact, track_direct):
    current = [0, 0]
    cuda = SimpleNamespace(init=lambda: None, synchronize=lambda: None, reset_peak_memory_stats=lambda: None,
                           get_allocator_backend=lambda: "native", memory_reserved=lambda device=0: current[0] * MIB,
                           max_memory_reserved=lambda: 2 * MIB)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda, OutOfMemoryError=MemoryError))

    class Driver:
        device = 0

        def call(self, name, *args):
            if name == "cuMemPoolGetAttribute":
                args[-1]._obj.value = (32 if args[1] == 6 else current[1]) * MIB
            elif name == "cuMemGetInfo_v2":
                args[0]._obj.value = 888 * MIB

    monkeypatch.setattr(helper, "_Driver", Driver)

    raw = SimpleNamespace(current_bytes=MIB, peak_bytes=MIB, minimum_bytes=MIB, reset_peak=lambda: None)

    def set_reserves(pair):
        raw.current_bytes = (1 + pair[0]) * MIB
        raw.peak_bytes = max(raw.current_bytes, raw.peak_bytes)
        current[:] = pair

    def scan(pair):
        set_reserves(pair)
        return pair

    utils = SimpleNamespace(array_scan=scan)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(utils=utils))
    ledger = {"_direct": raw} if track_direct else {}
    with helper._watch_warp_scans(True, ledger):
        imported_scan = utils.array_scan

        def workload():
            for pair in reserves:
                assert imported_scan(pair) is pair
            set_reserves((2, 0))

        if exact:
            extra = int(track_direct) * MIB
            assert helper._observe_device(workload, (), {}, 1024 * MIB, ledger) == 34 * MIB + extra
            assert ledger["free_bytes"] == 888 * MIB and ledger["live_bytes"] == 2 * MIB + extra
            assert helper._live_headroom(1024 * MIB, ledger["live_bytes"], ledger["live_bytes"],
                                         ledger["free_bytes"]) == 134 * MIB - extra
            expected = {"torch": 2 * MIB, "cuda_pool": 32 * MIB}
            if track_direct:
                expected["nonpool"] = 3 * MIB
            assert ledger["scan_peak_bytes"] == expected
        else:
            with pytest.raises(RuntimeError, match="simultaneous reserve"):
                helper._observe_device(workload, (), {}, 1024 * MIB, ledger)
        assert ledger.get("scan_returns", 0) == len(reserves)
        imported_scan((1, 1))
        assert ledger.get("scan_returns", 0) == len(reserves)
    assert utils.array_scan is scan


def test_failed_scan_propagates_without_sampling(monkeypatch):
    error = MemoryError("scan failed")

    def scan():
        raise error

    utils = SimpleNamespace(array_scan=scan)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(utils=utils))
    with pytest.raises(MemoryError) as raised, helper._watch_warp_scans(True, {}):
        token = helper._scan_sample.set(lambda: pytest.fail("sampled a failed scan"))
        try:
            utils.array_scan()
        finally:
            helper._scan_sample.reset(token)
    assert raised.value is error
    assert utils.array_scan is scan


WARP_OOM = "Warp CUDA error 2: out of memory (in function wp_alloc_device_async, /native/warp.cu:814)"


@pytest.mark.parametrize("wrapped, native, accepted", [
    (False, WARP_OOM, True), (True, WARP_OOM, True),
    (False, WARP_OOM.replace("wp_alloc_device_async", "get_context_info"), False),
    (True, WARP_OOM.replace("error 2:", "error 700:"), False),
])
def test_requires_warp_allocator_null_return_and_its_cuda_diagnostic(monkeypatch, wrapped, native, accepted):
    class Allocator:
        device = "cuda:0"

        def allocate(self, size_in_bytes):
            ptr = None
            if not ptr:
                raise RuntimeError(f"Failed to allocate {size_in_bytes} bytes on device '{self.device}'")

    context = SimpleNamespace(CudaMempoolAllocator=Allocator, runtime=SimpleNamespace(get_error_string=lambda: native))
    monkeypatch.setitem(sys.modules, "warp._src.context", context)
    try:
        try:
            Allocator().allocate(4)
        except RuntimeError as cause:
            if wrapped:
                raise RuntimeError(f"resource allocation failed: {native}") from cause
            raise
    except RuntimeError as error:
        assert helper._native_warp_allocation(error) == (native if accepted else None)
    assert helper._native_warp_allocation(RuntimeError("Failed to allocate 4 bytes on device 'cuda:0'")) is None


def test_proposal_device_allocation_rule_excludes_initialization():
    rule = "本次设备分配失败并返回 CUDA 错误 2"
    assert helper._matches_error(rule, ErrorEvidence("builtins.RuntimeError", "Warp分配", 2))
    assert not helper._matches_error(rule, ErrorEvidence("builtins.RuntimeError", "get_context_info", 2))
    assert not helper._matches_error(rule, ErrorEvidence("builtins.RuntimeError", "Warp分配", 700))


@pytest.mark.parametrize("message, in_scan, sync_fails, accepted", [
    (WARP_OOM, True, False, True),
    (WARP_OOM, False, False, False),
    (WARP_OOM.replace("error 2:", "error 700:"), True, False, False),
    (WARP_OOM.replace("wp_alloc_device_async", "wp_cuda_launch_kernel"), True, False, False),
    ("out of memory", True, False, False),
    (WARP_OOM, True, True, False),
])
def test_worker_checks_native_scan_oom_at_source(monkeypatch, capsys, message, in_scan, sync_fails, accepted):
    syncs = []

    class Driver:
        device = 0

        def call(self, name, *args):
            if name == "cuCtxSynchronize":
                syncs.append(name)
                if sync_fails:
                    raise RuntimeError("cuCtxSynchronize returned CUDA error 700")

    def fail():
        raise RuntimeError(message)

    utils = SimpleNamespace(array_scan=fail)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(utils=utils))
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setattr(helper, "_Driver", Driver)
    resolvers = {"observe": helper._observe_device, "factory": lambda: (), "entry": lambda: utils.array_scan()
                 if in_scan else fail()}
    monkeypatch.setattr(helper, "_resolve", resolvers.__getitem__)
    request = dict(search_path=[], entry="entry", observer="observe", factory="factory", cap_mib=167)
    rc = helper._worker(request)
    record = json.loads(capsys.readouterr().out.removeprefix(helper._PREFIX))
    result, ledger = record["result"], record["ledger"]
    assert result["entry_calls"] == 1
    assert utils.array_scan is fail
    if accepted:
        assert rc == 3 and result["status"] == "allocation_error"
        assert result["error"] == asdict(ErrorEvidence("builtins.RuntimeError", "Warp分配", 2)) | {"chain": []}
        assert ledger["warp_scan_oom"] == message and len(syncs) == 1
    else:
        assert rc == 2 and result["status"] == "operation_error"
        assert "warp_scan_oom" not in ledger
        if sync_fails:
            assert len(syncs) == 1 and "error 700" in result["raw_stderr"]
            assert result["error"]["chain"]


@pytest.mark.parametrize("stderr, marker, error, accepted", [
    (WARP_OOM, WARP_OOM, ErrorEvidence("builtins.RuntimeError", "Warp分配", 2), True),
    ("", WARP_OOM, ErrorEvidence("builtins.RuntimeError", "Warp分配", 2), False),
    (WARP_OOM, None, ErrorEvidence("builtins.RuntimeError", "Warp分配", 2), False),
    (WARP_OOM + "\nCUDA error 700", WARP_OOM, ErrorEvidence("builtins.RuntimeError", "Warp分配", 2), False),
    (WARP_OOM, WARP_OOM, ErrorEvidence("builtins.RuntimeError", "observer", 2), False),
    (WARP_OOM, WARP_OOM, ErrorEvidence("builtins.RuntimeError", "Warp分配", 700), False),
])
def test_parent_corroborates_native_warp_diagnostic(monkeypatch, stderr, marker, error, accepted):
    original = replace(FAILURE, error=error, raw_stderr=WARP_OOM)
    ledger = {"warp_scan_oom": marker} if marker else {}
    frame = helper._PREFIX + json.dumps({"result": asdict(original), "ledger": ledger})
    child = SimpleNamespace(stdout=frame + "\n", stderr=stderr, returncode=3)
    session = helper._CudaSession()
    child.timed_out = False
    monkeypatch.setattr(session, "_spawn", lambda *args: child)
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, _ = session._dispatch(execute, (), 167, phase="touchstone")
    assert result.status == ("allocation_error" if accepted else "operation_error")
    assert result.entry_calls == 1
    assert result.error == (replace(error, native_diagnostic=stderr) if accepted else error)


WARP_INIT_OOM = "Warp CUDA error 2: out of memory (in function get_context_info, /native/warp.cu:382)"


@pytest.mark.parametrize("stderr, recognized", [
    ("Warp CUDA error 2: out of memory", True), (WARP_INIT_OOM, True), (WARP_OOM, True),
    (WARP_INIT_OOM.replace("error 2:", "error 700:"), False),
    ("out of memory", False), ("unrelated: " + WARP_INIT_OOM, False),
    (WARP_INIT_OOM + "\nCUDA error 700: illegal address", False),
])
def test_native_stderr_oom_on_success_fails_both_limits(monkeypatch, stderr, recognized):
    original = ResourceResult(0, "success", 1, peak_bytes=2 * MIB)
    frame = helper._PREFIX + json.dumps({"result": asdict(original), "ledger": {}})
    child = SimpleNamespace(stdout=frame, stderr=stderr, returncode=0)
    session = helper._CudaSession()
    child.timed_out = False
    monkeypatch.setattr(session, "_spawn", lambda *args: child)
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, _ = session._dispatch(execute, (), 114, phase="touchstone")
    assert result.exit_code == 0 and result.peak_bytes == 2 * MIB and stderr in result.raw_stderr
    assert result.status == ("allocation_error" if recognized else "operation_error")
    if recognized:
        assert helper._matches_error("Warp CUDA error 2: out of memory", result.error)
        assert not helper._matches_error("torch.OutOfMemoryError", result.error)
    with patch.object(helper, "_CudaSession", return_value=Device(result)):
        for assertion in (case().assert_minimum, case().assert_upper, case().assert_lower):
            with pytest.raises(AssertionError):
                assertion()


def test_native_warp_oom_rule_through_worker_parent_and_lower(monkeypatch, capsys):
    rule = "Warp CUDA error 2: out of memory"

    class Driver:
        device = 0

        def call(self, name, *args):
            pass

    def fail():
        raise RuntimeError(WARP_INIT_OOM)

    native = SimpleNamespace(runtime=SimpleNamespace(get_error_string=lambda: WARP_INIT_OOM))
    monkeypatch.setitem(sys.modules, "warp._src.context", native)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(utils=SimpleNamespace(array_scan=lambda: None)))
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setattr(helper, "_Driver", Driver)
    monkeypatch.setattr(helper, "_resolve", {"o": helper._observe_device, "f": lambda: (), "e": fail}.__getitem__)
    rc = helper._worker(dict(search_path=[], observer="o", entry="e", factory="f", cap_mib=1))
    frame = capsys.readouterr().out
    assert rc == 3
    child = SimpleNamespace(stdout=frame, stderr=WARP_INIT_OOM, returncode=rc)
    session = helper._CudaSession()
    child.timed_out = False
    monkeypatch.setattr(session, "_spawn", lambda *args: child)
    monkeypatch.setattr(session, "record", lambda **kw: None)
    resource = case(maximum=(target_input, 20 * MIB + 1, (rule,)))
    for stderr in (WARP_INIT_OOM, "", WARP_OOM, WARP_INIT_OOM + "\nillegal access"):
        child.stderr = stderr
        result, _ = session._dispatch(execute, (), 167, phase="touchstone")
        with patch.object(helper, "_CudaSession", return_value=Device(result)):
            if stderr == WARP_INIT_OOM:
                resource.assert_lower()
            else:
                with pytest.raises(AssertionError):
                    resource.assert_lower()


def test_whitelisted_warp_stderr_preserves_primary_torch_allocation_error(monkeypatch):
    error = ErrorEvidence("torch.OutOfMemoryError", "torch.cuda")
    original = replace(FAILURE, error=error)
    frame = helper._PREFIX + json.dumps({"result": asdict(original), "ledger": {}})
    child = SimpleNamespace(stdout=frame, stderr=WARP_INIT_OOM, returncode=3)
    session = helper._CudaSession()
    child.timed_out = False
    monkeypatch.setattr(session, "_spawn", lambda *args: child)
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, _ = session._dispatch(execute, (), 167, phase="touchstone")
    assert result.status == "allocation_error" and result.error == error
    assert not helper._matches_error("Warp CUDA error 2: out of memory", result.error)


@pytest.mark.parametrize("frames, trailer, exit_code, valid", [
    (1, "", 0, True), (2, "", 0, False), (1, "trailing output\n", 0, False), (1, "", 2, False),
])
def test_dispatch_preserves_warp_logs_and_requires_one_final_result(monkeypatch, frames, trailer, exit_code, valid):
    record = ResourceResult(0, "success", 1, peak_bytes=34 * MIB)
    frame = helper._PREFIX + json.dumps({"result": asdict(record), "ledger": {"scan_returns": 2}}) + "\n"
    stdout = "Warp initialized\n" + frame * frames + trailer
    child = SimpleNamespace(stdout=stdout, stderr="", returncode=exit_code)
    session = helper._CudaSession()
    child.timed_out = False
    monkeypatch.setattr(session, "_spawn", lambda *args: child)
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, ledger = session._dispatch(execute, (), 168, phase="touchstone")
    if valid:
        assert result == record
        assert ledger == {"scan_returns": 2, "worker_stdout": "Warp initialized"}
    else:
        assert result.status == "operation_error"


def test_missing_optional_warp_is_not_a_cause_of_a_cuda_allocation_failure(monkeypatch):
    monkeypatch.setitem(sys.modules, "warp", None)
    ledger = {}
    with pytest.raises(helper.CudaAllocationError) as caught:
        with helper._warp_runtime_pool(ledger), helper._watch_warp_scans(True, ledger):
            raise helper.CudaAllocationError("cudaMalloc", 2)
    assert helper._error_chain(caught.value) == ()


@pytest.mark.parametrize("stage, rule, stderr, accepted", [
    ("cuMemAlloc_v2", "CUDA错误2", "cuMemAlloc (2) out of memory\n", True),
    ("cuMemAllocAsync", "CUDA错误2", "cuMemAllocAsync (2) out of memory\n", False),
    ("cuMemAllocAsync", "cuMemAllocAsync(2)", "cuMemAllocAsync (2) out of memory\n", True),
    ("cudaMallocAsync", "cudaMallocAsync(2)|admission(grid)", "cudaMallocAsync (2) out of memory\n", True),
    ("cudaMalloc", "CUDA错误2", "", False),
    ("cudaMalloc", "CUDA错误2", "cuMemAlloc (2) out of memory\n", False),
    ("cudaMalloc", "CUDA错误2", "cudaMalloc (2) out of memory\nCUDA error 700\n", False),
])
def test_cuda_error_needs_same_evidence_in_both_protocols(monkeypatch, stage, rule, stderr, accepted):
    import ctypes

    api = stage.removesuffix("_v2")
    native = helper._Process(3, 0, f"{api} 2\n".encode(), stderr.encode())
    overhead = ctypes.c_uint64()
    verdict = helper._native().rt_validate_native(native, 95, 20 * MIB + 1, 21, rule.encode(), overhead)
    assert (verdict == 0) == accepted

    original = replace(FAILURE, error=replace(OOM, stage=stage))
    frame = helper._PREFIX + json.dumps({"result": asdict(original), "ledger": {}})
    child = SimpleNamespace(stdout=frame, stderr=stderr, returncode=3, timed_out=False)
    session = helper._CudaSession()
    monkeypatch.setattr(session, "_spawn", lambda *args: child)
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, _ = session._dispatch(execute, (), 21, phase="touchstone")
    with patch.object(helper, "_CudaSession", return_value=Device(result)):
        resource = case(maximum=(target_input, 20 * MIB + 1, (rule,)))
        if accepted:
            resource.assert_lower()
        else:
            with pytest.raises(AssertionError):
                resource.assert_lower()


def test_bad_calibration_peak_is_not_cached_or_used_to_increase_limit():
    class BadCalibration(Device):
        def _dispatch(self, *args, **kwargs):
            result, ledger = super()._dispatch(*args, **kwargs)
            if len(self.samples) == 1:
                return replace(result, peak_bytes=result.peak_bytes + 1), ledger
            return result, ledger

    resource = case()
    device = BadCalibration()
    with patch.object(helper, "_CudaSession", return_value=device):
        with pytest.raises(AssertionError, match="expected measured peak"):
            resource.assert_upper()
        assert not device.runs
        resource.assert_upper()
    assert len(device.samples) == 2
    assert device.runs == [(execute, target_input, 23)]


def test_error_chain_and_embedded_nul_cannot_broaden_the_rule():
    cause = helper.ExceptionEvidence("builtins.RuntimeError", 700)
    bad = replace(FAILURE, error=replace(OOM, chain=(cause,)))
    with patch.object(helper, "_CudaSession", return_value=Device(bad)):
        with pytest.raises(AssertionError, match="did not match"):
            case().assert_lower()
    with pytest.raises(ValueError, match="NUL"):
        case(maximum=(target_input, 20 * MIB + 1, ("CUDA错误2\0|other",)))
