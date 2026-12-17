"""Check proposal structure and verify its Lean proofs against the referenced contract."""

import argparse
import ast
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
import unicodedata

if __package__:
    from .lean_proofs import MAIN, OBLIGATIONS, check_proofs
else:
    from lean_proofs import MAIN, OBLIGATIONS, check_proofs


REQUIRED_CHAPTERS = (
    "1. 问题引用（契约）",
    "2. 核心思想",
    "3. 朴素总体流程",
    "4. 朴素分步展开",
    "5. 工程化逻辑",
    "6. 正确性",
    "7. 备选方案对比",
)
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
LATEX_COMMAND = re.compile(r"\\([A-Za-z]+|.)")
MATH_SPAN = re.compile(r"\$([^$]+)\$")
IDENTIFIER = re.compile(r"(?:[^\W\d_]|_)\w*")
LATEX_COMMANDS = {
    "left", "right", "cdot", "times", "frac", "sqrt", "log", "ln", "exp",
    "min", "max", "sum", "prod", "infty", "mathcal", "mathbb", "mathrm",
    "mathbf", "operatorname", "text", "lVert", "rVert", "Vert", "vert",
    "lvert", "rvert", "lceil", "rceil", "lfloor", "rfloor",
    "sin", "cos", "tan", "deg", "arccos", "arcsin", "arctan",
    "|", "_", "{", "}", "(", ")", "[", "]", "+", "-", "/",
}
MATH_FUNCTIONS = {"log", "ln", "exp", "min", "max", "sqrt"}
LATEX_SYMBOLS = {
    "epsilon": "ε",
    "delta": "δ",
    "ell": "ℓ",
    "varphi": "φ",
    "kappa": "κ",
    "gamma": "γ",
    "mu": "μ",
}
PSEUDOCODE_LATEX_SYMBOLS = {
    **LATEX_SYMBOLS,
    "alpha": "α",
    "beta": "β",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "iota": "ι",
    "lambda": "λ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
}
COMPLEXITY_HEADER = ["操作（来源行）", "单次/单位成本", "频次阶", "小计", "span"]
VARIABLE_HEADER = ["变量", "符号", "语义"]
GPU_VARIABLE_HEADER = ["变量", "符号", "CPU对象属性", "GPU张量形状", "语义"]
RESOURCE_HEADER = ["操作（来源行）", "存活字段列表", "额外开销", "行内峰值"]
COMPUTE_HEADER = ["操作（来源行）", "详细计算", "汇总"]
INTEGER_TRIPLE = re.compile(r"^\(\d+,\d+,\d+\)$")


@dataclass
class Section:
    title: str
    level: int
    line: int
    children: list["Section"] = field(default_factory=list)


@dataclass
class Issue:
    code: str
    line: int
    message: str
    section: Section


def split_sections(text: str) -> Section:
    root = Section(title="", level=0, line=0)
    stack = [root]
    fence = None
    for line_number, line in enumerate(text.splitlines(), start=1):
        fence_match = FENCE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if fence is None:
                fence = marker[0], len(marker)
            elif marker[0] == fence[0] and re.fullmatch(
                rf"\s*{re.escape(fence[0])}{{{fence[1]},}}[ \t]*",
                line,
            ):
                fence = None
            continue
        if fence is not None:
            continue
        match = HEADING.match(line)
        if match is None:
            continue
        level = len(match.group(1))
        section = Section(match.group(2), level, line_number)
        while stack[-1].level >= level:
            stack.pop()
        stack[-1].children.append(section)
        stack.append(section)
    return root


def chapters(root: Section) -> list[Section]:
    result = []

    def visit(section: Section) -> None:
        if section.level == 2:
            result.append(section)
        for child in section.children:
            visit(child)

    visit(root)
    return result


def chapter_order_errors(path: Path, ordered: list[Section], required: tuple[str, ...]) -> list[str]:
    """Report missing, unexpected, duplicate and misplaced chapters in diagnostic order."""
    titles = [section.title for section in ordered]
    errors = [f"MISSING {path}: {title}" for title in required if title not in titles]
    for section in ordered:
        if section.title not in required:
            errors.append(f"EXTRA {path}: line {section.line}: {section.title}")
    for title in set(titles):
        if titles.count(title) > 1:
            errors.append(f"EXTRA {path}: duplicate chapter: {title}")
    if titles != list(required):
        errors.append(f"ORDER {path}: chapter order does not match the whitelist")
    return errors


def split_document(text: str, sections: list[Section]) -> list[str]:
    lines = text.splitlines(keepends=True)
    segments = []
    start = 1
    for section in sections:
        segments.append("".join(lines[start - 1:section.line - 1]))
        start = section.line
    segments.append("".join(lines[start - 1:]))
    return segments


DOCUMENT_LINE_LIMIT = 256


def document_line_length_errors(path: Path, text: str) -> list[str]:
    errors = []
    for line_number, line in enumerate(text.split("\n"), start=1):
        size = len(line.removesuffix("\r").encode("utf-8"))
        if size > DOCUMENT_LINE_LIMIT:
            errors.append(
                f"LINE_LENGTH {path}: line {line_number}: {size} bytes > {DOCUMENT_LINE_LIMIT}"
            )
    return errors


def valid_preamble(segment: str) -> bool:
    lines = [line for line in segment.splitlines() if line.strip()]
    return len(lines) == 1 and re.match(r"^#(?!#)[ \t]+\S", lines[0]) is not None


def proposal_kind(segment: str) -> str | None:
    if not valid_preamble(segment):
        return None
    title = next(line for line in segment.splitlines() if line.strip())
    verifier = "验证器" in title
    solver = "求解器" in title
    if verifier == solver:
        return None
    return "verifier" if verifier else "solver"


def relative_path(value: str) -> bool:
    if not value or value != value.strip() or "`" in value:
        return False
    if re.match(r"^\[[^]]*\]\(.+\)$", value):
        return False
    if re.match(r"^[A-Za-z]:", value):
        return False
    windows = PureWindowsPath(value)
    return not PurePosixPath(value).is_absolute() and not windows.is_absolute() and not windows.root


def problem_references(segment: str, kind: str) -> list[str]:
    lines = [line for line in segment.splitlines() if line.strip()]
    if not lines or lines[0].strip() != f"## {REQUIRED_CHAPTERS[0]}":
        return []
    labels = ["问题形式化"]
    if kind == "solver":
        labels.extend(["验证器方案", "验证器实现"])
    if len(lines) != len(labels) + 1:
        return []
    references = []
    for line, label in zip(lines[1:], labels):
        match = re.fullmatch(rf"《{re.escape(label)}》：(.+)", line)
        if match is None or not relative_path(match.group(1)):
            return []
        references.append(match[1])
    return references


def valid_core_idea(segment: str) -> bool:
    lines = segment.splitlines()
    if not lines or lines[0].strip() != f"## {REQUIRED_CHAPTERS[1]}":
        return False
    paragraphs = []
    current = []
    for line in lines[1:]:
        if line.strip():
            current.append(line)
        elif current:
            paragraphs.append(current)
            current = []
    if current:
        paragraphs.append(current)
    return len(paragraphs) == 3


def skip_blank_lines(lines: list[str], position: int) -> int:
    while position < len(lines) and not lines[position].strip():
        position += 1
    return position


def table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None
    cells = re.split(r"(?<!\\)\|", stripped[1:-1])
    return [cell.strip() for cell in cells]


MATH_IDENTIFIER = re.compile(r"[^\W\d_][^\W_]*(?:_(?:\{[^{}]+\}|[^\W_]+))*")
BARE_MATH = re.compile(r"[A-Za-zΑ-ωℓ0-9_\\{}\[\]^+*/().,≤≥<>=∣|−\s-]+")
CPU_ATTRIBUTE_REFERENCE = re.compile(r"`([^`]+：[^`]+)`")
SEMANTIC_SCALE = re.compile(
    r"(?:规模|形状|维度|元素数|顶点数|面数|边数|节点数|行数|列数|总数|数量"
    r"|(?:数组|列表|序列)长度)"
    r"\s*(?:为|是|等于|[:：=＝]|\$)"
    r"|(?:含有?|共有?|包含)\s*(?:\$[^$]+\$|[a-zA-Z0-9_]+)\s*(?:个|条|项|行|列|维)"
    r"|\$[^$]+\$\s*(?:为|表示|是)[^；;，。]{0,24}"
    r"(?:总数|数量|元素数|顶点数|面数|边数|节点数|行数|列数)"
    r"|\b(?:float|u?int|bool)\d*\s*\$?\[[^\]]+\]"
)


def math_command(match: re.Match) -> str:
    command = match[1]
    return PSEUDOCODE_LATEX_SYMBOLS.get(command, "_" if command == "_" else " ")


def math_identifiers(value: str) -> set[str]:
    value = LATEX_COMMAND.sub(math_command, value)
    return {re.sub(r"_\{(\w+)\}", r"_\1", name) for name in MATH_IDENTIFIER.findall(value)}


@dataclass
class CpuAttribute:
    field: str
    pair: str
    symbols: set[str]
    line: int
    is_input: bool


def parse_cpu_attributes(cell: str, field: str, line: int, is_input: bool) -> list[CpuAttribute] | None:
    attributes = []
    if not cell:
        return attributes
    for entry in cell.split("；"):
        key, colon, value = entry.partition("：")
        value = value.strip()
        if not key.strip() or not colon or not value or "：" in value or value.count("$") % 2:
            return None
        expressions = MATH_SPAN.findall(value)
        if not expressions and BARE_MATH.fullmatch(value) and not re.fullmatch(r"\w+(?:\s+\w+)+", value):
            expressions = [value]
        symbols = {name for expression in expressions for name in math_identifiers(expression)} - MATH_FUNCTIONS
        attributes.append(CpuAttribute(field, f"{key.strip()}：{value}", symbols, line, is_input))
    return attributes


def math_expression_problem(expression: str, symbols: set[str] | None, used: set[str] | None = None) -> str | None:
    problems = []
    commands = LATEX_COMMAND.findall(expression)
    unsupported = sorted(set(commands) - LATEX_COMMANDS - PSEUDOCODE_LATEX_SYMBOLS.keys())
    if unsupported:
        problems.append("unsupported math commands: " + ", ".join(unsupported))
    identifiers = math_identifiers(expression)
    if symbols is not None:
        unknown = sorted(identifiers - symbols - MATH_FUNCTIONS)
        if unknown:
            problems.append("non-input symbols: " + ", ".join(unknown))
    if used is not None and not problems:
        used.update(identifiers - MATH_FUNCTIONS)
    return "; ".join(problems) if problems else None


def valid_math_expression(expression: str, symbols: set[str]) -> bool:
    return math_expression_problem(expression, symbols) is None


def o_expression(cell: str) -> str | None:
    value = cell.strip()
    if len(value) >= 2 and value.startswith("$") and value.endswith("$"):
        value = value[1:-1].strip()
    if not value.startswith("O(") or not value.endswith(")"):
        return None
    depth = 0
    for index, character in enumerate(value[1:], start=1):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth < 0 or depth == 0 and index != len(value) - 1:
                return None
    expression = value[2:-1].strip()
    return expression if depth == 0 and expression else None


def cost_cell_problem(
    cell: str, symbols: set[str] | None, used: set[str] | None = None, allow_dash: bool = True,
) -> str | None:
    markers = {"同上", "同左"}
    if allow_dash:
        markers.add("—")
    if cell.strip() in markers:
        return None
    expression = o_expression(cell)
    if expression is None:
        return "expected O(...) with input-scale symbols"
    return math_expression_problem(expression, symbols, used)


def valid_cost_cell(cell: str, symbols: set[str]) -> bool:
    return cost_cell_problem(cell, symbols) is None


def bound_cell_problem(cell: str, symbols: set[str] | None, used: set[str] | None = None) -> str | None:
    average, separator, worst = cell.partition("；最坏：")
    if not separator or not average.startswith("平均："):
        return "expected 平均：…；最坏：…"
    problems = []
    reads = set()
    average_value = average.removeprefix("平均：")
    if average_value.strip() not in {"同上", "同左", "—", "未建立"}:
        problem = cost_cell_problem(average_value, symbols, reads)
        if problem:
            problems.append("average: " + problem)
    if worst.strip() not in {"同上", "同左"}:
        problem = cost_cell_problem(worst, symbols, reads, allow_dash=False)
        if problem:
            problems.append("worst: " + problem)
    if used is not None and not problems:
        used.update(reads)
    return "; ".join(problems) if problems else None


def valid_bound_cell(cell: str, symbols: set[str]) -> bool:
    return bound_cell_problem(cell, symbols) is None


def frequency_cell_problem(
    cell: str, symbols: set[str] | None, used: set[str] | None = None, input_pairs: set[str] | None = None,
) -> str | None:
    problems = []
    reads = set()
    pairs = CPU_ATTRIBUTE_REFERENCE.findall(cell)
    for pair in pairs:
        if symbols is not None and pair not in (input_pairs or ()):
            problems.append(f"unknown CPU input attribute: {pair}")
        reads.add(pair)
    cell = CPU_ATTRIBUTE_REFERENCE.sub(" ", cell)
    if pairs and not cell.strip():
        return "expected a frequency for the cited CPU input attribute"
    expressions = MATH_SPAN.findall(cell)
    prose = MATH_SPAN.sub(" ", cell)
    prose = re.sub(r"(?<![A-Za-z0-9_])[AP]\d+-L\d+(?:[–—-](?:L)?\d+)?(?![A-Za-z0-9_])", " ", prose)
    expressions.extend(BARE_MATH.findall(prose))
    for expression in expressions:
        expression = expression.strip()
        problem = math_expression_problem(o_expression(expression) or expression, symbols, reads)
        if problem:
            problems.append(problem)
    if used is not None and not problems:
        used.update(reads)
    return "; ".join(problems) if problems else None


def valid_frequency_cell(cell: str, symbols: set[str]) -> bool:
    return frequency_cell_problem(cell, symbols) is None


def valid_gpu_shape(cell: str) -> bool:
    if not cell:
        return True
    value = cell.removeprefix("$").removesuffix("$") if cell.startswith("$") and cell.endswith("$") else cell
    if not value.startswith("(") or not value.endswith(")") or "$" in value:
        return False
    body = value[1:-1].strip()
    if not body:
        return True
    closing = {"(": ")", "[": "]", "{": "}"}
    stack = []
    start = 0
    for index, char in enumerate(body):
        if char in closing:
            stack.append(closing[char])
        elif char in ")]}":
            if not stack or stack.pop() != char:
                return False
        elif char == "," and not stack:
            if not body[start:index].strip():
                return False
            start = index + 1
    return not stack and start > 0


def parse_variable_table(
    lines: list[str],
    position: int,
    symbols: set[str] | None,
    section: Section,
    line_offset: int,
    expected_header: list[str],
    cpu_attributes: list[CpuAttribute],
    is_input: bool,
    declarations: list[tuple[int, str]] | None = None,
) -> tuple[int | None, list[Issue]]:
    issues = []
    position = skip_blank_lines(lines, position)
    if position + 2 >= len(lines):
        issue = Issue("VARIABLE_TABLE", line_offset + position, "missing table", section)
        return None, [issue]
    header = table_cells(lines[position])
    separator = table_cells(lines[position + 1])
    if header != expected_header:
        issue = Issue("VARIABLE_HEADER", line_offset + position, "expected " + "|".join(expected_header), section)
        return None, [issue]
    if separator is None or len(separator) != len(header):
        issue = Issue("VARIABLE_SEPARATOR", line_offset + position + 1, "column count differs from header", section)
        return None, [issue]
    if any(re.fullmatch(r":?-{3,}:?", cell) is None for cell in separator):
        issue = Issue("VARIABLE_SEPARATOR", line_offset + position + 1, "invalid separator", section)
        return None, [issue]
    position += 2
    row_count = 0
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) != len(header):
            issues.append(Issue(
                "VARIABLE_ROW",
                line_offset + position,
                "column count differs from header",
                section,
            ))
            position += 1
            continue
        if header == GPU_VARIABLE_HEADER:
            _, _, cpu, gpu, semantics = cells
            attributes = parse_cpu_attributes(cpu, cells[1], line_offset + position, is_input)
            if attributes is None:
                issues.append(Issue("CPU_ATTRIBUTE", line_offset + position, "expected KEY：VALUE pairs", section))
            else:
                cpu_attributes.extend(attributes)
                if symbols is not None:
                    for attribute in attributes:
                        symbols.update(attribute.symbols)
            if not valid_gpu_shape(gpu):
                issues.append(Issue("GPU_SHAPE", line_offset + position, "expected a shape tuple or blank cell", section))
            elif symbols is not None:
                symbols.update(math_identifiers(gpu))
            if SEMANTIC_SCALE.search(semantics):
                issues.append(Issue(
                    "SEMANTIC_SCALE", line_offset + position, "scale declared in the semantics column", section,
                ))
        if declarations is not None:
            declarations.append((line_offset + position, cells[1]))
        row_count += 1
        position += 1
    if not row_count:
        issues.append(Issue("VARIABLE_TABLE", line_offset + position, "missing rows", section))
        return None, issues
    return position, issues


def parse_code_fence(
    lines: list[str],
    position: int,
    language: str,
) -> tuple[list[str], int] | None:
    position = skip_blank_lines(lines, position)
    if position >= len(lines):
        return None
    opening = re.fullmatch(
        rf"\s*(`{{3,}}|~{{3,}})[ \t]*{re.escape(language)}[ \t]*",
        lines[position],
    )
    if opening is None:
        return None
    marker = opening.group(1)
    closing = re.compile(
        rf"\s*{re.escape(marker[0])}{{{len(marker)},}}[ \t]*",
    )
    end = position + 1
    while end < len(lines) and closing.fullmatch(lines[end]) is None:
        end += 1
    if end == len(lines):
        return None
    return lines[position + 1:end], end + 1


def parse_complexity_table(
    lines: list[str],
    position: int,
    symbols: set[str],
    section: Section,
    line_offset: int,
    cpu_attributes: list[CpuAttribute],
    noninput_symbols: set[str],
) -> tuple[int | None, list[Issue]]:
    issues = []
    position = skip_blank_lines(lines, position)
    has_complexity_title = position < len(lines) and re.match(
        r"^\*\*A\d+ 逐操作复杂度表\*\*",
        lines[position].strip(),
    )
    if has_complexity_title:
        position = skip_blank_lines(lines, position + 1)
    if position + 2 >= len(lines):
        issue = Issue("COMPLEXITY_TABLE", line_offset + position, "missing table", section)
        return None, [issue]
    header = table_cells(lines[position])
    if header != COMPLEXITY_HEADER:
        has_intervening_content = has_complexity_title and header is None
        code = "COMPLEXITY_CONTENT" if has_intervening_content else "COMPLEXITY_HEADER"
        message = "content between complexity title and table" if has_intervening_content else "unexpected five-column header"
        issues.append(Issue(
            code,
            line_offset + position,
            message,
            section,
        ))
        if header is None or len(header) != 5:
            return None, issues
    separator = table_cells(lines[position + 1])
    if separator is None or len(separator) != 5:
        issues.append(Issue(
            "COMPLEXITY_SEPARATOR",
            line_offset + position + 1,
            "expected five columns",
            section,
        ))
    elif any(re.fullmatch(r":?-{3,}:?", cell) is None for cell in separator):
        issues.append(Issue(
            "COMPLEXITY_SEPARATOR",
            line_offset + position + 1,
            "invalid separator",
            section,
        ))
    position += 2
    row_count = 0
    used = set()
    used_noninput = set()
    input_pairs = {attr.pair for attr in cpu_attributes if attr.is_input}
    noninput_refs = noninput_symbols | {attr.pair for attr in cpu_attributes if not attr.is_input}
    declared_refs = symbols | input_pairs | noninput_refs
    checks = (
        ("COST_CELL", cost_cell_problem),
        ("FREQUENCY_CELL", partial(frequency_cell_problem, input_pairs=input_pairs)),
        ("BOUND_CELL", bound_cell_problem),
        ("BOUND_CELL", bound_cell_problem),
    )
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) != 5:
            issues.append(Issue(
                "COMPLEXITY_ROW",
                line_offset + position,
                "expected five cells",
                section,
            ))
            position += 1
            continue
        for cell, (code, check) in zip(cells[1:], checks):
            problem = check(cell, symbols, used)
            if problem:
                issues.append(Issue(code, line_offset + position, problem, section))
                if noninput_refs:
                    # Count declared reads despite their source error. An undeclared
                    # name still prevents the cell from covering input attributes.
                    reads = set()
                    check(cell, None, reads)
                    if reads <= declared_refs:
                        used.update(reads)
                    else:
                        used_noninput.update(reads & noninput_refs)
        row_count += 1
        position += 1
    if not row_count:
        issues.append(Issue("COMPLEXITY_TABLE", line_offset + position, "missing rows", section))
        return None, issues
    used_noninput.update(used)
    for attr in cpu_attributes:
        references = used if attr.is_input else used_noninput
        if attr.pair in references:
            continue
        missing = (attr.symbols or {attr.pair}) - references
        if missing:
            issues.append(Issue(
                "UNUSED_CPU_ATTRIBUTE", attr.line,
                f"{attr.field} {attr.pair}: not used in complexity: {', '.join(sorted(missing))}", section,
            ))
    return position, issues


PSEUDOCODE_LABEL = re.compile(r"^[\w][\w \t-]*[：:]")
PSEUDOCODE_NOTE = re.compile(r"(?:^|\s)(?:▷|//|#|(?:输入|输出|前提|约定|说明|Input|Output|Note)\s*[：:])", re.I)
QUOTED_TEXT = re.compile(r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""")


def pseudocode_header(
    lines: list[str], algorithm: str, section: Section, fence_line: int,
) -> tuple[int, list[str], list[Issue]]:
    issues = []
    code = []
    start = skip_blank_lines(lines, 0)
    index = start
    signature = ""
    if index < len(lines):
        signature = lines[index].strip()
        index += 1
        while signature.count("(") > signature.count(")") and index < len(lines):
            part = lines[index].strip()
            if not lines[index][:1].isspace() or not part or PSEUDOCODE_LABEL.match(part):
                break
            signature += " " + part
            index += 1
    signature, caller_mark, caller = signature.partition("Called by:")
    signature = signature.rstrip()
    parameters = re.fullmatch(rf"Algorithm {algorithm}:\s*\w+\((.*)\)", QUOTED_TEXT.sub('""', signature))
    depth = 0
    if parameters:
        for char in parameters[1]:
            depth += (char == "(") - (char == ")")
            if depth < 0:
                break
    if parameters and depth == 0 and not PSEUDOCODE_NOTE.search(parameters[1]):
        code.append(signature)
    else:
        issues.append(Issue("PSEUDOCODE_HEADER", fence_line + 1 + start, f"expected Algorithm {algorithm}", section))

    index = skip_blank_lines(lines, index)
    if not caller_mark and index < len(lines) and lines[index].strip().startswith("Called by:"):
        _, caller_mark, caller = lines[index].strip().partition("Called by:")
        index += 1
    if (caller_mark and not caller.strip()) or (not caller_mark and algorithm not in {"P0", "A0"}):
        issues.append(Issue("PSEUDOCODE_HEADER", fence_line + index, "expected nonempty Called by", section))
    elif caller_mark and re.search(r"[：:]", caller):
        issues.append(Issue("PSEUDOCODE_HEADER", fence_line + index, "unexpected field after Called by", section))

    return index, code, issues


def pseudocode_structure(
    lines: list[str], algorithm: str, section: Section, fence_line: int,
) -> tuple[list[str], list[Issue]]:
    """Only the signature and operations can establish that a variable is used."""
    index, code, issues = pseudocode_header(lines, algorithm, section, fence_line)
    operation_count = 0
    open_groups = 0
    previous = ""
    for offset in range(index, len(lines)):
        raw = lines[offset]
        content = raw.strip()
        if not content:
            previous = ""
            open_groups = 0
            continue
        number = re.fullmatch(r"([0-9]+)[ \t]+(.+)", content)
        if number:
            operation_count += 1
            if number[1] != str(operation_count):
                issues.append(Issue("PSEUDOCODE_NUMBER", fence_line + 1 + offset, f"expected {operation_count}", section))
            content = number[2].strip()
            open_groups = 0
        line = fence_line + 1 + offset
        syntax = QUOTED_TEXT.sub('""', content)
        if number:
            operation = re.match(r"(?:if|else|while|for|return|break|continue|error|assert)\b|[\w.]+\s*\(", syntax)
            valid = operation or "←" in syntax
        else:
            operators = "←+-−*/×÷∪∩=≤≥≠·"
            continuation = open_groups > 0 or previous.endswith(tuple(operators + ",")) or syntax[0] in operators
            continuation = continuation or re.match(r"(?:and|or|for each)\b", syntax)
            valid = raw[:1].isspace() and previous and continuation
        if not valid or PSEUDOCODE_LABEL.match(syntax) or PSEUDOCODE_NOTE.search(syntax):
            issues.append(Issue("PSEUDOCODE_CONTENT", line, "expected a pseudocode operation: " + content, section))
            previous = ""
            open_groups = 0
            continue
        code.append(content)
        open_groups += sum(syntax.count(c) for c in "([{") - sum(syntax.count(c) for c in ")]}")
        previous = syntax
    if not 1 <= operation_count <= 30:
        issues.append(Issue("PSEUDOCODE", fence_line, f"expected 1..30 operations, got {operation_count}", section))
    return code, issues


def algorithm_section_issues(
    segment: str,
    section: Section,
    algorithm: str,
    symbols: set[str] | None = None,
    allow_sequence: bool = False,
    require_complexity: bool = False,
    require_pseudocode_symbols: bool = False,
) -> list[Issue]:
    issues = []
    declarations = []
    cpu_attributes = []
    noninput_symbols = set()
    lines = segment.splitlines()
    line_offset = section.line
    heading = f"{'#' * section.level} {section.title}"
    if not lines or lines[0].strip() != heading:
        return [Issue("SECTION_HEADING", line_offset, "unexpected heading", section)]
    position = skip_blank_lines(lines, 1)
    introduction_start = position
    while position < len(lines) and lines[position].strip() != "**输入变量表**":
        position += 1
    if position == len(lines):
        return [Issue("VARIABLE_TABLE", line_offset + position, "missing 输入变量表", section)]
    introduction = [
        line for line in lines[introduction_start:position] if line.strip()
    ]
    if len(introduction) != 1:
        issues.append(Issue(
            "INTRODUCTION",
            line_offset + introduction_start,
            "expected exactly one source line",
            section,
        ))
    else:
        introduction_line = introduction[0].strip()
        if HEADING.match(introduction_line) or FENCE.match(introduction_line):
            issues.append(Issue(
                "INTRODUCTION",
                line_offset + introduction_start,
                "heading or fence is not an introduction",
                section,
            ))
        if introduction_line.startswith("|") or re.match(r"^(?:[-+*]|\d+[.)])\s", introduction_line):
            issues.append(Issue(
                "INTRODUCTION",
                line_offset + introduction_start,
                "table or list is not an introduction",
                section,
            ))
        if introduction_line.startswith("**") and introduction_line.endswith("**"):
            issues.append(Issue(
                "INTRODUCTION",
                line_offset + introduction_start,
                "bold block is not an introduction",
                section,
            ))
    for table_index, title in enumerate(("输入变量表", "输出变量表", "中间变量表")):
        if position >= len(lines) or lines[position].strip() != f"**{title}**":
            issues.append(Issue("VARIABLE_TABLE", line_offset + position, f"missing {title}", section))
            return issues
        table_symbols = symbols if table_index == 0 else noninput_symbols
        table_end, table_issues = parse_variable_table(
            lines,
            position + 1,
            table_symbols,
            section,
            line_offset,
            GPU_VARIABLE_HEADER if algorithm.startswith("A") else VARIABLE_HEADER,
            cpu_attributes,
            table_index == 0,
            declarations if require_pseudocode_symbols else None,
        )
        issues.extend(table_issues)
        if table_end is None:
            return issues
        position = skip_blank_lines(lines, table_end)
    diagram_types = set()
    while position < len(lines):
        title = re.fullmatch(
            rf"\*\*{algorithm}.+(流程图|时序图).*",
            lines[position].strip(),
        )
        if title is None:
            break
        diagram_type = title.group(1)
        if diagram_type in diagram_types:
            issues.append(Issue("DIAGRAM", line_offset + position, "duplicate diagram type", section))
        if diagram_type == "时序图" and not allow_sequence:
            issues.append(Issue("DIAGRAM", line_offset + position, "sequence diagram not allowed", section))
        diagram_types.add(diagram_type)
        diagram = parse_code_fence(lines, position + 1, "mermaid")
        if diagram is None:
            issues.append(Issue("DIAGRAM", line_offset + position, "missing Mermaid block", section))
            return issues
        first_line = next((line.strip() for line in diagram[0] if line.strip()), "")
        expected = "flowchart" if diagram_type == "流程图" else "sequenceDiagram"
        if re.match(rf"^{expected}(?:\s|$)", first_line) is None:
            issues.append(Issue("DIAGRAM", line_offset + position, f"expected {expected}", section))
        position = skip_blank_lines(lines, diagram[1])
    pseudocode_line = line_offset + position
    pseudocode = parse_code_fence(lines, position, "text")
    if pseudocode is None:
        issues.append(Issue("PSEUDOCODE", pseudocode_line, "missing text block", section))
        return issues
    body, position = pseudocode
    code, structure_issues = pseudocode_structure(body, algorithm, section, pseudocode_line)
    issues.extend(structure_issues)
    if require_pseudocode_symbols:
        issues.extend(pseudocode_symbol_issues(declarations, code, section))
    position = skip_blank_lines(lines, position)
    if require_complexity:
        table_end, table_issues = parse_complexity_table(
            lines,
            position,
            symbols or set(),
            section,
            line_offset,
            cpu_attributes,
            noninput_symbols,
        )
        issues.extend(table_issues)
        if table_end is None:
            return issues
        position = skip_blank_lines(lines, table_end)
    if position != len(lines):
        issues.append(Issue("TRAILING_CONTENT", line_offset + position, "content after final block", section))
    return issues


def naive_detail_issues(
    text: str,
    chapter: Section,
    next_chapter_line: int,
) -> list[Issue]:
    lines = text.splitlines(keepends=True)
    children = chapter.children
    issues = []
    first_child_line = children[0].line if children else next_chapter_line
    prefix = lines[chapter.line - 1:first_child_line - 1]
    if any(line.strip() for line in prefix[1:]):
        issues.append(Issue("CHAPTER_STRUCTURE", chapter.line, "content outside subsections", chapter))
    if not children:
        issues.append(Issue("CHAPTER_STRUCTURE", chapter.line, "missing subsections", chapter))
        return issues
    for expected, child in enumerate(children, start=1):
        title_pattern = rf"4\.{expected}(?:\s|$)"
        if child.level != 3 or re.match(title_pattern, child.title) is None:
            issues.append(Issue("SECTION_NUMBER", child.line, f"expected subsection 4.{expected}", chapter))
            continue
        end = children[expected].line if expected < len(children) else next_chapter_line
        segment = "".join(lines[child.line - 1:end - 1])
        issues.extend(algorithm_section_issues(segment, child, f"P{expected}"))
    return issues


def valid_call_topology(segment: str) -> bool:
    lines = segment.splitlines()
    if not lines or lines[0].strip() != f"## {REQUIRED_CHAPTERS[4]}":
        return False
    position = skip_blank_lines(lines, 1)
    if position >= len(lines) or lines[position].strip() != "**调用拓扑**：":
        return False
    topology = parse_code_fence(lines, position + 1, "text")
    if topology is None:
        return False
    body, position = topology
    first_line = next((line.strip() for line in body if line.strip()), "")
    if not first_line.startswith("Algorithm A0"):
        return False
    return skip_blank_lines(lines, position) == len(lines)


def engineering_issues(
    text: str,
    chapter: Section,
    next_chapter_line: int,
) -> list[Issue]:
    lines = text.splitlines(keepends=True)
    children = chapter.children
    issues = []
    if not children:
        return [Issue("CHAPTER_STRUCTURE", chapter.line, "missing subsections", chapter)]
    prefix = "".join(lines[chapter.line - 1:children[0].line - 1])
    if not valid_call_topology(prefix):
        issues.append(Issue("TOPOLOGY", chapter.line, "invalid call topology", chapter))
    for expected, child in enumerate(children):
        title_pattern = rf"5\.{expected}(?:\s|$)"
        if child.level != 3 or re.match(title_pattern, child.title) is None:
            issues.append(Issue("SECTION_NUMBER", child.line, f"expected subsection 5.{expected}", chapter))
            continue
        end = children[expected + 1].line if expected + 1 < len(children) else next_chapter_line
        segment = "".join(lines[child.line - 1:end - 1])
        issues.extend(algorithm_section_issues(
            segment,
            child,
            f"A{expected}",
            symbols=set(),
            allow_sequence=True,
            require_complexity=True,
            require_pseudocode_symbols=True,
        ))
    return issues


def canonical_variable(value: str) -> str:
    math_spans = MATH_SPAN.findall(value)
    symbol = math_spans[0] if math_spans else value.strip()
    symbol = symbol.split("=", 1)[0]
    for name, glyph in LATEX_SYMBOLS.items():
        symbol = symbol.replace("\\" + name, glyph)
    return symbol.strip().strip("$`").replace(" ", "").replace("\\{", "{").replace("\\}", "}")


STYLE_COMMAND = re.compile(
    r"\\(widehat|widetilde|mathcal|mathbb|mathbf)\s*\{?\s*([A-Za-z])\s*\}?",
)
SUBSCRIPT_RUN = re.compile(r"[₀₁₂₃₄₅₆₇₈₉]+")
SUBSCRIPT_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def variable_symbol_parts(value: str) -> list[str]:
    value = canonical_variable(value)
    parts = []
    start = 0
    depth = 0
    for index, character in enumerate(value):
        if character in "([{":
            depth += 1
        elif character in ")]}":
            depth = max(0, depth - 1)
        elif character == "," and depth == 0:
            parts.append(value[start:index])
            start = index + 1
    parts.append(value[start:])
    return [
        re.split(r"\\in\b|∈", part, maxsplit=1)[0].strip()
        for part in parts
        if part.strip()
    ]


def normalize_pseudocode_text(value: str) -> str:
    for name, glyph in PSEUDOCODE_LATEX_SYMBOLS.items():
        value = value.replace("\\" + name, glyph)
    value = STYLE_COMMAND.sub(lambda match: f"{match.group(1)}_{match.group(2)}", value)
    value = value.replace("^\\downarrow", "↓").replace("^\\uparrow", "↑")
    value = value.replace("\\downarrow", "↓").replace("\\uparrow", "↑")
    value = value.replace("\\_", "_")
    value = value.replace("\\left", "").replace("\\right", "")
    for command in ("lvert", "rvert", "vert"):
        value = value.replace("\\" + command, "|")
    for command in ("lVert", "rVert", "Vert"):
        value = value.replace("\\" + command, "‖")
    value = value.replace("{", "").replace("}", "")
    value = SUBSCRIPT_RUN.sub(
        lambda match: "_" + match.group(0).translate(SUBSCRIPT_DIGITS),
        value,
    )
    styled = []
    for character in value:
        name = unicodedata.name(character, "")
        plain = unicodedata.normalize("NFKD", character)
        style = None
        if "MATHEMATICAL" in name and re.fullmatch(r"[A-Za-z]", plain):
            if "SCRIPT" in name:
                style = "mathcal"
            elif "DOUBLE-STRUCK" in name:
                style = "mathbb"
            elif "BOLD" in name:
                style = "mathbf"
        styled.append(f"{style}_{plain}" if style else character)
    value = unicodedata.normalize("NFKD", "".join(styled))
    value = re.sub(r"([A-Za-z])\u0302", r"widehat_\1", value)
    return re.sub(r"([A-Za-z])\u0303", r"widetilde_\1", value)


def pseudocode_symbol_issues(
    declarations: list[tuple[int, str]],
    body: list[str],
    section: Section,
) -> list[Issue]:
    issues = []
    normalized_body = normalize_pseudocode_text("\n".join(body))
    for line, declaration in declarations:
        for symbol in variable_symbol_parts(declaration):
            normalized = normalize_pseudocode_text(symbol).replace(" ", "")
            if not normalized:
                continue
            pattern = rf"(?<![^\W\d]){re.escape(normalized)}(?![\w])"
            if re.search(pattern, normalized_body) is None:
                issues.append(Issue(
                    "PSEUDOCODE_SYMBOL",
                    line,
                    f"not used in pseudocode: {symbol}",
                    section,
                ))
    return issues


def variable_rows(lines: list[str], title: str, expected_header: list[str]) -> Iterator[list[str]]:
    try:
        position = lines.index(f"**{title}**")
    except ValueError:
        return
    position = skip_blank_lines(lines, position + 1)
    if position + 1 >= len(lines):
        return
    header = table_cells(lines[position])
    if header != expected_header:
        return
    position += 2
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) == len(header):
            yield cells
        position += 1


def variable_table_symbols(lines: list[str], title: str, header: list[str]) -> list[str]:
    return [canonical_variable(cells[1]) for cells in variable_rows(lines, title, header)]


def gpu_shape_fields(lines: list[str]) -> set[str]:
    fields = set()
    for title in ("输入变量表", "输出变量表", "中间变量表"):
        for cells in variable_rows(lines, title, GPU_VARIABLE_HEADER):
            if cells[3] and valid_gpu_shape(cells[3]):
                fields.add(normalize_pseudocode_text(canonical_variable(cells[1])).replace(" ", ""))
    return fields


def algorithm_io_maps(
    lines: list[str],
    naive_main: Section,
    naive_details: Section,
    engineering: Section,
) -> dict[str, dict[str, object]]:
    main_lines = lines[naive_main.line - 1:naive_details.line - 1]
    maps = {
        "P0": {
            "input": variable_table_symbols(main_lines, "输入变量表", VARIABLE_HEADER),
            "output": variable_table_symbols(main_lines, "输出变量表", VARIABLE_HEADER),
        }
    }
    signatures = {}
    operations = {}
    chapter_spans = [("P", naive_details), ("A", engineering)]
    for prefix, chapter in chapter_spans:
        header = GPU_VARIABLE_HEADER if prefix == "A" else VARIABLE_HEADER
        for expected, section in enumerate(chapter.children):
            end = (
                chapter.children[expected + 1].line
                if expected + 1 < len(chapter.children)
                else len(lines) + 1
            )
            section_lines = lines[section.line - 1:end - 1]
            number = expected if prefix == "A" else expected + 1
            if prefix == "A":
                algorithm = f"A{number}"
                code = re.search(rf"^```text\s*\nAlgorithm {algorithm}:\s*(\w+)\s*\(.*?^\s*1\s+(.*?)^```[ \t]*$",
                                 "\n".join(section_lines), re.M | re.S)
                if code:
                    signatures[algorithm] = code[1]
                    operations[algorithm] = set(re.findall(r"(?<!\w)(\w+)\s*\(", code[2]))
            maps[f"{prefix}{number}"] = {
                "input": variable_table_symbols(section_lines, "输入变量表", header),
                "output": variable_table_symbols(section_lines, "输出变量表", header),
                "shapes": gpu_shape_fields(section_lines),
            }
    if engineering.children:
        topology = lines[engineering.line:engineering.children[0].line - 1]
        for line in topology:
            edge = re.search(r"\bAlgorithm (A\d+)\b.*?[（(](A\d+)-L\d+", line)
            if edge:
                child, parent = edge.groups()
                if child != parent and signatures.get(child) in operations.get(parent, ()):
                    maps[parent].setdefault("children", set()).add(child)
    return maps


def parse_algorithm_list(value: str) -> list[str] | None:
    if re.fullmatch(r"[PA]\d+(?:/[PA]\d+)*", value.strip()) is None:
        return None
    return value.strip().split("/")


def variable_line_symbol(line: str) -> str | None:
    if not line.startswith("    - "):
        return None
    content = line[6:]
    if "=" not in content:
        return None
    symbol, value = content.split("=", 1)
    if not value.strip():
        return None
    return canonical_variable(symbol)


def compare_variable_lines(
    variable_lines: list[tuple[int, str]],
    symbols: list[str],
    code: str,
    section: Section,
) -> list[Issue]:
    issues = []
    for index, symbol in enumerate(symbols):
        if index >= len(variable_lines):
            line = variable_lines[-1][0] if variable_lines else section.line
            issues.append(Issue(code, line, f"missing variable: {symbol}", section))
            continue
        line, content = variable_lines[index]
        actual = variable_line_symbol(content)
        if actual != symbol:
            expected = f"expected {symbol}"
            issues.append(Issue(code, line, expected, section))
    for line, content in variable_lines[len(symbols):]:
        issues.append(Issue(code, line, f"unexpected variable line: {content.strip()}", section))
    return issues


def joined_symbols(
    algorithms: list[str],
    io_maps: dict[str, dict[str, object]],
    kind: str,
) -> list[str]:
    symbols = []
    for name in algorithms:
        for symbol in io_maps[name][kind]:
            if symbol not in symbols:
                symbols.append(symbol)
    return symbols


def touchstone_issues(
    lines: list[str],
    start: int,
    section: Section,
    io_maps: dict[str, dict[str, object]],
) -> tuple[int, list[Issue]]:
    issues = []
    line_offset = section.line
    title = lines[start]
    if re.fullmatch(r"- \*\*金\d+\*\*", title) is None:
        issues.append(Issue("TOUCHSTONE_TITLE", line_offset + start, "expected 金n on one line", section))
    position = start + 1
    if position >= len(lines) or not lines[position].startswith("  - **杀伤**："):
        issues.append(Issue("TOUCHSTONE_KILL", line_offset + position, "missing 杀伤", section))
        return position, issues
    position += 1
    expected_algorithms = None
    if position >= len(lines) or not lines[position].startswith("  - **期望**："):
        issues.append(Issue("EXPECTED_HEADER", line_offset + position, "missing 期望", section))
        return position, issues
    expected_algorithms = parse_algorithm_list(lines[position].removeprefix("  - **期望**："))
    if expected_algorithms is None:
        issues.append(Issue("EXPECTED_HEADER", line_offset + position, "invalid A/P algorithm list", section))
    position += 1
    expected_lines = []
    while position < len(lines):
        stripped = lines[position].strip()
        if not stripped:
            position += 1
            continue
        if lines[position].startswith("  - **输入**：") or re.match(r"(?:6\.\d+|- \*\*金\d+)", stripped):
            break
        expected_lines.append((line_offset + position, lines[position]))
        position += 1
    position = skip_blank_lines(lines, position)
    input_algorithms = None
    if position >= len(lines) or not lines[position].startswith("  - **输入**："):
        issues.append(Issue("INPUT_HEADER", line_offset + position, "missing 输入", section))
        return position, issues
    input_algorithms = parse_algorithm_list(lines[position].removeprefix("  - **输入**："))
    if input_algorithms is None:
        issues.append(Issue("INPUT_HEADER", line_offset + position, "invalid A/P algorithm list", section))
    position += 1
    input_lines = []
    while position < len(lines):
        stripped = lines[position].strip()
        if not stripped:
            position += 1
            continue
        if re.match(r"(?:6\.\d+|- \*\*金\d+)", stripped):
            break
        input_lines.append((line_offset + position, lines[position]))
        position += 1
    if (
        expected_algorithms is not None
        and input_algorithms is not None
        and expected_algorithms != input_algorithms
    ):
        issues.append(Issue("ALGORITHM_MISMATCH", line_offset + start, "期望与输入的算法列表不一致", section))
    algorithms = expected_algorithms or input_algorithms or []
    unknown = [name for name in algorithms if name not in io_maps]
    for name in unknown:
        issues.append(Issue("ALGORITHM", line_offset + start, f"unknown algorithm: {name}", section))
    if expected_algorithms is not None and not unknown:
        symbols = joined_symbols(expected_algorithms, io_maps, "output")
        issues.extend(compare_variable_lines(expected_lines, symbols, "EXPECTED_OUTPUT", section))
    if input_algorithms is not None and not unknown:
        symbols = joined_symbols(input_algorithms, io_maps, "input")
        issues.extend(compare_variable_lines(input_lines, symbols, "INPUT", section))
    return position, issues


SHAPE_READERS = {"shape", "shapes"}
FORMULA_OPERATIONS = {
    "abs", "min", "max", "sum", "prod", "len", "ceil", "floor", "sqrt",
    "map", "zip", "tuple", "sorted", "filter", "filterfalse", "reduce", "accumulate", "bisect_left",
}
EXPRESSION_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Load, ast.Slice,
    ast.Subscript, ast.Tuple, ast.List, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.And, ast.Or, ast.Not, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)


def resource_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and re.fullmatch(r"A\d+", node.value.id):
        return f"{node.value.id}.{node.attr}"
    return None


def shape_expression_problem(
    expression: str, shapes: set[str], formulas: dict[str, int | None], parameters: set[str],
    used_shapes: set[str],
) -> str | None:
    if "#" in expression:
        return "expected a single arithmetic expression"
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError):
        return "expected a single arithmetic expression"
    reads = set()
    pending = [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.Call):
            name = resource_name(node.func)
            if name is None or node.keywords:
                return "expected a named formula or a standard operation"
            if name in SHAPE_READERS:
                operand = ast.unparse(node.args[0]).replace(" ", "") if len(node.args) == 1 else None
                if operand not in shapes:
                    return "shape operand must have a declared GPU tensor shape"
                reads.add(operand)
                continue
            if name not in FORMULA_OPERATIONS and (name not in formulas or formulas[name] != len(node.args)):
                return f"unknown formula or incorrect number of arguments: {name}"
            for index, arg in enumerate(node.args):
                callback = (index == 0 and name in ("map", "filter", "filterfalse", "reduce")) or (
                    index == 1 and name == "accumulate"
                )
                if callback:
                    target = resource_name(arg)
                    if target in FORMULA_OPERATIONS or formulas.get(target) is not None:
                        continue
                    return "expected a proven formula function or standard operation"
                pending.append(arg)
            continue
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = resource_name(node)
            if name not in parameters and (name not in formulas or formulas[name] is not None):
                return f"undeclared resource operand: {ast.unparse(node)}"
            continue
        elif isinstance(node, ast.Constant):
            if type(node.value) not in (int, float):
                return "expected a numeric constant"
        elif not isinstance(node, EXPRESSION_NODES):
            return f"unsupported resource operation: {type(node).__name__}"
        pending.extend(ast.iter_child_nodes(node))
    used_shapes.update(reads)
    return None


def resource_proof_formulas(
    lines: list[str], start: int, end: int, section: Section, shapes: set[str],
    imports: dict[str, int | None], used_shapes: set[str],
) -> tuple[dict[str, int | None], list[Issue]]:
    formulas = imports.copy()
    issues = []
    seen = set()
    prefix = lines[start].split()[0]
    has_formula = False
    for pos in range(start, end):
        line = lines[pos].strip()
        heading = re.match(r"^(6\.\d+)\s", line)
        problem = None
        if heading:
            number = heading[1]
            if not number.startswith(prefix) or number in seen:
                problem = "expected a unique proposition number in this resource proof"
            seen.add(number)
            has_formula = False
        if "`" in line:
            match = re.fullmatch(r"`(\w+)(?:\(([^()]*)\))?\s*=\s*(.+)`", line)
            if not match or has_formula:
                problem = "expected one formula definition per numbered proposition"
            else:
                name, args, expression = match.groups()
                params = [p.strip() for p in args.split(",")] if args else []
                reserved = shapes | formulas.keys() | FORMULA_OPERATIONS | SHAPE_READERS
                if not name.isidentifier() or name in reserved:
                    problem = f"invalid or duplicate resource formula: {name}"
                elif len(set(params)) != len(params) or any(not p.isidentifier() or p in reserved for p in params):
                    problem = "invalid or shadowed formula parameter"
                else:
                    problem = shape_expression_problem(expression, shapes, formulas, set(params), used_shapes)
                if not problem:
                    formulas[name] = len(params) if args is not None else None
            has_formula = True
        elif any(mark in line for mark in ("$", "=", "＝", r"\(", r"\[")):
            problem = "resource equations must use the single formula definition of the proposition"
        if problem:
            issues.append(Issue("RESOURCE_PROOF", section.line + pos, problem, section))
    return formulas, issues


def resource_formula_problem(
    cell: str, shapes: set[str], formulas: dict[str, int | None], used_shapes: set[str],
) -> str | None:
    if cell == "0":
        return None
    match = re.fullmatch(r"`([^`]+)`", cell)
    if match is None:
        return "expected a GPU shape expression or a reference to an earlier proof formula"
    if match.group(1).strip().isdecimal():
        return "literal byte count"
    return shape_expression_problem(match[1], shapes, formulas, set(), used_shapes)


def parse_resource_peak_table(
    lines: list[str],
    start: int,
    section: Section,
    shapes: set[str],
    formulas: dict[str, int | None],
    used_shapes: set[str],
) -> tuple[int, list[Issue]]:
    issues = []
    line_offset = section.line
    if table_cells(lines[start]) != RESOURCE_HEADER:
        issues.append(Issue(
            "RESOURCE_HEADER", line_offset + start,
            "expected 操作（来源行）|存活字段列表|额外开销|行内峰值", section,
        ))
        return start + 1, issues
    separator = table_cells(lines[start + 1]) if start + 1 < len(lines) else None
    if separator is None or len(separator) != 4:
        issues.append(Issue(
            "RESOURCE_SEPARATOR", line_offset + start + 1,
            "expected four columns", section,
        ))
        return start + 1, issues
    position = start + 2
    row_count = 0
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) != 4:
            issues.append(Issue(
                "RESOURCE_ROW", line_offset + position,
                "expected four cells", section,
            ))
            position += 1
            continue
        live = cells[1]
        if live != "无":
            match = re.fullmatch(r"\$([^$]+)\$", live)
            names = "|".join(re.escape(name) for name in shapes)
            listed = normalize_pseudocode_text(match[1]).replace(" ", "") if match else ""
            if not names or not re.fullmatch(rf"(?:{names})(?:,(?:{names}))*", listed):
                issues.append(Issue(
                    "LIVE_FIELD", line_offset + position,
                    f"expected live GPU tensor fields: {live}", section,
                ))
        for column in (2, 3):
            problem = resource_formula_problem(cells[column], shapes, formulas, used_shapes)
            if problem:
                code = "RESOURCE_LITERAL" if problem == "literal byte count" else "RESOURCE_SYMBOL"
                issues.append(Issue(
                    code, line_offset + position, problem, section,
                ))
        row_count += 1
        position += 1
    if not row_count:
        issues.append(Issue(
            "RESOURCE_TABLE", line_offset + start, "missing resource rows", section,
        ))
    return position, issues


def parse_compute_table(
    lines: list[str],
    start: int,
    section: Section,
) -> tuple[int, list[Issue]]:
    issues = []
    line_offset = section.line
    if start >= len(lines) or table_cells(lines[start]) != COMPUTE_HEADER:
        issues.append(Issue(
            "COMPUTE_HEADER", line_offset + start,
            "expected 操作（来源行）|详细计算|汇总", section,
        ))
        return start + 1, issues
    separator = table_cells(lines[start + 1]) if start + 1 < len(lines) else None
    if separator is None or len(separator) != 3:
        issues.append(Issue(
            "COMPUTE_SEPARATOR", line_offset + start + 1,
            "expected three columns", section,
        ))
        return start + 1, issues
    position = start + 2
    row_count = 0
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) != 3:
            issues.append(Issue(
                "COMPUTE_ROW", line_offset + position,
                "expected three cells", section,
            ))
            position += 1
            continue
        if INTEGER_TRIPLE.fullmatch(cells[2]) is None:
            issues.append(Issue(
                "COMPUTE_SUMMARY", line_offset + position,
                "expected an integer triple such as (1,2,3)", section,
            ))
        row_count += 1
        position += 1
    if not row_count:
        issues.append(Issue(
            "COMPUTE_TABLE", line_offset + start, "missing computation rows", section,
        ))
    return position, issues


def resource_touchstone_issues(
    lines: list[str],
    start: int,
    section: Section,
    io_maps: dict[str, dict[str, object]],
    algorithm: str,
    kind: str,
) -> tuple[int, list[Issue]]:
    issues = []
    line_offset = section.line
    if re.fullmatch(r"- \*\*金\d+\*\*", lines[start]) is None:
        issues.append(Issue(
            "RESOURCE_ORDER", line_offset + start, "expected 金n", section,
        ))
    position = start + 1
    if position >= len(lines) or not lines[position].startswith("  - **杀伤**："):
        issues.append(Issue(
            "TOUCHSTONE_KILL", line_offset + position, "missing 杀伤", section,
        ))
        return position, issues
    position += 1
    if position >= len(lines) or not lines[position].startswith("  - **期望**："):
        issues.append(Issue(
            "RESOURCE_EXPECTED", line_offset + position, "missing 期望", section,
        ))
        return position, issues
    expected = lines[position].removeprefix("  - **期望**：")
    if kind in {"minimum", "target"} and re.search(r"R=\d+字节", expected) is None:
        issues.append(Issue(
            "RESOURCE_EXPECTED", line_offset + position,
            "expected R=<integer>字节", section,
        ))
    if kind == "target" and "error=" not in expected:
        issues.append(Issue(
            "RESOURCE_EXPECTED", line_offset + position,
            "target resource requires error", section,
        ))
    if kind == "compute" and re.search(r"\(\d+,\d+,\d+\)", expected) is None:
        issues.append(Issue(
            "RESOURCE_EXPECTED", line_offset + position,
            "expected an integer triple", section,
        ))
    position += 1
    input_algorithms = None
    if position < len(lines) and lines[position].startswith("  - **输入**："):
        value = lines[position].removeprefix("  - **输入**：")
        input_algorithms = parse_algorithm_list(value)
    if input_algorithms != [algorithm]:
        issues.append(Issue(
            "INPUT_HEADER", line_offset + position,
            f"expected input algorithm {algorithm}", section,
        ))
    position += 1
    input_lines = []
    while position < len(lines):
        stripped = lines[position].strip()
        if re.match(r"- \*\*金\d+", stripped):
            break
        cells = table_cells(stripped)
        if cells and cells[0] == "操作（来源行）":
            break
        if stripped:
            input_lines.append((line_offset + position, lines[position]))
        position += 1
    if input_algorithms == [algorithm]:
        symbols = io_maps[algorithm]["input"]
        issues.extend(compare_variable_lines(input_lines, symbols, "INPUT", section))
    return position, issues


CHAPTER_SIX_FORBIDDEN = re.compile(
    r"^(?:[-+*]\s|\d+[.)]\s|\*\*|```|~~~|#{1,6}\s|>|!\[)",
)


def proof_paragraph_issues(
    lines: list[str],
    start: int,
    end: int,
    section: Section,
) -> list[Issue]:
    issues = []
    paragraph_start = False
    in_math = False
    seen_proof = True
    for position in range(start, end):
        stripped = lines[position].strip()
        if not stripped:
            paragraph_start = True
            continue
        if in_math:
            if stripped == "$$":
                in_math = False
                paragraph_start = False
            continue
        if stripped == "$$":
            if not seen_proof:
                issues.append(Issue(
                    "CHAPTER_SIX_CONTENT", section.line + position,
                    "display math must follow a numbered proof", section,
                ))
            in_math = True
            paragraph_start = False
            continue
        if paragraph_start:
            if re.match(r"^6\.\d+", stripped):
                seen_proof = True
            else:
                issues.append(Issue(
                    "CHAPTER_SIX_CONTENT", section.line + position,
                    "expected a numbered proof paragraph", section,
                ))
            paragraph_start = False
        elif CHAPTER_SIX_FORBIDDEN.match(stripped):
            issues.append(Issue(
                "CHAPTER_SIX_CONTENT", section.line + position,
                "only proof prose is allowed", section,
            ))
    return issues


def child_resource_formulas(
    lines: list[str], chapter: Section, end_line: int, io_maps: dict[str, dict[str, object]],
) -> dict[str, dict[str, int | None]]:
    # A caller can precede its callee. Publish only formulas whose operands have already resolved.
    imports = {algorithm: {} for algorithm in io_maps}
    callers = {}
    for parent, fields in io_maps.items():
        for child in fields.get("children", ()):
            callers.setdefault(child, []).append(parent)
    proofs = {}
    for index, section in enumerate(chapter.children):
        algorithm = f"A{index}"
        end = chapter.children[index + 1].line if index + 1 < len(chapter.children) else end_line
        body = lines[section.line - 1:end - 1]
        start = next((i for i, line in enumerate(body) if line.strip().startswith(f"6.{index}5 资源峰值。")), None)
        if algorithm in callers and start is not None and "资源峰值。N/A" not in body[start].replace(" ", ""):
            stop = next((i for i in range(start + 1, len(body)) if body[i].lstrip().startswith(("|", "- **金"))), len(body))
            proofs[algorithm] = body, start, stop, section
    pending = deque(proofs)
    while pending:
        child = pending.popleft()
        formulas, _ = resource_proof_formulas(*proofs[child], io_maps[child]["shapes"], imports[child], set())
        for parent in callers[child]:
            additions = {f"{child}.{key}": value for key, value in formulas.items()
                         if "." not in key and f"{child}.{key}" not in imports[parent]}
            if additions:
                imports[parent].update(additions)
                if parent in proofs and parent not in pending:
                    pending.append(parent)
    return imports


def resource_issues(
    lines: list[str],
    start: int,
    section: Section,
    io_maps: dict[str, dict[str, object]],
    algorithm: str,
    imports: dict[str, int | None],
) -> list[Issue]:
    issues = []
    shapes = io_maps[algorithm]["shapes"]
    if re.search(r"资源峰值。\s*N/A", lines[start]):
        if shapes:
            issues.append(Issue("RESOURCE_NA", section.line + start, "GPU tensor fields require a resource proof", section))
        issues.extend(proof_paragraph_issues(lines, start + 1, len(lines), section))
        for position in range(start + 1, len(lines)):
            stripped = lines[position].strip()
            if stripped.startswith("|") or re.match(r"- \*\*金\d+", stripped):
                issues.append(Issue(
                    "RESOURCE_NA", section.line + position,
                    "N/A resource block cannot contain tables or touchstones", section,
                ))
        return issues
    position = start + 1
    while position < len(lines) and not lines[position].lstrip().startswith("|"):
        if re.match(r"- \*\*金\d+", lines[position].strip()):
            return [Issue(
                "RESOURCE_ORDER", section.line + position,
                "resource proof must precede all resource touchstones", section,
            )]
        position += 1
    if position == len(lines):
        return [Issue(
            "RESOURCE_TABLE", section.line + start,
            "missing resource peak table after the proof", section,
        )]
    issues.extend(proof_paragraph_issues(lines, start + 1, position, section))
    used_shapes = set()
    formulas, formula_issues = resource_proof_formulas(lines, start, position, section, shapes, imports, used_shapes)
    issues.extend(formula_issues)
    while position < len(lines):
        position, table_issues = parse_resource_peak_table(
            lines, position, section, shapes, formulas, used_shapes,
        )
        issues.extend(table_issues)
        for name in sorted(shapes - used_shapes):
            issues.append(Issue(
                "UNUSED_GPU_SHAPE", section.line + start,
                f"{algorithm}: GPU tensor shape not read in the resource proof or peak table: {name}", section,
            ))
        for kind in ("minimum", "target", "compute"):
            position = skip_blank_lines(lines, position)
            if position >= len(lines) or re.fullmatch(
                r"- \*\*金\d+\*\*", lines[position],
            ) is None:
                issues.append(Issue(
                    "RESOURCE_ORDER", section.line + position,
                    f"expected {kind} resource touchstone", section,
                ))
                return issues
            position, touch_issues = resource_touchstone_issues(
                lines, position, section, io_maps, algorithm, kind,
            )
            issues.extend(touch_issues)
        position = skip_blank_lines(lines, position)
        position, compute_issues = parse_compute_table(lines, position, section)
        issues.extend(compute_issues)
        position = skip_blank_lines(lines, position)
        if position != len(lines):
            issues.append(Issue(
                "RESOURCE_ORDER", section.line + position,
                "unexpected content after the computation table", section,
            ))
        break
    return issues


def correctness_issues(
    text: str,
    chapter: Section,
    next_chapter_line: int,
    io_maps: dict[str, dict[str, object]],
) -> list[Issue]:
    lines = text.splitlines()
    children = chapter.children
    issues = []
    if not children:
        return [Issue("CHAPTER_STRUCTURE", chapter.line, "missing subsections", chapter)]
    if len(children) != sum(name.startswith("A") for name in io_maps):
        issues.append(Issue("CHAPTER_STRUCTURE", chapter.line, "expected a proof section per A algorithm", chapter))
    imports = child_resource_formulas(lines, chapter, next_chapter_line, io_maps)
    prefix = lines[chapter.line:children[0].line - 1]
    for offset, line in enumerate(prefix, chapter.line + 1):
        if line.strip():
            issues.append(Issue("CHAPTER_SIX_CONTENT", offset, line.strip(), chapter))
    for expected, section in enumerate(children):
        title_pattern = rf"6\.{expected}(?:\s|$)"
        if section.level != 3 or re.match(title_pattern, section.title) is None:
            issues.append(Issue("SECTION_NUMBER", section.line, f"expected subsection 6.{expected}", chapter))
            continue
        end = children[expected + 1].line if expected + 1 < len(children) else next_chapter_line
        section_lines = lines[section.line - 1:end - 1]
        seen = set()
        in_proposition = False
        position = 1
        while position < len(section_lines):
            stripped = section_lines[position].strip()
            if not stripped:
                in_proposition = False
                position += 1
                continue
            main = MAIN.match(stripped)
            if main:
                obligation = int(main[3])
                if main[2] != str(expected) or main[4] != OBLIGATIONS[obligation - 1]:
                    issues.append(Issue(
                        "PROPOSITION_NUMBER",
                        section.line + position,
                        f"expected proposition 6.{expected}{obligation} {OBLIGATIONS[obligation - 1]}",
                        section,
                    ))
                if obligation in seen:
                    issues.append(Issue("DUPLICATE_OBLIGATION", section.line + position, stripped, section))
                elif obligation != len(seen) + 1:
                    issues.append(Issue("OBLIGATION_ORDER", section.line + position, stripped, section))
                seen.add(obligation)
                if obligation == 5:
                    if f"A{expected}" in io_maps:
                        issues.extend(resource_issues(
                            section_lines, position, section, io_maps, f"A{expected}", imports.get(f"A{expected}", {}),
                        ))
                    position = len(section_lines)
                    in_proposition = False
                    continue
                in_proposition = True
                position += 1
                continue
            if re.match(r"^6\.\d+", stripped):
                in_proposition = True
                position += 1
                continue
            if re.match(r"^- \*\*金\d+", section_lines[position]):
                in_proposition = False
                position, touch_issues = touchstone_issues(section_lines, position, section, io_maps)
                issues.extend(touch_issues)
                continue
            if CHAPTER_SIX_FORBIDDEN.match(stripped):
                issues.append(Issue(
                    "CHAPTER_SIX_CONTENT", section.line + position,
                    "only proof prose is allowed", section,
                ))
                in_proposition = False
                position += 1
                continue
            if not in_proposition:
                issues.append(Issue("CHAPTER_SIX_CONTENT", section.line + position, stripped, section))
            position += 1
        for obligation in range(1, 6):
            if obligation not in seen:
                issues.append(Issue(
                    "MISSING_OBLIGATION",
                    section.line,
                    f"missing obligation 6.{expected}{obligation}",
                    section,
                ))
    return issues


def report_section_issues(
    path: Path,
    chapter_code: str,
    issues: list[Issue],
) -> None:
    for issue in issues:
        section = issue.section
        if section.level == 2:
            print(f"{chapter_code} {path}:{issue.line}: {issue.code}: {issue.message}")
        else:
            print(f"SECTION {path}:{issue.line}: {section.title}: {issue.code}: {issue.message}")


def valid_final_table(segment: str) -> bool:
    lines = [line for line in segment.splitlines() if line.strip()]
    if len(lines) < 3 or lines[0].strip() != "## 7. 备选方案对比":
        return False
    table = lines[1:]
    if any(not line.lstrip().startswith("|") or not line.rstrip().endswith("|")
           for line in table):
        return False
    return re.match(r"^\s*\|(?:\s*:?-{3,}:?\s*\|)+\s*$", table[1]) is not None


def proposal_proof_issues(path: Path, kind: str, references: list[str], chapter: str, document: str) -> list[str]:
    contract = (path.parent / references[0]).resolve()
    proposals = [(path, kind.capitalize(), chapter)]
    documents = {path: document}
    if kind == "solver":
        verifier = path.parent / references[1]
        try:
            text = verifier.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            return [str(error)]
        ordered = chapters(split_sections(text))
        parts = split_document(text, ordered)
        if chapter_order_errors(verifier, ordered, REQUIRED_CHAPTERS) or proposal_kind(parts[0]) != "verifier":
            return [f"invalid verifier proposal {verifier}"]
        upstream = problem_references(parts[1], "verifier")
        if not upstream or (verifier.parent / upstream[0]).resolve() != contract:
            return [f"{verifier}: expected the same contract as {path}"]
        io_maps = algorithm_io_maps(text.splitlines(), ordered[2], ordered[3], ordered[4])
        issues = correctness_issues(text, ordered[5], ordered[6].line, io_maps)
        if issues:
            return [f"{verifier}:{issue.line}: {issue.code}: {issue.message}" for issue in issues]
        documents[verifier] = text
        proposals.insert(0, (verifier, "Verifier", parts[6]))
    # check_formalization uses the shared Markdown parser in this module.
    if __package__:
        from .check_formalization import check_file as check_contract
    else:
        from check_formalization import check_file as check_contract
    try:
        documents[contract] = contract.read_text(encoding="utf-8")
        errors = check_proofs(contract, proposals, check_contract)
        for file, original in documents.items():
            if file.read_text(encoding="utf-8") != original:
                errors.append(f"{file}: document changed during proof checking")
        return errors
    except (OSError, UnicodeError) as error:
        return [str(error)]


def check_file(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8")
        root = split_sections(text)
    except (OSError, UnicodeError) as error:
        print(f"ERROR {path}: {error}")
        return 2
    line_errors = document_line_length_errors(path, text)
    for error in line_errors:
        print(error)
    ordered = chapters(root)
    errors = chapter_order_errors(path, ordered, REQUIRED_CHAPTERS)
    for error in errors:
        print(error)
    status = int(bool(line_errors or errors))
    segments = split_document(text, ordered)
    if len(segments) != 8:
        print(f"SEGMENTS {path}: expected 8 segments, got {len(segments)}")
        status = 1
    if not valid_preamble(segments[0]):
        print(f"PREAMBLE {path}: only the document title is allowed before chapter 1")
        status = 1
    kind = proposal_kind(segments[0])
    if valid_preamble(segments[0]) and kind is None:
        print(f"TITLE {path}: title must contain exactly one of 验证器 or 求解器")
        status = 1
    has_chapter_one = ordered and ordered[0].title == REQUIRED_CHAPTERS[0]
    references = []
    if len(segments) == 8 and kind is not None and has_chapter_one:
        references = problem_references(segments[1], kind)
        if not references:
            print(f"REFERENCES {path}: invalid chapter 1 reference lines")
            status = 1
    has_chapter_two = len(ordered) > 1 and ordered[1].title == REQUIRED_CHAPTERS[1]
    if len(segments) == 8 and has_chapter_two and not valid_core_idea(segments[2]):
        print(f"CORE_IDEA {path}: chapter 2 must contain exactly three paragraphs")
        status = 1
    has_chapter_three = len(ordered) > 2 and ordered[2].title == REQUIRED_CHAPTERS[2]
    if len(segments) == 8 and has_chapter_three:
        issues = algorithm_section_issues(segments[3], ordered[2], "P0")
        report_section_issues(path, "CHAPTER_THREE", issues)
        if issues:
            status = 1
    has_chapter_four = len(ordered) > 4 and ordered[3].title == REQUIRED_CHAPTERS[3]
    if len(segments) == 8 and has_chapter_four:
        issues = naive_detail_issues(text, ordered[3], ordered[4].line)
        report_section_issues(path, "CHAPTER_FOUR", issues)
        if issues:
            status = 1
    has_chapter_five = len(ordered) > 5 and ordered[4].title == REQUIRED_CHAPTERS[4]
    if len(segments) == 8 and has_chapter_five:
        issues = engineering_issues(text, ordered[4], ordered[5].line)
        report_section_issues(path, "CHAPTER_FIVE", issues)
        if issues:
            status = 1
    has_chapter_six = len(ordered) > 6 and ordered[5].title == REQUIRED_CHAPTERS[5]
    if len(segments) == 8 and has_chapter_six:
        io_maps = algorithm_io_maps(text.splitlines(), ordered[2], ordered[3], ordered[4])
        issues = correctness_issues(text, ordered[5], ordered[6].line, io_maps)
        report_section_issues(path, "CHAPTER_SIX", issues)
        if issues:
            status = 1
        if references:
            for problem in proposal_proof_issues(path, kind, references, segments[6], text):
                print(f"LEAN_PROOF {path}: {problem}")
                status = 1
    if len(segments) == 8 and not valid_final_table(segments[-1]):
        print(f"FINAL {path}: chapter 7 must contain exactly one Markdown table")
        status = 1
    if status == 0:
        print(f"OK {path}")
    return status


def run_document_checks(description: str | None, check: Callable[[Path], int]) -> int:
    """Check every input in argument order and return the highest exit status."""
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args()
    return max(map(check, args.documents), default=0)


def main() -> int:
    return run_document_checks(__doc__, check_file)


if __name__ == "__main__":
    sys.exit(main())
