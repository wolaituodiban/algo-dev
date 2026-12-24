from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess

from typeguard import typechecked


ParentPointers = Sequence[int | None] | Mapping[int, int | None]

_ROOT = Path(__file__).resolve().parents[2]
_ASSEMBLY = _ROOT / "tmp/dotnet/bin/ReconstructPath/release/ReconstructPath.dll"
_LOCAL_DOTNET = _ROOT / ".dotnet" / ("dotnet.exe" if os.name == "nt" else "dotnet")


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
    target_index = index[target]
    if not _ASSEMBLY.is_file():
        raise FileNotFoundError(f"Missing C# Release assembly: {_ASSEMBLY}. Build ReconstructPath before running.")
    host = _LOCAL_DOTNET if _LOCAL_DOTNET.is_file() else "dotnet"
    output = subprocess.run(
        [host, _ASSEMBLY, str(target_index)],
        input=json.dumps(pointers), text=True, capture_output=True, check=True,
    ).stdout
    return ReconstructPathResult(path=[vertices[i] for i in json.loads(output)])
