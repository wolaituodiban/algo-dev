"""验证候选路径。"""

from argparse import Namespace
from functools import partial
from pathlib import Path

from examples.common.cli import InterfaceParser, run
from examples.common.graph_io import EdgeWeights, WeightedGraph, read_graph, read_json, require_vertex


def read_candidate(path: str | Path, graph: WeightedGraph) -> list[int]:
    """按验证器接口 §2 读取候选文件并核对顶点编号，保留违反约束的序列。"""

    candidate = read_json(path)["path"]
    if not isinstance(candidate, list):
        raise ValueError("path 须为数组")
    for vertex in candidate:
        require_vertex(vertex, graph.adjacency)
    return candidate


def verify(graph: WeightedGraph, weights: EdgeWeights, candidate: list[int]) -> dict:
    """将 A0 对候选路径的四项输出映射到验证器接口 §3。"""

    from .shortest_path_verifier_example import evaluate_path

    result = evaluate_path(graph, weights, candidate)
    return {
        "length_m": result.length,
        "constraints": {"C1": result.c1_satisfied, "C2": result.c2_satisfied},
        "no_candidate": result.no_candidate,
    }


def _prepare(args: Namespace) -> partial:
    """按验证器接口 §2 读取两份输入，返回待执行的验证调用。"""
    graph, weights = read_graph(args.graph, include_non_edges=True)
    return partial(verify, graph, weights, read_candidate(args.candidate, graph))


def build_parser() -> InterfaceParser:
    """按验证器接口 §1 配置参数。"""
    parser = InterfaceParser(description=__doc__, allow_abbrev=False)
    parser.add_graph()
    parser.add_argument("--candidate", required=True, help="候选路径的 UTF-8 JSON 文件")
    parser.add_argument("--output", required=True, help="验证结果的 UTF-8 JSON 文件")
    parser.set_defaults(prepare=_prepare)
    return parser


def main() -> int:
    """运行验证器，按接口 §5 返回退出码。"""
    return run(build_parser(), "verify")


if __name__ == "__main__":
    raise SystemExit(main())
