"""两份接口文档的真实 CLI 示例，提供最短路径求解与候选路径验证。"""

import argparse
import heapq
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from examples.verifier.shortest_path_verifier_example import evaluate_path


def build_parser() -> argparse.ArgumentParser:
    """构造与接口文档一致的 argparse 命令树。"""

    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify = subparsers.add_parser("verify", help="验证候选路径")
    verify.add_argument("--graph", required=True, help="给定图的 UTF-8 JSON 文件")
    verify.add_argument("--candidate", required=True, help="候选路径的 UTF-8 JSON 文件")
    verify.add_argument("--output", required=True, help="验证结果的 UTF-8 JSON 文件")
    solve = subparsers.add_parser("solve", help="求最短路径")
    solve.add_argument("--graph", required=True, help="给定图的 UTF-8 JSON 文件")
    solve.add_argument("--output", required=True, help="候选路径的 UTF-8 JSON 文件")
    solve.add_argument("--progress", action="store_true", help="启用逐轮进度")
    return parser


def read_json(path):
    """读取一个 UTF-8 JSON 文件。"""

    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    """按接口文档的紧凑 JSON 形式写输出文件。"""

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    Path(path).write_text(text, encoding="utf-8")


def read_graph(path):
    """将接口 JSON 图转换为邻接集合、边权和起终点。"""

    data = read_json(path)
    graph = {vertex: set() for vertex in range(data["vertex_count"])}
    weights = {}
    for start, end, weight in data["edges"]:
        graph[start].add(end)
        weights[start, end] = weight
    return graph, weights, data["source"], data["target"]


def verify(args):
    """调用现有验证器计算候选路径长度和 C1 判定。"""

    graph, weights, _, _ = read_graph(args.graph)
    candidate = read_json(args.candidate)["path"]
    result = evaluate_path(graph, weights, candidate)
    write_json(args.output, {
        "length_m": result.length,
        "constraints": {"C1": result.constraint_satisfied},
    })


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


def solve(args):
    """求解给定起终点的最短简单路径并写候选文件。"""

    graph, weights, source, target = read_graph(args.graph)
    write_json(args.output, {"path": shortest_path(graph, weights, source, target)})


def main() -> int:
    """解析子命令并执行验证或求解，成功时不写标准流。"""

    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    args = build_parser().parse_args()
    if args.command == "verify":
        verify(args)
    else:
        solve(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
