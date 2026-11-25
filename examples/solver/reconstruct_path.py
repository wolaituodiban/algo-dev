from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from typeguard import typechecked


ParentPointers = Sequence[int | None] | Mapping[int, int | None]


@dataclass(frozen=True)
class ReconstructPathResult:
    path: list[int] | None


@typechecked
def reconstruct_path_impl(
    parent: ParentPointers,
    target: int,
) -> ReconstructPathResult:
    """A2 ReconstructPathImpl 接口样例。

    输入：parent 为父指针数组，target 为终点。
    输出：ReconstructPathResult.path 为从起点到 target 的路径序列。
    主要逻辑：接口占位，未执行父链回溯，当前路径字段为 None。
    """
    return ReconstructPathResult(path=None)
