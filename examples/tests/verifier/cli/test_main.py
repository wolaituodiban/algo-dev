from examples.tests.common.cli.support import assert_cli_error, run_cli, run_verifier, verifier_graph


def test_verifier_missing_required_options():
    result = run_cli("examples.verifier.cli", "--graph", "graph.json")
    message = assert_cli_error(result)
    assert "--candidate" in message
    assert "--output" in message


def test_verifier_write_error(tmp_path):
    result = run_verifier(tmp_path, verifier_graph(), {"path": [0, 1]}, output=tmp_path)
    assert_cli_error(result, 1, "验证运行失败")
