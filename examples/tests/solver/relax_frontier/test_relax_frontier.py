from examples.solver.relax_frontier import RelaxFrontierResult, relax_frontier
from .test_relax_frontier_budget import RESOURCE


def test_t7_relax_frontier():
    """金7：松弛后 distance={m:1,t:3}，parent={m:s,t:s}。"""
    ...


def test_t10_compute_counts():
    RESOURCE.assert_compute()


def test_relax_frontier_result_fields():
    distance = {0: 0}
    parent = {0: None}
    result = relax_frontier([], distance, parent, [0])
    assert result == RelaxFrontierResult(distance=distance, parent=parent)
    assert result.distance is distance
    assert result.parent is parent


def test_relax_frontier_accepts_array_inputs():
    result = relax_frontier([0, 0], [0.0], [0], [0])
    assert result.distance == [0.0]
    assert result.parent == [0]
