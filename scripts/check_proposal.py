"""Parse a proposal into a section tree and report all structural issues in one pass."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys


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
IDENTIFIER = re.compile(r"[A-Za-z_\u0080-\uffff][\w\u0080-\uffff]*")
LATEX_COMMANDS = {
    "left", "right", "cdot", "times", "frac", "sqrt", "log", "ln", "exp",
    "min", "max", "sum", "prod", "infty", "mathcal", "mathbb", "mathrm",
    "mathbf", "operatorname", "text", "lVert", "rVert", "Vert", "vert",
    "|", "_", "{", "}", "(", ")", "[", "]", "+", "-", "/",
}
MATH_FUNCTIONS = {"log", "ln", "exp", "min", "max", "sqrt"}
COMPLEXITY_HEADER = ["操作（来源行）", "单次/单位成本", "频次阶", "小计", "span"]


@dataclass
class Section:
    title: str
    level: int
    line: int
    children: list["Section"] = field(default_factory=list)


def split_sections(text: str) -> Section:
    root = Section(title="", level=0, line=0)
    stack = [root]
    fence = None
    for line_number, line in enumerate(text.splitlines(), start=1):
        fence_match = FENCE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if fence is None:
                fence = marker[0]
            elif marker[0] == fence:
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


def split_document(text: str, sections: list[Section]) -> list[str]:
    lines = text.splitlines(keepends=True)
    segments = []
    start = 1
    for section in sections:
        segments.append("".join(lines[start - 1:section.line - 1]))
        start = section.line
    segments.append("".join(lines[start - 1:]))
    return segments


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


def valid_problem_references(segment: str, kind: str) -> bool:
    lines = [line for line in segment.splitlines() if line.strip()]
    if not lines or lines[0].strip() != f"## {REQUIRED_CHAPTERS[0]}":
        return False
    labels = ["问题形式化"]
    if kind == "solver":
        labels.extend(["验证器方案", "验证器实现"])
    if len(lines) != len(labels) + 1:
        return False
    for line, label in zip(lines[1:], labels):
        match = re.fullmatch(rf"《{re.escape(label)}》：(.+)", line)
        if match is None or not relative_path(match.group(1)):
            return False
    return True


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


def math_identifiers(value: str) -> set[str]:
    identifiers = {
        identifier.strip("_")
        for identifier in IDENTIFIER.findall(LATEX_COMMAND.sub("", value))
        if identifier.strip("_")
    }
    for identifier in tuple(identifiers):
        if "_" in identifier:
            identifiers.update(part for part in identifier.split("_") if part)
    return identifiers


def valid_math_expression(expression: str, symbols: set[str]) -> bool:
    commands = LATEX_COMMAND.findall(expression)
    if any(command not in LATEX_COMMANDS for command in commands):
        return False
    identifiers = math_identifiers(expression)
    return all(
        identifier in symbols or identifier in MATH_FUNCTIONS
        for identifier in identifiers
    )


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


def valid_cost_cell(cell: str, symbols: set[str]) -> bool:
    if cell.strip() in {"同上", "同左", "—"}:
        return True
    expression = o_expression(cell)
    return expression is not None and valid_math_expression(expression, symbols)


def valid_bound(bound: str, symbols: set[str], allow_unestablished: bool) -> bool:
    markers = {"同上", "同左", "—"}
    if allow_unestablished:
        markers.add("未建立")
    if bound.strip() in markers:
        return True
    return valid_cost_cell(bound, symbols)


def valid_bound_cell(cell: str, symbols: set[str]) -> bool:
    if cell.strip() in {"同上", "同左", "—"}:
        return True
    average, separator, worst = cell.partition("；最坏：")
    if not separator or not average.startswith("平均："):
        return False
    return (
        valid_bound(average.removeprefix("平均："), symbols, True)
        and valid_bound(worst, symbols, False)
    )


def valid_frequency_cell(cell: str, symbols: set[str]) -> bool:
    return all(
        valid_math_expression(expression, symbols)
        for expression in MATH_SPAN.findall(cell)
    )


def parse_variable_table(
    lines: list[str],
    position: int,
    symbols: set[str] | None = None,
) -> int | None:
    position = skip_blank_lines(lines, position)
    if position + 2 >= len(lines):
        return None
    header = table_cells(lines[position])
    separator = table_cells(lines[position + 1])
    if header != ["变量", "符号", "语义"] or separator is None:
        return None
    if len(separator) != 3:
        return None
    if any(re.fullmatch(r":?-{3,}:?", cell) is None for cell in separator):
        return None
    position += 2
    row_count = 0
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) != 3:
            return None
        if symbols is not None:
            symbols.update(math_identifiers(cells[1]))
            for expression in MATH_SPAN.findall(cells[2]):
                symbols.update(math_identifiers(expression))
        row_count += 1
        position += 1
    return position if row_count else None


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
) -> int | None:
    position = skip_blank_lines(lines, position)
    if position < len(lines) and re.match(
        r"^\*\*A\d+ 逐操作复杂度表\*\*",
        lines[position].strip(),
    ):
        position = skip_blank_lines(lines, position + 1)
    if position + 2 >= len(lines):
        return None
    if table_cells(lines[position]) != COMPLEXITY_HEADER:
        return None
    separator = table_cells(lines[position + 1])
    if separator is None or len(separator) != 5:
        return None
    if any(re.fullmatch(r":?-{3,}:?", cell) is None for cell in separator):
        return None
    position += 2
    row_count = 0
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        if len(cells) != 5:
            return None
        if not valid_frequency_cell(cells[2], symbols):
            return None
        if not valid_cost_cell(cells[1], symbols):
            return None
        if not valid_bound_cell(cells[3], symbols):
            return None
        if not valid_bound_cell(cells[4], symbols):
            return None
        row_count += 1
        position += 1
    return position if row_count else None


def valid_algorithm_section(
    segment: str,
    heading: str,
    algorithm: str,
    symbols: set[str] | None = None,
    allow_sequence: bool = False,
    require_complexity: bool = False,
) -> bool:
    lines = segment.splitlines()
    if not lines or lines[0].strip() != heading:
        return False
    position = skip_blank_lines(lines, 1)
    introduction_start = position
    while position < len(lines) and lines[position].strip() != "**输入变量表**":
        position += 1
    if position == len(lines):
        return False
    introduction = [
        line for line in lines[introduction_start:position] if line.strip()
    ]
    if len(introduction) != 1:
        return False
    introduction_line = introduction[0].strip()
    if HEADING.match(introduction_line) or FENCE.match(introduction_line):
        return False
    if introduction_line.startswith("|") or re.match(r"^(?:[-+*]|\d+[.)])\s", introduction_line):
        return False
    if introduction_line.startswith("**") and introduction_line.endswith("**"):
        return False
    for table_index, title in enumerate(("输入变量表", "输出变量表", "中间变量表")):
        if position >= len(lines) or lines[position].strip() != f"**{title}**":
            return False
        table_symbols = symbols if table_index == 0 else None
        table_end = parse_variable_table(lines, position + 1, table_symbols)
        if table_end is None:
            return False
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
            return False
        if diagram_type == "时序图" and not allow_sequence:
            return False
        diagram_types.add(diagram_type)
        diagram = parse_code_fence(lines, position + 1, "mermaid")
        if diagram is None:
            return False
        first_line = next((line.strip() for line in diagram[0] if line.strip()), "")
        expected = "flowchart" if diagram_type == "流程图" else "sequenceDiagram"
        if re.match(rf"^{expected}(?:\s|$)", first_line) is None:
            return False
        position = skip_blank_lines(lines, diagram[1])
    pseudocode = parse_code_fence(lines, position, "text")
    if pseudocode is None:
        return False
    body, position = pseudocode
    header = next((line.strip() for line in body if line.strip()), "")
    if not header.startswith(f"Algorithm {algorithm}:"):
        return False
    operation_count = sum(
        re.match(r"^\s*\d+[ \t]+", line) is not None for line in body
    )
    if not 1 <= operation_count <= 30:
        return False
    position = skip_blank_lines(lines, position)
    if require_complexity:
        table_end = parse_complexity_table(lines, position, symbols or set())
        if table_end is None:
            return False
        position = skip_blank_lines(lines, table_end)
        return skip_blank_lines(lines, position) == len(lines)
    return position == len(lines)


def naive_detail_issues(
    text: str,
    chapter: Section,
    next_chapter_line: int,
) -> list[tuple[Section, str]]:
    lines = text.splitlines(keepends=True)
    children = chapter.children
    issues = []
    first_child_line = children[0].line if children else next_chapter_line
    prefix = lines[chapter.line - 1:first_child_line - 1]
    if any(line.strip() for line in prefix[1:]):
        issues.append((chapter, "content outside subsections"))
    if not children:
        issues.append((chapter, "missing subsections"))
        return issues
    for expected, child in enumerate(children, start=1):
        title_pattern = rf"4\.{expected}(?:\s|$)"
        if child.level != 3 or re.match(title_pattern, child.title) is None:
            issues.append((chapter, f"expected subsection 4.{expected}"))
            continue
        end = children[expected].line if expected < len(children) else next_chapter_line
        segment = "".join(lines[child.line - 1:end - 1])
        if not valid_algorithm_section(
            segment,
            f"### {child.title}",
            f"P{expected}",
        ):
            issues.append((child, "invalid content blocks or pseudocode line count"))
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
) -> list[tuple[Section, str]]:
    lines = text.splitlines(keepends=True)
    children = chapter.children
    issues = []
    if not children:
        return [(chapter, "missing subsections")]
    prefix = "".join(lines[chapter.line - 1:children[0].line - 1])
    if not valid_call_topology(prefix):
        issues.append((chapter, "invalid call topology"))
    for expected, child in enumerate(children):
        title_pattern = rf"5\.{expected}(?:\s|$)"
        if child.level != 3 or re.match(title_pattern, child.title) is None:
            issues.append((chapter, f"expected subsection 5.{expected}"))
            continue
        end = children[expected + 1].line if expected + 1 < len(children) else next_chapter_line
        segment = "".join(lines[child.line - 1:end - 1])
        if not valid_algorithm_section(
            segment,
            f"### {child.title}",
            f"A{expected}",
            symbols=set(),
            allow_sequence=True,
            require_complexity=True,
        ):
            issues.append((child, "invalid algorithm section or complexity table"))
    return issues


def report_section_issues(
    path: Path,
    chapter_code: str,
    issues: list[tuple[Section, str]],
) -> None:
    for section, message in issues:
        if section.level == 2:
            print(f"{chapter_code} {path}: {message}")
        else:
            print(f"SECTION {path}:{section.line}: {section.title}: {message}")


def valid_final_table(segment: str) -> bool:
    lines = [line for line in segment.splitlines() if line.strip()]
    if len(lines) < 3 or lines[0].strip() != "## 7. 备选方案对比":
        return False
    table = lines[1:]
    if any(not line.lstrip().startswith("|") or not line.rstrip().endswith("|")
           for line in table):
        return False
    return re.match(r"^\s*\|(?:\s*:?-{3,}:?\s*\|)+\s*$", table[1]) is not None


def check_file(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8")
        root = split_sections(text)
    except (OSError, UnicodeError) as error:
        print(f"ERROR {path}: {error}")
        return 2
    ordered = chapters(root)
    present = {section.title for section in ordered}
    status = 0
    for title in REQUIRED_CHAPTERS:
        if title not in present:
            print(f"MISSING {path}: {title}")
            status = 1
    for section in ordered:
        if section.title not in REQUIRED_CHAPTERS:
            print(f"EXTRA {path}: line {section.line}: {section.title}")
            status = 1
    titles = [section.title for section in ordered]
    for title in set(titles):
        if titles.count(title) > 1:
            print(f"EXTRA {path}: duplicate chapter: {title}")
            status = 1
    if titles != list(REQUIRED_CHAPTERS):
        print(f"ORDER {path}: chapter order does not match the whitelist")
        status = 1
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
    if len(segments) == 8 and kind is not None and has_chapter_one:
        if not valid_problem_references(segments[1], kind):
            print(f"REFERENCES {path}: invalid chapter 1 reference lines")
            status = 1
    has_chapter_two = len(ordered) > 1 and ordered[1].title == REQUIRED_CHAPTERS[1]
    if len(segments) == 8 and has_chapter_two and not valid_core_idea(segments[2]):
        print(f"CORE_IDEA {path}: chapter 2 must contain exactly three paragraphs")
        status = 1
    has_chapter_three = len(ordered) > 2 and ordered[2].title == REQUIRED_CHAPTERS[2]
    if len(segments) == 8 and has_chapter_three:
        valid = valid_algorithm_section(
            segments[3],
            f"## {REQUIRED_CHAPTERS[2]}",
            "P0",
        )
        if not valid:
            print(f"CHAPTER_THREE {path}: invalid content blocks or pseudocode line count")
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
    if len(segments) == 8 and not valid_final_table(segments[-1]):
        print(f"FINAL {path}: chapter 7 must contain exactly one Markdown table")
        status = 1
    if status == 0:
        print(f"OK {path}")
    return status


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args()
    status = 0
    for path in args.documents:
        status = max(status, check_file(path))
    return status


if __name__ == "__main__":
    sys.exit(main())
