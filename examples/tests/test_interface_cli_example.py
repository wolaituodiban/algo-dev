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


def test_verifier_minimal_example_writes_verdict(tmp_path):
    graph = tmp_path / "graph.json"
    candidate = tmp_path / "path.json"
    output = tmp_path / "verdict.json"
    write_json(graph, minimal_graph())
    write_json(candidate, {"path": [0, 1, 3]})
    result = run_example(
        "verify", "--graph", graph, "--candidate", candidate, "--output", output,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    assert json.loads(output.read_text(encoding="utf-8")) == {
        "length_m": 2,
        "constraints": {"C1": True},
    }


def test_solver_minimal_example_writes_shortest_path(tmp_path):
    graph = tmp_path / "graph.json"
    output = tmp_path / "path.json"
    write_json(graph, minimal_graph())
    result = run_example("solve", "--graph", graph, "--output", output)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    assert json.loads(output.read_text(encoding="utf-8")) == {"path": [0, 1, 3]}
