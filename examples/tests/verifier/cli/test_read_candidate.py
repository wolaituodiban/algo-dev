import pytest

from examples.common.graph_io import WeightedGraph
from examples.tests.common.cli.support import assert_cli_error, run_verifier, verifier_graph, write_input
from examples.verifier.cli import read_candidate


@pytest.mark.parametrize("candidate", [
    {}, [], {"path": "01"}, {"path": None}, {"path": [0, -1]}, {"path": [2]},
    {"path": [0, True]}, {"path": [0, 1.0]}, {"path": [0, "1"]},
])
def test_verifier_rejects_invalid_candidate(tmp_path, candidate):
    assert_cli_error(run_verifier(tmp_path, verifier_graph(), candidate))


def test_preserves_candidate_sequence(tmp_path):
    path = tmp_path / "candidate.json"
    write_input(path, {"path": [1, 0, 1, 1]})
    graph = WeightedGraph({0: {1}, 1: set()}, 0, 1)
    assert read_candidate(path, graph) == [1, 0, 1, 1]
