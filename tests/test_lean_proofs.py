from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts import check_proposal, lean_proofs


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "examples" / "docs"
VERIFIER = DOCS / "shortest-path-verifier-proposal.md"
SOLVER = DOCS / "sssp-workfront-sweep-proposal.md"


def test_algorithm_scoped_numbers_and_refutation():
    chapter = """### 6.1 First
6.11 健全性。给定有效输入，返回可行解。
6.111 不成立。每个输入均有效。
6.1111 空输入也属于输入域。
6.14 最优性。不承诺。返回首个可行解。
6.15 资源峰值。N/A。纯 CPU。
### 6.11 Second
6.111 健全性。返回可行解。
- **金1**
  - **输入**：A11
"""
    items, errors = lean_proofs.propositions(chapter)
    assert not errors
    assert [item.entry("Solver") for item in items] == [
        ("Solver.A1.P6_11", "Solver.A1.claim6_11", "Solver.A1.p6_11", "false"),
        ("Solver.A1.P6_11", "Solver.A1.claim6_111", "Solver.A1.p6_111", "true"),
        ("Solver.A1.P6_11", "Solver.A1.claim6_1111", "Solver.A1.p6_1111", "false"),
        ("Solver.A11.P6_111", "Solver.A11.claim6_111", "Solver.A11.p6_111", "false"),
    ]


@pytest.mark.parametrize("line", [
    "6.01 健全性。重复编号。",
    "6.11 健全性。属于另一子过程。",
    "6.02 最优性。义务名错误。",
    "6.021 不属于当前义务。",
    "6.011 待证。尚无证明。",
    "6.02 完备性。N/A。",
    "6.03 终止性。不承诺。可能不停。",
    "6.03 终止性。不成立。总会停。",
    "6.02 完备性。",
    "6.011 N/A。理由。",
    "6.011 不成立.例子。",
    "6.011 不成立。",
    "6.04 最优性。N/A。无取舍。\n6.041 无取舍。",
])
def test_invalid_proposition(line):
    _, errors = lean_proofs.propositions(f"### 6.0 A0\n6.01 健全性。返回可行解。\n{line}")
    assert errors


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
        VERIFIER.read_text(encoding="utf-8").replace("shortest-path-formalization.md", "other.md"), encoding="utf-8",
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
    contract = tmp_path / "docs" / "shortest-path-formalization.md"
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
    contract = tmp_path / "docs" / "shortest-path-formalization.md"
    objective = contract.with_suffix("") / "Objective.lean"

    def change_contract(path, *, read_only):
        assert path == contract and read_only
        objective.write_bytes(objective.read_bytes() + b"\n")
        return 0

    monkeypatch.setattr(lean_proofs, "build_proofs", lambda sources, entries: None)
    errors = lean_proofs.check_proofs(contract, [], change_contract)
    assert errors == ["Lean sources changed during proof checking"]


def test_real_kernel_checks_refutations_and_rechecks_dependencies(tmp_path):
    contract = tmp_path / "契约.md"
    contract.write_text("# 契约\n\n**Lean 语义源**：`问题/`\n", encoding="utf-8")
    source = tmp_path / "问题"
    source.mkdir()
    for module in lean_proofs.lean.SEMANTIC_FILES:
        (source / f"{module}.lean").write_text("", encoding="utf-8")
    objective = source / "Objective.lean"
    objective.write_text("def bound : Nat := 1\n", encoding="utf-8")
    path = tmp_path / "验证.md"
    folder = path.with_suffix("")
    (folder / "A0").mkdir(parents=True)
    claims = folder / "Claims.lean"
    model = """import Objective
namespace Verifier.A0
def claim6_01 : Prop := bound = 1
def claim6_011 : Prop := ∀ n : Nat, n ≤ bound
def claim6_03 : Prop := ∃ n : Nat, n = bound
end Verifier.A0
"""
    claims.write_text(model, encoding="utf-8")
    main = folder / "A0/P6_01.lean"
    proof = "import Verifier.Claims\nnamespace Verifier.A0\n"
    for index, status in [(2, "N/A"), (4, "不承诺"), (5, "N/A")]:
        (folder / f"A0/P6_0{index}.lean").write_text(f"-- 6.0{index} {status}\n", encoding="utf-8")
    (folder / "A0/P6_03.lean").write_text(
        proof + "theorem p6_03 : claim6_03 := ⟨bound, rfl⟩\n", encoding="utf-8",
    )
    main.write_text(proof + """theorem p6_01 : claim6_01 := by rfl
theorem p6_011 : ¬ claim6_011 := by intro h; exact (by decide : ¬ 2 ≤ bound) (h 2)
""", encoding="utf-8")
    chapter = """### 6.0 A0
6.01 健全性。界为一。
6.011 不成立。所有自然数不超过该界。
6.02 完备性。N/A。纯簿记。
6.03 终止性。存在等于该界的停止步数。
6.04 最优性。不承诺。未作取舍。
6.05 资源峰值。N/A。纯 CPU。"""

    def check(text=chapter):
        proposals = [(path, "Verifier", text)]
        return "\n".join(lean_proofs.check_proofs(contract, proposals, lambda path, read_only: 0))

    assert not (errors := check()), errors
    assert "wrong theorem type" in check(chapter.replace("不成立。", ""))
    assert not (errors := check()), errors
    objective.write_text("def bound : Nat := 3\n", encoding="utf-8")
    assert "P6_01" in check()
    claims.write_text(model + """namespace Verifier.A0
axiom invented : claim6_01
theorem unfinished : claim6_01 := by sorry
theorem p6_011 : ¬ claim6_011 := by intro h; exact (by decide : ¬ 4 ≤ bound) (h 4)
theorem p6_099 : claim6_01 := invented
""", encoding="utf-8")
    main.write_text(proof + "theorem p6_01 : claim6_01 := unfinished\n", encoding="utf-8")
    errors = check()
    assert "forbidden axiom sorryAx" in errors
    assert "forbidden axiom Verifier.A0.invented" in errors
    assert "must be proved in Verifier.A0.P6_01" in errors
    assert "unexpected numbered declaration Verifier.A0.p6_099" in errors


def test_proof_audit_checks_private_declarations_in_lean_modules():
    sources = {
        "Verifier.Claims": b"""module

namespace Verifier.A0
public def claim6_01 : Prop := (1 : Nat) = 1
private axiom invented : claim6_01
end Verifier.A0
""",
        "Verifier.A0.P6_01": b"""module

public import Verifier.Claims

namespace Verifier.A0
private theorem unfinished : claim6_01 := by sorry
public theorem p6_01 : claim6_01 := unfinished
end Verifier.A0
""",
    }
    entry = lean_proofs.Proposition("A0", "6.01", "1", False).entry("Verifier")
    with pytest.raises(lean_proofs.lean.ExportError) as error:
        lean_proofs.build_proofs(sources, [entry])
    diagnostics = str(error.value)
    assert "uses forbidden axiom _private.Verifier.Claims.0.Verifier.A0.invented" in diagnostics
    assert "Verifier.A0.p6_01 uses forbidden axiom sorryAx" in diagnostics


def test_audit_checks_module_dependencies_and_shared_claims():
    sources = {
        "Solver.Base": b"",
        "Verifier.Claims": b"import Solver.Base\ndef Verifier.A0.claim6_01 : Prop := True\n",
        "Given": b"import Verifier.Claims\n",
        "Verifier.A0.P6_01": b"""import Verifier.Claims
namespace Verifier.A0
theorem p6_01 : claim6_01 := True.intro
def claim6_011 : Prop := (0 : Nat) = 0
theorem p6_011 : claim6_011 := rfl
end Verifier.A0
""",
    }
    entries = [lean_proofs.Proposition("A0", n, "1", False).entry("Verifier") for n in ("6.01", "6.011")]
    with pytest.raises(lean_proofs.lean.ExportError) as error:
        lean_proofs.build_proofs(sources, entries)
    diagnostics = str(error.value)
    assert "invalid dependency: Verifier.Claims imports Solver.Base" in diagnostics
    assert "invalid dependency: Given imports Verifier.Claims" in diagnostics
    assert "Verifier.A0.claim6_01 is a truth constant" in diagnostics
    assert "Verifier.A0.claim6_011 must be defined in a shared module of Verifier" in diagnostics


def test_large_audit_checks_the_last_subproposition():
    sources = {}
    claims = []
    entries = []
    for index in range(1, 6):
        proofs = ["import Verifier.Claims\n"]
        for sub in range(240):
            suffix = str(sub) if sub else ""
            item = lean_proofs.Proposition("A0", f"6.0{index}{suffix}", str(index), False)
            entry = item.entry("Verifier")
            module, claim, proof, _ = entry
            claims.append(f"def {claim} : Prop := ({sub} : Nat) = {sub}\n")
            proofs.append(f"theorem {proof} : {claim} := rfl\n")
            entries.append(entry)
        sources[module] = "".join(proofs).encode()
    sources["Verifier.Claims"] = "".join(claims).encode()
    lean_proofs.build_proofs(sources, entries)
    entries[-1] = (*entries[-1][:3], "true")
    with pytest.raises(lean_proofs.lean.ExportError, match="wrong theorem type for Verifier.A0.p6_05239"):
        lean_proofs.build_proofs(sources, entries)


def test_joint_checks_preserve_documents():
    documents = [DOCS / "shortest-path-formalization.md", VERIFIER, SOLVER]
    before = [path.read_bytes() for path in documents]
    result = subprocess.run(
        [sys.executable, ROOT / "scripts/check_proposal.py", VERIFIER, SOLVER],
        cwd=ROOT, capture_output=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"OK {path}" for path in documents[1:]]
    assert [path.read_bytes() for path in documents] == before
