from examples.solver.cli import _report_round


def test_report_round_writes_one_line_to_stderr(capsys):
    _report_round(12)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "已完成轮次 12/?\n"
