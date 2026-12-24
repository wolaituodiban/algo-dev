import pytest

from examples.solver.workfront_sweep import observe_rounds, workfront_sweep


def test_observe_rounds_restores_surrounding_callback_on_exception():
    outer, inner = [], []
    graph = (0, 0, 0)
    with observe_rounds(outer.append):
        with pytest.raises(RuntimeError, match="interrupt"):
            with observe_rounds(inner.append):
                workfront_sweep(graph, 0, 1)
                raise RuntimeError("interrupt")
        workfront_sweep(graph, 0, 1)
    workfront_sweep(graph, 0, 1)
    assert inner == [1]
    assert outer == [1]
