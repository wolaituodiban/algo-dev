"""最短路径命令行接口的公共参数、标准流和退出码。"""

from argparse import ArgumentParser
import json
import sys
from typing import NoReturn

from .graph_io import write_json


class InterfaceParser(ArgumentParser):
    def error(self, message: str) -> NoReturn:
        """将参数错误交给 CLI 统一写入标准错误流。"""
        raise ValueError(message)

    def add_graph(self) -> None:
        """注册两份接口 §1 共用的图文件参数。"""
        self.add_argument("--graph", required=True, help="给定图的 UTF-8 JSON 文件")


def run(parser: InterfaceParser, command: str) -> int:
    """解析命令并读入文件，按接口 §5 区分输入错误与执行、写出失败。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    verifying = command == "verify"
    try:
        args = parser.parse_args()
        execute = args.prepare(args)
    except (OSError, KeyError, ValueError, RecursionError) as error:
        prefix = "验证输入错误" if verifying else "输入错误"
        print(prefix, json.dumps(str(error)), file=sys.stderr)
        return 2

    try:
        write_json(args.output, execute())
    except Exception as error:
        prefix = "验证运行失败" if verifying else "求解失败"
        print(prefix, json.dumps(str(error)), file=sys.stderr)
        return 1
    return 0
