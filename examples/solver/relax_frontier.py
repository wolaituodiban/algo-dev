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


@typechecked
def relax_frontier(
    graph: CSRGraph,
    distance: VertexDistances,
    parent: ParentPointers,
    frontier: Frontier,
) -> RelaxFrontierResult:
    """A1 RelaxFrontier 接口样例。

    输入：graph 为 CSR 图，distance、parent 和 frontier 为当前状态。
    输出：RelaxFrontierResult 的 distance 和 parent 字段。
    主要逻辑：接口占位，未执行松弛，当前原样返回输入状态。
    """
    return RelaxFrontierResult(distance=distance, parent=parent)


def relax_frontier_budget(
    graph: CSRGraph,
    distance: VertexDistances,
    parent: ParentPointers,
    frontier: Frontier,
) -> int:
    """A1 RelaxFrontier 的显存预算接口样例。

    输入：与 relax_frontier 相同的 graph、distance、parent 和 frontier。
    输出：以字节为单位的整数预算。
    接口占位：返回 0，该值不是实际预算结果。
    """
    return 0
