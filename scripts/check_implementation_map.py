"""Check mapped interfaces and touchstone tests against their proposal and source files."""

import argparse
import ast
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
import json
from pathlib import Path
import re
import sys
import tokenize

if __package__:
    from .check_proposal import (
        FENCE, GPU_VARIABLE_HEADER, IDENTIFIER, RESOURCE_HEADER, Section, chapters, document_line_length_errors,
        relative_path, split_sections, table_cells,
    )
    from .dotnet_env import run_dotnet
    from .implementation_inventory import Source, Sources, python_inventory
else:
    from check_proposal import (
        FENCE, GPU_VARIABLE_HEADER, IDENTIFIER, RESOURCE_HEADER, Section, chapters, document_line_length_errors,
        relative_path, split_sections, table_cells,
    )
    from dotnet_env import run_dotnet
    from implementation_inventory import Source, Sources, python_inventory


DIRECTIONS = ("输入", "输出")
ALGORITHM_NUMBER = r"\d+(?:\.\d+)*"
MAP_HEADER = ["方向", "方案变量", "代码变量"]
PYTHON_MAP_HEADER = ["方向", "方案变量", "形参 / dataclass属性名称"]
TEST_HEADER = ["试金石", "单元测试"]
RESOURCE_HELPER = Path(__file__).resolve().parents[1] / "examples/tests/resource_touchstone.py"
TOUCHSTONE_TITLE = re.compile(r"- \*\*(金\d+)\*\*")
MEMORY_EXPECTED = r"  - \*\*期望\*\*：\s*R\s*=\s*(\d+)\s*字节\s*"
MIN_MEMORY_EXPECTED = re.compile(MEMORY_EXPECTED)
MAX_MEMORY_EXPECTED = re.compile(MEMORY_EXPECTED + r"[；;]\s*error\s*=\s*\{([^{}]+)\}\s*")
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


class ProposalStructureError(ValueError):
    def __init__(self, message: str, problems: list[str]):
        super().__init__(message)
        self.problems = problems


@dataclass
class AlgorithmSpec:
    variables: list[tuple[str, str]]
    touchstones: list[str] = field(default_factory=list)
    memory: "MemoryTouchstones | None" = None

    @property
    def max_memory_touchstone(self) -> str | None:
        return self.memory.maximum if self.memory else None


@dataclass(frozen=True)
class MemoryTouchstones:
    minimum: str
    maximum: str
    compute: str
    minimum_bytes: int
    maximum_bytes: int
    errors: frozenset[str]
    counts: tuple[int, int, int]


def memory_touchstones(lines: list[str], section_number: str, problems: list[str]) -> MemoryTouchstones | None:
    """The resource peak table is followed by the minimum, maximum and compute cases, in that order."""
    heading = re.compile(rf"6\.{re.escape(section_number)}5\s+资源峰值。")
    start = next((i for i, line in enumerate(lines) if heading.match(line)), None)
    if start is None or lines[start].split("资源峰值。", 1)[1].lstrip().startswith("N/A"):
        return None
    table = next((i for i in range(start + 1, len(lines)) if table_cells(lines[i]) == RESOURCE_HEADER), None)
    if table is None:
        problems.append(f"方案 A{section_number} 资源峰值块缺少资源峰值表，无法定位最大显存金")
        return None
    cases = [i for i in range(table + 1, len(lines)) if TOUCHSTONE_TITLE.fullmatch(lines[i].rstrip())]
    if len(cases) == 3:
        minimum, maximum, compute = cases
        first = MIN_MEMORY_EXPECTED.fullmatch(lines[minimum + 2]) if minimum + 2 < maximum else None
        target = MAX_MEMORY_EXPECTED.fullmatch(lines[maximum + 2]) if maximum + 2 < compute else None
        counts = re.fullmatch(r"  - \*\*期望\*\*：\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)\s*",
                              lines[compute + 2]) if compute + 2 < len(lines) else None
        if first and target and counts:
            # An error's parentheses can contain comma-separated stage and CUDA-code conditions.
            errors = re.split(r"[,，](?![^（(）)]*[）)])", target[2])
            return MemoryTouchstones(
                *(TOUCHSTONE_TITLE.fullmatch(lines[i].rstrip())[1] for i in cases),
                int(first[1]), int(target[1]), frozenset(error.strip() for error in errors),
                tuple(map(int, counts.groups())),
            )
    problems.append(f"方案 A{section_number} 峰值表后的三个资源用例无法定位最大显存金")
    return None


def read_touchstones(
    lines: list[str], sections: list[Section], algorithms: dict[str, AlgorithmSpec], problems: list[str],
) -> None:
    indices = [i for i, section in enumerate(sections) if re.match(r"6\.(?!\d)|6[ \t。．:：]", section.title)]
    if len(indices) != 1:
        problems.append(f"方案应有一个第六章，找到 {len(indices)} 个")
        return
    index = indices[0]
    chapter = sections[index]
    end = sections[index + 1].line if index + 1 < len(sections) else len(lines) + 1
    owners = {}
    seen = set()
    for section, body in section_bodies(lines, list(descendants(chapter)), end):
        number = re.match(rf"6\.({ALGORITHM_NUMBER})(?=\s|$)", section.title)
        if number is None:
            problems.append(f"方案第六章第 {section.line} 行的子过程小节缺少 6.x 编号：{section.title}")
            continue
        algorithm = "A" + number.group(1)
        if algorithm not in algorithms:
            problems.append(f"方案第六章 {algorithm} 不在第五章中")
            continue
        if algorithm in seen:
            problems.append(f"方案第六章重复定义 {algorithm}（第 {section.line} 行）")
        seen.add(algorithm)
        visible = outside_fences(body)
        algorithms[algorithm].memory = memory_touchstones(visible, number.group(1), problems)
        for offset, line in enumerate(visible, section.line + 1):
            if not line.startswith("- **金"):
                continue
            match = TOUCHSTONE_TITLE.fullmatch(line.rstrip())
            if match is None:
                problems.append(f"方案 {algorithm} 第 {offset} 行试金石编号无效：{line}")
                continue
            stone = match.group(1)
            if stone in owners:
                problems.append(f"方案 {algorithm} 第 {offset} 行重复定义 {stone}，首次定义在 {owners[stone]}")
            owners.setdefault(stone, algorithm)
            algorithms[algorithm].touchstones.append(stone)
    problems.extend(f"方案第六章缺少 {algorithm} 小节" for algorithm in algorithms if algorithm not in seen)


def read_proposal(path: Path) -> tuple[dict[str, AlgorithmSpec], list[str]]:
    text = path.read_text(encoding="utf-8-sig")
    problems = document_line_length_errors(path, text)
    sections = chapters(split_sections(text))
    indices = [i for i, section in enumerate(sections) if re.match(r"5\.(?!\d)|5[ \t。．:：]", section.title)]
    if len(indices) != 1:
        message = f"方案 {path} 应有一个第五章，找到 {len(indices)} 个"
        raise ProposalStructureError(message, problems)
    index = indices[0]
    lines = text.splitlines()
    end = sections[index + 1].line if index + 1 < len(sections) else len(lines) + 1
    subsections = list(descendants(sections[index]))
    algorithms = {}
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
        algorithms[algorithm] = AlgorithmSpec([
            (direction, name)
            for direction in DIRECTIONS
            for name in proposal_variables(visible, algorithm, direction, problems)
        ])
    if "A0" not in algorithms:
        problems.append(f"方案 {path} 第五章缺少 A0 主流程")
    read_touchstones(lines, sections, algorithms, problems)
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
class TestEntry:
    stone: str
    role: str
    path: Path
    function: str


@dataclass
class Binding:
    algorithm: str
    source: Path | None = None
    function: str = ""
    header: list[str] | None = None
    result_class: tuple[Path, str] | None = None
    result_class_found: bool = False
    variables: list[VariableBinding] = field(default_factory=list)
    tests: list[TestEntry] = field(default_factory=list)
    budget: tuple[Path, str] | None = None
    resource_object: tuple[Path, str] | None = None
    problems: list[str] = field(default_factory=list)


def function_location(directory: Path, value: str, context: str) -> tuple[Path, str]:
    target = unquote(value.strip())
    source_name, delimiter, function = target.partition("::")
    function = unquote(function.strip())
    if not delimiter or not all(part.isidentifier() for part in re.split(r"\.|::", function)):
        raise ValueError(f"{context} 的函数位置无效：{target!r}")
    return resolve_path(directory, unquote(source_name.strip()), context), function.replace("::", ".")


def class_location(directory: Path, value: str, context: str) -> tuple[Path, str]:
    target = unquote(value.strip())
    source_name, delimiter, class_name = target.partition("::")
    class_name = unquote(class_name.strip())
    if not delimiter or not all(part.isidentifier() for part in class_name.split(".")):
        raise ValueError(f"{context} 的类位置无效：{target!r}")
    return resolve_path(directory, unquote(source_name.strip()), context), class_name


def read_test_table(binding: Binding, path: Path, lines: list[str], first_line: int) -> None:
    algorithm = binding.algorithm
    if not lines or not is_separator(table_cells(lines[0]), len(TEST_HEADER)):
        binding.problems.append(f"{path} 第 {first_line} 行：{algorithm} 试金石映射表缺少有效的两列分隔行")
    else:
        lines = lines[1:]
        first_line += 1
    seen = set()
    ended = False
    for number, line in enumerate(lines, first_line):
        if not line.strip():
            ended = True
            continue
        cells = table_cells(line)
        context = f"{path} 第 {number} 行：{algorithm}"
        if cells is None:
            binding.problems.append(unexpected_content(path, number, line))
            continue
        if ended:
            binding.problems.append(f"{context} 试金石映射表不连续")
        key = re.fullmatch(r"(金\d+)(?:（([^（）]+)）)?", unquote(cells[0])) if len(cells) == 2 else None
        if key is None:
            binding.problems.append(f"{context} 试金石列应为 金n 或 金n（职责）：{line.strip()}")
            continue
        stone, role = key.groups(default="")
        try:
            source, function = function_location(path.parent, cells[1], f"{algorithm} {stone} 单元测试")
        except (OSError, RuntimeError, ValueError) as error:
            binding.problems.append(f"{context} {error}")
            continue
        row = (stone, source, function)
        if row in seen:
            binding.problems.append(f"{context} {stone} 重复映射同一单元测试：{cells[1]}")
        else:
            binding.tests.append(TestEntry(stone, role, source, function))
            seen.add(row)


def unexpected_content(path: Path, number: int, line: str) -> str:
    return f"{path} 第 {number} 行：检验不通过，存在映射格式之外的内容：{line.strip()}"


def read_binding(binding: Binding, path: Path, lines: list[str], first_line: int) -> None:
    """Read the function and both tables, continuing after local format errors."""
    algorithm = binding.algorithm
    test_header = next((i for i, line in enumerate(lines) if table_cells(line) == TEST_HEADER), None)
    if test_header is not None:
        if test_header and lines[test_header - 1].strip():
            number = first_line + test_header
            binding.problems.append(f"{path} 第 {number} 行：{algorithm} 两张映射表之间应有空行")
        read_test_table(binding, path, lines[test_header + 1:], first_line + test_header + 1)
        lines = lines[:test_header]
    header_found = False
    separator_found = False
    last_table_line = None
    target_found = False
    target_line = None
    result_class_line = None
    budget_found = False
    budget_line = None
    seen = set()
    for line_number, line in enumerate(lines, start=first_line):
        if not line.strip():
            continue
        resource = re.match(r"^\s*试金石对象[:：](.*)$", line)
        if resource:
            context = f"{algorithm} 试金石对象"
            if not target_found or header_found or binding.resource_object:
                binding.problems.append(f"{context} 须在函数之后、变量表之前唯一登记")
            try:
                binding.resource_object = function_location(path.parent, resource[1], context)
                if not binding.resource_object[1].isidentifier():
                    binding.problems.append(f"{context} 须为模块级构造对象")
            except ValueError as error:
                binding.problems.append(str(error))
            continue
        budget = re.match(r"^\s*预算函数[:：](.*)$", line)
        if budget:
            context = f"{path} 第 {line_number} 行：{algorithm} 预算函数"
            if not target_found or header_found:
                binding.problems.append(f"{context} 应在函数位置之后、变量表之前")
            if budget_found:
                binding.problems.append(f"{context} 重复登记")
            else:
                try:
                    binding.budget = function_location(path.parent, budget[1], f"{algorithm} 预算函数")
                except (OSError, RuntimeError, ValueError) as error:
                    binding.problems.append(f"{context}：{error}")
            budget_found = True
            budget_line = line_number
            continue
        result_class = re.match(r"^\s*dataclass[:：](.*)$", line)
        if result_class:
            context = f"{algorithm} dataclass"
            if not target_found or header_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{context} 应在函数位置之后、映射表之前")
            if binding.result_class_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 重复登记 dataclass")
            else:
                try:
                    binding.result_class = class_location(path.parent, result_class.group(1), context)
                except (OSError, RuntimeError, ValueError) as error:
                    binding.problems.append(f"{path} 第 {line_number} 行：{error}")
            binding.result_class_found = True
            result_class_line = line_number
            continue
        target = re.match(r"^\s*函数[:：](.*)$", line)
        if target:
            if target_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 重复登记函数位置")
            else:
                try:
                    binding.source, binding.function = function_location(path.parent, target.group(1), algorithm)
                except (OSError, RuntimeError, ValueError) as error:
                    binding.problems.append(f"{path} 第 {line_number} 行：{error}")
                target_line = line_number
            target_found = True
            continue
        cells = table_cells(line)
        if cells is None:
            binding.problems.append(unexpected_content(path, line_number, line))
            continue
        if last_table_line is not None and line_number != last_table_line + 1:
            binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 映射表不连续")
        last_table_line = line_number
        if cells in (MAP_HEADER, PYTHON_MAP_HEADER):
            if not target_found:
                binding.problems.append(f"{path} 第 {line_number} 行：{algorithm} 映射表应在函数位置之后")
            if header_found:
                binding.problems.append(f"{algorithm} 第 {line_number} 行重复映射表表头")
            else:
                binding.header = cells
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
    is_python = binding.source is not None and binding.source.suffix.lower() in {".py", ".pyw"}
    expected_header = PYTHON_MAP_HEADER if is_python else MAP_HEADER
    if is_python:
        if not binding.result_class_found:
            binding.problems.append(f"{algorithm} 缺少 dataclass：相对源码路径::限定类名")
        if result_class_line is not None and target_line is not None and result_class_line < target_line:
            binding.problems.append(f"{algorithm} dataclass 应登记在函数位置之后")
        if budget_line is not None and result_class_line is not None and budget_line < result_class_line:
            binding.problems.append(f"{algorithm} dataclass 应登记在预算函数之前")
    elif binding.result_class_found:
        binding.problems.append(f"{algorithm} 非 Python A 过程不能登记 dataclass")
    if not header_found:
        binding.problems.append(f"{binding.algorithm} 缺少表头：{' | '.join(expected_header)}")
    elif binding.header != expected_header:
        binding.problems.append(f"{binding.algorithm} 映射表表头应为 {' | '.join(expected_header)}")
    elif not separator_found:
        binding.problems.append(f"{binding.algorithm} 缺少有效的三列表格分隔行")


def read_map(path: Path) -> tuple[Path | None, list[Binding], list[str]]:
    text = path.read_text(encoding="utf-8-sig")
    raw = text.splitlines()
    lines = outside_fences(raw)
    problems = document_line_length_errors(path, text)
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


def python_function(
    tree: ast.Module, function: str, *, test: bool = False,
) -> ast.FunctionDef | ast.AsyncFunctionDef:
    nodes = [tree]
    *scopes, name = function.split(".")
    for scope_name in scopes:
        kinds = (ast.ClassDef,) if test else (ast.ClassDef, *FUNCTION_NODES)
        nodes = [node for scope in nodes for node in local_nodes(scope)
                 if isinstance(node, kinds) and node.name == scope_name]
    definitions = [node for scope in nodes for node in local_nodes(scope)
                   if isinstance(node, FUNCTION_NODES) and node.name == name]
    if test and not name.startswith("test"):
        raise ValueError(f"{function} 不是以 test 开头的单元测试函数")
    if len(definitions) != 1:
        raise ValueError(f"函数 {function} 应有一个 Python 定义，找到 {len(definitions)} 个")
    return definitions[0]


def check_python_entry(path: Path, tree: ast.Module, function: str, role: str) -> None:
    definition = python_function(tree, function, test=(role == "测试入口"))
    if definition.decorator_list:
        symbols = Source(path, tree)
        for decorator in definition.decorator_list:
            name = decorator.func if isinstance(decorator, ast.Call) else decorator
            if symbols.qualify(ast.unparse(name)) == ("pytest", "fixture"):
                raise ValueError(f"{function} 是 pytest fixture，不能登记为{role}")


def overlaps(left: Position, right: Position) -> bool:
    length = min(len(left), len(right))
    return left[:length] == right[:length]


@dataclass
class SourceInterface:
    line: int
    ports: dict[str, set[Position]]
    unresolved: dict[str, list[str]]
    aliases: dict[str, set[Position]]
    column: int = 0


@cache
def csharp_reader() -> Path:
    """Build the SDK's Roslyn reader once, outside the inspected project."""
    root = Path(__file__).resolve().parents[1]
    build = run_dotnet(
        "build", "scripts/CSharpInventory.csproj", "--nologo", "-v:q",
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if build.returncode:
        raise ValueError(f"C# 接口检查器构建失败：{build.stderr or build.stdout}")
    return root / "tmp/dotnet/bin/CSharpInventory/debug/CSharpInventory.dll"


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


def check_csharp_test(path: Path, source: str, function: str, tested_type: str = "") -> str:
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


def csharp_interface(source: str, function: str) -> SourceInterface:
    method = csharp_method(source, function)
    ports = {
        "输入": {(p["name"],) for p in method["parameters"] if p["input"]},
        "输出": {(p["name"],) for p in method["parameters"] if p["output"]},
    }
    ports["输出"].update(tuple(name.split(".")) for name in method["outputs"])
    return SourceInterface(method["line"], ports, {d: [] for d in DIRECTIONS}, {}, method["column"])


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
        if (binding.source is not None and binding.source.suffix.lower() in {".py", ".pyw"}
                and row.direction == "输出" and IDENTIFIER.fullmatch(row.code) is None):
            row.problems.append("输出应填写返回 dataclass 的顶层裸字段名")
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


def load_source(path: Path, sources: dict[Path, ast.Module | str]) -> ast.Module | str:
    if path not in sources:
        if path.suffix.lower() in {".py", ".pyw"}:
            with tokenize.open(str(path)) as file:
                sources[path] = ast.parse(file.read(), filename=str(path))
        else:
            sources[path] = path.read_text(encoding="utf-8-sig")
    return sources[path]


def inspect_source(
    path: Path, function: str, selectors: dict[str, set[Position]], sources: dict[Path, ast.Module | str],
    *, result_class: tuple[Path, str] | None = None,
) -> SourceInterface:
    source = load_source(path, sources)
    if isinstance(source, str):
        if path.suffix.lower() == ".cs":
            return csharp_interface(source, function)
        return native_interface(path, source, function)
    definition = python_function(source, function)
    ports, errors = python_inventory(path, source, definition, function, selectors, result_class=result_class)
    return SourceInterface(definition.lineno, ports, errors, {})


def format_position(position: Position) -> str:
    root, *selectors = position
    return str(root) + "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in selectors)


def default_key(value: ast.expr | None, sources: Sources) -> str | None:
    if value is None:
        return None
    try:
        return repr(ast.literal_eval(value))
    except (ValueError, TypeError):
        pass
    if isinstance(value, (ast.Name, ast.Attribute)):
        name = ast.unparse(value)
        symbol = sources.symbol(sources.source, name)
        if symbol is not None:
            origin, node = symbol
            if isinstance(node, ast.expr):
                try:
                    return repr(ast.literal_eval(node))
                except (ValueError, TypeError):
                    pass
            return f"{origin.path}::{sources.source.qualify(name)[-1]}"
        qualified = sources.source.qualify(name)
        if name.split(".")[0] in sources.source.imports and not qualified[0].startswith("."):
            return ".".join(qualified)
    raise ValueError(f"无法静态确认默认值 {ast.unparse(value)}")


def input_signature(
    path: Path, function: str, source: ast.Module | str, ports: set[Position], *, native_call: bool,
) -> list[tuple[str, str, str | None]]:
    if isinstance(source, str):
        if path.suffix.lower() == ".cs":
            return [(p["modifier"] or "仅位置", p["name"], p["value"])
                    for p in csharp_method(source, function)["parameters"] if p["input"]]
        _, _, arguments, _, _ = native_definition(source, function)
        if arguments.strip() in {"", "void"}:
            return []
        # Native scalar inputs in the supported inventory are mandatory and positional.
        return [("仅位置", arg.split()[-1], None) for arg in arguments.split(",")]
    args = python_function(source, function).args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults
    roots = {port[0] for port in ports}
    symbols = Sources(path, source)
    signature = []
    for i, (argument, default) in enumerate(zip(positional, defaults)):
        if argument.arg in roots:
            kind = "仅位置" if native_call or i < len(args.posonlyargs) else "位置或关键字"
            signature.append((kind, argument.arg, default_key(default, symbols)))
    for argument, default in sorted(zip(args.kwonlyargs, args.kw_defaults), key=lambda pair: pair[0].arg):
        signature.append(("仅关键字", argument.arg, default_key(default, symbols)))
    return signature


def budget_errors(
    binding: Binding, spec: AlgorithmSpec, interface: SourceInterface | None,
    inputs: set[Position], sources: dict[Path, ast.Module | str],
) -> list[str]:
    context = f"{binding.algorithm} 预算函数"
    if spec.max_memory_touchstone is None:
        return [f"{context}：本 A 过程没有显存资源峰值试金石"] if binding.budget else []
    if binding.budget is None:
        return [f"{binding.algorithm} {spec.max_memory_touchstone} 缺少预算函数入口"]
    path, function = binding.budget
    context += f" {path}::{function}"
    errors = []
    try:
        budget = inspect_source(path, function, {"输入": inputs, "输出": set()}, sources)
        if isinstance(sources[path], ast.Module):
            check_python_entry(path, sources[path], function, "预算函数")
        ports = budget.ports["输入"]
        for row in binding.variables:
            if row.direction == "输入" and row.locations - ports:
                errors.append(f"{context} 缺少 A 过程输入映射：{row.name} → {row.code}")
        for port in sorted(ports - inputs, key=format_position):
            errors.append(f"{context} 多余输入：{format_position(port)}")
        errors.extend(f"{context} 输入无法静态确认：{reason}" for reason in budget.unresolved["输入"])
        if interface and binding.source and not errors:
            algorithm_source = sources[binding.source]
            native_call = isinstance(sources[path], str) or isinstance(algorithm_source, str)
            actual = input_signature(path, function, sources[path], ports, native_call=native_call)
            expected = input_signature(
                binding.source, binding.function, algorithm_source, interface.ports["输入"], native_call=native_call,
            )
            if actual != expected:
                errors.append(f"{context} 调用签名不一致：A 过程 {expected}，预算函数 {actual}")
    except (OSError, SyntaxError, ValueError, RecursionError) as error:
        errors.append(f"{context} 无法静态确认输入接口：{error}")
    return errors


def resolve_rows(binding: Binding, interface: SourceInterface | None) -> None:
    python_result = (
        binding.source is not None
        and binding.source.suffix.lower() in {".py", ".pyw"}
        and binding.result_class is not None
    )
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
            if (python_result and row.direction == "输出" and not interface.unresolved["输出"]
                    and len(row.locations) == 1):
                field_name = next(iter(row.locations))[0]
                row.problems.append(f"{binding.result_class[1]} 未声明字段 {field_name}")
            else:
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
        if not unresolved:
            for port in sorted(unmatched, key=format_position):
                if (direction == "输出" and binding.result_class is not None
                        and binding.source is not None
                        and binding.source.suffix.lower() in {".py", ".pyw"}):
                    errors.append(
                        f"{algorithm} {binding.result_class[1]}.{format_position(port)} 未映射"
                    )
                else:
                    errors.append(f"{algorithm} {direction} — → {format_position(port)}"
                                  "：额外源码端口（无有效方案映射）")
        for problem in unresolved:
            errors.append(f"{algorithm} {direction} 无法静态确认：{problem}")
    for row in binding.variables:
        if row.direction not in DIRECTIONS:
            details = "；".join(row.problems)
            errors.append(f"{algorithm} {row.direction or '—'} {row.name or '—'} → {row.code or '—'}：{details}")
    return errors


def resolved_reference(symbols, source, expression):
    """Resolve a source-level name, module alias or class member without importing project code."""
    if not isinstance(expression, (ast.Name, ast.Attribute)):
        return None
    parts = ast.unparse(expression).split(".")
    for cut in range(len(parts), 0, -1):
        found = symbols.symbol(source, ".".join(parts[:cut]))
        if not found:
            continue
        owner, node = found
        for name in parts[cut:]:
            if not isinstance(node, ast.ClassDef):
                return None
            matches = [item for item in node.body if getattr(item, "name", None) == name]
            if len(matches) != 1:
                return None
            node = matches[0]
        return owner, node
    return None


def check_resource_object(binding, memory, budget, sources):
    if not binding.resource_object:
        raise ValueError("缺少试金石对象构造位置")
    path, name = binding.resource_object
    tree = load_source(path, sources)
    if not isinstance(tree, ast.Module):
        raise ValueError("试金石对象须在 Python 模块中构造")
    symbols = Sources(path, tree)
    source = symbols.source
    assignments = [n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                   and any(isinstance(t, ast.Name) and t.id == name
                           for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    if len(assignments) != 1 or not isinstance(constructor := assignments[0].value, ast.Call):
        raise ValueError(f"{name} 须在登记位置唯一直接构造")
    found = resolved_reference(symbols, source, constructor.func)
    if not found or not isinstance(found[1], ast.ClassDef) or found[1].name != "ResourceTouchstone":
        raise ValueError("构造函数须来自项目复制的 ResourceTouchstone")
    if found[0].path.read_bytes() != RESOURCE_HELPER.read_bytes():
        raise ValueError(f"帮助类文件与技能样例字节不同：{found[0].path}")
    fields = {keyword.arg: keyword.value for keyword in constructor.keywords}
    if constructor.args or len(constructor.keywords) != 5 or fields.keys() != {
        "entry", "budget", "minimum", "maximum", "compute",
    }:
        raise ValueError("构造须使用 entry、budget、minimum、maximum、compute 五个参数")
    for key, registered in (("entry", (binding.source, binding.function)), ("budget", budget)):
        found = resolved_reference(symbols, source, fields[key])
        if not registered or not found or found[0].path != registered[0]:
            raise ValueError(f"{key} 与登记的源码入口不符")
        target = python_function(found[0].tree, registered[1])
        if target is not found[1]:
            raise ValueError(f"{key} 与登记的源码入口不符")
    for key, length, expected in (("minimum", 2, memory.minimum_bytes), ("maximum", 3, memory.maximum_bytes),
                                  ("compute", 2, memory.counts)):
        value = fields[key]
        if not isinstance(value, ast.Tuple) or len(value.elts) != length:
            raise ValueError(f"{key} 须为 {length} 项元组")
        factory = resolved_reference(symbols, source, value.elts[0])
        if not factory or not isinstance(factory[1], ast.FunctionDef):
            raise ValueError(f"{key} 的输入构造或复算函数无法定位")
        args = factory[1].args
        if args.posonlyargs or args.args or args.kwonlyargs or args.vararg or args.kwarg:
            raise ValueError(f"{key} 的输入构造或复算函数须无参")
        try:
            literal = ast.literal_eval(value.elts[1])
        except (ValueError, TypeError):
            literal = None
        if repr(literal) != repr(expected):
            raise ValueError(f"{key} 期望须与方案字面量 {expected!r} 一致")
    allowed = ast.literal_eval(fields["maximum"].elts[2])
    if (type(allowed) is not tuple or not all(type(item) is str for item in allowed)
            or len(allowed) != len(memory.errors) or set(allowed) != memory.errors):
        raise ValueError("maximum 允许的错误须与方案一致")
    return path, constructor.lineno, constructor.col_offset


def check_resource_test(path, tree, function, methods, registered):
    definition = python_function(tree, function, test=True)
    args = definition.args
    positional = [*args.posonlyargs, *args.args]
    if "." in function and positional and positional[0].arg == "self":
        positional = positional[1:]
    if positional or args.kwonlyargs or args.vararg or args.kwarg or definition.decorator_list:
        raise ValueError("资源 pytest 须为无参且无装饰器的测试入口")
    body = definition.body[1:] if ast.get_docstring(definition) is not None else definition.body
    symbols = Sources(path, tree)
    if len(body) != len(methods):
        raise ValueError(f"测试体须依次且仅调用 {', '.join(methods)}")
    for statement, method in zip(body, methods):
        call = statement.value if isinstance(statement, ast.Expr) else None
        if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                or call.func.attr != method or call.args or call.keywords):
            raise ValueError(f"测试体须依次且仅调用 {', '.join(methods)}")
        found = resolved_reference(symbols, symbols.source, call.func.value)
        if found and isinstance(found[1], ast.AnnAssign):
            found = found[0], found[1].value
        if not found or (found[0].path, found[1].lineno, found[1].col_offset) != registered:
            raise ValueError(f"{method} 须调用登记的试金石对象")


def test_mapping_errors(
    binding: Binding, spec: AlgorithmSpec, sources: dict[Path, ast.Module | str],
    owners: dict[tuple[Path, str], str], budget,
) -> list[str]:
    errors = []
    registered = None
    methods = {}
    if memory := spec.memory:
        methods = {memory.minimum: ("assert_minimum_budget", "assert_minimum"),
                   memory.maximum: ("assert_maximum_budget", "assert_upper", "assert_lower"),
                   memory.compute: ("assert_compute",)}
        try:
            registered = check_resource_object(binding, memory, budget, sources)
        except (OSError, ValueError, TypeError, SyntaxError) as error:
            errors.append(f"{binding.algorithm} 试金石对象：{error}")
    elif binding.resource_object:
        errors.append(f"{binding.algorithm} 无资源试金石却登记了试金石对象")
    counts = Counter(entry.stone for entry in binding.tests)
    for stone in spec.touchstones:
        if not counts[stone]:
            errors.append(f"{binding.algorithm} {stone} 缺少单元测试映射")
        elif counts[stone] > 1:
            errors.append(f"{binding.algorithm} {stone} 应对应一个测试入口，登记了 {counts[stone]} 个")
    for entry in binding.tests:
        stone, path, function = entry.stone, entry.path, entry.function
        context = f"{binding.algorithm} {stone} → {path}::{function}"
        if stone not in spec.touchstones:
            errors.append(f"{context}：该子过程的方案中无此试金石")
        else:
            if entry.role:
                errors.append(f"{context}：每金登记一个入口，不加职责后缀")
        try:
            source = load_source(path, sources)
            if isinstance(source, ast.Module):
                check_python_entry(path, source, function, "测试入口")
                if stone in methods and registered:
                    check_resource_test(path, source, function, methods[stone], registered)
            elif stone in methods:
                raise ValueError("资源试金石须登记 pytest 函数")
            elif path.suffix.lower() == ".cs":
                tested_type = ""
                if binding.source and binding.source.suffix.lower() == ".cs" and "." in binding.function:
                    tested_type = binding.function.rsplit(".", 2)[-2]
                function = check_csharp_test(path, source, function, tested_type)
            else:
                native_definition(source, function)
        except (OSError, SyntaxError, ValueError, RecursionError) as error:
            errors.append(f"{context}：无法静态确认单元测试：{error}")
        if stone in spec.touchstones:
            previous = owners.setdefault((path, function), stone)
            if previous != stone:
                errors.append(f"{context}：测试入口已登记给 {previous}")
    return errors


def check_map(path: Path) -> list[str]:
    proposal, bindings, errors = read_map(path)
    expected = None
    if proposal is not None:
        try:
            expected, proposal_errors = read_proposal(proposal)
        except ProposalStructureError as error:
            errors.extend(error.problems)
            errors.append(f"{proposal}：{error}")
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
    test_owners = {}
    sources = {}
    algorithm_targets = {(b.source, b.function) for b in bindings if b.source}
    test_targets = {(entry.path, entry.function) for b in bindings for entry in b.tests}
    budget_owners = {}
    for binding in bindings:
        algorithm = binding.algorithm
        if algorithm not in expected:
            binding.problems.append(f"{algorithm} 不在方案第五章中")
        selectors = selectors_for(binding)
        interface = None
        if binding.source is not None:
            try:
                interface = inspect_source(
                    binding.source, binding.function, selectors, sources,
                    result_class=binding.result_class,
                )
            except (OSError, SyntaxError, ValueError, RecursionError) as error:
                target = f"{binding.source}::{binding.function}"
                binding.problems.append(f"{algorithm} {target} 无法静态确认函数接口：{error}")
        if interface is not None:
            key = (binding.source, interface.line, interface.column)
            if key in owners:
                target = f"{binding.source}:{interface.line}::{binding.function}"
                binding.problems.append(f"{algorithm} 与 {owners[key]} 映射到同一函数 {target}")
            owners.setdefault(key, algorithm)
        resolve_rows(binding, interface)
        spec = expected.get(algorithm, AlgorithmSpec([]))
        errors.extend(interface_errors(binding, spec.variables, interface))
        errors.extend(test_mapping_errors(binding, spec, sources, test_owners, binding.budget))
        if binding.budget:
            if binding.budget in algorithm_targets or binding.budget in test_targets:
                errors.append(f"{algorithm} 预算函数须独立于 A 过程及测试入口")
            previous = budget_owners.setdefault(binding.budget, algorithm)
            if previous != algorithm:
                errors.append(f"{algorithm} 与 {previous} 登记了同一预算函数")
        errors.extend(budget_errors(binding, spec, interface, selectors["输入"], sources))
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
