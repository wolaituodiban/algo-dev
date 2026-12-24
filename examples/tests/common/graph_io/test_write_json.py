import pytest

from examples.common.graph_io import write_json


def test_utf8_compact_json(tmp_path):
    output = tmp_path / "result.json"
    write_json(output, {"路径": [0, 1]})
    assert output.read_bytes() == '{"路径":[0,1]}'.encode("utf-8")


def test_rejects_nonfinite_output(tmp_path):
    output = tmp_path / "result.json"
    with pytest.raises(ValueError):
        write_json(output, {"length_m": float("inf")})
    assert not output.exists()
