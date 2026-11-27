from collections.abc import Sequence
from dataclasses import dataclass

from typeguard import typechecked

from .relax_frontier import _csr_shape, _frontier_reserve


CSRGraph = Sequence[int | float]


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
    """A0 WorkfrontSweep 接口样例。

    输入：graph 为 CSR 图，source 和 target 为起终点。
    输出：WorkfrontSweepResult.path 为最短路径或不可达状态。
    主要逻辑：接口占位，未实现方案计算，当前路径字段为 None。
    """
    return WorkfrontSweepResult(path=None)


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
