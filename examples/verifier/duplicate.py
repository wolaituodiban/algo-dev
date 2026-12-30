"""A2 的 .NET 同进程入口。调度与上层显存采样共用一个 CUDA 客户端。"""

from array import array
import ctypes as c
from functools import cache
from pathlib import Path
import shutil
import sys
from threading import local


_ROOT = Path(__file__).resolve().parents[2]
_ASSEMBLY = _ROOT / "tmp/dotnet/bin/Duplicate/release/Duplicate.dll"
_SAMPLE = local()


class CudaAllocationError(RuntimeError):
    stage = "cudaMalloc"
    code = 2


@cache
def _exports():
    """Load the prebuilt .NET assembly via hostfxr and its UnmanagedCallersOnly exports."""
    if not _ASSEMBLY.is_file():
        raise FileNotFoundError(f"Build {_ASSEMBLY} before running the verifier")
    windows = sys.platform == "win32"
    directory = _ROOT / ".dotnet"
    if not directory.is_dir():
        directory = Path(shutil.which("dotnet") or "dotnet").resolve().parent
    name = {"win32": "hostfxr.dll", "darwin": "libhostfxr.dylib"}.get(sys.platform, "libhostfxr.so")
    hosts = (directory / "host/fxr").glob(f"10.*/{name}")
    host = c.CDLL(str(max(hosts, key=lambda file: tuple(map(int, file.parent.name.split("."))))))
    string = c.c_wchar_p if windows else c.c_char_p
    ptr = c.c_void_p
    encode = str if windows else lambda s: str(s).encode()

    def check(status):
        if status < 0:
            raise RuntimeError(f"Failed to host A2: 0x{status & 0xffffffff:08x}")

    init = host.hostfxr_initialize_for_runtime_config
    init.argtypes = [string, ptr, c.POINTER(ptr)]
    context = ptr()
    check(init(encode(_ASSEMBLY.with_suffix(".runtimeconfig.json")), None, c.byref(context)))
    load = ptr()
    try:
        # hdt_load_assembly_and_get_function_pointer in hostfxr.h
        check(host.hostfxr_get_runtime_delegate(context, 5, c.byref(load)))
    finally:
        host.hostfxr_close(context)
    attach = c.CFUNCTYPE(c.c_int, string, string, string, ptr, ptr, c.POINTER(ptr))(load.value)

    def export(method, result, *parameters):
        address = ptr()
        owner = encode("Examples.Verifier.Duplicate, Duplicate")
        check(attach(encode(_ASSEMBLY), owner, encode(method), ptr(-1), None, c.byref(address)))
        return c.CFUNCTYPE(result, *parameters)(address.value)

    return (export("Invoke", c.c_int, ptr, c.c_int, c.c_int, ptr),
            export("Reserve", c.c_uint64, c.c_int, c.c_int))


def has_duplicate(path: array, vertex_count: int) -> bool:
    """用传入的稠密编号调用 C# 查重，区分设备分配失败和其他执行异常。"""
    if path.typecode != "i" or path.itemsize != 4 or max(len(path), vertex_count) >= 2**31:
        raise ValueError("A2 requires int32 vertex codes and dimensions")
    sample = (c.c_uint64 * 2)()
    result = _exports()[0](path.buffer_info()[0], len(path), vertex_count, sample)
    if result == -2:
        raise CudaAllocationError("cudaMalloc")
    if result < 0:
        raise RuntimeError("A2 failed")
    _SAMPLE.peak = tuple(sample)
    return bool(result)


def peak_sample() -> tuple[int, int]:
    return _SAMPLE.peak


def duplicate_budget(length: int, vertex_count: int) -> int:
    """按 A2 的形状调用同一预算公式，不执行查重。"""
    if not 0 < length < 2**31 or not 0 < vertex_count < 2**31:
        raise ValueError("A2 requires positive int32 dimensions")
    return _exports()[1](length, vertex_count)
