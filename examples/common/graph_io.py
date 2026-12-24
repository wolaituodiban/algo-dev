"""最短路径接口 §2 的图模型和 JSON 文件读写。"""

from collections.abc import Collection, Mapping, Set
from dataclasses import dataclass
import json
from math import isfinite
from pathlib import Path


MAX_VERTICES = 100_000
MAX_EDGES = 1_000_000
EdgeWeights = Mapping[tuple[int, int], int | float]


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


def read_json(path: str | Path) -> dict:
    """读取接口 §2 指定的 UTF-8 JSON 对象。"""

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("输入须为 JSON 对象")
    return data


def write_json(path: str | Path, value: dict) -> None:
    """按接口文档的紧凑 JSON 形式写输出文件。"""

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    Path(path).write_text(text, encoding="utf-8")


def read_graph(path: str | Path, *, include_non_edges: bool = False) -> tuple[WeightedGraph, EdgeWeights]:
    """按接口 §2 读取图和米制权重。仅验证时要求有序对权重全覆盖。"""

    data = read_json(path)
    count = data["vertex_count"]
    if type(count) is not int or not 1 <= count <= MAX_VERTICES:
        raise ValueError(f"vertex_count 须为 1 至 {MAX_VERTICES} 的整数")

    adjacency = {vertex: set() for vertex in range(count)}
    weights = {}
    fields = ("edges", "non_edge_weights") if include_non_edges else ("edges",)
    for field in fields:
        entries = data[field]
        if not isinstance(entries, list):
            raise ValueError(f"{field} 须为数组")
        is_edge = field == "edges"
        if is_edge and len(entries) > MAX_EDGES:
            raise ValueError(f"edges 不能超过 {MAX_EDGES} 项")
        for entry in entries:
            if not isinstance(entry, list) or len(entry) != 3:
                raise ValueError(f"{field} 每项须为 [起点, 终点, 权重]")
            start, end, weight = entry
            require_vertex(start, adjacency)
            require_vertex(end, adjacency)
            if (start, end) in weights:
                raise ValueError(f"重复的有序对 ({start}, {end})")
            if type(weight) is not int and not (type(weight) is float and isfinite(weight)):
                raise ValueError(f"{field} 权重须为有限数")
            if is_edge:
                if weight < 0:
                    raise ValueError("实边权重须非负")
                adjacency[start].add(end)
            weights[start, end] = weight

    if include_non_edges and len(weights) != count * count:
        raise ValueError("non_edge_weights 未覆盖全部非边")
    return WeightedGraph(adjacency, data["source"], data["target"]), weights
