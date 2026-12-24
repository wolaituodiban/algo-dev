"""Exercise the C ABI with malformed workers and boundary values."""

import ctypes

import pytest

from resource_touchstone.python import resource_touchstone as helper


def validate(code, stdout, stderr="", *, percent=95, timeout=False, rule="CUDA错误2", expected=107):
    lib = helper._native()
    record = helper._Process(code, timeout, stdout.encode(), stderr.encode())
    u64 = ctypes.c_uint64
    overhead = u64()
    lib.rt_validate_native.argtypes = [ctypes.POINTER(helper._Process), ctypes.c_int, u64, u64,
                                       ctypes.c_char_p, ctypes.POINTER(u64)]
    helper._check(lib.rt_validate_native(record, percent, expected, 112, rule.encode(), overhead))
    return overhead.value


@pytest.mark.parametrize("api", ["cudaMalloc", "cuMemAlloc"])
def test_oom_requires_corroborating_evidence_and_matching_rule(api):
    evidence = (3, f"{api} 2\n", f"{api} (2) out of memory\n")
    validate(*evidence)
    for change in (dict(percent=105), dict(rule="CUDA错误700"), dict(timeout=True)):
        with pytest.raises(AssertionError):
            validate(*evidence, **change)


@pytest.mark.parametrize("code,stdout,stderr", [
    (1, "cudaMalloc 2\n", "cudaMalloc (2) out of memory\n"),
    (3, "launch 2\n", "launch (2) out of memory\n"),
    (3, "cudaMalloc 2\n", "cudaMalloc (2) out of memory\nillegal memory access\n"),
    (3, "cudaMalloc 2\n", ""),
    (3, "cuMemAlloc 2\n", "cudaMalloc (2) out of memory\n"),
    (3, "cudaMalloc 2\ncudaMalloc 2\n", "cudaMalloc (2) out of memory\n"),
    (0, "measured 107 107 0\n", ""),
])
def test_lower_fails_closed(code, stdout, stderr):
    with pytest.raises(AssertionError):
        validate(code, stdout, stderr)


@pytest.mark.parametrize("stdout,stderr", [
    ("measured 107 107 0\n", "other error"),
    ("measured 107 107 117440513\n", ""),
    ("measured 107 107 117440500\n", ""),
    ("measured 107 107 0\nmeasured 107 107 0\n", ""),
    ("measured 107 106 0\n", ""),
    ("measured 107 0 0\n", ""),
    ("measured 106 106 0\n", ""),
    ("measured 107 107 -1\n", ""),
    ("measured 107 107 0 trailing\n", ""),
])
def test_native_measurement_fails_closed(stdout, stderr):
    with pytest.raises(AssertionError):
        validate(0, stdout, stderr, percent=105)


def test_measurement_keeps_peak_and_headroom_separate():
    assert validate(0, "measured 107 107 8192\n", percent=105) == 112 * helper.MIB - 8192 - 107
    assert validate(0, "measured 0 0 8192\n", percent=100, expected=0) == 112 * helper.MIB - 8192
    for live in (0, 59):
        with pytest.raises(AssertionError, match="measured peak"):
            helper._live_headroom(1024 * helper.MIB, 58, live, 1)


def test_native_uint64_and_percentage_boundaries():
    with pytest.raises(AssertionError):
        helper._bytes(helper._native().rt_cap_mib, 2**64 - 1, 2, 105)
    with pytest.raises(AssertionError):
        helper._bytes(helper._native().rt_cap_mib, 0, 2**64, 105)
    with pytest.raises(AssertionError):
        helper._bytes(helper._native().rt_cap_mib, 0, 1, 104)
    for percent in (95, 100, 105):
        for reserve in (1, 19, 20, 21, helper.MIB, 77594653, 2**53 + 1):
            headroom = 123 * helper.MIB
            unit = 100 * helper.MIB
            expected = (100 * headroom + percent * reserve + unit - 1) // unit
            if percent == 95:
                expected = min(expected, (headroom + reserve - 1) // helper.MIB)
            assert helper._bytes(helper._native().rt_cap_mib, headroom, reserve, percent) == expected


def test_unavailable_backend_does_not_count_as_a_success(monkeypatch):
    helper._native()
    monkeypatch.setenv("PATH", "")
    with pytest.raises(helper.CudaResourceUnavailable):
        with helper._CudaSession():
            pytest.fail("unsupported platform opened a GPU session")
