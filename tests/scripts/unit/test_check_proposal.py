from unittest.mock import patch

import pytest

from scripts._internal.proposal.check import check_file


VERIFIER_TITLE = "# 《最短路径》验证器方案"
SOLVER_TITLE = "# 《最短路径》求解器方案"
VERIFIER_REFERENCES = ("《问题形式化》：docs/formalization.md",)
SOLVER_REFERENCES = (
    *VERIFIER_REFERENCES,
    "《验证器方案》：docs/verifier.md",
    "《验证器实现》：verifier/",
)
MIDDLE_CHAPTERS = (
    "## 2. 核心思想",
    "## 3. 朴素总体流程",
    "## 4. 朴素分步展开",
    "## 5. 工程化逻辑",
    "## 6. 正确性",
)
CORE_IDEA = "朴素主流程。\n朴素子流程。\n\n工程困难。\n\n工程主流程。\n工程子流程。"
NAIVE_VARIABLE_TABLE = "|变量|符号|语义|\n|---|---|---|\n|输入|$x$|给定输入|"
VARIABLE_TABLE = "|变量|符号|CPU对象属性|GPU张量形状|语义|\n|---|---|---|---|---|\n|输入|$x$|||给定输入|"
PSEUDOCODE = """```text
Algorithm P0: ReturnInput(x)

1  return x
```"""
FLOWCHART = """**P0〈返回输入〉流程图**

```mermaid
flowchart TD
    Start(["开始"]) --> Return(["P0-L1：返回输入"])
```"""
CHAPTER_THREE = f"""返回输入。

**输入变量表**

{NAIVE_VARIABLE_TABLE}

**输出变量表**

{NAIVE_VARIABLE_TABLE}

**中间变量表**

{NAIVE_VARIABLE_TABLE}

{PSEUDOCODE}"""
CHAPTER_FOUR = "### 4.1 返回输入 ReturnInput\n\n" + CHAPTER_THREE.replace(
    "Algorithm P0:",
    "Algorithm P1:",
    1,
).replace("ReturnInput(x)\n", "ReturnInput(x)\nCalled by: P0-L1\n", 1)
COMPLEXITY_TABLE = """|操作（来源行）|单次/单位成本|频次阶|小计|span|
|---|---|---|---|---|
|返回输入（A0-L1）|$O(1)$|每任务1次|平均：$O(1)$；最坏：$O(1)$|平均：$O(1)$；最坏：$O(1)$|
|A0整体复杂度|—|—|平均：$O(1)$；最坏：$O(1)$|平均：同上；最坏：同上|"""
CHAPTER_FIVE_SECTION = CHAPTER_FOUR.replace(
    "### 4.1",
    "### 5.0",
    1,
).replace("Algorithm P1:", "Algorithm A0:", 1).replace("P0-L1\n", "宿主入口\n", 1).replace(
    NAIVE_VARIABLE_TABLE, VARIABLE_TABLE,
)
CHAPTER_FIVE = """**调用拓扑**：

```text
Algorithm A0
```

""" + CHAPTER_FIVE_SECTION + "\n\n" + COMPLEXITY_TABLE
CHAPTER_SIX = """### 6.0 返回输入 ReturnInput（A0）

6.01 健全性。返回输入。

6.02 完备性。覆盖输入。

6.03 终止性。单趟返回。

6.04 最优性。N/A——只返回输入。

6.05 资源峰值。N/A——纯CPU算法。"""


def proposal(
    title,
    references,
    before_chapter="",
    chapter_seven_extra="",
    core_idea=CORE_IDEA,
    chapter_three=CHAPTER_THREE,
    chapter_four=CHAPTER_FOUR,
    chapter_five=CHAPTER_FIVE,
    chapter_six=CHAPTER_SIX,
):
    lines = [title]
    if before_chapter:
        lines.extend(["", before_chapter])
    lines.extend(["", "## 1. 问题引用（契约）", "", *references, ""])
    for chapter in MIDDLE_CHAPTERS:
        lines.extend([chapter, ""])
        if chapter == "## 2. 核心思想":
            lines.extend([core_idea, ""])
        if chapter == "## 3. 朴素总体流程":
            lines.extend([chapter_three, ""])
        if chapter == "## 4. 朴素分步展开":
            lines.extend([chapter_four, ""])
        if chapter == "## 5. 工程化逻辑":
            lines.extend([chapter_five, ""])
        if chapter == "## 6. 正确性":
            lines.extend([chapter_six, ""])
    lines.extend([
        "## 7. 备选方案对比",
        "|方案|取舍|",
        "|---|---|",
        "|基线|保留|",
    ])
    if chapter_seven_extra:
        lines.append(chapter_seven_extra)
    return "\n".join(lines) + "\n"


def run_check(document, tmp_path, capsys):
    path = tmp_path / "proposal.md"
    path.write_text(document, encoding="utf-8")
    # These synthetic proposals exercise Markdown only and have no upstream project.
    with patch("scripts._internal.proposal.check.proposal_proof_issues", return_value=[]):
        status = check_file(path)
    output = capsys.readouterr().out
    return status, output


def run_chapter_three_check(chapter_three, tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_three=chapter_three,
    )
    return run_check(document, tmp_path, capsys)


def run_chapter_four_check(chapter_four, tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_four=chapter_four,
    )
    return run_check(document, tmp_path, capsys)


def run_chapter_five_check(chapter_five, tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_five=chapter_five,
    )
    return run_check(document, tmp_path, capsys)


def run_chapter_six_check(chapter_six, tmp_path, capsys):
    chapter_five = CHAPTER_FIVE
    if "6.05 资源峰值。CUDA" in chapter_six:
        chapter_five = chapter_five.replace("$x$|||", "$x$||$(n,)$|")
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_five=chapter_five,
        chapter_six=chapter_six,
    )
    return run_check(document, tmp_path, capsys)


def test_seven_chapters_pass(tmp_path, capsys):
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_all_overlong_lines_are_reported(tmp_path, capsys):
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES)
    document = document.replace("朴素主流程。", "朴素主流程。" + " " * 300, 1)
    document = document.replace("工程困难。", "工程困难。" + " " * 300, 1)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    diagnostics = [line for line in output.splitlines() if "LINE_LENGTH" in line]
    assert len(diagnostics) == 2
    expected_lines = [
        number
        for number, line in enumerate(document.splitlines(), 1)
        if len(line.encode("utf-8")) > 256
    ]
    for number in expected_lines:
        assert f"line {number}:" in output


def test_extra_content_before_first_chapter_fails(tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        before_chapter="多余内容",
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "PREAMBLE" in output


def test_chapter_seven_contains_non_table_content_fails(tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_seven_extra="额外说明",
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "FINAL" in output


def test_verifier_single_reference_passes(tmp_path, capsys):
    document = proposal(VERIFIER_TITLE, VERIFIER_REFERENCES)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_solver_three_references_pass(tmp_path, capsys):
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_verifier_additional_references_fail(tmp_path, capsys):
    document = proposal(VERIFIER_TITLE, SOLVER_REFERENCES)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "REFERENCES" in output


def test_solver_fourth_reference_fails(tmp_path, capsys):
    references = (*SOLVER_REFERENCES, "《补充材料》：docs/extra.md")
    document = proposal(SOLVER_TITLE, references)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "REFERENCES" in output


def test_chapter_two_with_two_paragraphs_fails(tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        core_idea="第一段。\n\n第二段。",
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "CORE_IDEA" in output


def test_chapter_two_with_four_paragraphs_fails(tmp_path, capsys):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        core_idea="第一段。\n\n第二段。\n\n第三段。\n\n第四段。",
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "CORE_IDEA" in output


def test_chapter_three_accepts_optional_flowchart(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(
        "```text",
        f"{FLOWCHART}\n\n```text",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_three_accepts_thirty_pseudocode_lines(tmp_path, capsys):
    operations = "\n".join(f"{line}  x ← x" for line in range(1, 31))
    chapter = CHAPTER_THREE.replace("1  return x", operations, 1)
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_three_rejects_extra_subsection(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(
        "```text",
        "### 补充说明\n\n额外内容。\n\n```text",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_rejects_multiline_introduction(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace("返回输入。", "第一行。\n第二行。", 1)
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_rejects_heading_as_introduction(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace("返回输入。", "### 一句话", 1)
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_requires_variable_tables(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(NAIVE_VARIABLE_TABLE, "输入为x。", 1)
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_requires_all_variable_tables(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(
        f"**输出变量表**\n\n{NAIVE_VARIABLE_TABLE}\n\n",
        "",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_missing_trailing_blocks_fails_cleanly(tmp_path, capsys):
    chapter = CHAPTER_THREE.split("**输出变量表**", 1)[0]
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_requires_exact_variable_columns(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(
        "|变量|符号|语义|",
        "|变量|符号|语义|备注|",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


@pytest.mark.parametrize("title", ["输入变量表", "输出变量表", "中间变量表"])
@pytest.mark.parametrize("chapter", ["chapter_three", "chapter_four", "chapter_five"])
def test_variable_table_schema_is_fixed_by_chapter(title, chapter, tmp_path, capsys):
    sections = {"chapter_three": CHAPTER_THREE, "chapter_four": CHAPTER_FOUR, "chapter_five": CHAPTER_FIVE}
    correct, wrong = (VARIABLE_TABLE, NAIVE_VARIABLE_TABLE) if chapter == "chapter_five" else (
        NAIVE_VARIABLE_TABLE, VARIABLE_TABLE,
    )
    sections[chapter] = sections[chapter].replace(f"**{title}**\n\n{correct}", f"**{title}**\n\n{wrong}", 1)
    status, output = run_check(proposal(SOLVER_TITLE, SOLVER_REFERENCES, **sections), tmp_path, capsys)
    assert status == 1
    assert "VARIABLE_HEADER" in output


def test_chapter_three_requires_specified_column_names(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(
        "|变量|符号|语义|",
        "|名称|符号|语义|",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_rejects_extra_flowchart_content(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(
        "```text",
        f"{FLOWCHART}\n\n流程图说明。\n\n```text",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_rejects_extra_pseudocode_content(tmp_path, capsys):
    chapter = CHAPTER_THREE + "\n\n补充说明。"
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


@pytest.mark.parametrize("extra", [
    "输入: x", "输出：x", "前提: x 有效", "约定: V_A9 仅用于资源证明", "任意字段：x",
    "无标签的额外说明。", "   约定：V_A11", "2  仅用于资源证明。", "2  约定: V_A9",
    "Called by: P1-L2", "Algorithm P0: Again(x)", "2  return x  约定：V_A9",
])
def test_pseudocode_rejects_extraneous_lines(tmp_path, capsys, extra):
    chapter = CHAPTER_THREE.replace("1  return x", "1  return x\n" + extra)
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_three=chapter)
    status, output = run_check(document, tmp_path, capsys)
    line = document.splitlines().index(extra) + 1
    assert status == 1
    assert f"proposal.md:{line}:" in output and "PSEUDOCODE_CONTENT" in output


@pytest.mark.parametrize("extra", ["输入: x", "输出：x", "前提: x 有效", "约定: V_A9", "无标签说明。"])
def test_pseudocode_rejects_extra_header_fields(tmp_path, capsys, extra):
    chapter = CHAPTER_FOUR.replace("Called by: P0-L1", "Called by: P0-L1\n" + extra)
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1 and "PSEUDOCODE_CONTENT" in output


def test_caller_and_explanations_cannot_satisfy_symbol_check(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("宿主入口", "V_A9").replace(
        "**中间变量表**\n\n" + VARIABLE_TABLE,
        "**中间变量表**\n\n" + VARIABLE_TABLE + "\n|驻留数据|V_A9|||仅作证明|",
    ).replace("1  return x", "约定: V_A9 仅用于资源证明\n\n1  return x")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "PSEUDOCODE_CONTENT" in output and "not used in pseudocode: V_A9" in output


@pytest.mark.parametrize("separator", ["\n", "   "])
def test_pseudocode_accepts_wrapped_signature_expression_and_caller(tmp_path, capsys, separator):
    chapter = CHAPTER_FOUR.replace("ReturnInput(x)\nCalled by:", "ReturnInput(\n    x)" + separator + "Called by:")
    chapter = chapter.replace("1  return x", '1  x ← Select(\n         x, "约定: 不是字段")\n2  return x')
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 0, output


@pytest.mark.parametrize("replacement", ["", "Called by:", "Called by: P0-L1\nCalled by: P0-L2"])
def test_subprocedure_requires_one_caller(tmp_path, capsys, replacement):
    chapter = CHAPTER_FOUR.replace("Called by: P0-L1", replacement)
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1 and "PSEUDOCODE" in output


def test_chapter_three_requires_pseudocode(tmp_path, capsys):
    chapter = CHAPTER_THREE.replace(PSEUDOCODE, "", 1)
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_three_rejects_more_than_thirty_pseudocode_lines(
    tmp_path,
    capsys,
):
    operations = "\n".join(f"{line}  x ← x" for line in range(1, 32))
    chapter = CHAPTER_THREE.replace("1  return x", operations, 1)
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_four_accepts_multiple_subsections(tmp_path, capsys):
    second = CHAPTER_FOUR.replace("### 4.1", "### 4.2", 1).replace(
        "Algorithm P1:",
        "Algorithm P2:",
        1,
    )
    status, output = run_chapter_four_check(
        CHAPTER_FOUR + "\n\n" + second,
        tmp_path,
        capsys,
    )
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_four_accepts_optional_flowchart(tmp_path, capsys):
    flowchart = FLOWCHART.replace("P0", "P1")
    chapter = CHAPTER_FOUR.replace(
        "```text",
        f"{flowchart}\n\n```text",
        1,
    )
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_three_rejects_sequence_diagram(tmp_path, capsys):
    sequence = FLOWCHART.replace("flowchart TD", "sequenceDiagram", 1)
    chapter = CHAPTER_THREE.replace(
        "```text",
        f"{sequence}\n\n```text",
        1,
    )
    status, output = run_chapter_three_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_THREE" in output


def test_chapter_four_rejects_sequence_diagram(tmp_path, capsys):
    sequence = FLOWCHART.replace("P0", "P1").replace(
        "flowchart TD",
        "sequenceDiagram",
        1,
    )
    chapter = CHAPTER_FOUR.replace(
        "```text",
        f"{sequence}\n\n```text",
        1,
    )
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_four_rejects_content_outside_subsections(tmp_path, capsys):
    chapter = "章首说明。\n\n" + CHAPTER_FOUR
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_FOUR" in output


def test_chapter_four_requires_continuous_subsection_numbers(tmp_path, capsys):
    chapter = CHAPTER_FOUR.replace("### 4.1", "### 4.2", 1)
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_FOUR" in output


def test_chapter_four_checks_subsection_contents(tmp_path, capsys):
    chapter = CHAPTER_FOUR.replace(
        "|变量|符号|语义|",
        "|变量|符号|语义|备注|",
        1,
    )
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_four_requires_matching_algorithm_number(tmp_path, capsys):
    chapter = CHAPTER_FOUR.replace("Algorithm P1:", "Algorithm P0:", 1)
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_four_rejects_more_than_thirty_pseudocode_lines(
    tmp_path,
    capsys,
):
    operations = "\n".join(f"{line}  x ← x" for line in range(1, 32))
    chapter = CHAPTER_FOUR.replace("1  return x", operations, 1)
    status, output = run_chapter_four_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_accepts_registered_symbols_and_same_markers(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|取值：x||", 1)
    chapter = chapter.replace("$O(1)$", "$O(x)$").replace("同上", "同左")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_accepts_sequence_diagram(tmp_path, capsys):
    sequence = FLOWCHART.replace("P0", "A0").replace("流程图", "时序图")
    sequence = sequence.replace("flowchart TD", "sequenceDiagram", 1)
    chapter = CHAPTER_FIVE.replace(
        "```text\nAlgorithm A0: ReturnInput",
        f"{sequence}\n\n```text\nAlgorithm A0: ReturnInput",
        1,
    )
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_requires_complexity_table(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("\n\n" + COMPLEXITY_TABLE, "", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_requires_exact_complexity_header(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("|span|", "|span（$T_\\infty$ 贡献）|", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_cost_unit_suffix(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$O(1)$", "$O(1)$/顶点", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_extra_cell_text(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace(
        "平均：$O(1)$；最坏：$O(1)$",
        "平均：$O(1)$；最坏：$O(1)$串行",
        1,
    )
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_accepts_unestablished_average(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("平均：$O(1)$", "平均：未建立")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


@pytest.mark.parametrize("cell", ["同上", "同左", "—"])
def test_chapter_five_requires_average_and_worst_fields(cell, tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("平均：$O(1)$；最坏：$O(1)$", cell, 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "BOUND_CELL: expected 平均：…；最坏：…" in output


@pytest.mark.parametrize("worst", ["未建立", "—", "--", "", "无效"])
def test_chapter_five_rejects_invalid_worst(worst, tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace(
        "平均：$O(1)$；最坏：$O(1)$",
        f"平均：$O(1)$；最坏：{worst}",
        1,
    )
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "BOUND_CELL: worst: expected O(...) with input-scale symbols" in output


def test_chapter_five_rejects_unregistered_symbol(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$O(1)$", "$O(y)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_natural_language_in_cost(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$O(1)$", "$O(顶点数)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_assignment_in_cost_cell(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$O(1)$", "$T_1=O(1)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_requires_call_topology(tmp_path, capsys):
    chapter = "### 5.0" + CHAPTER_FIVE.split("### 5.0", 1)[1]
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_FIVE" in output


def test_chapter_five_requires_matching_algorithm_number(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("Algorithm A0:", "Algorithm A1:", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_four_reports_all_invalid_subsections(tmp_path, capsys):
    second = CHAPTER_FOUR.replace("### 4.1", "### 4.2", 1).replace(
        "Algorithm P1:",
        "Algorithm P2:",
        1,
    )
    third = CHAPTER_FOUR.replace("### 4.1", "### 4.3", 1).replace(
        "Algorithm P1:",
        "Algorithm P3:",
        1,
    )
    third = third.replace("|变量|符号|语义|", "|变量|符号|语义|备注|", 1)
    first = CHAPTER_FOUR.replace("|变量|符号|语义|", "|变量|符号|语义|备注|", 1)
    chapter = first + "\n\n" + second + "\n\n" + third
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_four=chapter)
    bad_lines = [
        number
        for number, line in enumerate(document.splitlines(), 1)
        if line == "|变量|符号|语义|备注|"
    ]
    first_line, third_line = bad_lines
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output
    assert f"proposal.md:{first_line}: 4.1" in output
    assert f"proposal.md:{third_line}: 4.3" in output
    assert ": 4.2 " not in output
    assert "CHAPTER_FOUR" not in output


def test_chapter_five_reports_all_invalid_subsections(tmp_path, capsys):
    second = CHAPTER_FIVE_SECTION.replace("### 5.0", "### 5.1", 1).replace(
        "Algorithm A0:",
        "Algorithm A1:",
        1,
    )
    second += "\n\n" + COMPLEXITY_TABLE.replace("A0", "A1")
    third = CHAPTER_FIVE_SECTION.replace("### 5.0", "### 5.2", 1).replace(
        "Algorithm A0:",
        "Algorithm A2:",
        1,
    )
    third += "\n\n" + COMPLEXITY_TABLE.replace("A0", "A2").replace(
        "$O(1)$",
        "$O(y)$",
        1,
    )
    chapter = CHAPTER_FIVE.replace("$O(1)$", "$O(y)$", 1)
    chapter += "\n\n" + second + "\n\n" + third
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter)
    first_row = COMPLEXITY_TABLE.splitlines()[2].replace("$O(1)$", "$O(y)$", 1)
    third_row = COMPLEXITY_TABLE.replace("A0", "A2").splitlines()[2]
    third_row = third_row.replace("$O(1)$", "$O(y)$", 1)
    first_line = document.splitlines().index(first_row) + 1
    third_line = document.splitlines().index(third_row) + 1
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output
    assert f"proposal.md:{first_line}: 5.0" in output
    assert f"proposal.md:{third_line}: 5.2" in output
    assert ": 5.1 " not in output
    assert "CHAPTER_FIVE" not in output


def test_chapter_five_rejects_text_after_complexity_table(tmp_path, capsys):
    chapter = CHAPTER_FIVE + "\n\n任意推导文字。"
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output
    assert ": 5.0 " in output


def chapter_five_with_local_symbol(table_title, symbol):
    table = VARIABLE_TABLE.replace("$x$", f"${symbol}$")
    chapter = CHAPTER_FIVE.replace(
        f"**{table_title}**\n\n{VARIABLE_TABLE}",
        f"**{table_title}**\n\n{table}",
        1,
    )
    return chapter.replace("1  return x", f"1  return {symbol}", 1)


def test_chapter_five_requires_every_variable_symbol_in_pseudocode(
        tmp_path, capsys,
):
    chapter = CHAPTER_FIVE
    symbols = ("unused_input", "unused_output", "unused_intermediate")
    for title, symbol in zip(("输入变量表", "输出变量表", "中间变量表"), symbols):
        table = VARIABLE_TABLE.replace("$x$", f"${symbol}$")
        chapter = chapter.replace(
            f"**{title}**\n\n{VARIABLE_TABLE}",
            f"**{title}**\n\n{table}",
            1,
        )
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert output.count("PSEUDOCODE_SYMBOL") == 3
    for symbol in symbols:
        row = f"|输入|${symbol}$|||给定输入|"
        source_line = document.splitlines().index(row) + 1
        assert f"proposal.md:{source_line}: 5.0" in output
        assert f"not used in pseudocode: {symbol}" in output


def test_chapter_five_accepts_multiple_symbols_from_one_table_row(
        tmp_path, capsys,
):
    input_table = VARIABLE_TABLE + "\n|路径参数|$k_{e,j},k_j$|||两个符号|"
    chapter = CHAPTER_FIVE.replace(
        f"**输入变量表**\n\n{VARIABLE_TABLE}",
        f"**输入变量表**\n\n{input_table}",
        1,
    )
    chapter = chapter.replace("1  return x", "1  return x+k_{e,j}+k_j", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_symbol_usage_rule_does_not_apply_to_naive_chapters(
        tmp_path, capsys,
):
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_three=CHAPTER_THREE.replace("$x$", "$unused_naive$"),
        chapter_four=CHAPTER_FOUR.replace("$x$", "$unused_detail$"),
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_accepts_equivalent_unicode_symbol_forms(
        tmp_path, capsys,
):
    replacements = (
        ("输入变量表", r"$\{\widehat C_k\}$"),
        ("输出变量表", r"$\mathcal G_A$"),
        ("中间变量表", r"$\eta$"),
    )
    chapter = CHAPTER_FIVE
    for title, symbol in replacements:
        table = VARIABLE_TABLE.replace("$x$", symbol)
        chapter = chapter.replace(
            f"**{title}**\n\n{VARIABLE_TABLE}",
            f"**{title}**\n\n{table}",
            1,
        )
    chapter = chapter.replace(
        "|输入|$\\eta$|||给定输入|",
        "|输入|$\\eta$|||给定输入|\n|输出|$g1\\_pass$|||给定输入|\n"
        "|曲线|$\\{\\widetilde C_k\\}$|||给定输入|",
        1,
    )
    chapter = chapter.replace(
        "1  return x",
        "1  return Ĉ_k+𝒢_A+η+g1_pass+C̃_k",
        1,
    )
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_accepts_coefficients_subscripts_and_delimiters(
        tmp_path, capsys,
):
    replacements = (
        ("输入变量表", r"$\epsilon_{fp32}$"),
        ("输出变量表", r"$C_3$"),
        ("中间变量表", r"$\lvert P_e\rvert$"),
    )
    chapter = CHAPTER_FIVE
    for title, symbol in replacements:
        table = VARIABLE_TABLE.replace("$x$", symbol)
        chapter = chapter.replace(
            f"**{title}**\n\n{VARIABLE_TABLE}",
            f"**{title}**\n\n{table}",
            1,
        )
    chapter = chapter.replace("1  return x", "1  return 8ε_fp32+C₃+|P_e|", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_rejects_intermediate_symbol_in_cost(tmp_path, capsys):
    chapter = chapter_five_with_local_symbol("中间变量表", "z")
    chapter = chapter.replace("$O(1)$", "$O(z)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_output_symbol_in_subtotal(tmp_path, capsys):
    chapter = chapter_five_with_local_symbol("输出变量表", "z")
    chapter = chapter.replace("平均：$O(1)$", "平均：$O(z)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_intermediate_symbol_in_frequency(tmp_path, capsys):
    chapter = chapter_five_with_local_symbol("中间变量表", "z")
    chapter = chapter.replace("每任务1次", "$z$次", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SECTION" in output


def test_chapter_five_rejects_scale_from_input_semantics(tmp_path, capsys):
    input_table = VARIABLE_TABLE.replace("给定输入", "含$n$个元素")
    chapter = CHAPTER_FIVE.replace(
        f"**输入变量表**\n\n{VARIABLE_TABLE}",
        f"**输入变量表**\n\n{input_table}",
        1,
    )
    chapter = chapter.replace("$O(1)$", "$O(n)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "SEMANTIC_SCALE" in output and "COST_CELL" in output


def test_all_complexity_columns_use_input_attributes_and_gpu_dimensions(tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||", r"$x$|面数：$N_{face}$；边数：m|$(k,3)$|")
    chapter = CHAPTER_FIVE.replace(VARIABLE_TABLE, table, 1)
    chapter = chapter.replace("$O(1)$", "$O(N_face+k+m)$").replace("每任务1次", "至多 2*m 次")
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=cuda_resource_chapter())
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0, output


@pytest.mark.parametrize("expression", ["x", "label", "note", "N", "face"])
def test_complexity_cannot_borrow_names_or_split_a_subscript(expression, tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||给定输入", r"$x$|label：$N_{face}$||与 $note$ 同向")
    chapter = CHAPTER_FIVE.replace(VARIABLE_TABLE, table, 1).replace("O(1)", f"O({expression})")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1 and f"non-input symbols: {expression}" in output


def test_frequency_checks_unmarked_symbols_throughout_prose(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("每任务1次", "每条路径重复 ghost 层（A0-L1）")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1 and "FREQUENCY_CELL: non-input symbols: ghost" in output


def test_bare_cpu_expression_and_marked_attribute_in_text(tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||", r"$x$|节点上界：a + b；边数：至多 $\ell$ 条||")
    chapter = CHAPTER_FIVE.replace(VARIABLE_TABLE, table, 1).replace("O(1)", r"O(a+b+\ell)")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0, output


@pytest.mark.parametrize("title", ["输出变量表", "中间变量表"])
@pytest.mark.parametrize(("cpu", "gpu"), [("数量：m", ""), ("", "(m,)")])
def test_noninput_sizes_do_not_authorize_complexity(title, cpu, gpu, tmp_path, capsys):
    local = VARIABLE_TABLE.replace("$x$|||", f"$x$|{cpu}|{gpu}|")
    chapter = CHAPTER_FIVE.replace(f"**{title}**\n\n{VARIABLE_TABLE}", f"**{title}**\n\n{local}")
    chapter = chapter.replace("O(1)", "O(m)").replace("每任务1次", "至多 m 次")
    proof = cuda_resource_chapter() if gpu else CHAPTER_SIX
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=proof)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and all(code in output for code in ("COST_CELL", "FREQUENCY_CELL", "BOUND_CELL"))
    assert "UNUSED_" not in output


@pytest.mark.parametrize(("column", "value", "error"), [
    (1, "$O(n+m+k)$", "COST_CELL"), (2, "至多 $n+m+k$ 次", "FREQUENCY_CELL"),
    (3, "平均：$O(n)$；最坏：$O(m+k)$", "BOUND_CELL"), (4, "平均：$O(m+k)$；最坏：$O(n)$", "BOUND_CELL"),
])
def test_declared_noninput_references_only_report_the_source_error(column, value, error, tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|输入数：n||", 1)
    local = VARIABLE_TABLE.replace("$x$|||", "$x$|面数：m|(k,)|")
    chapter = chapter.replace(f"**中间变量表**\n\n{VARIABLE_TABLE}", f"**中间变量表**\n\n{local}")
    row = COMPLEXITY_TABLE.splitlines()[2]
    cells = row.strip("|").split("|")
    cells[column] = value
    chapter = chapter.replace(row, "|" + "|".join(cells) + "|")
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=cuda_resource_chapter())
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and len(output.splitlines()) == 1
    assert error in output and "non-input symbols: k, m" in output


def test_noninput_attribute_use_preserves_unknown_and_unused_diagnostics(tmp_path, capsys):
    local = VARIABLE_TABLE.replace("$x$|||", "$x$|计数：m+r；模式：稀疏||")
    chapter = CHAPTER_FIVE.replace(f"**输出变量表**\n\n{VARIABLE_TABLE}", f"**输出变量表**\n\n{local}")
    chapter = chapter.replace("$O(1)$", "$O(m+ghost)$", 1).replace("每任务1次", "`模式：稀疏` 时执行1次")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1 and "COST_CELL: non-input symbols: ghost, m" in output
    assert "FREQUENCY_CELL: unknown CPU input attribute: 模式：稀疏" in output
    unused = [line for line in output.splitlines() if "UNUSED_" in line]
    assert len(unused) == 1 and unused[0].endswith("计数：m+r: not used in complexity: r")


def test_shared_output_dimension_does_not_hide_invalid_input_usage(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|输入数：n||", 1)
    local = VARIABLE_TABLE.replace("$x$|||", "$x$|输出数：n|(n,)|")
    chapter = chapter.replace(f"**输出变量表**\n\n{VARIABLE_TABLE}", f"**输出变量表**\n\n{local}")
    chapter = chapter.replace("$O(1)$", "$O(n+ghost)$", 1)
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=cuda_resource_chapter())
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and "COST_CELL: non-input symbols: ghost" in output
    unused = [line for line in output.splitlines() if "UNUSED_CPU_ATTRIBUTE" in line]
    assert len(unused) == 1 and "输入数：n" in unused[0]


@pytest.mark.parametrize("properties", ["面数", "：n", "面数：", "面数：n；无键值对", "面数：n 边数：m"])
def test_cpu_attributes_require_complete_pairs(properties, tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||", f"$x$|{properties}||")
    status, output = run_chapter_five_check(CHAPTER_FIVE.replace(VARIABLE_TABLE, table, 1), tmp_path, capsys)
    assert status == 1 and "CPU_ATTRIBUTE" in output


@pytest.mark.parametrize("title", ["输入变量表", "输出变量表", "中间变量表"])
def test_semantic_scale_declarations_are_rejected_even_if_unused(title, tmp_path, capsys):
    table = VARIABLE_TABLE.replace("给定输入", "规模：$n$ 个面")
    chapter = CHAPTER_FIVE.replace(f"**{title}**\n\n{VARIABLE_TABLE}", f"**{title}**\n\n{table}")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1 and "SEMANTIC_SCALE" in output


def test_cpu_properties_do_not_declare_gpu_storage(tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||", "$x$|面数：n；内核：几何内核||")
    chapter = CHAPTER_FIVE.replace(VARIABLE_TABLE, table, 1).replace("O(1)", "O(n)")
    chapter = chapter.replace("每任务1次", "`内核：几何内核` 时每任务1次")
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0, output
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=cuda_resource_chapter())
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and "RESOURCE_PROOF" in output


@pytest.mark.parametrize(("column", "value"), [
    (1, "$O(n)$"), (2, "至多 $n$ 次"), (3, "平均：未建立；最坏：$O(n)$"),
    (4, "平均：$O(n)$；最坏：$O(n)$"),
])
def test_each_complexity_column_can_use_a_cpu_attribute(column, value, tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|面数：n||", 1)
    row = COMPLEXITY_TABLE.splitlines()[2]
    cells = row.strip("|").split("|")
    cells[column] = value
    status, output = run_chapter_five_check(chapter.replace(row, "|" + "|".join(cells) + "|"), tmp_path, capsys)
    assert status == 0, output


def test_unused_attribute_reports_the_declaration_and_missing_symbols(tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||", "$x$|面数：n；节点上界：n+m||")
    chapter = CHAPTER_FIVE.replace(VARIABLE_TABLE, table, 1).replace("O(1)", "O(n)")
    chapter = chapter.replace("返回输入（A0-L1）", "返回输入 m（A0-L1）")
    chapter = chapter.replace("1  return x", "1  m ← 1；return x")
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter)
    line = document.splitlines().index(table.splitlines()[-1]) + 1
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and len(output.splitlines()) == 1
    assert f"proposal.md:{line}:" in output and "UNUSED_CPU_ATTRIBUTE: $x$ 节点上界：n+m:" in output
    assert output.rstrip().endswith(": m")


@pytest.mark.parametrize("cell", ["$O(n+ghost)$", "平均：$O(n)$；最坏：$O(ghost)$"])
def test_invalid_complexity_cell_does_not_cover_attribute(cell, tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|面数：n||", 1)
    row = COMPLEXITY_TABLE.splitlines()[2].split("|")
    row[4 if cell.startswith("平均") else 2] = cell
    chapter = chapter.replace(COMPLEXITY_TABLE.splitlines()[2], "|".join(row))
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1 and "UNUSED_CPU_ATTRIBUTE" in output


@pytest.mark.parametrize("pair", ["维数：1", "内核：几何内核", "格式：CSR"])
def test_fixed_attribute_requires_a_matching_reference(pair, tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", f"$x$|{pair}||", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1 and "UNUSED_CPU_ATTRIBUTE" in output
    for frequency in (f"`{pair}`", "`其他：1` 时执行1次"):
        status, output = run_chapter_five_check(chapter.replace("每任务1次", frequency), tmp_path, capsys)
        assert status == 1 and "UNUSED_CPU_ATTRIBUTE" in output and "FREQUENCY_CELL" in output
    status, output = run_chapter_five_check(chapter.replace("每任务1次", f"`{pair}` 时执行1次"), tmp_path, capsys)
    assert status == 0, output


def test_child_complexity_and_resource_proof_do_not_cover_parent_attribute(tmp_path, capsys):
    document = called_resource_proposal()
    start = document.index("### 5.1 ")
    parent = document[:start].replace("$x$||$()$|", "$x$|面数：x|$()$|", 1)
    child = document[start:].replace("$x$||$()$|", "$x$|面数：x|$()$|", 1).replace("$O(1)$", "$O(x)$", 1)
    document = parent + child
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and len(output.splitlines()) == 1
    assert "5.0" in output and "UNUSED_CPU_ATTRIBUTE" in output


def test_chapter_five_rejects_previous_four_column_schema(tmp_path, capsys):
    old = "|变量|符号|GPU张量形状|语义|\n|---|---|---|---|\n|输入|$x$||给定输入|"
    status, output = run_chapter_five_check(CHAPTER_FIVE.replace(VARIABLE_TABLE, old, 1), tmp_path, capsys)
    assert status == 1 and "VARIABLE_HEADER" in output


def test_chapter_five_reports_each_complexity_cell_error(tmp_path, capsys):
    chapter = chapter_five_with_local_symbol("中间变量表", "z")
    first_row = COMPLEXITY_TABLE.splitlines()[2]
    bad_row = (
        "|返回输入（A0-L1）|$O(z)$|$z$次|"
        "平均：$O(z)$；最坏：$O(z)$|无效|"
    )
    chapter = chapter.replace(first_row, bad_row, 1)
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter)
    source_line = document.splitlines().index(bad_row) + 1
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert output.count("SECTION ") == 4
    assert output.count(f"proposal.md:{source_line}:") == 4
    assert "COST_CELL" in output
    assert "FREQUENCY_CELL" in output
    assert output.count("BOUND_CELL") == 2
    assert "non-input symbols: z" in output


def test_chapter_five_reports_pseudocode_and_complexity_errors(tmp_path, capsys):
    operations = "\n".join(f"{line}  x ← x" for line in range(1, 32))
    chapter = CHAPTER_FIVE.replace("1  return x", operations, 1)
    chapter = chapter.replace("\n\n" + COMPLEXITY_TABLE, "", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "PSEUDOCODE" in output
    assert "COMPLEXITY_TABLE" in output
    assert output.count("SECTION ") == 2


def test_chapter_five_accepts_unicode_delimiters_around_input(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|取值：x||", 1)
    chapter = chapter.replace("$O(1)$", "$O(∣x∣)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_accepts_standard_math_commands(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace("$x$|||", "$x$|取值：x||", 1)
    chapter = chapter.replace("$O(1)$", "$O(\\lvert x\\rvert+\\deg(x))$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_five_does_not_report_numeric_subscript_as_symbol(tmp_path, capsys):
    chapter = chapter_five_with_local_symbol("中间变量表", "C_3")
    chapter = chapter.replace("$O(1)$", "$O(C_3)$", 1)
    status, output = run_chapter_five_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "non-input symbols: C_3\n" in output
    assert "3, C_3" not in output


def test_chapter_five_rejects_content_between_title_and_table(tmp_path, capsys):
    chapter = CHAPTER_FIVE.replace(
        "|操作（来源行）",
        "**A0 逐操作复杂度表**\n\n说明文字。\n\n|操作（来源行）",
        1,
    )
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter)
    source_line = document.splitlines().index("说明文字。") + 1
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "COMPLEXITY_CONTENT" in output
    assert f"proposal.md:{source_line}:" in output


def expanded_touchstone():
    return """- **金1**
  - **杀伤**：漏返回输入。
  - **期望**：A0
    - $x$=输入值
  - **输入**：A0
    - $x$=输入值"""


def test_chapter_six_accepts_expanded_touchstone(tmp_path, capsys):
    chapter = CHAPTER_SIX.replace("6.02", expanded_touchstone() + "\n\n6.02", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_six_rejects_flat_touchstone(tmp_path, capsys):
    flat = """**金1**
**杀伤**：漏返回输入。
**期望**：A0
$x$=输入值
**输入**：A0
$x$=输入值"""
    chapter = CHAPTER_SIX.replace("6.02", flat + "\n\n6.02", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_chapter_six_rejects_indented_touchstone_title(tmp_path, capsys):
    gold = expanded_touchstone().replace("- **金1**", "  - **金1**", 1)
    chapter = CHAPTER_SIX.replace("6.02", gold + "\n\n6.02", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_chapter_six_rejects_misindented_touchstone_field(tmp_path, capsys):
    gold = expanded_touchstone().replace("  - **期望**", "    - **期望**", 1)
    chapter = CHAPTER_SIX.replace("6.02", gold + "\n\n6.02", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "EXPECTED_HEADER" in output


def test_chapter_six_rejects_misindented_touchstone_variable(tmp_path, capsys):
    gold = expanded_touchstone().replace("    - $x$=输入值", "      - $x$=输入值", 1)
    chapter = CHAPTER_SIX.replace("6.02", gold + "\n\n6.02", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "EXPECTED_OUTPUT" in output


def test_chapter_six_rejects_extra_prose(tmp_path, capsys):
    chapter = "额外说明。\n\n" + CHAPTER_SIX
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_chapter_six_rejects_touchstone_title_suffix(tmp_path, capsys):
    chapter = CHAPTER_SIX.replace("6.02", expanded_touchstone() + "\n\n6.02", 1)
    chapter = chapter.replace("**金1**", "**金1（T1）**　附加说明", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "TOUCHSTONE_TITLE" in output


def test_chapter_six_requires_input_and_output_lines(tmp_path, capsys):
    chapter = CHAPTER_SIX.replace("6.02", expanded_touchstone() + "\n\n6.02", 1)
    chapter = chapter.replace("    - $x$=输入值\n", "", 2)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "EXPECTED_OUTPUT" in output
    assert "INPUT" in output


def test_chapter_six_requires_one_variable_per_line(tmp_path, capsys):
    input_table = VARIABLE_TABLE + "\n|第二输入|$y$|||第二输入|"
    output_table = VARIABLE_TABLE + "\n|第二输出|$y$|||第二输出|"
    chapter_five = CHAPTER_FIVE.replace(
        f"**输入变量表**\n\n{VARIABLE_TABLE}",
        f"**输入变量表**\n\n{input_table}",
        1,
    )
    chapter_five = chapter_five.replace(
        f"**输出变量表**\n\n{VARIABLE_TABLE}",
        f"**输出变量表**\n\n{output_table}",
        1,
    )
    gold = expanded_touchstone().replace("$x$=输入值", "$x$=1；$y$=2")
    chapter_six = CHAPTER_SIX.replace("6.02", gold + "\n\n6.02", 1)
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_five=chapter_five,
        chapter_six=chapter_six,
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "EXPECTED_OUTPUT" in output
    assert "INPUT" in output


def cuda_resource_chapter():
    return CHAPTER_SIX.replace(
        "6.05 资源峰值。N/A——纯CPU算法。",
        """6.05 资源峰值。CUDA输入与临时量可同时存活。

6.051 输入在调用期间存活，每元素八字节。
`Bytes = 8*prod(shape(x))`

6.052 对拍件按相同形状复算字节数。
`Peak = Bytes`

| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |
|---|---|---|---|
| 返回输入（A0-L1） | $x$ | `Bytes` | `Peak` |

- **金1**
  - **杀伤**：漏算最小输入。
  - **期望**：R=8字节
  - **输入**：A0
    - $x$=1

- **金2**
  - **杀伤**：漏算目标输入。
  - **期望**：R=16字节；error={CUDA错误2}
  - **输入**：A0
    - $x$=2

- **金3**
  - **杀伤**：漏算或重复计算。
  - **期望**：(1,2,3)
  - **输入**：A0
    - $x$=1

| 操作（来源行） | 详细计算 | 汇总 |
|---|---|---|
| 返回输入（A0-L1） | 一次双精度、两次单精度、三次整数操作 | (1,2,3) |""",
    )


def test_chapter_six_accepts_cuda_resource_sequence(tmp_path, capsys):
    status, output = run_chapter_six_check(
        cuda_resource_chapter(), tmp_path, capsys,
    )
    assert status == 0
    assert output.startswith("OK ")


def gpu_proposal():
    table = VARIABLE_TABLE.replace("$x$|||", "$x$||$()$|")
    gpu = CHAPTER_FIVE.replace(VARIABLE_TABLE, table)
    return proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=gpu, chapter_six=cuda_resource_chapter())


def called_resource_proposal():
    document = gpu_proposal()
    first = document.index("### 5.0 ")
    end = document.index("## 6. 正确性", first)
    parent = document[first:end]
    child = parent.replace("5.0", "5.1").replace("A0", "A1").replace("ReturnInput", "Child")
    parent = parent.replace("1  return x", "1  return Child(x)")
    document = document[:first] + parent + child + document[end:]
    document = document.replace("Algorithm A0\n```", "Algorithm A0\n└─ Algorithm A1 Child（A0-L1）\n```", 1)
    proof = cuda_resource_chapter().replace("6.0", "6.1").replace("A0", "A1").replace("ReturnInput", "Child")
    proof = proof.replace("`Peak = Bytes`", "`Peak = Bytes`\n\n6.153 两份工作量。\n`Twice(n) = 2*n`")
    document = document.replace("## 7. ", proof + "\n\n## 7. ", 1)
    return document.replace("`Peak = Bytes`", "`Peak = A1.Twice(A1.Bytes)`", 1)


def test_parent_can_use_child_resource_formulas_in_proof_and_table(tmp_path, capsys):
    document = called_resource_proposal().replace("| `Bytes` | `Peak` |", "| `A1.Bytes` | `A1.Twice(Bytes)` |", 1)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0, output


@pytest.mark.parametrize("reference", [
    "A2.Bytes", "A0.Bytes", "A1.missing", "A1.x", "shape(A1.x)", "A1.Bytes()", "A1.Twice", "A1.Twice(1,2)",
])
def test_parent_rejects_invalid_child_resource_reference(reference, tmp_path, capsys):
    document = called_resource_proposal().replace("A1.Twice(A1.Bytes)", reference, 1)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and "RESOURCE_PROOF" in output


@pytest.mark.parametrize(("before", "after"), [
    ("└─ Algorithm A1 Child（A0-L1）", ""),
    ("1  return Child(x)", "1  return x"),
    ("`Twice(n) = 2*n`", "`Twice(n) = 2*missing`"),
    ("`Twice(n) = 2*n`", "`Twice(n) = A0.Peak+n`"),
])
def test_child_resource_proof_must_exist_on_a_direct_call(before, after, tmp_path, capsys):
    document = called_resource_proposal().replace(before, after)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and "RESOURCE_PROOF" in output


def test_circular_resource_dependencies_are_not_proofs(tmp_path, capsys):
    document = called_resource_proposal().replace(
        "└─ Algorithm A1 Child（A0-L1）",
        "└─ Algorithm A1 Child（A0-L1）\n   └─ Algorithm A0 ReturnInput（A1-L1）",
    )
    start = document.index("### 5.1 ")
    document = document[:start] + document[start:].replace("1  return x", "1  return ReturnInput(x)", 1)
    document = document.replace("`Twice(n) = 2*n`", "`Twice(n) = n+A0.Peak`")
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and "RESOURCE_PROOF" in output

    status, output = run_check(document.replace("n+A0.Peak", "n+A0.Bytes"), tmp_path, capsys)
    assert status == 0, output


def test_shape_formulas_use_prior_proofs_and_scalar_shape(tmp_path, capsys):
    status, output = run_check(gpu_proposal(), tmp_path, capsys)
    assert status == 0, output


@pytest.mark.parametrize("title", ["输入变量表", "输出变量表", "中间变量表"])
def test_unused_gpu_shape_in_each_variable_table(title, tmp_path, capsys):
    table = f"**{title}**\n\n{VARIABLE_TABLE}"
    chapter = CHAPTER_FIVE.replace(table, table.replace("$x$|||", "$x$||()|"))
    proof = cuda_resource_chapter().replace("8*prod(shape(x))", "8")
    proof = proof.replace("每元素八字节。", "每元素八字节，元素个数见 shape(x)。")
    proof = proof.replace("一次双精度、两次单精度、三次整数操作", "对 shape(x) 中的元素计数")
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=proof)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert len(output.splitlines()) == 1 and "UNUSED_GPU_SHAPE" in output and output.rstrip().endswith(": x")


def test_complexity_dimension_does_not_cover_a_missing_resource_shape_read(tmp_path, capsys):
    local = VARIABLE_TABLE.replace("$x$|||", "$x$||(m,)|")
    chapter = CHAPTER_FIVE.replace(f"**输出变量表**\n\n{VARIABLE_TABLE}", f"**输出变量表**\n\n{local}")
    chapter = chapter.replace("$O(1)$", "$O(m)$", 1)
    proof = cuda_resource_chapter().replace("8*prod(shape(x))", "8")
    status, output = run_check(proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter,
                                        chapter_six=proof), tmp_path, capsys)
    assert status == 1 and len(output.splitlines()) == 2
    assert "COST_CELL: non-input symbols: m" in output
    assert "UNUSED_GPU_SHAPE: A0: GPU tensor shape not read in the resource proof or peak table: x" in output


@pytest.mark.parametrize(("extra", "peak"), [
    ("8*prod(shape(x))", "Peak"),
    ("Bytes", "8*sum(map(prod,shapes(x)))"),
])
def test_gpu_shape_can_be_read_in_either_peak_table_byte_column(extra, peak, tmp_path, capsys):
    document = gpu_proposal().replace("8*prod(shape(x))", "8")
    document = document.replace("| `Bytes` | `Peak` |", f"| `{extra}` | `{peak}` |", 1)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0, output


def test_unused_gpu_shapes_are_checked_per_symbol(tmp_path, capsys):
    table = VARIABLE_TABLE.replace("$x$|||", "$x$||(n,)|")
    chapter = CHAPTER_FIVE.replace(VARIABLE_TABLE, table)
    middle = f"**中间变量表**\n\n{table}"
    chapter = chapter.replace(middle, middle + "\n|视图|$xx$||(n,)|共享存储|")
    chapter = chapter.replace("1  return x", "1  xx ← x\n2  return xx")
    proof = cuda_resource_chapter().replace("| $x$ | `Bytes`", "| $x,xx$ | `Bytes`")
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter, chapter_six=proof)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert len(output.splitlines()) == 1 and "UNUSED_GPU_SHAPE" in output and output.rstrip().endswith(": xx")


def test_invalid_expression_does_not_cover_a_shape(tmp_path, capsys):
    document = gpu_proposal().replace("8*prod(shape(x))", "missing+prod(shape(x))")
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and "RESOURCE_PROOF" in output and "UNUSED_GPU_SHAPE" in output


def test_child_shape_read_is_scoped_to_the_child(tmp_path, capsys):
    document = called_resource_proposal().replace("8*prod(shape(x))", "8", 1)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1 and output.count("UNUSED_GPU_SHAPE") == 1 and "UNUSED_GPU_SHAPE: A0:" in output
    document = document.replace("A1.Twice(A1.Bytes)", "A1.Twice(prod(shape(x)))", 1)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0, output


def test_gpu_scalar_requires_resource_proof_even_on_its_own(tmp_path, capsys):
    chapter_five = CHAPTER_FIVE.replace("$x$|||", "$x$||()|", 1)
    status, output = run_check(proposal(SOLVER_TITLE, SOLVER_REFERENCES, chapter_five=chapter_five), tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_NA" in output


@pytest.mark.parametrize(("before", "after", "issue"), [
    ("$()$", "$(n)$", "GPU_SHAPE"),
    ("$()$", "$(n,,m)$", "GPU_SHAPE"),
    ("$()$", "", "RESOURCE_PROOF"),
    ("8*prod(shape(x))", "8*prod(shape(y))", "RESOURCE_PROOF"),
    ("8*prod(shape(x))", "8*x", "RESOURCE_PROOF"),
    ("8*prod(shape(x))", "8*n", "RESOURCE_PROOF"),
    ("8*prod(shape(x))", "8*Peak", "RESOURCE_PROOF"),
    ("8*prod(shape(x))", "8*Bytes", "RESOURCE_PROOF"),
    ("`Peak = Bytes`", "`Bytes = 2*Bytes`", "RESOURCE_PROOF"),
    ("`Peak = Bytes`", "`Peak = Bytes`\n`Next = Peak`", "RESOURCE_PROOF"),
    ("`Peak = Bytes`", "`Peak = Bytes`\n$x=8$", "RESOURCE_PROOF"),
    ("`Peak = Bytes`", "`Peak = other(Bytes)`", "RESOURCE_PROOF"),
    ("| `Bytes` | `Peak` |", "| `Bytes` | `n` |", "RESOURCE_SYMBOL"),
    ("| `Bytes` | `Peak` |", "| `Bytes` | `prod` |", "RESOURCE_SYMBOL"),
    ("| `Bytes` | `Peak` |", "| `Bytes` | `8` |", "RESOURCE_LITERAL"),
    ("| $x$ | `Bytes`", "| $other$ | `Bytes`", "LIVE_FIELD"),
    ("| $x$ | `Bytes`", "| $x=n$ | `Bytes`", "LIVE_FIELD"),
])
def test_shape_formulas_reject_invalid_sources(before, after, issue, tmp_path, capsys):
    status, output = run_check(gpu_proposal().replace(before, after), tmp_path, capsys)
    assert status == 1
    assert issue in output


def test_resource_proof_allows_continuation_after_a_formula(tmp_path, capsys):
    marker = "| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |"
    chapter = cuda_resource_chapter().replace(
        marker,
        "6.053 公式证明。\n`Again = Peak`\n公式后的续写。\n\n" + marker,
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_resource_main_proposition_allows_continuation_line(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "6.05 资源峰值。CUDA输入与临时量可同时存活。",
        "6.05 资源峰值。CUDA输入与临时量可同时存活。\n换行续写证明。",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_six_rejects_unstructured_resource_touchstones(tmp_path, capsys):
    chapter = CHAPTER_SIX + "\n\n**金2（T8）**　资源峰值\n\n```text\n任意内容\n```"
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1


def test_resource_peak_header_is_exact(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace("存活字段列表", "入行存活属主", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_HEADER" in output


def test_resource_live_fields_must_be_declared(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "| 返回输入（A0-L1） | $x$ | `Bytes` | `Peak` |",
        "| 返回输入（A0-L1） | $y$ | `Bytes` | `Peak` |",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "LIVE_FIELD" in output


def test_resource_formulas_must_use_declared_variables(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "| 返回输入（A0-L1） | $x$ | `Bytes` | `Peak` |",
        "| 返回输入（A0-L1） | $x$ | `y` | `Peak` |",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_SYMBOL" in output


def test_resource_extra_overhead_rejects_literal_byte_count(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "| 返回输入（A0-L1） | $x$ | `Bytes` | `Peak` |",
        "| 返回输入（A0-L1） | $x$ | `8` | `Peak` |",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_LITERAL" in output


def test_resource_line_peak_rejects_literal_byte_count(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "| 返回输入（A0-L1） | $x$ | `Bytes` | `Peak` |",
        "| 返回输入（A0-L1） | $x$ | `Bytes` | `16` |",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_LITERAL" in output


@pytest.mark.parametrize(("title", "references"), [
    (SOLVER_TITLE, SOLVER_REFERENCES),
    (VERIFIER_TITLE, VERIFIER_REFERENCES),
])
def test_old_schema_cannot_select_old_resource_rules(title, references, tmp_path, capsys):
    three_columns = "|变量|符号|语义|\n|---|---|---|\n|输入|$x$|含$n$个元素|"
    chapter = cuda_resource_chapter().replace("`Bytes` | `Peak`", "$8n$ | $8n$")
    document = proposal(title, references, chapter_six=chapter).replace(VARIABLE_TABLE, three_columns)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 1
    assert "VARIABLE_HEADER" in output
    assert "RESOURCE_SYMBOL" in output


def test_resource_touchstones_follow_required_order(tmp_path, capsys):
    chapter = cuda_resource_chapter()
    start = chapter.index("- **金2**")
    end = chapter.index("- **金3**")
    chapter = chapter[:start] + chapter[end:]
    chapter = chapter.replace("- **金3**", "- **金2**", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_ORDER" in output


def test_resource_peak_table_precedes_all_resource_touchstones(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |",
        "- **金0**\n  - **杀伤**：错位。\n  - **期望**：R=0字节\n  - **输入**：A0\n    - $x$=0\n\n"
        "| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_ORDER" in output


def test_resource_proof_rejects_unnumbered_configuration_prose(tmp_path, capsys):
    marker = "| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |"
    chapter = cuda_resource_chapter().replace(
        marker,
        "6.053 对拍件说明。\n\n任意构型说明。\n\n" + marker,
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_resource_proof_rejects_bold_lists_and_code_fences(tmp_path, capsys):
    marker = "| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |"
    chapter = cuda_resource_chapter().replace(
        marker,
        "6.053 对拍件说明。\n\n**构型T8**\n\n- **曲线**。最小输入。\n\n"
        "```text\n任意内容\n```\n\n" + marker,
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_chapter_six_rejects_list_inside_proof_paragraph(tmp_path, capsys):
    chapter = CHAPTER_SIX.replace(
        "6.01 健全性。返回输入。",
        "6.01 健全性。返回输入。\n- 不应出现的列表",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_resource_expectation_is_numeric(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace("**期望**：R=8字节", "**期望**：A0", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "RESOURCE_EXPECTED" in output


def test_resource_rejects_additional_budget_branch(tmp_path, capsys):
    chapter = cuda_resource_chapter()
    marker = "| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |"
    branch = chapter[chapter.index(marker):]
    branch = branch.replace("**金1**", "**金4**", 1)
    branch = branch.replace("**金2**", "**金5**", 1)
    branch = branch.replace("**金3**", "**金6**", 1)
    status, output = run_chapter_six_check(
        chapter + "\n\n" + branch, tmp_path, capsys,
    )
    assert status == 1
    assert "RESOURCE_ORDER" in output


def test_compute_table_header_is_exact(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace("详细计算", "计算明细", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "COMPUTE_HEADER" in output


def test_compute_summary_is_integer_triple(tmp_path, capsys):
    chapter = cuda_resource_chapter().replace(
        "| 返回输入（A0-L1） | 一次双精度、两次单精度、三次整数操作 | (1,2,3) |",
        "| 返回输入（A0-L1） | 一次双精度、两次单精度、三次整数操作 | 1次；(1,2,3) |",
        1,
    )
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "COMPUTE_SUMMARY" in output


def test_chapter_six_rejects_unrelated_prose_in_nonresource_block(tmp_path, capsys):
    chapter = CHAPTER_SIX.replace("6.05", "额外散文。\n\n6.05", 1)
    status, output = run_chapter_six_check(chapter, tmp_path, capsys)
    assert status == 1
    assert "CHAPTER_SIX_CONTENT" in output


def test_chapter_six_accepts_unicode_greek_equivalent(tmp_path, capsys):
    input_table = VARIABLE_TABLE.replace("$x$", "$\\epsilon$")
    chapter_five = CHAPTER_FIVE.replace(
        f"**输入变量表**\n\n{VARIABLE_TABLE}",
        f"**输入变量表**\n\n{input_table}",
        1,
    )
    chapter_five = chapter_five.replace("1  return x", "1  return ε", 1)
    gold = expanded_touchstone().replace(
        "**输入**：A0\n    - $x$=输入值",
        "**输入**：A0\n    - ε=0.1",
        1,
    )
    chapter_six = CHAPTER_SIX.replace("6.02", gold + "\n\n6.02", 1)
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_five=chapter_five,
        chapter_six=chapter_six,
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


def test_chapter_six_uses_naive_subsection_number_for_io(tmp_path, capsys):
    first = CHAPTER_FOUR.replace("$x$", "$z$")
    second = CHAPTER_FOUR.replace("### 4.1", "### 4.2", 1).replace(
        "Algorithm P1:",
        "Algorithm P2:",
        1,
    )
    chapter_four = first + "\n\n" + second
    gold = expanded_touchstone().replace("A0", "P1/A0")
    gold = gold.replace("$x$=输入值", "$z$=输入值", 1)
    gold = gold.replace(
        "$z$=输入值\n  - **输入**",
        "$z$=输入值\n    - $x$=输入值\n  - **输入**",
        1,
    )
    gold = gold.replace(
        "**输入**：P1/A0\n    - $x$=输入值",
        "**输入**：P1/A0\n    - $z$=输入值\n    - $x$=输入值",
        1,
    )
    chapter_six = CHAPTER_SIX.replace("6.02", gold + "\n\n6.02", 1)
    document = proposal(
        SOLVER_TITLE,
        SOLVER_REFERENCES,
        chapter_four=chapter_four,
        chapter_six=chapter_six,
    )
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")
