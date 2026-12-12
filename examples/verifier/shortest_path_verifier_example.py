from collections.abc import Collection, Mapping, Sequence, Set
from dataclasses import dataclass

from typeguard import typechecked


EdgeWeights = Mapping[tuple[int, int], int | float]
CandidatePath = Sequence[int]


def require_vertex(vertex: object, vertices: Collection[int]) -> None:
    """核对 A0 的顶点域，非整数或不在给定枚举中的编号报错。"""
    if type(vertex) is not int or vertex not in vertices:
        raise ValueError(f"无效的顶点编号 {vertex!r}")


@dataclass(frozen=True)
class WeightedGraph:
    """A0 的 G 以 adjacency 的键枚举 V，值为出邻点集合，source、target 对应 s、t。"""

    adjacency: Mapping[int, Set[int]]
    source: int
    target: int

    def __post_init__(self) -> None:
        """核对 A0 给定图中的起终点与邻接关系，端点须属于 V。"""
        require_vertex(self.source, self.adjacency)
        require_vertex(self.target, self.adjacency)
        for vertex, neighbors in self.adjacency.items():
            require_vertex(vertex, self.adjacency)
            if not isinstance(neighbors, Set):
                raise ValueError("出邻点须为集合")
            for neighbor in neighbors:
                require_vertex(neighbor, self.adjacency)


@dataclass(frozen=True)
class HasDuplicatePrefixResult:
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
    """A0 EvaluatePath。按相邻顶点对累加长度，分别返回 C1、C2 判定及无候选标记。

    path 为 graph 中的整数顶点序列。weights 给出所有有序对的米值，实边权非负。
    """
    no_candidate = not path
    if no_candidate:
        return EvaluatePathResult(
            length=0,
            c1_satisfied=True,
            c2_satisfied=False,
            no_candidate=no_candidate,
        )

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
    return EvaluatePathResult(
        length=length,
        c1_satisfied=not duplicate,
        c2_satisfied=c2_satisfied,
        no_candidate=no_candidate,
    )
