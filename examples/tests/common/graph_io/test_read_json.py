import json

import pytest

from examples.common.graph_io import read_json


def test_utf8_json_object(tmp_path):
    path = tmp_path / "data.json"
    path.write_text('{"名称":"路径"}', encoding="utf-8")
    assert read_json(path) == {"名称": "路径"}


def test_malformed_json(tmp_path):
    path = tmp_path / "data.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        read_json(path)


def test_non_object(tmp_path):
    path = tmp_path / "data.json"
    path.write_text("null", encoding="utf-8")
    with pytest.raises(ValueError, match="输入须为 JSON 对象"):
        read_json(path)
