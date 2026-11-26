from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_formalization.py"
EXAMPLE = ROOT / "examples" / "docs" / "shortest-path-formalization.md"
VALID_DOCUMENT = """# 《示例》问题形式化

## 1. 背景与动机

背景。

## 2. 术语与符号表

| 术语 | 符号 | 精确含义 |
|---|---|---|
| 通行网络 | $G$ | 带权图 |
| 路径 | $P$ | 顶点序列 |

## 3. 形式化

给定通行网络 $G$，求路径 $P$。

## 4. 算法无关性自检

只定义问题。
"""


def run_cli(*paths):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *(str(path) for path in paths)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def run_check(document, tmp_path):
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    return run_cli(path)


def test_valid_document_passes(tmp_path):
    result = run_check(VALID_DOCUMENT, tmp_path)
    assert result.returncode == 0
    assert result.stdout.startswith("OK ")
    assert result.stderr == ""


def test_bundled_example_passes():
    result = run_cli(EXAMPLE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("OK ")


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


def test_every_term_is_referenced_in_chapter_three(tmp_path):
    document = VALID_DOCUMENT.replace("给定通行网络 $G$", "给定带权图 $G$", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "TERM" in result.stdout
    assert "通行网络" in result.stdout
    assert "路径" not in result.stdout.split("TERM", 1)[1]


def test_reference_in_another_chapter_does_not_count(tmp_path):
    document = VALID_DOCUMENT.replace("给定通行网络 $G$", "给定带权图 $G$", 1)
    document = document.replace("只定义问题。", "只定义通行网络问题。", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "TERM" in result.stdout
    assert "通行网络" in result.stdout


def test_partial_term_does_not_count_as_a_reference(tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 路径 | $P$ | 顶点序列 |",
        "| 起终点 | $s,t$ | 起点和终点 |",
        1,
    )
    document = document.replace("求路径 $P$", "给定起点 $s$、终点 $t$", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "起终点" in result.stdout


def test_every_symbol_is_referenced_in_chapter_three(tmp_path):
    document = VALID_DOCUMENT.replace("给定通行网络 $G$", "给定通行网络", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "SYMBOL" in result.stdout
    assert result.stdout.rstrip().endswith(": G")
    assert "TERM " not in result.stdout


def test_symbol_reference_in_another_chapter_does_not_count(tmp_path):
    document = VALID_DOCUMENT.replace("给定通行网络 $G$", "给定通行网络", 1)
    document = document.replace("只定义问题。", "只定义问题，使用 $G$。", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "SYMBOL" in result.stdout
    assert result.stdout.rstrip().endswith(": G")


def test_each_comma_separated_symbol_is_required(tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 路径 | $P$ | 顶点序列 |",
        "| 路径 | $s,t$ | 起终点 |",
        1,
    )
    document = document.replace("求路径 $P$", "求路径并保留 $s$", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert result.stdout.count("SYMBOL") == 1
    assert result.stdout.rstrip().endswith(": t")


def test_symbol_substring_inside_an_identifier_does_not_count(tmp_path):
    document = VALID_DOCUMENT.replace("求路径 $P$", "求路径 NP", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "SYMBOL" in result.stdout
    assert result.stdout.rstrip().endswith(": P")


def test_glossary_requires_a_symbol(tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 路径 | $P$ | 顶点序列 |",
        "| 路径 |  | 顶点序列 |",
        1,
    )
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "GLOSSARY_SYMBOL" in result.stdout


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


def test_symbol_matching_ignores_whitespace_inside_math(tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 通行网络 | $G$ | 带权图 |",
        "| 通行网络 | $x_{i,j}$ | 带权图 |",
        1,
    )
    document = document.replace("给定通行网络 $G$", "给定通行网络 $x_{i, j}$", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 0, result.stdout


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


@pytest.mark.parametrize(("declaration", "reference"), [
    ("$F$", "$q \\in F$"),
    ("$P_e$", "$q \\in P_e$"),
    ("$\\prec$", "$L \\prec L'$"),
    ("$\\operatorname{Leaves}(T)$", "$\\mu:\\Theta\\to\\operatorname{Leaves}(T)$"),
    ("$\\mathrm{Esc}_{fork}(T)$", "$q\\in\\mathrm{Esc}_{fork}(T)$"),
    ("$\\partial\\widehat B_i$", "$\\partial\\widehat B_i\\text{ 无自交}$"),
    ("$D(\\varphi)$", "$q \\in D(\\varphi)$"),
    ("$G,\\ dir_i$", "$G,dir_i$"),
    ("$G,\\ \\mathrm{Av}$", "$G,\\mathrm{Av}$"),
    ("$dist(X,Y)$", "$dist(q,S_i)$"),
    ("$arclen(p,q)$", "$arclen(q,q_e)$"),
    ("$\\kappa(s)$", "$\\kappa_{\\gamma_{ab}}(s)$"),
    ("$L_x(T)$", "$L_x(P)$"),
    ("$P_e$", "$P _e$"),
    ("$P_e$", "$P_ e$"),
    ("$x_{i,j}$", "$x_{i ,j}$"),
    ("$\\widehat{B}$", "$\\widehat {B}$"),
])
def test_symbol_reference_supports_latex_usage_forms(declaration, reference, tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 通行网络 | $G$ | 带权图 |",
        f"| 通行网络 | {declaration} | 带权图 |",
        1,
    )
    document = document.replace("给定通行网络 $G$", f"给定通行网络 {reference}", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(("declaration", "reference", "missing"), [
    ("$S$", "$S_i$", "S"),
    ("$G^1$", "G1", "G^1"),
])
def test_symbol_reference_does_not_overmatch(declaration, reference, missing, tmp_path):
    document = VALID_DOCUMENT.replace(
        "| 通行网络 | $G$ | 带权图 |",
        f"| 通行网络 | {declaration} | 带权图 |",
        1,
    )
    document = document.replace("给定通行网络 $G$", f"给定通行网络 {reference}", 1)
    result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "SYMBOL" in result.stdout
    assert result.stdout.rstrip().endswith(f": {missing}")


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
    missing = tmp_path / "missing.md"
    result = run_cli(missing)
    assert result.returncode == 2
    assert "ERROR" in result.stdout
