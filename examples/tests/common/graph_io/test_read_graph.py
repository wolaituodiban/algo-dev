import pytest

from examples.common.graph_io import WeightedGraph, read_graph
from examples.tests.common.cli.support import (
    assert_cli_error, minimal_graph, run_solver, run_verifier, verifier_graph, write_input,
)


def test_verifier_requires_non_edge_weights(tmp_path):
    result = run_verifier(tmp_path, minimal_graph(), {"path": [0, 1, 3]})
    assert_cli_error(result)


@pytest.mark.parametrize(("field", "value"), [
    ("vertex_count", 0),
    ("vertex_count", 100_001),
    ("vertex_count", 2.0),
    ("vertex_count", True),
    ("source", -1),
    ("source", False),
    ("target", 2),
    ("target", 1.0),
    ("target", True),
    ("edges", {}),
    ("edges", [[0, 1]]),
    ("edges", [[0, 1, 2], [0, 1, 3]]),
    ("non_edge_weights", None),
    ("non_edge_weights", [[0, 0, 1], [1, 0, 7]]),
    ("non_edge_weights", [[0, 0, 1], [1, 1, 3]]),
    ("non_edge_weights", [[0, 0, 1], [1, 0, 7], [1, 1, 3], [1, 0, 4]]),
    ("non_edge_weights", [[0, 0, 1], [1, 0, 7], [1, 1, 3], [0, 1, 4]]),
    ("non_edge_weights", [[0, 0, 1], [1, 0, 7], [1, 1, 3, 4]]),
])
def test_verifier_rejects_invalid_graph(tmp_path, field, value):
    result = run_verifier(tmp_path, verifier_graph() | {field: value}, {"path": [0, 1]})
    assert_cli_error(result)


@pytest.mark.parametrize("field", ["edges", "non_edge_weights"])
@pytest.mark.parametrize(("position", "value"), [
    (0, -1),
    (0, False),
    (1, 2),
    (1, "1"),
    (2, True),
    (2, "2"),
    (2, None),
    (2, float("nan")),
    (2, float("inf")),
    (2, float("-inf")),
])
def test_verifier_rejects_invalid_weighted_pair(tmp_path, field, position, value):
    graph = verifier_graph()
    graph[field][0][position] = value
    result = run_verifier(tmp_path, graph, {"path": [0, 1]})
    assert_cli_error(result)


def test_verifier_rejects_negative_edge(tmp_path):
    graph = verifier_graph()
    graph["edges"][0][2] = -0.5
    assert_cli_error(run_verifier(tmp_path, graph, {"path": [0, 1]}))


def test_non_edges_contribute_weights_without_adjacency(tmp_path):
    path = tmp_path / "graph.json"
    write_input(path, verifier_graph())
    graph, weights = read_graph(path, include_non_edges=True)
    assert graph == WeightedGraph({0: {1}, 1: set()}, 0, 1)
    assert weights == {(0, 1): 2, (0, 0): 1, (1, 0): 7, (1, 1): 3}
    graph, weights = read_graph(path)
    assert graph == WeightedGraph({0: {1}, 1: set()}, 0, 1)
    assert weights == {(0, 1): 2}


def test_solver_rejects_invalid_graph(tmp_path):
    result = run_solver(tmp_path, minimal_graph() | {"edges": [[0, 1, -1]]})
    assert_cli_error(result, 2, "输入错误")
