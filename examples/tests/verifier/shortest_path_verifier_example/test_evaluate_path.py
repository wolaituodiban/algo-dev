import pytest
from typeguard import TypeCheckError

import examples.verifier.shortest_path_verifier_example as verifier_module
from examples.verifier.shortest_path_verifier_example import EvaluatePathResult, evaluate_path


def test_t1_path_length():
    graph = {0: {1}, 1: {2}, 2: set()}
    weights = {(0, 1): 2, (1, 2): 3}
    assert evaluate_path(graph, weights, (0, 1, 2)) == EvaluatePathResult(5, True, False)


def test_t2_single_vertex():
    assert evaluate_path({0: set()}, {}, (0,)) == EvaluatePathResult(0, True, False)


def test_t3_repeated_vertex():
    graph = {0: {1, 2}, 1: {0, 2}, 2: set()}
    weights = {(0, 1): 1, (1, 0): 1, (1, 2): 1, (0, 2): 1}
    assert evaluate_path(graph, weights, (0, 1, 0, 2)) == EvaluatePathResult(3, False, False)


def test_t4_empty_path():
    assert evaluate_path({}, {}, ()) == EvaluatePathResult(None, False, True)


def test_evaluate_path_result_typeguard(monkeypatch):
    monkeypatch.setattr(
        EvaluatePathResult,
        "__new__",
        staticmethod(lambda cls, *args, **kwargs: object()),
    )
    with pytest.raises(TypeCheckError):
        evaluate_path({}, {}, ())
