"""Read C# interfaces and test entries with the SDK's Roslyn reader."""

from functools import cache
import json
from pathlib import Path

from ...common.paths import ROOT
from ...environment.dotnet import run_dotnet
from ..model import DIRECTIONS, SourceInterface


@cache
def csharp_reader() -> Path:
    """Build the SDK's Roslyn reader once, outside the inspected project."""
    build = run_dotnet(
        "build", Path(__file__).with_name("CSharpInventory.csproj"), "--nologo", "-v:q",
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if build.returncode:
        raise ValueError(f"C# 接口检查器构建失败：{build.stderr or build.stdout}")
    return ROOT / "tmp/dotnet/bin/CSharpInventory/debug/CSharpInventory.dll"


@cache
def csharp_methods(source: str) -> list[dict]:
    reader = csharp_reader()
    result = run_dotnet(reader, input=source, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise ValueError(f"C# 源码解析失败：{result.stderr.strip()}")
    return json.loads(result.stdout)


def csharp_method(source: str, function: str) -> dict:
    matches = [m for m in csharp_methods(source) if ("." + m["name"]).endswith("." + function)]
    if len(matches) != 1:
        raise ValueError(f"函数 {function} 应有一个可定位的源码定义，找到 {len(matches)} 个")
    return matches[0]


def check_test(path: Path, source: str, function: str, tested_type: str = "") -> str:
    """Check the declared test entry without loading the test project or running it."""
    method = csharp_method(source, function)
    if "." not in function:
        raise ValueError("C# 测试入口须登记类名和方法名")
    expected = tested_type or path.stem.removesuffix("Tests")
    if not expected or path.stem != expected + "Tests":
        raise ValueError(f"C# 测试文件应为 {tested_type or '<类型名>'}Tests.cs")

    def has(namespace: str, *names: str, field: str = "attributes") -> bool:
        return any(name in method[field] or f"{namespace}.{name}" in method[field] for name in names)

    nunit = "NUnit.Framework"
    mstest = "Microsoft.VisualStudio.TestTools.UnitTesting"
    if (has(nunit, "SetUp", "TearDown", "OneTimeSetUp", "OneTimeTearDown", "TestFixtureSetUp", "TestFixtureTearDown")
            or has(mstest, "TestInitialize", "TestCleanup", "ClassInitialize", "ClassCleanup",
                   "AssemblyInitialize", "AssemblyCleanup")):
        raise ValueError(f"{function} 是初始化或清理方法，不能登记为测试入口")
    mstest_entry = has(mstest, "TestMethod", "DataTestMethod")
    if mstest_entry:
        if not has(mstest, "TestClass", field="typeAttributes"):
            raise ValueError(f"{function} 所在的 MSTest 类缺少 [TestClass]")
        if method["isStatic"]:
            raise ValueError(f"{function} 不是 MSTest 实例方法")
    elif not (has("Xunit", "Fact", "Theory") or has(nunit, "Test", "TestCase", "TestCaseSource", "Theory")):
        raise ValueError(f"{function} 缺少可识别的 C# 测试特性")
    if not (method["isPublic"] or method["isInternal"] and mstest_entry):
        raise ValueError(f"{function} 的访问级别不适用于测试入口")
    if has("Xunit", "Fact") and method["parameters"]:
        raise ValueError(f"{function} 的 [Fact] 测试不能有形参")
    return method["name"]


def interface(source: str, function: str) -> SourceInterface:
    method = csharp_method(source, function)
    ports = {
        "输入": {(p["name"],) for p in method["parameters"] if p["input"]},
        "输出": {(p["name"],) for p in method["parameters"] if p["output"]},
    }
    ports["输出"].update(tuple(name.split(".")) for name in method["outputs"])
    return SourceInterface(method["line"], ports, {d: [] for d in DIRECTIONS}, {}, method["column"])


def signature(source: str, function: str) -> list[tuple[str, str, str | None]]:
    return [(p["modifier"] or "仅位置", p["name"], p["value"])
            for p in csharp_method(source, function)["parameters"] if p["input"]]
