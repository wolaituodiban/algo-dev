import json
import sys

from examples.common.cli import InterfaceParser, run


def test_run_encodes_multiline_error_as_one_json_string(capsys, monkeypatch, tmp_path):
    def prepare(args):
        raise ValueError("first line\nsecond line")

    parser = InterfaceParser()
    parser.add_argument("--output", required=True)
    parser.set_defaults(prepare=prepare)
    output = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["solver", "--output", str(output)])
    assert run(parser, "solve") == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    prefix, reason = captured.err.split(" ", 1)
    assert prefix == "输入错误"
    assert json.loads(reason) == "first line\nsecond line"
    assert not output.exists()
