from examples.common.graph_io import WeightedGraph
from examples.solver.cli import pack_csr


def test_pack_csr_preserves_empty_rows_edge_pairs_and_weights():
    graph = WeightedGraph({4: set(), 2: {2}, 0: {2, 4}, 3: {0}, 1: set()}, 3, 4)
    packed = pack_csr(graph, {(2, 2): 0, (0, 4): 9, (3, 0): 5, (0, 2): 0.125, (3, 4): -7})
    assert len(packed) == 14
    assert packed[:6] == [0, 2, 2, 3, 4, 4]
    assert sorted(zip(packed[6:8], packed[10:12], strict=True)) == [(2, 0.125), (4, 9)]
    assert packed[8:10] == [2, 0]
    assert packed[12:] == [0, 5]


def test_pack_csr_single_vertex_without_edges():
    assert pack_csr(WeightedGraph({0: set()}, 0, 0), {}) == [0, 0]
