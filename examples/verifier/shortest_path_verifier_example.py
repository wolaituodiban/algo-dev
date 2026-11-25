from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass

from typeguard import typechecked


WeightedGraph = Mapping[int, Set[int]]
EdgeWeights = Mapping[tuple[int, int], int | float]
CandidatePath = Sequence[int]


@dataclass(frozen=True)
class HasDuplicatePrefixResult:
    duplicate: bool


@dataclass(frozen=True)
class EvaluatePathResult:
    length: int | float | None
    constraint_satisfied: bool
    no_candidate: bool


@typechecked
def has_duplicate_prefix(
    path: CandidatePath,
    index: int,
) -> HasDuplicatePrefixResult:
    """A1 HasDuplicatePrefix。按顺序扫描整数顶点序列中 index 之前的位置，返回是否出现当前顶点。"""
    vertex = path[index]
    for previous in range(index):
        if path[previous] == vertex:
            return HasDuplicatePrefixResult(duplicate=True)
    return HasDuplicatePrefixResult(duplicate=False)


@typechecked
def evaluate_path(
    graph: WeightedGraph,
    weights: EdgeWeights,
    path: CandidatePath,
) -> EvaluatePathResult:
    """A0 EvaluatePath。顺序累加边权并检查前缀重复，返回长度、C1 判定和无候选标记。

    graph 按顶点存储出邻点集合。weights 将有向边映射到非负米值。
    path 是整数顶点序列。无候选时长度为 None。
    """
    no_candidate = not path
    if no_candidate:
        return EvaluatePathResult(
            length=None,
            constraint_satisfied=False,
            no_candidate=True,
        )

    length = 0
    duplicate = False
    last_index = len(path) - 1
    for index in range(last_index):
        start, end = path[index], path[index + 1]
        if end not in graph.get(start, ()):
            raise ValueError(f"图中不存在有向边 ({start}, {end})")
        length += weights[start, end]
        duplicate = duplicate or has_duplicate_prefix(path, index).duplicate
    if path[last_index] not in graph:
        raise ValueError(f"图中不存在顶点 {path[last_index]}")
    duplicate = duplicate or has_duplicate_prefix(path, last_index).duplicate
    return EvaluatePathResult(
        length=length,
        constraint_satisfied=not duplicate,
        no_candidate=False,
    )
