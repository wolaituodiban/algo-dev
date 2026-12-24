from collections.abc import MutableMapping, MutableSequence, Sequence
import ctypes as c
from dataclasses import dataclass
from functools import cache
from pathlib import Path
import sys

from typeguard import typechecked


CSRGraph = Sequence[int | float]
VertexDistances = MutableSequence[int | float] | MutableMapping[int, int | float]
ParentPointers = MutableSequence[int | None] | MutableMapping[int, int | None]
Frontier = Sequence[int]

_LIBRARY_SUFFIX = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")
_LIBRARY = Path(__file__).resolve().parents[2] / f"tmp/cpp/bin/Release/sssp.{_LIBRARY_SUFFIX}"


@dataclass(frozen=True)
class RelaxFrontierResult:
    distance: VertexDistances
    parent: ParentPointers
    frontier: list[int]


class CudaAllocationError(RuntimeError):
    stage = "cudaMalloc"
    code = 2


@cache
def _native():
    """载入预先构建的 C++ 库。"""
    if not _LIBRARY.is_file():
        raise FileNotFoundError(f"Missing C++ Release library: {_LIBRARY}. Build it with CMake before running.")
    lib = c.CDLL(str(_LIBRARY))
    ints, doubles = c.POINTER(c.c_int), c.POINTER(c.c_double)
    lib.sssp_relax.argtypes = [c.c_int, c.c_int, ints, ints, doubles, doubles, ints, c.c_int, ints, ints]
    lib.sssp_relax.restype = c.c_int
    lib.sssp_reserve.argtypes = [c.c_size_t] * 3
    lib.sssp_reserve.restype = c.c_int64
    lib.sssp_diagnostic.argtypes = []
    lib.sssp_diagnostic.restype = c.c_char_p
    return lib


def _checked(value: int) -> int:
    if value < 0:
        error = {-1: ValueError, -2: ArithmeticError, -3: CudaAllocationError}.get(value, RuntimeError)
        raise error(_native().sssp_diagnostic().decode(errors="replace"))
    return value


def _index(value: int) -> int:
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("expected a nonnegative int32 index")
    return value


def _double(value: int | float) -> float:
    if type(value) not in (int, float) or float(value) != value:
        raise ValueError("value cannot be represented exactly in FP64")
    return float(value)


@typechecked
def relax_frontier(
    graph: CSRGraph,
    distance: VertexDistances,
    parent: ParentPointers,
    frontier: Frontier,
) -> RelaxFrontierResult:
    """调用 C++ A1。仅在整轮成功后写回原容器，跨语言用 -1 表示空父指针。"""
    n, edges = _csr_shape(graph)
    if len(distance) != n or len(parent) != n:
        raise ValueError("distance and parent must have one slot per CSR vertex")
    split = n + 1 + edges
    offsets = (c.c_int * (n + 1))(*map(_index, graph[:n + 1]))
    columns = (c.c_int * edges)(*map(_index, graph[n + 1:split]))
    weights = (c.c_double * edges)(*map(_double, graph[split:]))
    d = (c.c_double * n)(*(_double(distance[v]) for v in range(n)))
    p = (c.c_int * n)(*(-1 if parent[v] is None else _index(parent[v]) for v in range(n)))
    active = (c.c_int * len(frontier))(*map(_index, frontier))
    following = (c.c_int * n)()
    size = _native().sssp_relax(_index(n), _index(edges), offsets, columns, weights, d, p,
                                _index(len(frontier)), active, following)
    _checked(size)
    for v in range(n):
        distance[v] = d[v]
        parent[v] = None if p[v] == -1 else p[v]
    return RelaxFrontierResult(distance, parent, following[:size])


def _csr_shape(graph: CSRGraph) -> tuple[int, int]:
    """Read the vertex and edge counts from the packed CSR row offsets."""
    if not graph or graph[0] != 0:
        raise ValueError("CSR row offsets must start at zero")
    previous = 0
    for vertices, offset in enumerate(graph):
        if type(offset) is not int or offset < previous:
            break
        if vertices + 1 + 2 * offset == len(graph):
            return vertices, offset
        previous = offset
    raise ValueError("CSR row offsets, column indices and weights disagree")


def _frontier_reserve(graph_slots: int, vertices: int, active: int) -> int:
    """A0 用各轮已知形状调用 A1 的存储预算。"""
    return _checked(_native().sssp_reserve(graph_slots, vertices, active))
