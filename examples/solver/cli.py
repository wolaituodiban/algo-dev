"""求解最短路径。"""

from argparse import Namespace
from functools import partial
import sys

from examples.common.cli import InterfaceParser, run
from examples.common.graph_io import EdgeWeights, WeightedGraph, read_graph


def pack_csr(graph: WeightedGraph, weights: EdgeWeights) -> list[int | float]:
    """按求解器方案 §5 的 A0 输入顺序打包连续编号图的行偏移、列和实边米值。"""
    offsets = [0]
    columns = []
    lengths = []
    for start in range(len(graph.adjacency)):
        for end in graph.adjacency[start]:
            columns.append(end)
            lengths.append(weights[start, end])
        offsets.append(len(columns))
    return offsets + columns + lengths


def _report_round(done: int) -> None:
    """按求解器接口 §5 立即报告 A0 已完成的轮数。"""
    print(f"已完成轮次 {done}/?", file=sys.stderr, flush=True)


def solve(graph: WeightedGraph, weights: EdgeWeights, *, progress: bool = False) -> dict:
    """对给定图和米制边权运行 A0，按需报告进度，返回接口 §3 的候选对象。"""
    from .workfront_sweep import observe_rounds, workfront_sweep

    packed = pack_csr(graph, weights)
    with observe_rounds(_report_round if progress else None):
        result = workfront_sweep(packed, graph.source, graph.target)
    return {"path": [] if result.path is None else result.path}


def _prepare(args: Namespace) -> partial:
    """按求解器接口 §2 读取图文件，返回待执行的求解调用。"""
    return partial(solve, *read_graph(args.graph), progress=args.progress)


def build_parser() -> InterfaceParser:
    """按求解器接口 §1 配置参数。"""
    parser = InterfaceParser(description=__doc__)
    parser.add_graph()
    parser.add_argument("--output", required=True, help="候选路径的 UTF-8 JSON 文件")
    parser.add_argument("--progress", action="store_true", help="启用逐轮进度")
    parser.set_defaults(prepare=_prepare)
    return parser


def main() -> int:
    """运行求解器，按接口 §5 返回退出码。"""
    return run(build_parser(), "solve")


if __name__ == "__main__":
    raise SystemExit(main())
