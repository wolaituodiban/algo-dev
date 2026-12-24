from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from typeguard import typechecked

from .reconstruct_path import reconstruct_path_impl
from .relax_frontier import _csr_shape, _frontier_reserve, relax_frontier


CSRGraph = Sequence[int | float]
UNREACHED = float("inf")  # WorkfrontSweep: 不可达标签


_round_callback: ContextVar[Callable[[int], None] | None] = ContextVar("round_callback", default=None)


@contextmanager
def observe_rounds(callback: Callable[[int], None] | None) -> Iterator[None]:
    """在当前上下文为 A0 安装轮次回调，传入 None 时暂停通知，退出时恢复。"""
    token = _round_callback.set(callback)
    try:
        yield
    finally:
        _round_callback.reset(token)


class CSRWithFrontiers(tuple):
    """Packed CSR values carrying known active-frontier widths for the budget."""

    frontier_sizes: tuple[int, ...]

    def __new__(cls, values: CSRGraph, frontier_sizes: tuple[int, ...]):
        graph = super().__new__(cls, values)
        graph.frontier_sizes = frontier_sizes
        return graph


@dataclass(frozen=True)
class WorkfrontSweepResult:
    path: list[int] | None


@typechecked
def workfront_sweep(
    graph: CSRGraph,
    source: int,
    target: int,
) -> WorkfrontSweepResult:
    """A0 WorkfrontSweep：按改进前沿迭代求解单源最短路径。

    输入：graph 为 packed CSR 图，source 和 target 为合法顶点编号。
    输出：WorkfrontSweepResult.path 为最短路径；target 不可达时为 None。
    主要逻辑：初始化距离与父指针，以 |V|+1 为轮界反复调用 A1 并消费其
    返回的下一轮前沿；前沿耗尽后，对可达终点调用 A2 回溯路径。
    """
    vertices, _ = _csr_shape(graph)
    if not (0 <= source < vertices and 0 <= target < vertices):
        raise ValueError("source and target must be CSR vertex indices")

    distance = [0.0] * vertices
    parent = [None] * vertices
    distance[source] = 0.0
    parent[source] = None
    for vertex in range(vertices):
        if vertex != source:
            distance[vertex] = UNREACHED

    frontier = [source]
    maximum_rounds = vertices + 1
    report = _round_callback.get()
    rounds = 0
    while frontier and rounds < maximum_rounds:
        rounds += 1
        result = relax_frontier(graph, distance, parent, frontier)
        distance = result.distance
        parent = result.parent
        frontier = result.frontier
        if report is not None:
            report(rounds)

    if frontier:
        raise RuntimeError("frontier propagation exceeded the |V| + 1 round limit")
    if distance[target] == UNREACHED:
        return WorkfrontSweepResult(path=None)
    return WorkfrontSweepResult(path=reconstruct_path_impl(parent, target).path)


def workfront_sweep_budget(
    graph: CSRGraph,
    source: int,
    target: int,
) -> int:
    """按方案 §6.05 在主机计算 A0 的峰值预算。

    输入：与 workfront_sweep 相同的图、起点和终点。
    输出：逐轮存活字段和最大的邻接槽占用所需总字节数。
    主要逻辑：从 CSR 行偏移读取顶点数，并使用已知轮前沿宽度计算邻接槽。
    """
    vertices, _ = _csr_shape(graph)
    if not (0 <= source < vertices and 0 <= target < vertices):
        raise ValueError("source and target must be CSR vertex indices")
    if not isinstance(graph, CSRWithFrontiers) or not graph.frontier_sizes:
        raise ValueError("the exact budget requires known active-frontier widths")
    if graph.frontier_sizes[0] != 1 or any(not 1 <= size <= vertices for size in graph.frontier_sizes):
        raise ValueError("invalid active-frontier widths")
    return _frontier_reserve(len(graph), vertices, max(graph.frontier_sizes))
