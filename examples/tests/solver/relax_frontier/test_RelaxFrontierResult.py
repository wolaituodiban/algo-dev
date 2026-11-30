from examples.solver.relax_frontier import RelaxFrontierResult


def test_relax_frontier_result_fields():
    distance = [0.0]
    parent = [None]
    frontier = [0]
    result = RelaxFrontierResult(distance=distance, parent=parent, frontier=frontier)
    assert result.distance is distance
    assert result.parent is parent
    assert result.frontier is frontier
