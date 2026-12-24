"""Markdown sections, tables, code fences and shared document rules."""

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
import re


HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
IDENTIFIER = re.compile(r"(?:[^\W\d_]|_)\w*")
GPU_VARIABLE_HEADER = ["变量", "符号", "CPU对象属性", "GPU张量形状", "语义"]
RESOURCE_HEADER = ["操作（来源行）", "存活字段列表", "额外开销", "行内峰值"]
DOCUMENT_LINE_LIMIT = 256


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
