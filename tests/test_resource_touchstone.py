"""CPU tests of the fixed resource assertion workflow."""

import json
import sys
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest.mock import patch

from examples.tests import resource_touchstone as helper

import pytest

from examples.tests.resource_touchstone import (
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


OOM = ErrorEvidence("workload.Allocation", "cuMemAllocAsync", 2)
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

    def sample(self, entry, factory):
        self.samples.append((entry, factory))
        return self.sample_bytes

    def record(self, **record):
        pass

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
        with pytest.raises(AssertionError, match="nonnegative integer"):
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


@pytest.mark.parametrize("reserves, exact", [
    ([(2, 32), (2, 32)], True),
    ([(2, 0), (0, 32)], False),
    ([], False),
])
def test_scan_samples_witness_only_simultaneous_reserves(monkeypatch, reserves, exact):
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

    def scan(pair):
        current[:] = pair
        return pair

    utils = SimpleNamespace(array_scan=scan)
    monkeypatch.setitem(sys.modules, "warp", SimpleNamespace(utils=utils))
    ledger = {}
    with helper._watch_warp_scans(True, ledger):
        imported_scan = utils.array_scan

        def workload():
            for pair in reserves:
                assert imported_scan(pair) is pair
            current[:] = (2, 0)

        if exact:
            assert helper._observe_device(workload, (), {}, 1024 * MIB, ledger) == 34 * MIB
            assert ledger["headroom_bytes"] == 134 * MIB
            assert ledger["scan_peak_bytes"] == {"torch": 2 * MIB, "cuda_pool": 32 * MIB}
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
    monkeypatch.setattr(helper.subprocess, "run", lambda *a, **kw: child)
    session = helper._CudaSession()
    session.environment = {}
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, _ = session._dispatch(execute, (), 167, phase="touchstone")
    assert result.status == ("allocation_error" if accepted else "operation_error")
    assert result.entry_calls == 1 and result.error == error


@pytest.mark.parametrize("frames, trailer, exit_code, valid", [
    (1, "", 0, True), (2, "", 0, False), (1, "trailing output\n", 0, False), (1, "", 2, False),
])
def test_dispatch_preserves_warp_logs_and_requires_one_final_result(monkeypatch, frames, trailer, exit_code, valid):
    record = ResourceResult(0, "success", 1, peak_bytes=34 * MIB)
    frame = helper._PREFIX + json.dumps({"result": asdict(record), "ledger": {"scan_returns": 2}}) + "\n"
    stdout = "Warp initialized\n" + frame * frames + trailer
    child = SimpleNamespace(stdout=stdout, stderr="", returncode=exit_code)
    monkeypatch.setattr(helper.subprocess, "run", lambda *a, **kw: child)
    session = helper._CudaSession()
    session.environment = {}
    monkeypatch.setattr(session, "record", lambda **kw: None)
    result, ledger = session._dispatch(execute, (), 168, phase="touchstone")
    if valid:
        assert result == record
        assert ledger == {"scan_returns": 2, "worker_stdout": "Warp initialized"}
    else:
        assert result.status == "operation_error"
