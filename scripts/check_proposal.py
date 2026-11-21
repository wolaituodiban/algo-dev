"""Parse a proposal into a section tree and check structural rules."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path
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


def check_file(path: Path) -> int:
    try:
        root = split_sections(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as error:
        print(f"ERROR {path}: {error}")
        return 2
    present = {section.title for section in chapters(root)}
    status = 0
    for title in REQUIRED_CHAPTERS:
        if title not in present:
            print(f"MISSING {path}: {title}")
            status = 1
    for section in chapters(root):
        if section.title not in REQUIRED_CHAPTERS:
            print(f"EXTRA {path}: line {section.line}: {section.title}")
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
