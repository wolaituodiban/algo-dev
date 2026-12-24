import pytest

from examples.common.graph_io import require_vertex


def test_accepts_exact_integer_in_domain():
    assert require_vertex(1, {1, 2}) is None


@pytest.mark.parametrize("vertex", [True, 1.0, "1", -1])
def test_rejects_numbers_outside_integer_vertex_domain(vertex):
    with pytest.raises(ValueError, match="无效的顶点编号"):
        require_vertex(vertex, {1, 2})
