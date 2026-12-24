from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts._internal.lean import proofs as lean_proofs
from scripts._internal.proposal import check as check_proposal


ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "examples" / "docs"
VERIFIER = DOCS / "verifier-proposal.md"
SOLVER = DOCS / "solver-proposal.md"


def test_inventory_reports_missing_and_orphan_proofs(tmp_path, capsys):
    shutil.copytree(DOCS, tmp_path / "docs")
    path = tmp_path / "docs" / VERIFIER.name
    folder = path.with_suffix("") / "A0"
    (folder / "P6_04.lean").rename(folder / "P6_011.lean")
    assert check_proposal.check_file(path) == 1
    output = capsys.readouterr().out
    assert "missing proof" in output and "P6_04.lean" in output
    assert "unexpected proof" in output and "P6_011.lean" in output


def test_solver_rejects_mismatched_upstream(tmp_path, capsys):
    (tmp_path / VERIFIER.name).write_text(
        VERIFIER.read_text(encoding="utf-8").replace("problem-formalization.md", "other.md"), encoding="utf-8",
    )
    path = tmp_path / SOLVER.name
    shutil.copyfile(SOLVER, path)
    assert check_proposal.check_file(path) == 1
    assert "same contract" in capsys.readouterr().out


@pytest.mark.parametrize("replacement", ["", "6.04 终止性。总会停止。"])
def test_solver_validates_upstream_obligations(tmp_path, capsys, replacement):
    path = tmp_path / SOLVER.name
    shutil.copyfile(SOLVER, path)
    text = VERIFIER.read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("6.04 "))
    (tmp_path / VERIFIER.name).write_text(text.replace(line, replacement), encoding="utf-8")
    assert check_proposal.check_file(path) == 1
    assert "6.04" in capsys.readouterr().out


def test_check_rejects_stale_s1_without_regenerating(tmp_path, capsys):
    shutil.copytree(DOCS, tmp_path / "docs")
    contract = tmp_path / "docs" / "problem-formalization.md"
    stale = contract.read_bytes().replace(b"L(D, []) = 0", b"L(D, []) = 1")
    contract.write_bytes(stale)
    assert check_proposal.check_file(tmp_path / "docs" / VERIFIER.name) == 1
    assert "STALE_FORMULAS" in capsys.readouterr().out
    assert contract.read_bytes() == stale


@pytest.mark.parametrize("edit_model", [False, True])
def test_check_detects_source_change_during_build(tmp_path, monkeypatch, capsys, edit_model):
    shutil.copytree(DOCS, tmp_path / "docs")
    path = tmp_path / "docs" / VERIFIER.name
    source = path.with_suffix("") / "A0/P6_01.lean" if edit_model else path

    def mutate(sources, entries):
        source.write_text("", encoding="utf-8")

    monkeypatch.setattr(lean_proofs, "build_proofs", mutate)
    assert check_proposal.check_file(path) == 1
    assert "changed during proof checking" in capsys.readouterr().out


def test_s1_change_after_formula_validation(tmp_path, monkeypatch):
    shutil.copytree(DOCS, tmp_path / "docs")
    contract = tmp_path / "docs" / "problem-formalization.md"
    objective = contract.with_suffix("") / "Objective.lean"

    def change_contract(path, *, read_only):
        assert path == contract and read_only
        objective.write_bytes(objective.read_bytes() + b"\n")
        return 0

    monkeypatch.setattr(lean_proofs, "build_proofs", lambda sources, entries: None)
    errors = lean_proofs.check_proofs(contract, [], change_contract)
    assert errors == ["Lean sources changed during proof checking"]


def test_joint_checks_preserve_documents():
    documents = [DOCS / "problem-formalization.md", VERIFIER, SOLVER]
    before = [path.read_bytes() for path in documents]
    result = subprocess.run(
        [sys.executable, ROOT / "scripts/check_proposal.py", VERIFIER, SOLVER],
        cwd=ROOT, capture_output=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"OK {path}" for path in documents[1:]]
    assert [path.read_bytes() for path in documents] == before
