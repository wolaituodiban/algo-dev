import pytest
from typeguard import TypeCheckError

from examples.verifier.shortest_path_verifier_example import EvaluatePathResult, WeightedGraph, evaluate_path


def line_graph():
    graph = WeightedGraph({0: {1}, 1: {2}, 2: set()}, source=0, target=2)
    weights = {(u, v): 0 for u in range(3) for v in range(3)}
    weights.update({(0, 1): 2, (1, 2): 3})
    return graph, weights


def test_t1_path_length():
    graph, weights = line_graph()
    result = evaluate_path(graph, weights, (0, 1, 2))
    assert type(result) is EvaluatePathResult
    assert result == EvaluatePathResult(5, True, True, False)


def test_t2_single_vertex():
    graph = WeightedGraph({0: set()}, source=0, target=0)
    assert evaluate_path(graph, {(0, 0): 0}, (0,)) == EvaluatePathResult(0, True, True, False)


def test_t3_repeated_vertex():
    graph = WeightedGraph({0: {1, 2}, 1: {0, 2}, 2: set()}, source=0, target=2)
    weights = {(u, v): 0 for u in range(3) for v in range(3)}
    weights.update({(0, 1): 1, (1, 0): 1, (1, 2): 1, (0, 2): 1})
    assert evaluate_path(graph, weights, (0, 1, 0, 2)) == EvaluatePathResult(3, False, True, False)


def test_t4_empty_path():
    graph, weights = line_graph()
    assert evaluate_path(graph, weights, ()) == EvaluatePathResult(0, True, False, True)


@pytest.mark.parametrize(("path", "length"), [((1, 2), 3), ((0, 1), 2), ((0,), 0)])
def test_c2_checks_both_endpoints(path, length):
    graph, weights = line_graph()
    assert evaluate_path(graph, weights, path) == EvaluatePathResult(length, True, False, False)


def test_non_edge_contributes_weight_but_fails_c2():
    graph, weights = line_graph()
    weights[0, 2] = -2.5
    assert evaluate_path(graph, weights, (0, 2)) == EvaluatePathResult(-2.5, True, False, False)


def test_last_vertex_repeats_on_missing_loop():
    graph, weights = line_graph()
    weights[2, 2] = 7
    assert evaluate_path(graph, weights, (0, 1, 2, 2)) == EvaluatePathResult(12, False, False, False)


@pytest.mark.parametrize("path", [(3,), (0, -1, 2), (0, True), (False, 1, 2)])
def test_rejects_invalid_vertex(path):
    graph, weights = line_graph()
    with pytest.raises(ValueError):
        evaluate_path(graph, weights, path)


@pytest.mark.parametrize(("adjacency", "source", "target"), [
    ({0: {1}}, 0, 0),
    ({False: set()}, 0, 0),
    ({0: set()}, False, 0),
    ({0: set()}, 0, 1),
])
def test_rejects_invalid_graph(adjacency, source, target):
    with pytest.raises(ValueError):
        WeightedGraph(adjacency, source, target)


def test_evaluate_path_argument_typeguard():
    graph, weights = line_graph()
    with pytest.raises(TypeCheckError):
        evaluate_path({}, weights, ())
    with pytest.raises(TypeCheckError):
        evaluate_path(graph, [], ())
    with pytest.raises(TypeCheckError):
        evaluate_path(graph, weights, 0)


def test_evaluate_path_result_typeguard(monkeypatch):
    graph, weights = line_graph()
    monkeypatch.setattr(
        EvaluatePathResult,
        "__new__",
        staticmethod(lambda cls, *args, **kwargs: object()),
    )
    with pytest.raises(TypeCheckError):
        evaluate_path(graph, weights, ())
