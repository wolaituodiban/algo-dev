from collections.abc import MutableMapping, MutableSequence, Sequence
from dataclasses import dataclass

from typeguard import typechecked


CSRGraph = Sequence[int | float]
VertexDistances = MutableSequence[int | float] | MutableMapping[int, int | float]
ParentPointers = MutableSequence[int | None] | MutableMapping[int, int | None]
Frontier = Sequence[int]


@dataclass(frozen=True)
class RelaxFrontierResult:
    distance: VertexDistances
    parent: ParentPointers
    frontier: list[int]


@typechecked
def relax_frontier(
    graph: CSRGraph,
    distance: VertexDistances,
    parent: ParentPointers,
    frontier: Frontier,
) -> RelaxFrontierResult:
    """A1 RelaxFrontier：松弛当前前沿的全部出边。

    输入：graph 为 packed CSR 图；distance、parent 和 frontier 为当前状态。
    输出：更新后的 distance、parent，以及按顶点编号升序排列的 frontier。
    主要逻辑：仅在候选距离严格减小时更新记录并标记邻点，同距保持原记录；
    最后压缩标记，得到确定顺序且不含重复顶点的下一轮前沿。
    """
    vertices, _ = _csr_shape(graph)
    if len(distance) != vertices or len(parent) != vertices:
        raise ValueError("distance and parent must have one slot per CSR vertex")

    mark = [False] * vertices
    column_start = vertices + 1
    weight_start = column_start + graph[vertices]
    for u in frontier:
        for edge_index in range(graph[u], graph[u + 1]):
            v = graph[column_start + edge_index]
            weight = graph[weight_start + edge_index]
            candidate = distance[u] + weight
            old_distance = distance[v]
            if candidate < old_distance:
                distance[v] = candidate
                parent[v] = u
                mark[v] = True

    next_frontier = [v for v in range(vertices) if mark[v]]
    return RelaxFrontierResult(distance=distance, parent=parent, frontier=next_frontier)


def _csr_shape(graph: CSRGraph) -> tuple[int, int]:
    """Read the vertex and edge counts from the packed CSR row offsets."""
    if not graph or graph[0] != 0:
        raise ValueError("CSR row offsets must start at zero")
    previous = 0
    for vertices, offset in enumerate(graph):
        if type(offset) is not int or offset < previous:
            break
        if vertices + 1 + 2 * offset == len(graph):
            return vertices, offset
        previous = offset
    raise ValueError("CSR row offsets, column indices and weights disagree")


def _frontier_reserve(graph_slots: int, vertices: int, active: int) -> int:
    """Evaluate the live fields and scratch slots specified in §§6.05 and 6.15."""
    inputs = 4 * graph_slots + (8 + 4 + 4) * vertices
    following_frontier = (1 + 4) * vertices
    return inputs + following_frontier + 4 * active


def relax_frontier_budget(
    graph: CSRGraph,
    distance: VertexDistances,
    parent: ParentPointers,
    frontier: Frontier,
) -> int:
    """按方案 §6.15 在主机计算 A1 的峰值预算。

    输入：与 relax_frontier 相同的图、距离、父指针和前沿。
    输出：方案存活字段的整数总字节数。
    主要逻辑：从 CSR 行偏移读取顶点数，并按实际前沿项数计算邻接槽。
    """
    vertices, _ = _csr_shape(graph)
    if len(distance) != vertices or len(parent) != vertices:
        raise ValueError("distance and parent must have one slot per CSR vertex")
    return _frontier_reserve(len(graph), vertices, len(frontier))
