"""Regenerate Lean-backed problem formalizations and check their structure."""

import argparse
from pathlib import Path
import re
import sys

if __package__:
    from .lean_export import ExportError, export_formalization
    from .check_proposal import (
        chapters, document_line_length_errors, normalize_pseudocode_text, split_sections,
        valid_preamble, variable_symbol_parts,
    )
else:
    from lean_export import ExportError, export_formalization
    from check_proposal import (
        chapters, document_line_length_errors, normalize_pseudocode_text, split_sections,
        valid_preamble, variable_symbol_parts,
    )


REQUIRED_CHAPTERS = (
    "1. 背景与动机",
    "2. 形式化",
    "3. 算法无关性自检",
)
LATEX_SPACING = re.compile(r"\\[ \t]+")
LEAN_SOURCE_LINE = re.compile(r"^\*\*Lean 语义源\*\*：`([^`]+)`", re.MULTILINE)
LEAN_SOURCE = re.compile(
    r"\A# [^\r\n]+\r?\n\r?\n\*\*Lean 语义源\*\*：`([^`]+)`[^\r\n]*(?:\r?\n|$)"
)
CATEGORY_TITLES = (
    ("Given", "2.1 给定"),
    ("Decision", "2.2 决策变量"),
    ("Derived", "2.3 辅助定义"),
    ("Constraints", "2.4 约束"),
    ("Objective", "2.5 优化目标"),
)
ENTRY_HEADER = re.compile(r"^术语：(.+?) ([^ \t]+)$")
MEANING_PREFIX = "精确含义："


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


def compact_math_whitespace(value):
    def separator(match):
        left = value[:match.start()].rstrip()
        right = value[match.end():].lstrip()
        if left and right and left[-1].isalnum() and right[0].isalnum():
            return " "
        return ""

    return re.sub(r"\s+", separator, value)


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


def formalization_entries(path, lines, chapter, end_line):
    status = 0
    entries = []
    category = None
    category_index = 0
    current = None

    def finish_entry():
        nonlocal status
        if current is None:
            return
        if len(current["meaning_lines"]) != 1:
            print(f"ENTRY_MEANING {path}: line {current['line']}: expected exactly one precise-meaning line")
            status = 1
        entries.append(current)

    body = list(enumerate(lines[chapter.line:end_line], start=chapter.line + 1))
    position = 0
    while position < len(body):
        line_number, line = body[position]
        stripped = line.strip()
        if not stripped:
            position += 1
            continue
        if stripped.startswith("###"):
            finish_entry()
            current = None
            expected = (
                f"### {CATEGORY_TITLES[category_index][1]}"
                if category_index < len(CATEGORY_TITLES) else None
            )
            if stripped != expected:
                print(f"ENTRY_CATEGORY {path}: line {line_number}: {stripped}")
                status = 1
                category = None
            else:
                category = CATEGORY_TITLES[category_index][0]
            category_index += 1
            position += 1
            continue
        if line.startswith("术语："):
            finish_entry()
            current = None
            match = ENTRY_HEADER.fullmatch(line)
            if match is None:
                print(f"ENTRY_HEADER {path}: line {line_number}: {stripped}")
                status = 1
                position += 1
                continue
            symbol = match.group(2).strip()
            symbols = variable_symbol_parts(LATEX_SPACING.sub(" ", symbol))
            if len(symbols) != 1 or not symbols[0]:
                print(f"ENTRY_SYMBOL {path}: line {line_number}: expected exactly one primary symbol")
                status = 1
            if category is None:
                print(f"ENTRY_CATEGORY {path}: line {line_number}: entry has no category")
                status = 1
            current = {
                "category": category,
                "line": line_number,
                "term": match.group(1).strip(),
                "symbol": symbol,
                "normalized": normalized_symbol(symbol),
                "meaning_lines": [],
                "formula_seen": False,
                "formula_count": 0,
            }
            position += 1
            continue
        if stripped.startswith(MEANING_PREFIX):
            if current is None or current["meaning_lines"] or current["formula_seen"]:
                print(f"ENTRY_MEANING {path}: line {line_number}: misplaced precise meaning")
                status = 1
            elif not stripped.removeprefix(MEANING_PREFIX).strip():
                print(f"ENTRY_MEANING {path}: line {line_number}: empty precise meaning")
                status = 1
            else:
                current["meaning_lines"].append(line)
            position += 1
            continue
        if line.startswith("  ") and stripped:
            if current is not None and current["meaning_lines"] and not current["formula_seen"]:
                print(f"ENTRY_MEANING {path}: line {line_number}: expected exactly one precise-meaning line")
            else:
                print(f"ENTRY_CONTENT {path}: line {line_number}: {stripped}")
            status = 1
            position += 1
            continue
        if line.startswith("$$"):
            if current is None or not current["meaning_lines"]:
                print(f"ENTRY_FORMULA {path}: line {line_number}: formula has no entry")
                status = 1
            else:
                current["formula_seen"] = True
                current["formula_count"] += 1
                if current["formula_count"] > 1:
                    print(f"ENTRY_FORMULA {path}: line {line_number}: expected exactly one formula block")
                    status = 1
            end = position
            if not (line.rstrip().endswith("$$") and len(line.rstrip()) >= 4):
                end += 1
                while end < len(body) and not body[end][1].rstrip().endswith("$$"):
                    end += 1
                if end >= len(body):
                    print(f"ENTRY_FORMULA {path}: line {line_number}: unclosed display formula")
                    status = 1
                    position = len(body)
                    continue
            position = end + 1
            continue
        print(f"ENTRY_CONTENT {path}: line {line_number}: {stripped}")
        status = 1
        position += 1
    finish_entry()
    if category_index != len(CATEGORY_TITLES):
        print(f"ENTRY_CATEGORY {path}: expected all five formalization categories")
        status = 1
    return status, entries


def formula_map(formulas):
    mapped = {}
    for category, symbol, formula in formulas:
        key = (category, normalized_symbol(symbol))
        mapped.setdefault(key, []).append(formula)
    return mapped


def check_lean_symbols(path, entries, exported):
    status = 0
    symbols, formulas, consumed = exported
    consumed = {(category, normalized_symbol(symbol)) for category, symbol in consumed}
    mapped = formula_map(formulas)
    export_categories = {}
    reported = set()
    for category, symbol, _ in formulas:
        normalized = normalized_symbol(symbol)
        export_categories.setdefault(normalized, set()).add(category)
        key = (category, normalized)
        if key not in consumed and key not in reported:
            print(f"UNCONSUMED {path}: {category} {symbol}: no dependency path to Optimal")
            status = 1
            reported.add(key)
    exported_normalized = []
    for symbol in symbols:
        normalized = normalized_symbol(symbol)
        if normalized in exported_normalized:
            print(f"SYMBOL {path}: duplicate Lean export: {symbol}")
            status = 1
        exported_normalized.append(normalized)
        if normalized not in export_categories:
            print(f"SYMBOL {path}: Lean export has no formula: {symbol}")
            status = 1
    declared = []
    for entry in entries:
        normalized = entry["normalized"]
        if normalized in declared:
            print(f"SYMBOL {path}: line {entry['line']}: duplicate symbol: {entry['symbol']}")
            status = 1
        declared.append(normalized)
        categories = export_categories.get(normalized, set())
        if not categories:
            print(f"SYMBOL {path}: line {entry['line']}: not declared in Lean: {entry['symbol']}")
            status = 1
        elif entry["category"] not in categories:
            print(f"SYMBOL {path}: line {entry['line']}: category mismatch: {entry['symbol']}")
            status = 1
        if (entry["category"], normalized) not in mapped:
            print(f"SYMBOL {path}: line {entry['line']}: no formula for {entry['symbol']}")
            status = 1
    for source, normalized in zip(symbols, exported_normalized):
        if normalized not in declared:
            print(f"SYMBOL {path}: missing from chapter 2: {source}")
            status = 1
    return status


def lean_source(path, text):
    match = LEAN_SOURCE.search(text)
    if match is None:
        return None
    source = Path(match.group(1))
    return source if source.is_absolute() else path.parent / source


def joined_formula(formulas):
    if len(formulas) == 1:
        return formulas[0]
    equations = []
    for formula in formulas:
        formula = formula.removeprefix("\\begin{gathered}\n").removesuffix("\n\\end{gathered}")
        equations.append(formula)
    return "\\begin{gathered}\n" + (" " + "\\" * 2 + "\n").join(equations) + "\n\\end{gathered}"


def regenerated_chapter(entries, formulas, newline):
    mapped = formula_map(formulas)
    lines = []
    number = 1
    for category, title in CATEGORY_TITLES:
        lines.extend((f"### {title}", ""))
        for entry in entries:
            if entry["category"] != category:
                continue
            lines.extend((f"术语：{entry['term']} {entry['symbol']}", ""))
            lines.extend(entry["meaning_lines"])
            lines.append("")
            declarations = mapped.get((category, entry["normalized"]), [])
            if declarations:
                formula = joined_formula(declarations).replace("\n", newline)
                lines.extend((f"$${formula}. \\tag{{{number}}}$$", ""))
                number += 1
    return lines


def regenerate_lean_chapter(path, text, ordered):
    if [section.title for section in ordered] != list(REQUIRED_CHAPTERS):
        return text, 1
    source = lean_source(path, text)
    if source is None:
        return text, 1
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = re.split(r"\r\n|\n", text)
    entry_status, entries = formalization_entries(
        path, lines, ordered[1], ordered[2].line - 1,
    )
    exported = export_formalization(source)
    symbol_status = check_lean_symbols(path, entries, exported)
    status = max(entry_status, symbol_status)
    if status:
        return text, status
    trailing_newline = lines[-1] == ""
    if trailing_newline:
        lines.pop()
    start = ordered[1].line
    end = ordered[2].line - 1
    updated_lines = lines[:start] + [""] + regenerated_chapter(entries, exported[1], newline) + lines[end:]
    updated = newline.join(updated_lines) + (newline if trailing_newline else "")
    if updated != text:
        path.write_text(updated, encoding="utf-8", newline="")
    return updated, 0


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
        text, entry_status = regenerate_lean_chapter(path, text, ordered)
    except (ExportError, OSError, UnicodeError, ValueError) as error:
        print(f"LEAN_EXPORT {path}: {error}")
        return 2
    root = split_sections(text)
    ordered = chapters(root)
    line_errors = document_line_length_errors(path, text)
    for error in line_errors:
        print(error)
    status = max(1 if line_errors else 0, entry_status, check_chapters(path, ordered))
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
