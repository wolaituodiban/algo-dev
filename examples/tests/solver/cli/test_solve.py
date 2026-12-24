from io import StringIO
import sys
from unittest.mock import patch

import pytest

from examples.common.graph_io import WeightedGraph, read_graph
from examples.solver import workfront_sweep as sweep
from examples.solver.cli import solve
from examples.tests.common.cli.support import write_input


@pytest.fixture
def line_graph(tmp_path):
    graph_path = tmp_path / "graph.json"
    write_input(graph_path, {"vertex_count": 3, "edges": [[0, 1, 1], [0, 2, 3], [1, 2, 1]], "source": 0, "target": 2})
    return read_graph(graph_path)


def test_solve_calls_real_workfront_sweep(line_graph):
    with patch.object(sweep, "workfront_sweep", wraps=sweep.workfront_sweep) as observed:
        assert solve(*line_graph) == {"path": [0, 1, 2]}
    observed.assert_called_once()
    packed, source, target = observed.call_args.args
    assert packed[:4] == [0, 2, 3, 3]
    assert (source, target) == (0, 2)


@pytest.mark.parametrize("fail_second_round", [False, True])
def test_progress_flushes_after_successful_rounds(monkeypatch, line_graph, fail_second_round):
    events = []

    class Stderr(StringIO):
        def flush(self):
            line = self.getvalue()
            self.seek(0)
            self.truncate(0)
            events.append(("flush", line))

    stderr = Stderr()
    monkeypatch.setattr(sys, "stderr", stderr)
    real_relax = sweep.relax_frontier
    real_reconstruct = sweep.reconstruct_path_impl

    def relax(graph, distance, parent, frontier):
        events.append(("relax", tuple(frontier)))
        if fail_second_round and frontier == [1, 2]:
            raise RuntimeError("round failed")
        result = real_relax(graph, distance, parent, frontier)
        events.append(("relaxed", tuple(result.frontier)))
        return result

    def reconstruct(parent, target):
        events.append(("reconstruct", target))
        return real_reconstruct(parent, target)

    monkeypatch.setattr(sweep, "relax_frontier", relax)
    monkeypatch.setattr(sweep, "reconstruct_path_impl", reconstruct)
    expected = [
        ("relax", (0,)),
        ("relaxed", (1, 2)),
        ("flush", "已完成轮次 1/?\n"),
        ("relax", (1, 2)),
    ]
    if fail_second_round:
        with pytest.raises(RuntimeError, match="round failed"):
            solve(*line_graph, progress=True)
    else:
        assert solve(*line_graph, progress=True) == {"path": [0, 1, 2]}
        expected.extend([
            ("relaxed", (2,)),
            ("flush", "已完成轮次 2/?\n"),
            ("relax", (2,)),
            ("relaxed", ()),
            ("flush", "已完成轮次 3/?\n"),
            ("reconstruct", 2),
        ])
    assert events == expected
    assert stderr.getvalue() == ""

    events.clear()
    assert sweep.workfront_sweep((0, 0, 0), 0, 1).path is None
    assert events == [("relax", (0,)), ("relaxed", ())]
    assert stderr.getvalue() == ""


def test_default_progress_suppresses_surrounding_observer():
    rounds = []
    with sweep.observe_rounds(rounds.append):
        assert solve(WeightedGraph({0: set(), 1: set()}, 0, 1), {}) == {"path": []}
        assert rounds == []
        assert sweep.workfront_sweep((0, 0, 0), 0, 1).path is None
        assert rounds == [1]
