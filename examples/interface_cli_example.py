"""两份接口文档的真实 CLI 示例，提供最短路径求解与候选路径验证。"""

import argparse
import heapq
import json
from math import isfinite
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from examples.verifier.shortest_path_verifier_example import WeightedGraph, evaluate_path, require_vertex


# 求解器接口 §2 的图规模上限。
MAX_VERTICES = 100_000
MAX_EDGES = 1_000_000


class InterfaceParser(argparse.ArgumentParser):
    def error(self, message):
        """将参数错误交给 CLI 统一写入标准错误流。"""
        raise ValueError(message)


def build_parser() -> argparse.ArgumentParser:
    """构造与接口文档一致的 argparse 命令树。"""

    parser = InterfaceParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify = subparsers.add_parser("verify", help="验证候选路径", allow_abbrev=False)
    verify.add_argument("--graph", required=True, help="给定图的 UTF-8 JSON 文件")
    verify.add_argument("--candidate", required=True, help="候选路径的 UTF-8 JSON 文件")
    verify.add_argument("--output", required=True, help="验证结果的 UTF-8 JSON 文件")
    solve = subparsers.add_parser("solve", help="求最短路径")
    solve.add_argument("--graph", required=True, help="给定图的 UTF-8 JSON 文件")
    solve.add_argument("--output", required=True, help="候选路径的 UTF-8 JSON 文件")
    solve.add_argument("--progress", action="store_true", help="启用逐轮进度")
    return parser


def read_json(path):
    """读取接口 §2 指定的 UTF-8 JSON 对象。"""

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("输入须为 JSON 对象")
    return data


def write_json(path, value):
    """按接口文档的紧凑 JSON 形式写输出文件。"""

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    Path(path).write_text(text, encoding="utf-8")


def read_graph(path, *, include_non_edges=False):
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


def read_candidate(path, graph):
    """按验证器接口 §2 读取候选文件并核对顶点编号，保留违反约束的序列。"""

    candidate = read_json(path)["path"]
    if not isinstance(candidate, list):
        raise ValueError("path 须为数组")
    for vertex in candidate:
        require_vertex(vertex, graph.adjacency)
    return candidate


def verify(graph, weights, candidate):
    """将 A0 对候选路径的四项输出映射到验证器接口 §3。"""

    result = evaluate_path(graph, weights, candidate)
    return {
        "length_m": result.length,
        "constraints": {"C1": result.c1_satisfied, "C2": result.c2_satisfied},
        "no_candidate": result.no_candidate,
    }


def shortest_path(graph, weights, source, target):
    """按 SSSP 朴素方案使用 Dijkstra 定标并回溯最短路径。"""

    distances = {vertex: float("inf") for vertex in graph}
    parents = {source: None}
    distances[source] = 0
    queue = [(0, source)]
    while queue:
        distance, vertex = heapq.heappop(queue)
        if distance != distances[vertex]:
            continue
        if vertex == target:
            break
        for neighbor in sorted(graph[vertex]):
            candidate = distance + weights[vertex, neighbor]
            if candidate < distances[neighbor]:
                distances[neighbor] = candidate
                parents[neighbor] = vertex
                heapq.heappush(queue, (candidate, neighbor))
    if distances[target] == float("inf"):
        return []
    path = []
    vertex = target
    while vertex is not None:
        path.append(vertex)
        vertex = parents[vertex]
    path.reverse()
    return path


def solve(graph, weights):
    """求解给定起终点的最短简单路径，返回求解器接口 §3 的候选对象。"""

    return {"path": shortest_path(graph.adjacency, weights, graph.source, graph.target)}


def main() -> int:
    """解析子命令并执行验证或求解，成功时不写标准流。"""

    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        args = build_parser().parse_args()
        verifying = args.command == "verify"
        graph, weights = read_graph(args.graph, include_non_edges=verifying)
        if verifying:
            candidate = read_candidate(args.candidate, graph)
    except (OSError, KeyError, ValueError, RecursionError) as error:
        prefix = "验证输入错误" if sys.argv[1:2] == ["verify"] else "输入错误"
        print(prefix, json.dumps(str(error)), file=sys.stderr)
        return 2

    try:
        output = verify(graph, weights, candidate) if verifying else solve(graph, weights)
        write_json(args.output, output)
    except Exception as error:
        prefix = "验证运行失败" if verifying else "求解失败"
        print(prefix, json.dumps(str(error)), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
