import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "examples" / "interface_cli_example.py"


@pytest.mark.parametrize(("command", "options"), [
    ("verify", ["--graph GRAPH", "--candidate CANDIDATE", "--output OUTPUT"]),
    ("solve", ["--graph GRAPH", "--output OUTPUT", "--progress"]),
])
def test_subcommand_help_exposes_documented_interface(command, options):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), command, "--help"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"usage: interface_cli_example.py {command}" in result.stdout
    for option in options:
        assert option in result.stdout
    assert result.stderr == ""


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def run_example(*arguments):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, arguments)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def minimal_graph():
    return {
        "vertex_count": 4,
        "edges": [[0, 1, 1], [1, 3, 1], [0, 2, 2], [2, 3, 2]],
        "source": 0,
        "target": 3,
    }


def verifier_graph():
    return {
        "vertex_count": 2,
        "source": 0,
        "target": 1,
        "edges": [[0, 1, 2]],
        "non_edge_weights": [[0, 0, 1], [1, 0, 7], [1, 1, 3]],
    }


def run_verifier(tmp_path, graph_data, candidate_data, output=None):
    graph = tmp_path / "graph.json"
    candidate = tmp_path / "path.json"
    output = output or tmp_path / "verdict.json"
    write_json(graph, graph_data)
    write_json(candidate, candidate_data)
    return run_example(
        "verify", "--graph", graph, "--candidate", candidate, "--output", output,
    )


def assert_verdict(tmp_path, result, length, c1, c2, no_candidate):
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    verdict = json.loads((tmp_path / "verdict.json").read_text(encoding="utf-8"))
    assert verdict.keys() == {"length_m", "constraints", "no_candidate"}
    assert type(verdict["length_m"]) in (int, float)
    assert verdict["length_m"] == length
    assert verdict["constraints"].keys() == {"C1", "C2"}
    assert verdict["constraints"]["C1"] is c1
    assert verdict["constraints"]["C2"] is c2
    assert verdict["no_candidate"] is no_candidate


def assert_verifier_error(result, code=2, prefix="验证输入错误"):
    assert result.returncode == code, result.stdout + result.stderr
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    label, reason = result.stderr.split(" ", 1)
    assert label == prefix
    message = json.loads(reason)
    assert isinstance(message, str) and message


def test_verifier_minimal_example_writes_verdict(tmp_path):
    result = run_verifier(tmp_path, verifier_graph(), {"path": [0, 1]})
    assert_verdict(tmp_path, result, 2, True, True, False)


@pytest.mark.parametrize(("changes", "path", "length", "c1", "c2", "no_candidate"), [
    ({}, [], 0, True, False, True),
    ({"target": 0}, [0], 0, True, True, False),
    ({}, [0], 0, True, False, False),
    ({}, [1], 0, True, False, False),
    ({"source": 1, "target": 0}, [1, 0], 7, True, False, False),
    ({"non_edge_weights": [[0, 0, -3.5], [1, 0, 7], [1, 1, 3]]}, [0, 0, 1], -1.5, False, False, False),
    (
        {"edges": [[0, 0, 0], [0, 1, 2], [1, 0, 1], [1, 1, 1]], "non_edge_weights": []},
        [0, 0, 1], 2, False, True, False,
    ),
])
def test_verifier_independent_outputs(tmp_path, changes, path, length, c1, c2, no_candidate):
    result = run_verifier(tmp_path, verifier_graph() | changes, {"path": path})
    assert_verdict(tmp_path, result, length, c1, c2, no_candidate)


def test_verifier_requires_non_edge_weights(tmp_path):
    result = run_verifier(tmp_path, minimal_graph(), {"path": [0, 1, 3]})
    assert_verifier_error(result)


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
    assert_verifier_error(result)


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
    assert_verifier_error(result)


def test_verifier_rejects_negative_edge(tmp_path):
    graph = verifier_graph()
    graph["edges"][0][2] = -0.5
    assert_verifier_error(run_verifier(tmp_path, graph, {"path": [0, 1]}))


@pytest.mark.parametrize("candidate", [
    {}, [], {"path": "01"}, {"path": None}, {"path": [0, -1]}, {"path": [2]},
    {"path": [0, True]}, {"path": [0, 1.0]}, {"path": [0, "1"]},
])
def test_verifier_rejects_invalid_candidate(tmp_path, candidate):
    assert_verifier_error(run_verifier(tmp_path, verifier_graph(), candidate))


def test_verifier_parameter_error():
    assert_verifier_error(run_example("verify", "--graph", "graph.json"))


def test_verifier_write_error(tmp_path):
    result = run_verifier(tmp_path, verifier_graph(), {"path": [0, 1]}, output=tmp_path)
    assert_verifier_error(result, 1, "验证运行失败")


@pytest.mark.parametrize("include_non_edges", [False, True])
def test_solver_minimal_example_writes_shortest_path(tmp_path, include_non_edges):
    graph = tmp_path / "graph.json"
    output = tmp_path / "path.json"
    data = minimal_graph()
    if include_non_edges:
        data["non_edge_weights"] = [
            [0, 0, -1], [0, 3, -1], [1, 0, -1], [1, 1, -1], [1, 2, -1], [2, 0, -1],
            [2, 1, -1], [2, 2, -1], [3, 0, -1], [3, 1, -1], [3, 2, -1], [3, 3, -1],
        ]
    write_json(graph, data)
    result = run_example("solve", "--graph", graph, "--output", output)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    assert json.loads(output.read_text(encoding="utf-8")) == {"path": [0, 1, 3]}
    if include_non_edges:
        result = run_example(
            "verify", "--graph", graph, "--candidate", output, "--output", tmp_path / "verdict.json",
        )
        assert_verdict(tmp_path, result, 2, True, True, False)
