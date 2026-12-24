from argparse import Namespace

from examples.common.graph_io import WeightedGraph
from examples.solver import cli
from examples.tests.common.cli.support import write_input


def test_prepare_passes_graph_and_progress_to_solver(tmp_path, monkeypatch):
    graph_path = tmp_path / "graph.json"
    write_input(
        graph_path, {"vertex_count": 2, "edges": [[0, 1, 2]], "source": 0, "target": 1, "non_edge_weights": "ignored"},
    )
    calls = []

    def solve(graph, weights, *, progress):
        calls.append((graph, weights, progress))
        return {"path": [0, 1]}

    monkeypatch.setattr(cli, "solve", solve)
    execute = cli._prepare(Namespace(graph=graph_path, progress=True))
    assert calls == []
    assert execute() == {"path": [0, 1]}
    assert calls == [(WeightedGraph({0: {1}, 1: set()}, 0, 1), {(0, 1): 2}, True)]
