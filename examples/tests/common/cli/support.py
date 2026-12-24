import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[4]


def write_input(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def run_cli(module, *arguments, stderr=subprocess.PIPE):
    return subprocess.run(
        [sys.executable, "-m", module, *map(str, arguments)],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=stderr,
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
    write_input(graph, graph_data)
    write_input(candidate, candidate_data)
    return run_cli("examples.verifier.cli", "--graph", graph, "--candidate", candidate, "--output", output)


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


def assert_cli_error(result, code=2, prefix="验证输入错误"):
    assert result.returncode == code, result.stdout + result.stderr
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    label, reason = result.stderr.split(" ", 1)
    assert label == prefix
    message = json.loads(reason)
    assert isinstance(message, str) and message
    return message


def run_solver(tmp_path, graph_data, output=None):
    graph = tmp_path / "graph.json"
    output = output or tmp_path / "path.json"
    write_input(graph, graph_data)
    return run_cli("examples.solver.cli", "--graph", graph, "--output", output)


def assert_candidate(tmp_path, result, path, *, stderr=""):
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert result.stdout == ""
    assert result.stderr == stderr
    candidate = json.loads((tmp_path / "path.json").read_text(encoding="utf-8"))
    assert candidate == {"path": path}
    assert all(type(vertex) is int for vertex in candidate["path"])
