from examples.solver.relax_frontier import RelaxFrontierResult, relax_frontier
from examples.tests.solver import RELAX_FRONTIER_CSR
from .test_relax_frontier_budget import RESOURCE


def test_t7_relax_frontier():
    """金7：严格降距、同距保持，并按顶点序返回下一轮前沿。"""
    result = relax_frontier(
        RELAX_FRONTIER_CSR,
        [0.0, float("inf"), float("inf")],
        [None, None, None],
        [0],
    )
    assert result == RelaxFrontierResult(
        distance=[0.0, 1, 3],
        parent=[None, 0, 0],
        frontier=[1, 2],
    )


def test_t10_compute_counts():
    RESOURCE.assert_compute()


def test_relax_frontier_result_fields():
    distance = {0: 0}
    parent = {0: None}
    result = relax_frontier([0, 0], distance, parent, [0])
    assert result == RelaxFrontierResult(distance=distance, parent=parent, frontier=[])
    assert result.distance is distance
    assert result.parent is parent


def test_relax_frontier_accepts_array_inputs():
    result = relax_frontier([0, 0], [0.0], [0], [0])
    assert result.distance == [0.0]
    assert result.parent == [0]
    assert result.frontier == []
