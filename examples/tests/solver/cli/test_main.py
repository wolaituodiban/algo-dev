import json

import pytest

from examples.tests.common.cli.support import (
    assert_candidate, assert_cli_error, assert_verdict, minimal_graph, run_cli, run_solver, write_input,
)


def test_solver_missing_required_options():
    result = run_cli("examples.solver.cli", "--graph", "graph.json")
    assert "--output" in assert_cli_error(result, 2, "输入错误")


def test_solver_malformed_graph(tmp_path):
    graph = tmp_path / "graph.json"
    graph.write_text("{", encoding="utf-8")
    result = run_cli("examples.solver.cli", "--graph", graph, "--output", tmp_path / "path.json")
    assert_cli_error(result, 2, "输入错误")


def test_solver_write_error(tmp_path):
    result = run_solver(tmp_path, minimal_graph(), output=tmp_path)
    assert_cli_error(result, 1, "求解失败")


def test_zero_weight_cycle_still_yields_shortest_simple_path(tmp_path):
    data = minimal_graph() | {
        "edges": [[0, 1, 4], [0, 2, 1], [1, 2, 0], [1, 3, 1], [2, 1, 0], [2, 3, 5]],
    }
    result = run_solver(tmp_path, data)
    assert_candidate(tmp_path, result, [0, 2, 1, 3])


def test_solver_accepts_graph_without_non_edges(tmp_path):
    result = run_solver(tmp_path, minimal_graph())
    assert_candidate(tmp_path, result, [0, 1, 3])


@pytest.mark.parametrize(("changes", "path", "length"), [
    ({}, [0, 1, 3], 2),
    ({"edges": minimal_graph()["edges"][::-1]}, [0, 1, 3], 2),
    ({"edges": [[0, 1, 1]]}, [], 0),
    ({"target": 0}, [0], 0),
], ids=["reachable", "reversed-edges", "unreachable", "same-vertex"])
def test_solve_and_verify_candidate(tmp_path, changes, path, length):
    data = minimal_graph() | changes
    edges = {(start, end) for start, end, _ in data["edges"]}
    vertices = range(data["vertex_count"])
    data["non_edge_weights"] = [
        [start, end, -1] for start in vertices for end in vertices if (start, end) not in edges
    ]
    graph = tmp_path / "graph.json"
    candidate = tmp_path / "path.json"
    graph.write_text("\n\n" + json.dumps(data) + "\n", encoding="utf-8")
    result = run_cli("examples.solver.cli", "--graph", graph, "--output", candidate)
    assert_candidate(tmp_path, result, path)
    result = run_cli(
        "examples.verifier.cli", "--graph", graph, "--candidate", candidate, "--output", tmp_path / "verdict.json",
    )
    assert_verdict(tmp_path, result, length, True, bool(path), not path)


def test_progress_lines_survive_stderr_redirection(tmp_path):
    graph = tmp_path / "graph.json"
    output = tmp_path / "path.json"
    log = tmp_path / "progress.log"
    write_input(graph, minimal_graph())
    with log.open("wb") as stream:
        result = run_cli(
            "examples.solver.cli", "--graph", graph, "--output", output, "--progress", stderr=stream,
        )
    assert_candidate(tmp_path, result, [0, 1, 3], stderr=None)
    assert log.read_text(encoding="utf-8") == "已完成轮次 1/?\n已完成轮次 2/?\n已完成轮次 3/?\n"


def test_failed_native_round_reports_error_without_progress_or_candidate(tmp_path):
    graph = tmp_path / "graph.json"
    output = tmp_path / "path.json"
    write_input(graph, {"vertex_count": 2, "edges": [[0, 1, 2**53 + 1]], "source": 0, "target": 1})
    result = run_cli("examples.solver.cli", "--graph", graph, "--output", output, "--progress")
    assert_cli_error(result, 1, "求解失败")
    assert not output.exists()
