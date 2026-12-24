from examples.tests.common.cli.support import assert_cli_error, run_cli


def test_verifier_help():
    result = run_cli("examples.verifier.cli", "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout
    for option in ("--graph GRAPH", "--candidate CANDIDATE", "--output OUTPUT"):
        assert option in result.stdout
    assert result.stderr == ""


def test_verifier_rejects_abbreviated_options():
    result = run_cli(
        "examples.verifier.cli", "--graph", "graph.json", "--candid", "path.json", "--output", "verdict.json",
    )
    assert "--candidate" in assert_cli_error(result)
