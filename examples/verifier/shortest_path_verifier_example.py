from array import array
from collections.abc import Sequence
from dataclasses import dataclass

from typeguard import typechecked

from examples.common.graph_io import EdgeWeights, WeightedGraph, require_vertex
from .duplicate import duplicate_budget, has_duplicate


CandidatePath = Sequence[int]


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
    codes = {v: i for i, v in enumerate(graph.adjacency)}
    encoded = array("i", [codes[path[0]]])
    last_index = len(path) - 1
    for index in range(last_index):
        start, end = path[index], path[index + 1]
        require_vertex(end, graph.adjacency)
        length += weights[start, end]
        c2_satisfied = c2_satisfied and end in graph.adjacency[start]
        encoded.append(codes[end])
    duplicate = has_duplicate(encoded, len(codes))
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


def scan_path_budget(graph: WeightedGraph, weights: EdgeWeights, path: CandidatePath) -> int:
    """§6.15。非空路径的显存峰值由 A2 的路径长度和顶点数确定，单位字节。"""
    return duplicate_budget(len(path), len(graph.adjacency))


def evaluate_path_budget(graph: WeightedGraph, weights: EdgeWeights, path: CandidatePath) -> int:
    """§6.05。空路径不调用 A1，其余输入按 A1 计算峰值字节数。"""
    return scan_path_budget(graph, weights, path) if path else 0
