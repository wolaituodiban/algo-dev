"""Check the closed structure of a problem-formalization Markdown document."""

import argparse
from pathlib import Path
import re
import sys

if __package__:
    from .check_proposal import (
        MATH_SPAN, chapters, document_line_length_errors, normalize_pseudocode_text, split_sections, table_cells,
        valid_preamble, variable_symbol_parts,
    )
else:
    from check_proposal import (
        MATH_SPAN, chapters, document_line_length_errors, normalize_pseudocode_text, split_sections, table_cells,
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


def symbol_pattern(normalized):
    base, opening, _ = normalized.partition("(")
    is_call = bool(opening and base and normalized.endswith(")"))
    stem = base if is_call else normalized
    left = r"(?<![^\W\d])" if stem[:1].isalnum() or stem.startswith("_") else ""
    if is_call:
        subscript = r"(?:_[\w]+)?" if "_" not in base else ""
        return f"{left}{re.escape(base)}{subscript}\\s*\\("
    right = r"(?![\w])" if normalized[-1:].isalnum() or normalized.endswith("_") else ""
    return f"{left}{re.escape(normalized)}{right}"


def check_file(path):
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
    status = max(1 if line_errors else 0, check_chapters(path, ordered))
    lines = text.splitlines()
    preamble_end = ordered[0].line - 1 if ordered else len(lines)
    if not valid_preamble("\n".join(lines[:preamble_end])):
        print(f"PREAMBLE {path}: only the document title is allowed before chapter 1")
        status = 1
    if [section.title for section in ordered] == list(REQUIRED_CHAPTERS):
        glossary_status, entries = check_glossary(
            path,
            ordered[1],
            lines,
            ordered[2].line,
        )
        status = max(status, glossary_status)
        formalization = "\n".join(lines[ordered[2].line:ordered[3].line - 1])
        normalized_source = LATEX_SPACING.sub(" ", formalization)
        compact_math = MATH_SPAN.sub(lambda match: compact_math_whitespace(match.group()), normalized_source)
        normalized_formalization = normalize_pseudocode_text(compact_math)
        for line_number, term, symbols in entries:
            if term not in formalization:
                print(f"TERM {path}: line {line_number}: not referenced in chapter 3: {term}")
                status = 1
            for symbol in symbols:
                normalized = normalize_pseudocode_text(compact_math_whitespace(symbol))
                pattern = symbol_pattern(normalized)
                if re.search(pattern, normalized_formalization) is None:
                    print(f"SYMBOL {path}: line {line_number}: not referenced in chapter 3: {symbol}")
                    status = 1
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
