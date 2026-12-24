import pytest

from examples.common.graph_io import WeightedGraph


@pytest.mark.parametrize(("adjacency", "source", "target"), [
    ({0: {1}}, 0, 0),
    ({0: []}, 0, 0),
    ({False: set()}, 0, 0),
    ({0: set()}, False, 0),
    ({0: set()}, 0, 1),
])
def test_rejects_invalid_graph(adjacency, source, target):
    with pytest.raises(ValueError):
        WeightedGraph(adjacency, source, target)
