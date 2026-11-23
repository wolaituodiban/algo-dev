"""Check a Markdown implementation map against chapter 5 and its source files."""

import argparse
import ast
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys
import tokenize

if __package__:
    from .check_proposal import FENCE, IDENTIFIER, Section, chapters, relative_path, split_sections, table_cells
else:
    from check_proposal import FENCE, IDENTIFIER, Section, chapters, relative_path, split_sections, table_cells


DIRECTIONS = ("输入", "输出")
ALGORITHM_NUMBER = r"\d+(?:\.\d+)*"
MAP_HEADER = ["方向", "方案变量", "代码变量"]
VARIABLE_HEADERS = (["变量", "符号", "语义"], ["变量", "符号", "语义说明"])
NO_VARIABLES = {"无", "（无）", "—", "-"}
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE_NODES = (*FUNCTION_NODES, ast.ClassDef, ast.Lambda)
SELECTOR = re.compile(rf"{IDENTIFIER.pattern}(?:\.{IDENTIFIER.pattern}|\[(?:0|[1-9]\d*)\])*")
SOURCE_COMMENT_OR_STRING = re.compile(
    r'''//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*' '''.rstrip()
)

Position = tuple[str | int, ...]


def unquote(value: str) -> str:
    if value.startswith("`") and value.endswith("`") and value.count("`") == 2:
        return value[1:-1].strip()
    return value


def table_rows(lines: list[str], headers: tuple[list[str], ...], context: str) -> Iterator[list[str]]:
    if not lines or table_cells(lines[0]) not in headers:
        raise ValueError(f"{context} 表头应为 {' | '.join(headers[0])}")
    separator = table_cells(lines[1]) if len(lines) > 1 else None
    if not separator or len(separator) != 3 or any(not re.fullmatch(r":?-{3,}:?", col) for col in separator):
        raise ValueError(f"{context} 缺少有效的三列表格分隔行")
    for line in lines[2:]:
        cells = table_cells(line)
        if cells is None:
            return
        if len(cells) != 3:
            raise ValueError(f"{context} 表格行应有三列：{line.strip()}")
        yield [unquote(cell) for cell in cells]


def outside_fences(lines: list[str]) -> list[str]:
    result = []
    fence = None
    for line in lines:
        match = FENCE.match(line)
        if match:
            marker = match.group(1)[0]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
        result.append(line if fence is None and not match else "")
    return result


def descendants(section: Section) -> Iterator[Section]:
    for child in section.children:
        yield child
        yield from descendants(child)


def section_bodies(lines: list[str], sections: list[Section], end: int) -> Iterator[tuple[Section, list[str]]]:
    ends = [section.line for section in sections[1:]] + [end]
    for section, next_line in zip(sections, ends):
        yield section, lines[section.line:next_line - 1]


def proposal_variables(lines: list[str], algorithm: str, direction: str) -> list[str]:
    title = f"**{direction}变量表**"
    indices = [i for i, line in enumerate(lines) if line.strip() == title]
    context = f"方案 {algorithm} {direction}变量表"
    if len(indices) != 1:
        raise ValueError(f"{context} 应出现一次，找到 {len(indices)} 次")
    start = indices[0] + 1
    while start < len(lines) and not lines[start].strip():
        start += 1
    content = lines[start:]
    if content and content[0].strip() in NO_VARIABLES:
        return []
    rows = list(table_rows(content, VARIABLE_HEADERS, context))
    if len(rows) == 1 and rows[0][0] in NO_VARIABLES:
        return []
    names = []
    for name, _, _ in rows:
        if not name or name in NO_VARIABLES:
            raise ValueError(f"{context} 有无效的变量名 {name!r}")
        if name in names:
            raise ValueError(f"{context} 重复变量 {name}")
        names.append(name)
    return names


def read_proposal(path: Path) -> dict[str, list[tuple[str, str]]]:
    text = path.read_text(encoding="utf-8-sig")
    sections = chapters(split_sections(text))
    indices = [i for i, section in enumerate(sections) if re.match(r"5\.(?!\d)|5[ \t。．:：]", section.title)]
    if len(indices) != 1:
        raise ValueError(f"方案 {path} 应有一个第五章，找到 {len(indices)} 个")
    index = indices[0]
    lines = text.splitlines()
    end = sections[index + 1].line if index + 1 < len(sections) else len(lines) + 1
    subsections = list(descendants(sections[index]))
    algorithms = {}
    for section, body in section_bodies(lines, subsections, end):
        number = re.match(rf"5\.({ALGORITHM_NUMBER})(?=\s|$)", section.title)
        if number is None:
            raise ValueError(f"方案第五章第 {section.line} 行的子过程小节缺少 5.x 编号：{section.title}")
        algorithm = "A" + number.group(1)
        if algorithm in algorithms:
            raise ValueError(f"方案第五章重复定义 {algorithm}（第 {section.line} 行）")
        declarations = re.findall(rf"(?m)^\s*Algorithm\s+(A{ALGORITHM_NUMBER})\s*[:：]", "\n".join(body))
        if declarations and declarations != [algorithm]:
            raise ValueError(f"方案 {algorithm} 小节的算法框编号不一致：{', '.join(declarations)}")
        visible = outside_fences(body)
        algorithms[algorithm] = [
            (direction, name)
            for direction in DIRECTIONS
            for name in proposal_variables(visible, algorithm, direction)
        ]
    if "A0" not in algorithms:
        raise ValueError(f"方案 {path} 第五章缺少 A0 主流程")
    return algorithms


def resolve_path(directory: Path, value: str, context: str) -> Path:
    if not relative_path(value):
        raise ValueError(f"{context} 应使用相对路径：{value!r}")
    return (directory / value).resolve()


@dataclass
class Binding:
    source: Path
    function: str
    variables: dict[tuple[str, str], str]


def read_map(path: Path) -> tuple[Path, dict[str, Binding]]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    sections = chapters(split_sections(text))
    preamble = outside_fences(lines[:sections[0].line - 1] if sections else lines)
    proposals = [match.group(1).strip() for line in preamble if (match := re.match(r"^\s*方案[:：](.*)", line))]
    if len(proposals) != 1:
        raise ValueError("映射文首应有一行 方案：相对路径")
    proposal = resolve_path(path.parent, unquote(proposals[0]), "方案")
    bindings = {}
    for section, section_lines in section_bodies(lines, sections, len(lines) + 1):
        heading = re.match(rf"(A{ALGORITHM_NUMBER})(?=\s|$)", section.title)
        if heading is None:
            raise ValueError(f"映射第 {section.line} 行应为子过程标题：## A0 名称")
        algorithm = heading.group(1)
        if algorithm in bindings:
            raise ValueError(f"映射重复定义 {algorithm} 小节（第 {section.line} 行）")
        body = [line.strip() for line in section_lines if line.strip()]
        target = re.match(r"^函数[:：](.*)", body[0]) if body else None
        if target is None:
            raise ValueError(f"{algorithm} 缺少 函数：相对源码路径::限定函数名")
        value = unquote(target.group(1).strip())
        source_name, delimiter, function = value.partition("::")
        function = unquote(function.strip())
        parts = re.split(r"\.|::", function)
        if not delimiter or not all(part.isidentifier() for part in parts):
            raise ValueError(f"{algorithm} 的函数位置无效：{value!r}")
        source = resolve_path(path.parent, unquote(source_name.strip()), f"{algorithm} 源码")
        if any(table_cells(line) is None for line in body[1:]):
            raise ValueError(f"{algorithm} 函数行后应只有一张方向、方案变量、代码变量表")
        variables = {}
        for direction, name, code in table_rows(body[1:], (MAP_HEADER,), algorithm):
            context = f"{algorithm} {direction} {name}"
            if direction not in DIRECTIONS:
                raise ValueError(f"{context} 的方向应为输入或输出")
            if not name or not code:
                raise ValueError(f"{context} 的方案变量和代码变量均须填写：{code!r}")
            if (direction, name) in variables:
                raise ValueError(f"{context} 重复映射")
            variables[direction, name] = code
        bindings[algorithm] = Binding(source, function, variables)
    return proposal, bindings


def local_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Walk within one lexical scope and yield, but do not enter, nested scopes."""
    for child in ast.iter_child_nodes(node):
        yield child
        if not isinstance(child, SCOPE_NODES):
            yield from local_nodes(child)


def python_function(tree: ast.Module, function: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    nodes = [tree]
    for name in function.split("."):
        nodes = [node for scope in nodes for node in local_nodes(scope)
                 if isinstance(node, (ast.ClassDef, *FUNCTION_NODES)) and node.name == name]
    definitions = [node for node in nodes if isinstance(node, FUNCTION_NODES)]
    if len(definitions) != 1:
        raise ValueError(f"函数 {function} 应有一个 Python 定义，找到 {len(definitions)} 个")
    return definitions[0]


def expression_path(node: ast.AST) -> Position:
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        base = expression_path(node.value)
        return (*base, node.attr) if base else ()
    if isinstance(node, (ast.Subscript, ast.Starred)):
        return expression_path(node.value)
    return ()


def overlaps(left: Position, right: Position) -> bool:
    length = min(len(left), len(right))
    return left[:length] == right[:length]


@dataclass
class PythonPositions:
    parameters: set[str]
    returns: set[Position] = field(default_factory=set)
    dynamic_returns: set[Position] = field(default_factory=set)
    names: dict[str, set[Position]] = field(default_factory=lambda: defaultdict(set))
    writes: set[Position] = field(default_factory=set)

    def add_return(self, value: ast.expr, position: Position = ("return",)) -> None:
        self.returns.add(position)
        if isinstance(value, (ast.Tuple, ast.List)):
            for index, element in enumerate(value.elts):
                if isinstance(element, ast.Starred):
                    self.dynamic_returns.add(position)
                    break
                self.add_return(element, (*position, index))
        elif isinstance(value, ast.Dict):
            for key, element in zip(value.keys, value.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, (str, int)):
                    self.add_field(key.value, element, position)
                else:
                    self.dynamic_returns.add(position)
        elif isinstance(value, ast.Call):
            for keyword in value.keywords:
                if keyword.arg is not None:
                    self.add_field(keyword.arg, keyword.value, position)
            if not isinstance(value.func, ast.Name) or value.func.id != "dict" or value.args:
                self.dynamic_returns.add(position)
            if any(keyword.arg is None for keyword in value.keywords):
                self.dynamic_returns.add(position)
        elif not isinstance(value, ast.Constant):
            if isinstance(value, ast.Name):
                self.names[value.id].add(position)
            self.dynamic_returns.add(position)

    def add_field(self, name: str | int, value: ast.expr, parent: Position) -> None:
        position = (*parent, name)
        if parent == ("return",) and isinstance(name, str):
            self.names[name].add(position)
        self.add_return(value, position)

    def known_or_dynamic_return(self, position: Position) -> bool:
        return position in self.returns or any(position[:len(path)] == path for path in self.dynamic_returns)

    def positions(self, direction: str, parts: Position) -> set[Position]:
        if direction == "输入":
            return {parts} if parts[0] in self.parameters else set()
        if parts[0] == "return":
            return {parts} if self.known_or_dynamic_return(parts) else set()
        aliases = {(*alias, *parts[1:]) for alias in self.names.get(parts[0], ())}
        if aliases:
            return {alias for alias in aliases if self.known_or_dynamic_return(alias)}
        return {parts} if any(overlaps(parts, write) for write in self.writes) else set()


def python_positions(definition: ast.FunctionDef | ast.AsyncFunctionDef) -> PythonPositions:
    args = definition.args
    parameters = {arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg)
                  if arg is not None}
    positions = PythonPositions(parameters)
    nodes = list(local_nodes(ast.Module(body=definition.body)))
    stores = Counter(node.id for node in nodes if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load))
    assignments = {node.targets[0].id: node.value for node in definition.body
                   if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                   and stores[node.targets[0].id] == 1}
    for node in nodes:
        if isinstance(node, ast.Return) and node.value is not None:
            value = node.value
            if isinstance(value, ast.Name) and value.id in assignments:
                value = assignments[value.id]
            if not (isinstance(value, ast.Constant) and value.value is None):
                if isinstance(node.value, ast.Name):
                    positions.names[node.value.id].add(("return",))
                positions.add_return(value)
        writes = []
        if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, ast.Store):
            writes = [node]
        elif isinstance(node, ast.AugAssign):
            writes = [node.target]
        elif isinstance(node, ast.Call):
            writes = [*node.args, *(keyword.value for keyword in node.keywords)]
            if isinstance(node.func, ast.Attribute):
                writes.append(node.func.value)
        positions.writes.update(path for item in writes if (path := expression_path(item)) and path[0] in parameters)
    return positions


@dataclass
class NativePositions:
    offset: int
    signature_names: set[str]
    body_names: set[str]
    has_return: bool

    def positions(self, direction: str, parts: Position) -> set[Position]:
        if direction == "输入":
            return {parts} if parts[0] in self.signature_names else set()
        if parts[0] == "return":
            return {parts} if self.has_return else set()
        return {parts} if parts[0] in self.body_names else set()


def native_positions(source: str, function: str) -> NativePositions:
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
    has_return = re.search(r"\breturn\b\s*(?=[^;\s}])", body) is not None
    if re.search(r"\bfn\s*$", prefix) and suffix.startswith("->"):
        # A Rust function can return its tail expression without a return keyword.
        has_return |= bool(body.strip()) and not body.rstrip().endswith(";")
    if prefix.startswith("func") and suffix:
        has_return |= re.search(r"\breturn\b", body) is not None
    return NativePositions(
        match.start(), set(IDENTIFIER.findall(match.group("parameters"))), set(IDENTIFIER.findall(body)), has_return,
    )


def check_map(path: Path) -> tuple[list[str], Counter[str]]:
    proposal, bindings = read_map(path)
    expected = read_proposal(proposal)
    errors = [f"缺少 {algorithm} 小节" for algorithm in expected if algorithm not in bindings]
    owners = {}
    sources = {}
    counts = Counter(子过程=len(expected))
    for algorithm, binding in bindings.items():
        if algorithm not in expected:
            errors.append(f"{algorithm} 不在方案第五章中")
            continue
        variables = expected[algorithm]
        counts.update(direction for direction, _ in variables)
        errors.extend(f"{algorithm} 缺少{direction}映射：{name}"
                      for direction, name in variables if (direction, name) not in binding.variables)
        errors.extend(f"{algorithm} 多余的{direction}映射：{name}"
                      for direction, name in binding.variables if (direction, name) not in variables)

        function = binding.function.replace("::", ".")
        try:
            if binding.source not in sources:
                if binding.source.suffix.lower() in {".py", ".pyw"}:
                    with tokenize.open(str(binding.source)) as source:
                        sources[binding.source] = ast.parse(source.read(), filename=str(binding.source))
                else:
                    sources[binding.source] = binding.source.read_text(encoding="utf-8-sig")
            source = sources[binding.source]
            if isinstance(source, ast.Module):
                definition = python_function(source, function)
                offset = definition.lineno
                positions = python_positions(definition)
            else:
                positions = native_positions(source, function)
                offset = positions.offset
        except (OSError, SyntaxError, ValueError) as error:
            errors.append(f"{algorithm} {binding.source}::{function}：{error}")
            continue

        target = (binding.source, offset)
        if target in owners:
            errors.append(f"{algorithm} 与 {owners[target]} 映射到同一函数 {binding.source}::{function}")
        owners.setdefault(target, algorithm)
        used = defaultdict(list)
        for (direction, name), code in binding.variables.items():
            context = f"{algorithm} {direction} {name} → {code}"
            if SELECTOR.fullmatch(code) is None:
                errors.append(f"{context}：代码变量格式无效")
                continue
            parts = tuple(int(part) if part.isdecimal() else part for part in re.findall(r"\w+", code))
            if direction == "输入" and parts[0] == "return":
                errors.append(f"{context}：输入应对应函数形参")
                continue
            locations = positions.positions(direction, parts)
            if not locations:
                errors.append(f"{context}：在 {function} 中找不到对应位置")
                continue
            for other_name, other_code, other_locations in used[direction]:
                if any(overlaps(left, right) for left in locations for right in other_locations):
                    errors.append(f"{context}：与 {other_name} → {other_code} 占用同一或相互包含的位置")
            used[direction].append((name, code, locations))
    return errors, counts


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping", type=Path, help="方案实现映射 Markdown 文件")
    args = parser.parse_args()
    try:
        errors, counts = check_map(args.mapping)
    except (OSError, ValueError) as error:
        errors = [str(error)]
    if errors:
        for error in errors:
            print(f"{args.mapping}：{error}")
        return 1
    print(f"{args.mapping}：通过，{counts['子过程']} 个子过程，"
          f"{counts['输入']} 个输入，{counts['输出']} 个输出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
