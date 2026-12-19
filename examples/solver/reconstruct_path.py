from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

from typeguard import typechecked

from scripts.dotnet_env import run_dotnet


ParentPointers = Sequence[int | None] | Mapping[int, int | None]


@dataclass(frozen=True)
class ReconstructPathResult:
    path: list[int] | None


@typechecked
def reconstruct_path_impl(
    parent: ParentPointers,
    target: int,
) -> ReconstructPathResult:
    """调用 A2 ReconstructPathImpl。

    输入：parent 为父指针数组或映射，None 表示链首；target 为终点。
    输出：ReconstructPathResult.path 为从链首到 target 的顶点序列。
    主要逻辑：按数组下标传入父链，把 C# 返回的下标还原为顶点编号。
    """
    vertices = list(parent) if isinstance(parent, Mapping) else range(len(parent))
    index = {v: i for i, v in enumerate(vertices)}
    pointers = [None if parent[v] is None else index[parent[v]] for v in vertices]
    project = Path(__file__).with_name("ReconstructPath.csproj")
    output = run_dotnet(
        "run", "--project", project, "--", str(index[target]),
        input=json.dumps(pointers), text=True, stdout=subprocess.PIPE, check=True,
    ).stdout
    return ReconstructPathResult(path=[vertices[i] for i in json.loads(output.splitlines()[-1])])
