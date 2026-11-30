from examples.solver.relax_frontier import relax_frontier, relax_frontier_budget
from examples.tests.resource_touchstone import ResourceTouchstone
from examples.tests.solver import EMPTY_CSR, RELAX_FRONTIER_CSR


def minimum_inputs():
    return EMPTY_CSR, [0.0, float("inf")], [None, None], [0]


def target_inputs():
    return RELAX_FRONTIER_CSR, [0.0, float("inf"), float("inf")], [None, None, None], [0]


def compute_counts():
    graph, _, _, frontier = target_inputs()
    additions = sum(graph[u + 1] - graph[u] for u in frontier)
    return additions, 0, 0


RESOURCE = ResourceTouchstone(
    entry=relax_frontier,
    budget=relax_frontier_budget,
    minimum=(minimum_inputs, 58),
    maximum=(target_inputs, 107, ("CUDA错误2",)),
    compute=(compute_counts, (3, 0, 0)),
)


def test_t8_minimum_memory():
    RESOURCE.assert_minimum_budget()
    RESOURCE.assert_minimum()


def test_t9_maximum_memory():
    RESOURCE.assert_maximum_budget()
    RESOURCE.assert_upper()
    RESOURCE.assert_lower()
