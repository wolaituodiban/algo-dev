from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts.lean_export import export_formalization


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_formalization.py"
TARGET = ROOT / "examples" / "docs" / "shortest-path-formalization.md"
FORMALIZATION = ROOT / "examples" / "docs" / "shortest-path-formalization"


@pytest.fixture(scope="module", autouse=True)
def prepare_example():
    export_formalization(FORMALIZATION)


def target_document():
    return TARGET.read_text(encoding="utf-8").replace(
        "`shortest-path-formalization/`",
        f"`{FORMALIZATION.as_posix()}/`",
        1,
    )


def run_check(document, tmp_path):
    path = tmp_path / "formalization.md"
    path.write_text(document, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    return path, result


def copied_formalization(tmp_path):
    source = tmp_path / "shortest-path-formalization"
    shutil.copytree(FORMALIZATION, source)
    return source


def test_lean_source_is_required(tmp_path):
    document = "\n".join(
        line for line in target_document().splitlines() if not line.startswith("**Lean 语义源**")
    ) + "\n"
    _, result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "LEAN_SOURCE" in result.stdout


def test_check_restores_hand_edited_formulas(tmp_path):
    expected = target_document()
    edited = expected.replace(
        "L(D, []) = 0",
        "L(D, []) = 99",
        1,
    )
    assert edited != expected
    path, result = run_check(edited, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert path.read_text(encoding="utf-8") == expected


def test_entries_must_cover_every_exported_symbol(tmp_path):
    document = target_document()
    start = document.index("术语：路径长度 L")
    end = document.index("### 2.4 约束", start)
    document = document[:start] + document[end:]
    _, result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "SYMBOL" in result.stdout
    assert "missing from chapter 2: L" in result.stdout


def test_new_declaration_must_be_declared_in_an_entry(tmp_path):
    source = copied_formalization(tmp_path)
    constraints = source / "Constraints.lean"
    constraints.write_text(
        constraints.read_text(encoding="utf-8").replace(
            "\nend ShortestPath\n",
            "\ndef C3 {D : Given} (X : Decision D) : Prop := True\n\nend ShortestPath\n",
            1,
        ),
        encoding="utf-8",
    )
    document = target_document().replace(FORMALIZATION.as_posix(), source.as_posix(), 1)
    _, result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "C3" in result.stdout + result.stderr


def test_unconsumed_declaration_is_rejected(tmp_path):
    source = copied_formalization(tmp_path)
    derived = source / "Derived.lean"
    derived.write_text(
        derived.read_text(encoding="utf-8").replace(
            "\nend ShortestPath\n",
            "\ndef unused {D : Given} (X : Decision D) : Nat := 0\n\nend ShortestPath\n",
            1,
        ),
        encoding="utf-8",
    )
    document = target_document().replace(FORMALIZATION.as_posix(), source.as_posix(), 1)
    document = document.replace(
        "### 2.4 约束",
        "术语：冗余 unused\n精确含义：不进入优化目标的声明。\n\n### 2.4 约束",
        1,
    )
    _, result = run_check(document, tmp_path)
    assert result.returncode == 1
    assert "UNCONSUMED" in result.stdout
    assert "unused" in result.stdout


def test_semantic_mutations_change_output_or_fail(tmp_path):
    source = copied_formalization(tmp_path)
    document = target_document().replace(FORMALIZATION.as_posix(), source.as_posix(), 1)
    _, baseline = run_check(document, tmp_path)
    assert baseline.returncode == 0, baseline.stdout + baseline.stderr
    mutations = [
        ("Objective.lean", "  Feasible X ∧ ∀ Y", "  True ∧ ∀ Y"),
        ("Given.lean", "E u v → 0 ≤ f u v", "E u v → f u v = 0"),
        ("Derived.lean", "D.w.1 u v + L D (v :: vs)", "0"),
        ("Constraints.lean", "  | [_] => True", "  | [_] => False"),
    ]
    for filename, original, replacement in mutations:
        semantic_file = source / filename
        text = semantic_file.read_text(encoding="utf-8")
        assert original in text
        semantic_file.write_text(text.replace(original, replacement, 1), encoding="utf-8")
        path, result = run_check(document, tmp_path)
        if result.returncode == 0:
            assert path.read_text(encoding="utf-8") != document
        else:
            assert result.returncode in (1, 2)
        semantic_file.write_text(text, encoding="utf-8")
