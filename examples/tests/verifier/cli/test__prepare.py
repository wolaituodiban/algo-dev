from argparse import Namespace

from examples.common.graph_io import WeightedGraph
from examples.tests.common.cli.support import verifier_graph, write_input
from examples.verifier import cli


def test_prepare_passes_graph_and_candidate_to_verifier(tmp_path, monkeypatch):
    graph_path = tmp_path / "graph.json"
    candidate_path = tmp_path / "path.json"
    write_input(graph_path, verifier_graph())
    write_input(candidate_path, {"path": [1, 0]})
    calls = []

    def verify(graph, weights, candidate):
        calls.append((graph, weights, candidate))
        return {"length_m": 7, "constraints": {"C1": True, "C2": False}, "no_candidate": False}

    monkeypatch.setattr(cli, "verify", verify)
    execute = cli._prepare(Namespace(graph=graph_path, candidate=candidate_path))
    assert calls == []
    assert execute()["length_m"] == 7
    assert calls == [(WeightedGraph({0: {1}, 1: set()}, 0, 1), {(0, 0): 1, (0, 1): 2, (1, 0): 7, (1, 1): 3}, [1, 0])]
