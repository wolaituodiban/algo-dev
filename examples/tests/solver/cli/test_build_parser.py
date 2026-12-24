import pytest

from examples.solver.cli import build_parser
from examples.tests.common.cli.support import run_cli


def test_solver_help():
    result = run_cli("examples.solver.cli", "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout
    for option in ("--graph GRAPH", "--output OUTPUT", "[--progress]"):
        assert option in result.stdout
    assert result.stderr == ""


@pytest.mark.parametrize("flags", [[], ["--progress"]])
def test_progress_option(flags):
    parsed = build_parser().parse_args(["--graph", "graph.json", "--output", "path.json", *flags])
    assert parsed.graph == "graph.json"
    assert parsed.output == "path.json"
    assert parsed.progress is bool(flags)
