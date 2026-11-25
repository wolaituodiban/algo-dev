from collections.abc import Sequence
from dataclasses import dataclass

from typeguard import typechecked


CSRGraph = Sequence[int | float]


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
    """A0 WorkfrontSweep 的显存预算接口样例。

    输入：与 workfront_sweep 相同的 graph、source 和 target。
    输出：以字节为单位的整数预算。
    接口占位：返回 0，该值不是实际预算结果。
    """
    return 0
