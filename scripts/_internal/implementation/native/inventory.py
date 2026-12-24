"""Read the existing scalar C and CUDA signatures and locate other native definitions."""

from pathlib import Path
import re

from ...common.markdown import IDENTIFIER
from ..model import DIRECTIONS, SourceInterface


SOURCE_COMMENT_OR_STRING = re.compile(
    r'''//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*' '''.rstrip()
)


def definition(source: str, function: str) -> tuple[int, str, str, str, str]:
    source = SOURCE_COMMENT_OR_STRING.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), source)
    name = re.escape(function.replace(".", "::"))
    pattern = re.compile(
        rf"(?m)^[ \t]*(?P<prefix>(?:func[ \t]+\([^()\n]+\)[ \t]+)?[^()\n{{}};]*?)\b{name}"
        r"[ \t]*\((?P<parameters>(?:[^()]|\([^()]*\))*)\)[ \t]*"
        r"(?P<suffix>[\w\s:<>*&,(\)\[\]-]*?)\{"
    )
    definitions = []
    for match in pattern.finditer(source):
        prefix = match.group("prefix").strip()
        if not re.search(r"(?:\b(?:if|else|for|while|switch|return|throw|new)\b|[.#=])", prefix):
            definitions.append(match)
    if len(definitions) != 1:
        raise ValueError(f"函数 {function} 应有一个可定位的源码定义，找到 {len(definitions)} 个")
    match = definitions[0]
    depth = 1
    start = match.end()
    for brace in re.finditer(r"[{}]", source[start:]):
        depth += 1 if brace.group() == "{" else -1
        if depth == 0:
            break
    else:
        raise ValueError(f"函数 {function} 的定义缺少闭合的函数体")
    body = source[start:start + brace.start()]
    suffix = match.group("suffix").strip()
    prefix = match.group("prefix").strip()
    return source.count("\n", 0, match.start()) + 1, prefix, match.group("parameters"), suffix, body


NATIVE_EXTENSIONS = {".c", ".h", ".cu", ".cuh"}
NATIVE_SCALAR = (
    r"(?:signed\s+|unsigned\s+)?(?:int|(?:short|long(?:\s+long)?)(?:\s+int)?)"
    r"|(?:signed\s+|unsigned\s+)?char|(?:un)?signed|(?:long\s+)?double|float|bool|_Bool"
    r"|(?:u?int(?:8|16|32|64)|size|ptrdiff)_t"
)


def interface(source_path: Path, source: str, function: str) -> SourceInterface:
    line, prefix, parameters, suffix, body = definition(source, function)
    ports = {direction: set() for direction in DIRECTIONS}
    unresolved = {direction: [] for direction in DIRECTIONS}
    aliases = {}
    if source_path.suffix.lower() not in NATIVE_EXTENSIONS or suffix:
        for direction in DIRECTIONS:
            unresolved[direction].append("该源码签名超出静态清点范围")
        return SourceInterface(line, ports, unresolved, aliases)
    parameters = parameters.strip()
    if parameters and parameters != "void":
        for parameter in parameters.split(","):
            match = re.fullmatch(rf"\s*(?:const\s+)?(?:{NATIVE_SCALAR})\s+({IDENTIFIER.pattern})\s*", parameter)
            if match:
                ports["输入"].add((match.group(1),))
            else:
                unresolved["输入"].append(f"无法枚举形参 {parameter.strip()!r}")
    return_type = re.sub(r"\b(?:static|inline|constexpr|const|__global__|__host__|__device__)\b\s*", "", prefix)
    values = [value.strip() for value in re.findall(r"\breturn\b\s*([^;]*);", body)]
    if re.fullmatch(NATIVE_SCALAR, return_type) and values and all(values):
        ports["输出"].add(("return",))
        if len(set(values)) == 1 and IDENTIFIER.fullmatch(values[0]):
            aliases[values[0]] = {("return",)}
    elif return_type != "void" or any(values):
        unresolved["输出"].append(f"无法确认返回类型或返回表达式（声明类型 {return_type or '未知'}）")
    return SourceInterface(line, ports, unresolved, aliases)


def signature(source: str, function: str) -> list[tuple[str, str, str | None]]:
    _, _, arguments, _, _ = definition(source, function)
    if arguments.strip() in {"", "void"}:
        return []
    # Native scalar inputs in the supported inventory are mandatory and positional.
    return [("仅位置", arg.split()[-1], None) for arg in arguments.split(",")]
