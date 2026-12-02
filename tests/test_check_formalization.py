import contextlib
import io
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from scripts import check_formalization as checker


ROOT = Path(__file__).resolve().parents[1]
VALID_DOCUMENT = """# 《示例》问题形式化

**Lean 语义源**：`formalization/`

## 1. 背景与动机

背景。

## 2. 术语与符号表

| 术语 | 符号 | 精确含义 |
|---|---|---|
| 通行网络 | $G$ | 带权图 |
| 路径 | $P$ | 顶点序列 |

## 3. 形式化

### 3.1 给定

$$G. \\tag{1}$$

### 3.2 决策变量

$$P. \\tag{2}$$

### 3.3 辅助定义

$$P. \\tag{3}$$

$$G. \\tag{4}$$

### 3.4 约束

$$C1(P). \\tag{5}$$

$$C2(P). \\tag{6}$$

### 3.5 优化目标

$$P. \\tag{7}$$

## 4. 算法无关性自检

只定义问题。
"""


def fake_export(_):
    return ["G", "P"], [
        ("Given", "G"),
        ("Decision", "P"),
        ("Derived", "P"),
        ("Derived", "G"),
        ("Constraints", "C1(P)"),
        ("Constraints", "C2(P)"),
        ("Objective", "P"),
    ]


def run_cli(*paths):
    output = io.StringIO()
    status = 0
    with contextlib.redirect_stdout(output), mock.patch.object(
        checker, "export_formalization", side_effect=fake_export
    ):
        for path in paths:
            status = max(status, checker.check_file(path))
    return SimpleNamespace(returncode=status, stdout=output.getvalue(), stderr="")


def run_check(document, tmp_path):
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    return run_cli(path)


def test_valid_document_passes(tmp_path):
    result = run_check(VALID_DOCUMENT, tmp_path)
    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("OK ")
    assert result.stderr == ""


@pytest.mark.parametrize("preamble", [
    "说明。\n# 《示例》问题形式化",
    "# 《示例》问题形式化\n\n说明。",
    "# 《示例》问题形式化\n# 另一个标题",
    "",
])
def test_preamble_contains_exactly_one_title(preamble, tmp_path):
    document = preamble + VALID_DOCUMENT.split("\n", 1)[1]
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "PREAMBLE" in result.stdout


@pytest.mark.parametrize(("original", "replacement", "code"), [
    ("## 1. 背景与动机", "## 1. 背景", "MISSING"),
    ("## 3. 形式化", "### 3. 形式化", "MISSING"),
    ("## 4. 算法无关性自检", "## 3. 形式化", "EXTRA"),
    ("## 4. 算法无关性自检", "## 5. 额外章节", "EXTRA"),
])
def test_chapter_whitelist_is_closed(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert code in result.stdout


def test_chapter_order_is_fixed(tmp_path):
    document = VALID_DOCUMENT.replace("## 3. 形式化", "## 临时", 1)
    document = document.replace("## 4. 算法无关性自检", "## 3. 形式化", 1)
    document = document.replace("## 临时", "## 4. 算法无关性自检", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "ORDER" in result.stdout


@pytest.mark.parametrize("inner_fence", ["```", "````text"])
def test_fenced_heading_is_not_a_chapter(inner_fence, tmp_path):
    block = f"````text\n{inner_fence}\n## 5. 虚假章节\n{inner_fence}\n````"
    document = VALID_DOCUMENT.replace("背景。", "背景。\n\n" + block, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("addition", [
    "表前说明。",
    "### 术语补充",
    "- 额外列表",
    "> 额外引用",
])
def test_glossary_rejects_content_outside_table(addition, tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 术语 | 符号 | 精确含义 |",
        addition + "\n\n| 术语 | 符号 | 精确含义 |",
        1,
    )
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_CONTENT" in result.stdout
    assert addition in result.stdout


def test_glossary_rejects_content_after_table(tmp_path):
    document = VALID_DOCUMENT.replace(
        "\n## 3. 形式化",
        "\n表后说明。\n\n## 3. 形式化",
        1,
    )
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_CONTENT" in result.stdout


def test_glossary_rejects_a_second_table(tmp_path):
    document = VALID_DOCUMENT.replace(
        "\n## 3. 形式化",
        "\n| 术语 | 符号 | 精确含义 |\n|---|---|---|\n| 额外 | $x$ | 额外 |\n\n## 3. 形式化",
        1,
    )
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_TABLE" in result.stdout


@pytest.mark.parametrize(("original", "replacement", "code"), [
    ("| 术语 | 符号 | 精确含义 |", "| 名称 | 符号 | 精确含义 |", "GLOSSARY_HEADER"),
    ("| 术语 | 符号 | 精确含义 |", "| 术语 | 符号 | 精确含义 | 备注 |", "GLOSSARY_HEADER"),
    ("|---|---|---|", "|---|---|", "GLOSSARY_SEPARATOR"),
    ("|---|---|---|", "|--|---|---|", "GLOSSARY_SEPARATOR"),
    ("| 路径 | $P$ | 顶点序列 |", "| 路径 | $P$ |", "GLOSSARY_ROW"),
    ("| 路径 | $P$ | 顶点序列 |", "| 路径 | $P$ | 顶点序列 | 备注 |", "GLOSSARY_ROW"),
    ("| 路径 | $P$ | 顶点序列 |", "|  | $P$ | 顶点序列 |", "GLOSSARY_TERM"),
])
def test_glossary_schema_is_exact(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert code in result.stdout


def test_glossary_requires_a_data_row(tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 通行网络 | $G$ | 带权图 |\n| 路径 | $P$ | 顶点序列 |\n",
        "",
        1,
    )
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_TABLE" in result.stdout


def test_glossary_requires_a_table(tmp_path):
    start = VALID_DOCUMENT.index("| 术语 |")
    end = VALID_DOCUMENT.index("\n## 3. 形式化")
    document = VALID_DOCUMENT[:start] + "没有表格。" + VALID_DOCUMENT[end:]
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_TABLE" in result.stdout


def test_glossary_rejects_symbols_missing_from_lean(tmp_path):
    document = VALID_DOCUMENT.replace("| 路径 | $P$ |", "| 路径 | $Q$ |", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "not declared in Lean: Q" in result.stdout


def test_glossary_rejects_omitted_lean_symbols(tmp_path):
    document = VALID_DOCUMENT.replace("| 通行网络 | $G$ | 带权图 |\n", "", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "missing from chapter 2: G" in result.stdout


def test_glossary_requires_a_symbol(tmp_path):
    document = VALID_DOCUMENT.replace("| 路径 | $P$ |", "| 路径 |  |", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_SYMBOL" in result.stdout


def test_chapter_three_is_regenerated_before_validation(tmp_path):
    document = VALID_DOCUMENT.replace("$$P. \\tag{2}$$", "$$Q. \\tag{2}$$", 1)
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    result = run_cli(path)
    assert result.returncode == 0, result.stdout
    assert path.read_text(encoding="utf-8") == VALID_DOCUMENT


def test_all_overlong_lines_are_reported(tmp_path):
    document = VALID_DOCUMENT.replace("背景。", "背景。" + " " * 300, 1)
    document = document.replace("只定义问题。", "只定义问题。" + " " * 300, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    diagnostics = [line for line in result.stdout.splitlines() if "LINE_LENGTH" in line]
    assert len(diagnostics) == 2
    expected_lines = [
        number
        for number, line in enumerate(document.splitlines(), 1)
        if len(line.encode("utf-8")) > 256
    ]
    for number in expected_lines:
        assert f"line {number}:" in result.stdout


@pytest.mark.parametrize(("suffix", "expected"), [("a", 0), ("ab", 1)])
def test_line_length_boundary_uses_utf8_bytes(suffix, expected, tmp_path):
    document = VALID_DOCUMENT.replace("背景。", "甲" * 85 + suffix, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == expected
    assert ("LINE_LENGTH" in result.stdout) == (expected == 1)


def test_only_lf_and_crlf_delimit_source_lines(tmp_path):
    document = VALID_DOCUMENT.replace("背景。", "甲" * 85 + "\u2028" + "乙" * 85, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert result.stdout.count("LINE_LENGTH") == 1
    assert "513 bytes > 256" in result.stdout


def test_crlf_is_not_counted_toward_line_length(tmp_path):
    document = VALID_DOCUMENT.replace("背景。", "甲" * 85 + "a", 1)
    path = tmp_path / "formalization.md"
    path.write_bytes(document.replace("\n", "\r\n").encode("utf-8"))
    result = run_cli(path)
    assert result.returncode == 0, result.stdout


def test_cli_checks_multiple_documents_and_combines_status(tmp_path):
    valid = tmp_path / "valid.md"
    valid.write_text(VALID_DOCUMENT, encoding="utf-8")
    invalid = tmp_path / "invalid.md"
    invalid.write_text(VALID_DOCUMENT + "\n## 5. 额外章节\n", encoding="utf-8")
    result = run_cli(valid, invalid)
    assert result.returncode == 1
    assert f"OK {valid}" in result.stdout
    assert "EXTRA" in result.stdout


def test_cli_reports_read_errors(tmp_path):
    result = run_cli(tmp_path / "missing.md")
    assert result.returncode == 2
    assert "ERROR" in result.stdout


def test_duplicate_glossary_symbols_are_rejected(tmp_path):
    row = "| 通行网络 | $G$ | 带权图 |\n"
    document = VALID_DOCUMENT.replace(row, row + row, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "duplicate" in result.stdout


def test_lean_source_must_follow_the_title(tmp_path):
    lines = VALID_DOCUMENT.splitlines()
    source = lines.pop(2)
    lines.append(source)
    result = run_check("\n".join(lines) + "\n", tmp_path)
    assert result.returncode == 1
    assert "LEAN_SOURCE" in result.stdout


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_rewrite_preserves_physical_newlines(newline, tmp_path):
    edited = VALID_DOCUMENT.replace("$$P. \\tag{2}$$", "$$Q. \\tag{2}$$", 1)
    path = tmp_path / "formalization.md"
    path.write_bytes(edited.replace("\n", newline).encode("utf-8"))
    result = run_cli(path)
    assert result.returncode == 0, result.stdout
    assert path.read_bytes() == VALID_DOCUMENT.replace("\n", newline).encode("utf-8")


def test_rewrite_preserves_absent_final_newline(tmp_path):
    document = VALID_DOCUMENT.rstrip("\n")
    edited = document.replace("$$P. \\tag{2}$$", "$$Q. \\tag{2}$$", 1)
    path = tmp_path / "formalization.md"
    path.write_bytes(edited.encode("utf-8"))
    result = run_cli(path)
    assert result.returncode == 0, result.stdout
    assert path.read_bytes() == document.encode("utf-8")
