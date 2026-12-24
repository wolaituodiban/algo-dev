import contextlib
import io
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from scripts._internal.formalization import check as checker


VALID_DOCUMENT = r"""# 《示例》问题形式化

**Lean 语义源**：`formalization/`

## 1. 背景与动机

背景。

## 2. 形式化

### 2.1 给定

术语：通行网络 G

精确含义：带权图。

$$G. \tag{1}$$

### 2.2 决策变量

术语：路径 P

精确含义：顶点序列。

$$P. \tag{2}$$

### 2.3 辅助定义

术语：路径长度 L

精确含义：相邻边权之和。

$$\begin{gathered}
L([]) \\
L(u::v)
\end{gathered}. \tag{3}$$

术语：有效路径 ValidPath

精确含义：满足相邻关系的路径。

$$ValidPath(P). \tag{4}$$

### 2.4 约束

术语：简单路径约束 C1

精确含义：路径不重复经过顶点。

$$C1(P). \tag{5}$$

术语：端点约束 C2

精确含义：路径端点符合声明。

$$C2(P). \tag{6}$$

### 2.5 优化目标

术语：最优路径 Optimal

精确含义：可行且长度最小。

$$Optimal(P). \tag{7}$$

## 3. 算法无关性自检

只定义问题。
"""


def fake_export(_):
    symbols = ["G", "P", "L", "ValidPath", "C1", "C2", "Optimal"]
    formulas = [
        ("Given", "G", "G"),
        ("Decision", "P", "P"),
        ("Derived", "L", "L([])"),
        ("Derived", "L", "L(u::v)"),
        ("Derived", "ValidPath", "ValidPath(P)"),
        ("Constraints", "C1", "C1(P)"),
        ("Constraints", "C2", "C2(P)"),
        ("Objective", "Optimal", "Optimal(P)"),
    ]
    consumed = [(category, symbol) for category, symbol, _ in formulas]
    return symbols, formulas, consumed


def run_cli(*paths, exporter=fake_export):
    output = io.StringIO()
    status = 0
    with contextlib.redirect_stdout(output), mock.patch.object(
        checker, "export_formalization", side_effect=exporter
    ):
        for path in paths:
            status = max(status, checker.check_file(path))
    return SimpleNamespace(returncode=status, stdout=output.getvalue(), stderr="")


def run_check(document, tmp_path, **kwargs):
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    return run_cli(path, **kwargs)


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
    ("## 2. 形式化", "### 2. 形式化", "MISSING"),
    ("## 3. 算法无关性自检", "## 2. 形式化", "EXTRA"),
    ("## 3. 算法无关性自检", "## 4. 额外章节", "EXTRA"),
])
def test_chapter_whitelist_is_closed(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert code in result.stdout


def test_chapter_order_is_fixed(tmp_path):
    document = VALID_DOCUMENT.replace("## 2. 形式化", "## 临时", 1)
    document = document.replace("## 3. 算法无关性自检", "## 2. 形式化", 1)
    document = document.replace("## 临时", "## 3. 算法无关性自检", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "ORDER" in result.stdout


@pytest.mark.parametrize("inner_fence", ["```", "````text"])
def test_fenced_heading_is_not_a_chapter(inner_fence, tmp_path):
    block = f"````text\n{inner_fence}\n## 4. 虚假章节\n{inner_fence}\n````"
    document = VALID_DOCUMENT.replace("背景。", "背景。\n\n" + block, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("addition", [
    "条目前说明。",
    "### 术语补充",
    "- 额外列表",
    "> 额外引用",
])
def test_entries_reject_content_outside_entries(addition, tmp_path):
    document = VALID_DOCUMENT.replace("术语：通行网络 G", addition + "\n\n术语：通行网络 G", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "ENTRY" in result.stdout
    assert addition in result.stdout


def test_entries_reject_content_after_formalization(tmp_path):
    document = VALID_DOCUMENT.replace("\n## 3. 算法无关性自检", "\n额外说明。\n\n## 3. 算法无关性自检", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "ENTRY_CONTENT" in result.stdout


@pytest.mark.parametrize(("original", "replacement", "code"), [
    ("术语：通行网络 G", "术语：通行网络 G 额外", "SYMBOL"),
    ("术语：通行网络 G", "术语：通行网络", "ENTRY_HEADER"),
    ("术语：通行网络 G", "术语：通行网络 G,P", "ENTRY_SYMBOL"),
    ("精确含义：带权图。", "含义：带权图。", "ENTRY_MEANING"),
    ("精确含义：带权图。", "精确含义：", "ENTRY_MEANING"),
    ("精确含义：带权图。", "精确含义：带权图。\n无缩进续行。", "ENTRY_CONTENT"),
    ("精确含义：带权图。", "精确含义：带权图。\n  缩进续行。", "ENTRY_MEANING"),
])
def test_entry_schema_is_exact(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert code in result.stdout


@pytest.mark.parametrize(("markup", "name"), [
    (r"\Theta", "Θ"), (r"\Xi_j", "Ξ_j"), (r"\Omega_{i}", "Ω_i"),
    (r"\varphi", "φ"), (r"\varepsilon", "ε"), (r"\lambda", "λ"),
    (r"\mathrm{gain}_k", "gain_k"), (r"\operatorname{cost}(x)", "cost"),
])
def test_markup_and_lean_names_agree(markup, name):
    assert checker.normalized_symbol(markup) == checker.normalized_symbol(name)


def test_entry_rejects_symbols_missing_from_lean(tmp_path):
    document = VALID_DOCUMENT.replace("术语：路径 P", "术语：路径 Q", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "not declared in Lean: Q" in result.stdout


def test_entry_rejects_omitted_lean_symbols(tmp_path):
    block = "术语：通行网络 G\n\n精确含义：带权图。\n\n$$G. \\tag{1}$$\n\n"
    document = VALID_DOCUMENT.replace(block, "", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "missing from chapter 2: G" in result.stdout


def test_entry_rejects_wrong_category(tmp_path):
    block = "术语：路径 P\n\n精确含义：顶点序列。\n\n$$P. \\tag{2}$$\n\n"
    document = VALID_DOCUMENT.replace(block, "", 1)
    document = document.replace("### 2.2 决策变量", block + "### 2.2 决策变量", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "category" in result.stdout


def test_duplicate_entry_symbols_are_rejected(tmp_path):
    block = "术语：通行网络 G\n\n精确含义：带权图。\n\n$$G. \\tag{1}$$\n\n"
    document = VALID_DOCUMENT.replace(block, block + block, 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "duplicate" in result.stdout


def test_formulas_are_regenerated_before_validation(tmp_path):
    document = VALID_DOCUMENT.replace("$$P. \\tag{2}$$", "$$Q. \\tag{2}$$", 1)
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    result = run_cli(path)
    assert result.returncode == 0, result.stdout
    assert path.read_text(encoding="utf-8") == VALID_DOCUMENT


def test_missing_formula_is_inserted_after_its_entry(tmp_path):
    document = VALID_DOCUMENT.replace("\n$$P. \\tag{2}$$\n", "", 1)
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    result = run_cli(path)
    assert result.returncode == 0, result.stdout
    assert path.read_text(encoding="utf-8") == VALID_DOCUMENT


def test_multiple_equations_share_one_formula_block(tmp_path):
    block = "$$\\begin{gathered}\nL([]) \\\\\nL(u::v)\n\\end{gathered}. \\tag{3}$$"
    document = VALID_DOCUMENT.replace(block, "$$wrong. \\tag{3}$$", 1)
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    result = run_cli(path)
    assert result.returncode == 0, result.stdout
    text = path.read_text(encoding="utf-8")
    start = text.index("术语：路径长度 L")
    end = text.index("术语：有效路径 ValidPath")
    assert text[start:end].count("$$") == 2
    assert text == VALID_DOCUMENT


def test_multiple_formula_blocks_are_rejected(tmp_path):
    document = VALID_DOCUMENT.replace("$$G. \\tag{1}$$", "$$G. \\tag{1}$$\n\n$$G. \\tag{1}$$", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "ENTRY_FORMULA" in result.stdout


def test_declaration_without_path_to_optimal_is_rejected(tmp_path):
    def exporter(path):
        symbols, formulas, consumed = fake_export(path)
        consumed = [item for item in consumed if item != ("Derived", "ValidPath")]
        return symbols, formulas, consumed

    result = run_check(VALID_DOCUMENT, tmp_path, exporter=exporter)
    assert result.returncode == 1
    assert "UNCONSUMED" in result.stdout
    assert "ValidPath" in result.stdout
    assert "Optimal" in result.stdout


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
    invalid.write_text(VALID_DOCUMENT + "\n## 4. 额外章节\n", encoding="utf-8")
    result = run_cli(valid, invalid)
    assert result.returncode == 1
    assert f"OK {valid}" in result.stdout
    assert "EXTRA" in result.stdout


def test_cli_reports_read_errors(tmp_path):
    result = run_cli(tmp_path / "missing.md")
    assert result.returncode == 2
    assert "ERROR" in result.stdout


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
