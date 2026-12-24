from contextlib import contextmanager
import ctypes
from itertools import chain, repeat

from examples.solver.relax_frontier import _native
from examples.solver.workfront_sweep import CSRWithFrontiers, workfront_sweep, workfront_sweep_budget
from examples.tests.solver import EMPTY_CSR, THREE_VERTEX_CSR
from resource_touchstone.python.resource_touchstone import ResourceTouchstone, cuda_direct_allocations


@contextmanager
def workspace_sample():
    """Read the peak workspace while it is live. CUPTI checks its size independently."""
    class Sample(ctypes.Structure):
        _fields_ = [("live", ctypes.c_uint64), ("free", ctypes.c_uint64)]

    sample = Sample()
    observe = _native().sssp_sample_workspace
    observe.argtypes = [ctypes.POINTER(Sample)]
    observe.restype = None
    observe(ctypes.byref(sample))
    try:
        yield lambda: (sample.live, sample.free)
    finally:
        observe(None)


@cuda_direct_allocations(sample=workspace_sample)
def minimum_inputs():
    return CSRWithFrontiers(EMPTY_CSR, (1,)), 0, 1


@cuda_direct_allocations(sample=workspace_sample)
def target_inputs():
    # 金5：按行偏移、列号、权重打包。第二轮全部叶子活跃。
    leaves = 1 << 21
    rows = chain((0,), repeat(leaves, leaves + 1))
    graph = chain(rows, range(1, leaves + 1), repeat(1, leaves))
    return CSRWithFrontiers(graph, (1, leaves)), 0, leaves


def compute_counts():
    graph, source = THREE_VERTEX_CSR, 0
    vertices = 3  # Vertices s, m, t of the declared compute input.
    offsets = graph[:vertices + 1]
    edge_count = offsets[-1]
    columns = graph[vertices + 1:vertices + 1 + edge_count]
    weights = graph[vertices + 1 + edge_count:]
    distances = [float("inf")] * vertices
    distances[source] = 0
    frontier = {source}
    additions = rounds = 0
    while frontier:
        following = set()
        for u in frontier:
            for i in range(offsets[u], offsets[u + 1]):
                v = columns[i]
                candidate = distances[u] + weights[i]
                additions += 1
                if candidate < distances[v]:
                    distances[v] = candidate
                    following.add(v)
        frontier = following
        rounds += 1
    return additions, 0, 1 + rounds


RESOURCE = ResourceTouchstone(
    entry=workfront_sweep,
    budget=workfront_sweep_budget,
    minimum=(minimum_inputs, 58),
    maximum=(target_inputs, 77594653, ("CUDA错误2",)),
    compute=(compute_counts, (3, 0, 4)),
)


def test_t4_minimum_memory():
    RESOURCE.assert_minimum_budget()
    RESOURCE.assert_minimum()


def test_t5_maximum_memory():
    RESOURCE.assert_maximum_budget()
    RESOURCE.assert_upper()
    RESOURCE.assert_lower()
