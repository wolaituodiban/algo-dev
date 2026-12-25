from itertools import pairwise
from unittest.mock import patch

import pytest
from typeguard import TypeCheckError

from examples.common.graph_io import WeightedGraph
from examples.verifier import shortest_path_verifier_example as verifier
from examples.verifier.shortest_path_verifier_example import ScanPathResult, scan_path

from . import line_graph


def test_t5_single_vertex_wrong_target():
    graph, weights = line_graph()
    result = scan_path(graph, weights, (0,))
    assert type(result) is ScanPathResult
    assert result == ScanPathResult(0, False, False)


def test_t6_non_edge_weight():
    graph, weights = line_graph()
    weights[0, 2] = -2
    assert scan_path(graph, weights, (0, 2)) == ScanPathResult(-2, False, False)


def test_t7_repeated_last_vertex():
    graph, weights = line_graph()
    graph = WeightedGraph({**graph.adjacency, 1: {0, 2}}, source=0, target=0)
    weights[1, 0] = 1
    assert scan_path(graph, weights, (0, 1, 0)) == ScanPathResult(3, True, True)


def test_rejects_empty_path():
    graph, weights = line_graph()
    with pytest.raises(ValueError):
        scan_path(graph, weights, ())


def test_scan_path_argument_typeguard():
    graph, weights = line_graph()
    with pytest.raises(TypeCheckError):
        scan_path(graph, weights, 0)


def test_scan_prefix_invariants():
    graph, weights = line_graph()
    path = (0, 1, 2, 0, 1, 2)
    for size in range(1, len(path) + 1):
        prefix = path[:size]
        result = scan_path(graph, weights, prefix)
        assert result.length == sum(weights[pair] for pair in pairwise(prefix))
        assert result.c2_satisfied == (
            prefix[-1] == graph.target and all(v in graph.adjacency[u] for u, v in pairwise(prefix))
        )
        assert result.duplicate == (len(set(prefix)) < size)


def test_duplicate_stops_prefix_queries_only():
    graph, weights = line_graph()
    path = (0, 1, 1, 1, 2)
    with patch.object(verifier, "has_duplicate_prefix", wraps=verifier.has_duplicate_prefix) as query:
        assert scan_path(graph, weights, path) == ScanPathResult(5, False, True)
    assert [call.args[1] for call in query.call_args_list] == [0, 1, 2]
