from collections import deque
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
    """A2 ReconstructPathImpl：沿父指针重建到终点的路径。

    输入：parent 为父指针数组或映射，None 表示链首；target 为终点。
    输出：ReconstructPathResult.path 为从链首到 target 的顶点序列。
    主要逻辑：沿父链回溯并前插顶点，形成从链首到终点的路径。
    """
    path = deque([target])
    vertex = target
    while parent[vertex] is not None:
        vertex = parent[vertex]
        path.appendleft(vertex)
    return ReconstructPathResult(path=list(path))
