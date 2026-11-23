from scripts.check_proposal import check_file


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


def proposal(title, references, before_chapter="", chapter_seven_extra=""):
    lines = [title]
    if before_chapter:
        lines.extend(["", before_chapter])
    lines.extend(["", "## 1. 问题引用（契约）", "", *references, ""])
    for chapter in MIDDLE_CHAPTERS:
        lines.extend([chapter, ""])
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
    status = check_file(path)
    output = capsys.readouterr().out
    return status, output


def test_seven_chapters_pass(tmp_path, capsys):
    document = proposal(SOLVER_TITLE, SOLVER_REFERENCES)
    status, output = run_check(document, tmp_path, capsys)
    assert status == 0
    assert output.startswith("OK ")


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
