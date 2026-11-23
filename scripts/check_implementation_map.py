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
    from .check_proposal import (
        FENCE, GPU_VARIABLE_HEADER, IDENTIFIER, Section, chapters, relative_path, split_sections, table_cells,
    )
    from .implementation_inventory import python_inventory
else:
    from check_proposal import (
        FENCE, GPU_VARIABLE_HEADER, IDENTIFIER, Section, chapters, relative_path, split_sections, table_cells,
    )
    from implementation_inventory import python_inventory


DIRECTIONS = ("输入", "输出")
ALGORITHM_NUMBER = r"\d+(?:\.\d+)*"
MAP_HEADER = ["方向", "方案变量", "代码变量"]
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


def is_separator(cells: list[str] | None, width: int = 3) -> bool:
    return cells is not None and len(cells) == width and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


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


def proposal_variables(lines: list[str], algorithm: str, direction: str, problems: list[str]) -> list[str]:
    title = f"**{direction}变量表**"
    indices = [i for i, line in enumerate(lines) if line.strip() == title]
    context = f"方案 {algorithm} {direction}变量表"
    if len(indices) != 1:
        problems.append(f"{context} 应出现一次，找到 {len(indices)} 次")
    if not indices:
        return []
    start = indices[0] + 1
    while start < len(lines) and not lines[start].strip():
        start += 1
    content = lines[start:]
    if content and content[0].strip() in NO_VARIABLES:
        return []
    header = table_cells(content[0]) if content else None
    if header != GPU_VARIABLE_HEADER:
        problems.append(f"{context} 表头应为 {' | '.join(GPU_VARIABLE_HEADER)}")
        return []
    separator = table_cells(content[1]) if len(content) > 1 else None
    width = len(header)
    data_start = 2 if is_separator(separator, width) else 1
    if data_start != 2:
        problems.append(f"{context} 缺少有效的 {width} 列表格分隔行")
    rows = []
    for line in content[data_start:]:
        cells = table_cells(line)
        if not cells:
            break
        rows.append(cells)
    if len(rows) == 1 and len(rows[0]) == width and unquote(rows[0][0]) in NO_VARIABLES:
        return []
    names = []
    for cells in rows:
        name = unquote(cells[0])
        if len(cells) != width:
            problems.append(f"{context} 变量 {name!r} 所在行应有 {width} 列")
        if not name or name in NO_VARIABLES:
            problems.append(f"{context} 有无效的变量名 {name!r}")
            continue
        if name in names:
            problems.append(f"{context} 重复变量 {name}")
        else:
            names.append(name)
    return names


def read_proposal(path: Path) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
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
    problems: list[str] = []
    for section, body in section_bodies(lines, subsections, end):
        number = re.match(rf"5\.({ALGORITHM_NUMBER})(?=\s|$)", section.title)
        if number is None:
            problems.append(f"方案第五章第 {section.line} 行的子过程小节缺少 5.x 编号：{section.title}")
            continue
        algorithm = "A" + number.group(1)
        if algorithm in algorithms:
            problems.append(f"方案第五章重复定义 {algorithm}（第 {section.line} 行）")
            continue
        declarations = re.findall(rf"(?m)^\s*Algorithm\s+(A{ALGORITHM_NUMBER})\s*[:：]", "\n".join(body))
        if declarations and declarations != [algorithm]:
            problems.append(f"方案 {algorithm} 小节的算法框编号不一致：{', '.join(declarations)}")
        visible = outside_fences(body)
        algorithms[algorithm] = [
            (direction, name)
            for direction in DIRECTIONS
            for name in proposal_variables(visible, algorithm, direction, problems)
        ]
    if "A0" not in algorithms:
        problems.append(f"方案 {path} 第五章缺少 A0 主流程")
    return algorithms, problems


def resolve_path(directory: Path, value: str, context: str) -> Path:
    if not relative_path(value):
        raise ValueError(f"{context} 应使用相对路径：{value!r}")
    return (directory / value).resolve()


@dataclass
class VariableBinding:
    direction: str
    name: str
    code: str
    problems: list[str] = field(default_factory=list)
    locations: set[Position] = field(default_factory=set)


@dataclass
class Binding:
    algorithm: str
    source: Path | None = None
    function: str = ""
    target: str = ""
    variables: list[VariableBinding] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def read_target(binding: Binding, directory: Path, value: str) -> None:
    binding.target = unquote(value.strip())
    source_name, delimiter, function = binding.target.partition("::")
    function = unquote(function.strip())
    if not delimiter or not all(part.isidentifier() for part in re.split(r"\.|::", function)):
        raise ValueError(f"{binding.algorithm} 的函数位置无效：{binding.target!r}")
    binding.source = resolve_path(directory, unquote(source_name.strip()), f"{binding.algorithm} 源码")
    binding.function = function.replace("::", ".")


def unexpected_content(path: Path, number: int, line: str) -> str:
    return f"{path} 第 {number} 行：检验不通过，存在映射格式之外的内容：{line.strip()}"


def read_binding(binding: Binding, path: Path, lines: list[str], first_line: int) -> None:
    """Read the function path and table, continuing after local format errors."""
    algorithm = binding.algorithm
    header_found = False
    separator_found = False
    last_table_line = None
    target_found = False
    seen = set()
    for line_number, line in enumerate(lines, start=first_line):
        if not line.strip():
            continue
        target = re.match(r"^\s*函数[:：](.*)$", line)
        if target:
            if target_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 重复登记函数位置")
            else:
                try:
                    read_target(binding, path.parent, target.group(1))
                except (OSError, RuntimeError, ValueError) as error:
                    binding.problems.append(f"{path} 第 {line_number} 行：{error}")
            target_found = True
            continue
        cells = table_cells(line)
        if cells is None:
            binding.problems.append(unexpected_content(path, line_number, line))
            continue
        if last_table_line is not None and line_number != last_table_line + 1:
            binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 映射表不连续")
        last_table_line = line_number
        if cells == MAP_HEADER:
            if not target_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 映射表应在函数位置之后")
            if header_found:
                binding.problems.append(f"{algorithm} 第 {line_number} 行重复方向、方案变量、代码变量表头")
            header_found = True
        elif is_separator(cells):
            if not header_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 分隔行前缺少表头")
            elif separator_found:
                binding.problems.append(f"{algorithm} 第 {line_number} 行重复表格分隔行")
            separator_found = header_found
        else:
            direction, name, code = (unquote(cell) for cell in [*cells, "", ""][:3])
            row = VariableBinding(direction, name, code)
            binding.variables.append(row)
            context = f"{algorithm} {direction} {name}"
            if len(cells) != 3:
                row.problems.append(f"第 {line_number} 行应有三列：{line.strip()}")
            if not separator_found:
                row.problems.append(f"第 {line_number} 行出现在有效表头与分隔行之前")
            if direction not in DIRECTIONS:
                row.problems.append("方向应为输入或输出")
            if not name or not code:
                row.problems.append(f"{context} 的方案变量和代码变量均须填写")
            if (direction, name) in seen:
                row.problems.append(f"{context} 重复映射")
            seen.add((direction, name))
    if not target_found:
        binding.problems.append(f"{algorithm} 缺少 函数：相对源码路径::限定函数名")
    if not header_found:
        binding.problems.append(f"{binding.algorithm} 缺少表头：{' | '.join(MAP_HEADER)}")
    elif not separator_found:
        binding.problems.append(f"{binding.algorithm} 缺少有效的三列表格分隔行")


def read_map(path: Path) -> tuple[Path | None, list[Binding], list[str]]:
    raw = path.read_text(encoding="utf-8-sig").splitlines()
    lines = outside_fences(raw)
    problems = []
    for i, line in enumerate(raw):
        if line.strip() and (not lines[i] or line.expandtabs(4).startswith("    ")):
            problems.append(unexpected_content(path, i + 1, line))
            lines[i] = ""

    sections = [
        section for section in chapters(split_sections("\n".join(lines)))
        if re.match(rf"A{ALGORITHM_NUMBER}(?=\s|$)", section.title)
    ]
    preamble = lines[:sections[0].line - 1] if sections else lines
    proposal = None
    path_found = False
    title_found = False
    for number, line in enumerate(preamble, start=1):
        if not line.strip():
            continue
        if not title_found and not path_found and re.fullmatch(r"#\s+\S.*", line):
            title_found = True
            continue
        match = re.match(r"^\s*方案[:：](.*)$", line)
        if not match:
            problems.append(unexpected_content(path, number, line))
        elif path_found:
            problems.append(f"{path} 第 {number} 行：检验不通过，重复登记方案路径")
        else:
            path_found = True
            try:
                proposal = resolve_path(path.parent, unquote(match.group(1).strip()), "方案")
            except (OSError, RuntimeError, ValueError) as error:
                problems.append(f"{path} 第 {number} 行：{error}")
    if not path_found:
        problems.append(f"{path}：映射文首应有一行 方案：相对路径")

    bindings = []
    seen = set()
    for section, section_lines in section_bodies(lines, sections, len(lines) + 1):
        algorithm = section.title.split()[0]
        binding = Binding(algorithm)
        bindings.append(binding)
        if algorithm in seen:
            binding.problems.append(f"映射重复定义 {algorithm} 小节（第 {section.line} 行）")
        seen.add(algorithm)
        read_binding(binding, path, section_lines, section.line + 1)
    return proposal, bindings, problems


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


def overlaps(left: Position, right: Position) -> bool:
    length = min(len(left), len(right))
    return left[:length] == right[:length]


def python_return_aliases(definition: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, set[Position]]:
    nodes = list(local_nodes(ast.Module(body=definition.body)))
    writes = Counter(node.id for node in nodes if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load))
    assignments = {}
    for statement in definition.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and writes[target.id] == 1:
                assignments[target.id] = statement.value

    names = defaultdict(set)

    def add_field(field_name: str | int, value: ast.expr, parent: Position, active: set[str]) -> None:
        position = (*parent, field_name)
        if parent == ("return",) and isinstance(field_name, str):
            names[field_name].add(position)
        visit(value, position, active)

    def visit(value: ast.expr, position: Position, active: set[str]) -> None:
        if isinstance(value, ast.Name):
            names[value.id].add(position)
            if value.id in assignments and value.id not in active:
                replacement = assignments[value.id]
                if isinstance(replacement, (ast.Call, ast.Dict, ast.IfExp, ast.List, ast.Name, ast.Tuple)):
                    visit(replacement, position, active | {value.id})
        elif isinstance(value, ast.IfExp):
            visit(value.body, position, active)
            visit(value.orelse, position, active)
        elif isinstance(value, (ast.Tuple, ast.List)):
            for index, element in enumerate(value.elts):
                if isinstance(element, ast.Starred):
                    break
                visit(element, (*position, index), active)
        elif isinstance(value, ast.Dict):
            for key, element in zip(value.keys, value.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, (str, int)):
                    add_field(key.value, element, position, active)
        elif isinstance(value, ast.Call):
            for keyword in value.keywords:
                if keyword.arg is not None:
                    add_field(keyword.arg, keyword.value, position, active)

    for node in nodes:
        if isinstance(node, ast.Return) and node.value is not None:
            visit(node.value, ("return",), set())
    return names


@dataclass
class SourceInterface:
    line: int
    ports: dict[str, set[Position]]
    unresolved: dict[str, list[str]]
    aliases: dict[str, set[Position]]


def native_definition(source: str, function: str) -> tuple[int, str, str, str, str]:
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


NATIVE_EXTENSIONS = {".c", ".h", ".cc", ".cpp", ".cxx", ".cu", ".cuh", ".hpp", ".hxx"}
NATIVE_SCALAR = (
    r"(?:signed\s+|unsigned\s+)?(?:int|(?:short|long(?:\s+long)?)(?:\s+int)?)"
    r"|(?:signed\s+|unsigned\s+)?char|(?:un)?signed|(?:long\s+)?double|float|bool|_Bool"
    r"|(?:u?int(?:8|16|32|64)|size|ptrdiff)_t"
)


def native_interface(source_path: Path, source: str, function: str) -> SourceInterface:
    line, prefix, parameters, suffix, body = native_definition(source, function)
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
                unresolved["输出"].append(f"无法确认形参 {parameter.strip()!r} 是否写回")
    return_type = re.sub(r"\b(?:static|inline|constexpr|const|__global__|__host__|__device__)\b\s*", "", prefix)
    values = [value.strip() for value in re.findall(r"\breturn\b\s*([^;]*);", body)]
    if re.fullmatch(NATIVE_SCALAR, return_type) and values and all(values):
        ports["输出"].add(("return",))
        if len(set(values)) == 1 and IDENTIFIER.fullmatch(values[0]):
            aliases[values[0]] = {("return",)}
    elif return_type != "void" or any(values):
        unresolved["输出"].append(f"无法确认返回类型或返回表达式（声明类型 {return_type or '未知'}）")
    return SourceInterface(line, ports, unresolved, aliases)


def selectors_for(binding: Binding) -> dict[str, set[Position]]:
    selectors = {direction: set() for direction in DIRECTIONS}
    for row in binding.variables:
        if row.problems:
            continue
        if SELECTOR.fullmatch(row.code) is None:
            row.problems.append("代码变量格式无效，无法静态确认派生表达式或该位置")
            continue
        parts = tuple(int(part) if part.isdecimal() else part for part in re.findall(r"\w+", row.code))
        if row.direction == "输入" and parts[0] == "return":
            row.problems.append("输入应对应函数形参")
            continue
        row.locations = {parts}
        selectors[row.direction].add(parts)
    return selectors


def inspect_source(
    path: Path, function: str, selectors: dict[str, set[Position]], sources: dict[Path, ast.Module | str],
) -> SourceInterface:
    if path not in sources:
        if path.suffix.lower() in {".py", ".pyw"}:
            with tokenize.open(str(path)) as file:
                sources[path] = ast.parse(file.read(), filename=str(path))
        else:
            sources[path] = path.read_text(encoding="utf-8-sig")
    source = sources[path]
    if isinstance(source, str):
        return native_interface(path, source, function)
    definition = python_function(source, function)
    aliases = python_return_aliases(definition)
    output_positions = set(selectors["输出"])
    for parts in output_positions:
        selectors["输出"].update((*alias, *parts[1:]) for alias in aliases.get(parts[0], ()))
    ports, unresolved = python_inventory(path, source, definition, function, selectors)
    for port in ports["输出"]:
        if port[0] == "return" and len(port) >= 2 and isinstance(port[1], str):
            aliases[port[1]].add(port[:2])
    return SourceInterface(definition.lineno, ports, unresolved, aliases)


def format_position(position: Position) -> str:
    root, *selectors = position
    return str(root) + "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in selectors)


def resolve_rows(binding: Binding, interface: SourceInterface | None) -> None:
    for row in binding.variables:
        if not row.locations:
            continue
        if interface is None:
            row.problems.append("函数未定位，无法静态确认代码位置")
            continue
        parts = next(iter(row.locations))
        port_set = interface.ports[row.direction]
        if row.direction == "输出" and parts[0] != "return" and parts not in port_set:
            aliases = interface.aliases.get(parts[0], ())
            row.locations = {(*alias, *parts[1:]) for alias in aliases} or {parts}

    visited = defaultdict(list)
    for row in binding.variables:
        if not row.locations or interface is None:
            continue
        port_set = interface.ports[row.direction]
        if len(row.locations) > 1:
            options = ", ".join(sorted(map(format_position, row.locations)))
            row.problems.append(f"代码位置存在多个可能的返回别名：{options}")
        if not row.locations <= port_set:
            contained = {port for port in port_set if any(overlaps(port, part) for part in row.locations)}
            if contained:
                options = ", ".join(sorted(map(format_position, contained)))
                row.problems.append(f"未与源码的单一端口精确对应；相关端口：{options}")
            else:
                row.problems.append(f"在 {binding.function} 中找不到可静态确认的对应位置")
        for previous in visited[row.direction]:
            if any(overlaps(left, right) for left in row.locations for right in previous.locations):
                row.problems.append(f"与 {previous.name} → {previous.code} 占用同一或相互包含的位置")
                previous.problems.append(f"与 {row.name} → {row.code} 占用同一或相互包含的位置")
        visited[row.direction].append(row)


def interface_errors(
    binding: Binding, expected: list[tuple[str, str]], interface: SourceInterface | None,
) -> list[str]:
    algorithm = binding.algorithm
    errors = list(binding.problems)
    rows = defaultdict(list)
    for row in binding.variables:
        rows[row.direction, row.name].append(row)
    for direction in DIRECTIONS:
        keys = list(dict.fromkeys(key for key in [*expected, *rows] if key[0] == direction))
        unmatched = set(interface.ports[direction]) if interface else set()
        unresolved = interface.unresolved[direction] if interface else []
        for key in keys:
            _, name = key
            if not rows[key]:
                errors.append(f"{algorithm} 缺少{direction}映射：{name}")
            for row in rows[key]:
                details = list(row.problems)
                if key not in expected:
                    details.append(f"{algorithm} 多余的{direction}映射：{name or '未填写方案变量'}")
                if details:
                    context = f"{algorithm} {direction} {name or '—'} → {row.code or '—'}"
                    errors.append(f"{context}：不匹配（{'；'.join(details)}）")
                else:
                    unmatched.difference_update(row.locations)
        for port in sorted(unmatched, key=format_position):
            errors.append(f"{algorithm} {direction} — → {format_position(port)}"
                          "：额外源码端口（无有效方案映射）")
        for problem in unresolved:
            errors.append(f"{algorithm} {direction} 无法静态确认：{problem}")
    for row in binding.variables:
        if row.direction not in DIRECTIONS:
            details = "；".join(row.problems)
            errors.append(f"{algorithm} {row.direction or '—'} {row.name or '—'} → {row.code or '—'}：{details}")
    return errors


def check_map(path: Path) -> list[str]:
    proposal, bindings, errors = read_map(path)
    expected = None
    if proposal is not None:
        try:
            expected, proposal_errors = read_proposal(proposal)
        except (OSError, RuntimeError, ValueError) as error:
            errors.append(f"{proposal}：{error}")
        else:
            errors.extend(proposal_errors)
    if expected is None:
        for binding in bindings:
            errors.extend(binding.problems)
        return errors
    seen = {binding.algorithm for binding in bindings}
    for algorithm in expected.keys() - seen:
        bindings.append(Binding(algorithm, problems=[f"缺少 {algorithm} 小节"]))
    order = {algorithm: index for index, algorithm in enumerate(expected)}
    bindings.sort(key=lambda binding: order.get(binding.algorithm, len(order)))
    owners = {}
    sources = {}
    for binding in bindings:
        algorithm = binding.algorithm
        if algorithm not in expected:
            binding.problems.append(f"{algorithm} 不在方案第五章中")
        selectors = selectors_for(binding)
        interface = None
        if binding.source is not None:
            try:
                interface = inspect_source(binding.source, binding.function, selectors, sources)
            except (OSError, SyntaxError, ValueError, RecursionError) as error:
                target = f"{binding.source}::{binding.function}"
                binding.problems.append(f"{algorithm} {target} 无法静态确认函数接口：{error}")
        if interface is not None:
            key = (binding.source, interface.line)
            if key in owners:
                target = f"{binding.source}:{interface.line}::{binding.function}"
                binding.problems.append(f"{algorithm} 与 {owners[key]} 映射到同一函数 {target}")
            owners.setdefault(key, algorithm)
        resolve_rows(binding, interface)
        errors.extend(interface_errors(binding, expected.get(algorithm, []), interface))
    return errors


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping", type=Path, help="方案实现映射 Markdown 文件")
    args = parser.parse_args()
    try:
        errors = check_map(args.mapping)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"{args.mapping}：{error}")
        return 1
    if errors:
        print("\n".join(errors))
        return 1
    print("校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
