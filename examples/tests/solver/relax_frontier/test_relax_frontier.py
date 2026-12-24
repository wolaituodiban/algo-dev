import pytest

from examples.solver import relax_frontier as module
from examples.solver.relax_frontier import RelaxFrontierResult, relax_frontier
from examples.tests.solver import RELAX_FRONTIER_CSR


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


def test_mapping_writeback():
    distance = {2: float("inf"), 1: 1, 0: 0}
    parent = {1: 2, 2: None, 0: None}
    result = relax_frontier(RELAX_FRONTIER_CSR, distance, parent, [0])
    assert result.distance is distance and distance == {0: 0, 1: 1, 2: 3}
    assert result.parent is parent and parent == {0: None, 1: 2, 2: 0}
    assert result.frontier == [2]


@pytest.mark.parametrize("graph", [(0, 1, 2**32, 1), (0, 1, 0, 2**53 + 1), (0, 1, 1, 0), (0, 1, 0, -1)])
def test_reject_invalid_native_inputs(graph):
    distance, parent = [0], [None]
    with pytest.raises(ValueError):
        relax_frontier(graph, distance, parent, [0])
    assert distance == [0] and parent == [None]


def test_missing_library_reports_path(monkeypatch, tmp_path):
    library = tmp_path / module._LIBRARY.name
    monkeypatch.setattr(module, "_LIBRARY", library)
    module._native.cache_clear()
    with pytest.raises(FileNotFoundError) as error:
        relax_frontier([0, 0], [0], [None], [0])
    assert str(library) in str(error.value)
