import pytest

from examples.common.cli import InterfaceParser


def test_error_raises_value_error():
    parser = InterfaceParser()
    with pytest.raises(ValueError, match="invalid option"):
        parser.error("invalid option")


def test_graph_option_is_required_and_binds_path():
    parser = InterfaceParser()
    parser.add_graph()
    with pytest.raises(ValueError, match="--graph"):
        parser.parse_args([])
    assert parser.parse_args(["--graph", "graph.json"]).graph == "graph.json"
