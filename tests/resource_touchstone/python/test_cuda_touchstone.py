"""Run the same real direct allocation as the C++ and C# bindings."""

import ctypes
from contextlib import contextmanager

import pytest

from resource_touchstone.python import resource_touchstone as rt


@contextmanager
def workspace():
    global sample
    sample = None
    yield lambda: sample


@rt.cuda_direct_allocations(sample=workspace)
def minimum():
    return (rt.MIB,)


@rt.cuda_direct_allocations(sample=workspace)
def maximum():
    return (24 * rt.MIB,)


def budget(elements):
    return elements * ctypes.sizeof(ctypes.c_uint32)


def allocate(elements):
    global sample
    driver = rt._Driver()
    pointer = ctypes.c_uint64()
    size = elements * 4
    driver.call("cuMemAlloc_v2", ctypes.byref(pointer), ctypes.c_size_t(size))
    try:
        free, total = ctypes.c_size_t(), ctypes.c_size_t()
        driver.call("cuMemGetInfo_v2", ctypes.byref(free), ctypes.byref(total))
        sample = size, free.value
    finally:
        driver.call("cuMemFree_v2", pointer)


def admit(elements):
    driver = rt._Driver()
    free, total = ctypes.c_size_t(), ctypes.c_size_t()
    driver.call("cuMemGetInfo_v2", ctypes.byref(free), ctypes.byref(total))
    if elements * 4 > free.value:
        raise rt.AdmissionError("grid", elements * 4, free.value)
    allocate(elements)


@pytest.mark.parametrize("entry, rule", [(allocate, "CUDA错误2"), (admit, "admission(grid)")])
def test_python_cuda_touchstone(entry, rule):
    test = rt.ResourceTouchstone(entry=entry, budget=budget, minimum=(minimum, 4 * rt.MIB),
                                 maximum=(maximum, 96 * rt.MIB, (rule,)),
                                 compute=(lambda: (2, 3, 2 + 3), (2, 3, 5)))
    test.assert_minimum_budget()
    test.assert_maximum_budget()
    test.assert_compute()
    try:
        with rt.resource_test_session():
            test.assert_minimum()
            test.assert_upper()
            test.assert_lower()
    except rt.CudaResourceUnavailable as error:
        pytest.skip(str(error))
