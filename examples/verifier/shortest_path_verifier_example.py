from collections.abc import Sequence
from dataclasses import dataclass

from typeguard import typechecked

from examples.common.graph_io import EdgeWeights, WeightedGraph, require_vertex


CandidatePath = Sequence[int]


@dataclass(frozen=True)
class HasDuplicatePrefixResult:
    duplicate: bool


@dataclass(frozen=True)
class ScanPathResult:
    length: int | float
    c2_satisfied: bool
    duplicate: bool


@dataclass(frozen=True)
class EvaluatePathResult:
    length: int | float
    c1_satisfied: bool
    c2_satisfied: bool
    no_candidate: bool


@typechecked
def has_duplicate_prefix(
    path: CandidatePath,
    index: int,
) -> HasDuplicatePrefixResult:
    """A2 HasDuplicatePrefix。index 为整数顶点序列 path 的有效下标，按序查询严格前缀，首次匹配即返回真。"""
    vertex = path[index]
    for previous in range(index):
        if path[previous] == vertex:
            return HasDuplicatePrefixResult(duplicate=True)
    return HasDuplicatePrefixResult(duplicate=False)


@typechecked
def scan_path(
    graph: WeightedGraph,
    weights: EdgeWeights,
    path: CandidatePath,
) -> ScanPathResult:
    """A1 ScanPath。扫描 graph 中的非空整数顶点序列 path，返回长度、C2 判定及重复标记。

    weights 给出所有有序顶点对的米值，实边权非负。
    """
    if not path:
        raise ValueError("扫描路径不能为空")
    require_vertex(path[0], graph.adjacency)
    length = 0
    c2_satisfied = path[0] == graph.source and path[-1] == graph.target
    duplicate = False
    last_index = len(path) - 1
    for index in range(last_index):
        start, end = path[index], path[index + 1]
        require_vertex(end, graph.adjacency)
        length += weights[start, end]
        c2_satisfied = c2_satisfied and end in graph.adjacency[start]
        duplicate = duplicate or has_duplicate_prefix(path, index).duplicate
    duplicate = duplicate or has_duplicate_prefix(path, last_index).duplicate
    return ScanPathResult(length=length, c2_satisfied=c2_satisfied, duplicate=duplicate)


@typechecked
def evaluate_path(
    graph: WeightedGraph,
    weights: EdgeWeights,
    path: CandidatePath,
) -> EvaluatePathResult:
    """A0 EvaluatePath。空序列标记为无候选，否则由扫描结果生成长度和 C1、C2 判定。

    graph、weights、path 见 A1 ScanPath，允许空路径。
    """
    no_candidate = not path
    if no_candidate:
        return EvaluatePathResult(
            length=0,
            c1_satisfied=True,
            c2_satisfied=False,
            no_candidate=no_candidate,
        )

    scan = scan_path(graph, weights, path)
    return EvaluatePathResult(
        length=scan.length,
        c1_satisfied=not scan.duplicate,
        c2_satisfied=scan.c2_satisfied,
        no_candidate=no_candidate,
    )
