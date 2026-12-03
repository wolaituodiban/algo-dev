"""Regenerate Lean-backed problem formalizations and check their structure."""

import argparse
from pathlib import Path
import re
import sys

if __package__:
    from .lean_export import ExportError, export_formalization
    from .check_proposal import (
        chapters, document_line_length_errors, normalize_pseudocode_text, split_sections, table_cells,
        valid_preamble, variable_symbol_parts,
    )
else:
    from lean_export import ExportError, export_formalization
    from check_proposal import (
        chapters, document_line_length_errors, normalize_pseudocode_text, split_sections, table_cells,
        valid_preamble, variable_symbol_parts,
    )


REQUIRED_CHAPTERS = (
    "1. 背景与动机",
    "2. 术语与符号表",
    "3. 形式化",
    "4. 算法无关性自检",
)
GLOSSARY_HEADER = ["术语", "符号", "精确含义"]
LATEX_SPACING = re.compile(r"\\[ \t]+")
LEAN_SOURCE_LINE = re.compile(r"^\*\*Lean 语义源\*\*：`([^`]+)`", re.MULTILINE)
LEAN_SOURCE = re.compile(
    r"\A# [^\r\n]+\r?\n\r?\n\*\*Lean 语义源\*\*：`([^`]+)`[^\r\n]*(?:\r?\n|$)"
)
CATEGORY_TITLES = (
    ("Given", "3.1 给定"),
    ("Decision", "3.2 决策变量"),
    ("Derived", "3.3 辅助定义"),
    ("Constraints", "3.4 约束"),
    ("Objective", "3.5 优化目标"),
)


def check_chapters(path, ordered):
    status = 0
    present = {section.title for section in ordered}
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
    return status


def glossary_runs(path, body):
    runs = []
    current = []
    for line_number, line in body:
        if not line.strip():
            if current:
                runs.append(current)
                current = []
            continue
        if table_cells(line) is None:
            if current:
                runs.append(current)
                current = []
            print(f"GLOSSARY_CONTENT {path}: line {line_number}: {line.strip()}")
            continue
        current.append((line_number, line))
    if current:
        runs.append(current)
    return runs


def check_glossary(path, chapter, lines, end_line):
    body = list(enumerate(lines[chapter.line:end_line - 1], start=chapter.line + 1))
    runs = glossary_runs(path, body)
    status = 1 if len(runs) != 1 or any(
        table_cells(line) is None for _, line in body if line.strip()
    ) else 0
    if not runs:
        print(f"GLOSSARY_TABLE {path}: line {chapter.line}: missing table")
        return status, []
    for run in runs[1:]:
        print(f"GLOSSARY_TABLE {path}: line {run[0][0]}: expected exactly one table")
    run = runs[0]
    if table_cells(run[0][1]) != GLOSSARY_HEADER:
        print(f"GLOSSARY_HEADER {path}: line {run[0][0]}: expected 术语 | 符号 | 精确含义")
        status = 1
    separator = table_cells(run[1][1]) if len(run) > 1 else None
    valid_separator = (
        separator is not None
        and len(separator) == 3
        and all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator)
    )
    if not valid_separator:
        line_number = run[1][0] if len(run) > 1 else run[0][0]
        print(f"GLOSSARY_SEPARATOR {path}: line {line_number}: expected three columns")
        status = 1
    rows = run[2:]
    if not rows:
        print(f"GLOSSARY_TABLE {path}: line {run[0][0]}: missing data rows")
        status = 1
    entries = []
    for line_number, line in rows:
        cells = table_cells(line)
        if len(cells) != 3:
            print(f"GLOSSARY_ROW {path}: line {line_number}: expected three cells")
            status = 1
            continue
        term = cells[0]
        if not term:
            print(f"GLOSSARY_TERM {path}: line {line_number}: empty term")
            status = 1
            continue
        symbols = variable_symbol_parts(LATEX_SPACING.sub(" ", cells[1]))
        if not symbols:
            print(f"GLOSSARY_SYMBOL {path}: line {line_number}: missing symbol")
            status = 1
        entries.append((line_number, term, symbols))
    return status, entries


def compact_math_whitespace(value):
    def separator(match):
        left = value[:match.start()].rstrip()
        right = value[match.end():].lstrip()
        if left and right and left[-1].isalnum() and right[0].isalnum():
            return " "
        return ""

    return re.sub(r"\s+", separator, value)


def lean_source(path, text):
    match = LEAN_SOURCE.search(text)
    if match is None:
        return None
    source = Path(match.group(1))
    return source if source.is_absolute() else path.parent / source


def regenerated_chapter(formulas, newline):
    lines = []
    number = 1
    for category, title in CATEGORY_TITLES:
        lines.extend((f"### {title}", ""))
        for actual_category, formula in formulas:
            if actual_category != category:
                continue
            formula = formula.replace("\n", newline)
            lines.extend((f"$${formula}. \\tag{{{number}}}$$", ""))
            number += 1
    return lines


def regenerate_lean_chapter(path, text, ordered):
    source = lean_source(path, text)
    if source is None or [section.title for section in ordered] != list(REQUIRED_CHAPTERS):
        return text, None
    symbols, formulas = export_formalization(source)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = re.split(r"\r\n|\n", text)
    trailing_newline = lines[-1] == ""
    if trailing_newline:
        lines.pop()
    start = ordered[2].line
    end = ordered[3].line - 1
    updated_lines = lines[:start] + [""] + regenerated_chapter(formulas, newline) + lines[end:]
    updated = newline.join(updated_lines) + (newline if trailing_newline else "")
    if updated != text:
        path.write_text(updated, encoding="utf-8", newline="")
    return updated, symbols


def normalized_symbol(symbol):
    normalized = normalize_pseudocode_text(compact_math_whitespace(symbol))
    normalized = normalized.replace("\\varepsilon", "\\epsilon").replace("ε", "\\epsilon")
    normalized = normalized.replace("\\varphi", "\\phi").replace("φ", "\\phi")
    wrapper = re.fullmatch(r"\\(?:mathrm|operatorname)\{([^{}]+)\}(.*)", normalized)
    if wrapper:
        normalized = wrapper.group(1) + wrapper.group(2)
    base, opening, _ = normalized.partition("(")
    if opening and base and normalized.endswith(")"):
        return base
    return normalized


def check_lean_symbols(path, entries, exported):
    status = 0
    exported_parts = [
        (source, normalized_symbol(part))
        for source in exported
        for part in variable_symbol_parts(LATEX_SPACING.sub(" ", source))
    ]
    exported_normalized = [part for _, part in exported_parts]
    declared = []
    seen = set()
    for line_number, _, symbols in entries:
        for symbol in symbols:
            normalized = normalized_symbol(symbol)
            declared.append(normalized)
            if normalized in seen:
                print(f"SYMBOL {path}: line {line_number}: duplicate symbol: {symbol}")
                status = 1
            seen.add(normalized)
            if normalized not in exported_normalized:
                print(f"SYMBOL {path}: line {line_number}: not declared in Lean: {symbol}")
                status = 1
    seen = set()
    for source, normalized in exported_parts:
        if normalized in seen:
            print(f"SYMBOL {path}: duplicate Lean export: {source}")
            status = 1
        seen.add(normalized)
        if normalized not in declared:
            print(f"SYMBOL {path}: missing from chapter 2: {source}")
            status = 1
    return status


def check_file(path):
    try:
        text = path.read_text(encoding="utf-8", newline="")
        root = split_sections(text)
    except (OSError, UnicodeError) as error:
        print(f"ERROR {path}: {error}")
        return 2
    ordered = chapters(root)
    lines = text.splitlines()
    preamble_end = ordered[0].line - 1 if ordered else len(lines)
    preamble = "\n".join(line for line in lines[:preamble_end] if not LEAN_SOURCE_LINE.match(line))
    if not valid_preamble(preamble):
        print(f"PREAMBLE {path}: only the document title is allowed before chapter 1")
        return 1
    if len(LEAN_SOURCE_LINE.findall(text)) != 1 or lean_source(path, text) is None:
        print(f"LEAN_SOURCE {path}: expected exactly one declaration immediately after the title")
        return 1
    try:
        text, exported_symbols = regenerate_lean_chapter(path, text, ordered)
    except (ExportError, OSError, UnicodeError, ValueError) as error:
        print(f"LEAN_EXPORT {path}: {error}")
        return 2
    root = split_sections(text)
    ordered = chapters(root)
    line_errors = document_line_length_errors(path, text)
    for error in line_errors:
        print(error)
    status = max(1 if line_errors else 0, check_chapters(path, ordered))
    lines = text.splitlines()
    if [section.title for section in ordered] == list(REQUIRED_CHAPTERS):
        glossary_status, entries = check_glossary(
            path,
            ordered[1],
            lines,
            ordered[2].line,
        )
        status = max(status, glossary_status)
        status = max(status, check_lean_symbols(path, entries, exported_symbols))
    if status == 0:
        print(f"OK {path}")
    return status


def main():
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
