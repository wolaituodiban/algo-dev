import hashlib
from pathlib import Path
import subprocess
import sys

import pytest

from scripts._internal.lean import export as lean_export


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "check_formalization.py"
SOURCE_FILES = {
    "Given.lean": """namespace SecondProblem

structure Given where
  bound : Nat

end SecondProblem
""",
    "Decision.lean": """import Given

namespace SecondProblem

structure Decision (D : Given) where
  x : Nat

end SecondProblem
""",
    "Derived.lean": """import Decision

namespace SecondProblem

def value {D : Given} (X : Decision D) : Nat := X.x

end SecondProblem
""",
    "Constraints.lean": """import Decision

namespace SecondProblem

def Feasible {D : Given} (X : Decision D) : Prop :=
  X.x ≤ D.bound

end SecondProblem
""",
    "Objective.lean": """import Constraints
import Derived

namespace SecondProblem

def Optimal (D : Given) (X : Decision D) : Prop :=
  Feasible X ∧ ∀ Y : Decision D, Feasible Y → value X ≤ value Y

end SecondProblem
""",
}
SEMANTIC_FILES = {"Given.lean", "Decision.lean", "Derived.lean", "Constraints.lean", "Objective.lean"}
DOCUMENT = """# 《有界自然数》问题形式化

**Lean 语义源**：`formalization/`

## 1. 背景与动机

确定不超过上界的自然数中最小的一个。

## 2. 形式化

### 2.1 给定

术语：上界 bound
精确含义：可选自然数的上界。

### 2.2 决策变量

术语：决策值 x
精确含义：一个自然数。

### 2.3 辅助定义

术语：目标值 value
精确含义：决策值本身。

### 2.4 约束

术语：可行 Feasible
精确含义：决策值不超过上界。

### 2.5 优化目标

术语：最优 Optimal
精确含义：可行且不大于任何可行决策。

## 3. 算法无关性自检

只定义问题。
"""


def test_fixed_exporter_supports_a_second_problem_with_only_six_inputs(tmp_path):
    source = tmp_path / "formalization"
    source.mkdir()
    for filename, content in SOURCE_FILES.items():
        (source / filename).write_text(content, encoding="utf-8")
    document = tmp_path / "formalization.md"
    document.write_text(DOCUMENT, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(document)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert {path.name for path in source.iterdir()} == SEMANTIC_FILES
    generated = document.read_text(encoding="utf-8")
    assert "待生成" not in generated
    assert "bound" in generated
    assert "value" in generated
    assert "Feasible" in generated
    assert "Optimal" in generated
    assert "\\operatorname{Lean}" not in generated
    assert "ShortestPath" not in generated
    before = document.read_bytes()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(document)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert document.read_bytes() == before


def test_empty_structure_is_rejected(tmp_path):
    source = tmp_path / "formalization"
    source.mkdir()
    for filename, content in SOURCE_FILES.items():
        if filename == "Given.lean":
            content = content.replace(
                "\nend SecondProblem\n",
                "\nstructure Marker where\n\nend SecondProblem\n",
                1,
            )
        (source / filename).write_text(content, encoding="utf-8")
    document = tmp_path / "formalization.md"
    document.write_text(DOCUMENT, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(document)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 2
    assert "Empty structure" in result.stdout + result.stderr


def test_interleaved_exports_keep_their_own_modules_and_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    lake = lean_export.lake_executable(ROOT)
    sources = tuple(SOURCE_FILES[name + ".lean"].encode() for name in lean_export.SEMANTIC_FILES)
    strict = tuple(source.replace("≤ D.bound".encode(), b"< D.bound") for source in sources)
    original_run = lean_export.run
    nested = []

    def overlap(command, *args, **kwargs):
        if command[-1] == "--stdin" and not nested:
            nested.append(None)
            nested[0] = lean_export.export_snapshot(strict, ROOT, lake, cache)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(lean_export, "run", overlap)
    first = lean_export.export_snapshot(sources, ROOT, lake, cache)
    for result, operator in [(first, "≤"), (nested[0], "<")]:
        formula, = [value for category, _, value in result[1] if category == "Constraints"]
        assert rf"x_{{X}} {operator} \mathrm{{bound}}_{{D}}" in formula
    assert lean_export.export_snapshot(sources, ROOT, lake, cache) == first
    assert lean_export.export_snapshot(strict, ROOT, lake, cache) == nested[0]


def test_fresh_external_symbol_needs_no_renderer_rule(tmp_path, monkeypatch):
    # Changing the renderer also changes the external name. No fixed allowlist can satisfy the test.
    name = "f" + hashlib.sha256(lean_export.RENDERER.read_bytes()).hexdigest()[:16]
    build = lean_export.build_modules

    def build_with_library(support, lake, root, output, library, roots, targets, **kwargs):
        (root / "Unseen.lean").write_text(
            f"def Unseen.{name} {{scale : Nat}} (x : Nat) := scale * x\n", encoding="utf-8",
        )
        build(support, lake, root, output, library, [*roots, "Unseen"], [*targets, "+Unseen:olean"], **kwargs)

    inputs = []
    for module in lean_export.SEMANTIC_FILES:
        code = SOURCE_FILES[module + ".lean"]
        if module == "Derived":
            code = "import Unseen\n" + code.replace(
                ":= X.x", f":= Unseen.{name} (scale := 5) X.x + Unseen.{name} (scale := 7) X.x",
            )
        inputs.append(code.encode())
    monkeypatch.setattr(lean_export, "build_modules", build_with_library)
    symbols, formulas, _ = lean_export.export_snapshot(inputs, ROOT, lean_export.lake_executable(ROOT), tmp_path)
    assert name not in symbols
    formula, = [f for _, s, f in formulas if s == "value"]
    for scale in (5, 7):
        assert rf"\mathrm{{Unseen.{name}}}((\mathrm{{scale}} := {scale}), x_{{X}})" in formula


def test_module_mode_reuses_private_definitions_and_declaration_ranges(tmp_path, monkeypatch):
    inputs = []
    for module in lean_export.SEMANTIC_FILES:
        code = SOURCE_FILES[module + ".lean"]
        code = "module\n" + code.replace("import ", "public import ")
        code = code.replace("structure ", "public structure ").replace("def ", "public def ")
        if module == "Derived":
            code = code.replace("public def value", "private def measure (x : Nat) := Nat.gcd x 20\n\npublic def value")
            code = code.replace(":= X.x", ":= measure X.x")
        inputs.append(code.encode())
    args = (inputs, ROOT, lean_export.lake_executable(ROOT), tmp_path / "cache")
    cold = lean_export.export_snapshot(*args)
    assert ("Derived", "measure") in cold[2]
    monkeypatch.setattr(lean_export, "LEAN_EXPORT_SOURCE", lean_export.LEAN_EXPORT_SOURCE + "\n")
    assert lean_export.export_snapshot(*args) == cold


def test_empty_domain_quantifier_scope(tmp_path):
    source = tmp_path / "formalization"
    source.mkdir()
    document = tmp_path / "formalization.md"
    rendered = []
    for body in ["(∀ i : Fin 0, X.x + i.val ≤ D.bound) ∧ False", "∀ i : Fin 0, X.x + i.val ≤ D.bound ∧ False"]:
        for name, content in SOURCE_FILES.items():
            (source / name).write_text(content.replace("X.x ≤ D.bound", body), encoding="utf-8")
        document.write_text(DOCUMENT, encoding="utf-8")
        subprocess.run([sys.executable, SCRIPT, document], cwd=ROOT, check=True)
        rendered.append(document.read_text(encoding="utf-8"))
    assert "(∀ (i :" in rendered[0]
    assert "(∀ (i :" not in rendered[1]
    assert rendered[0] != rendered[1]


def export_definitions(tmp_path, definitions, imports=""):
    for name, content in SOURCE_FILES.items():
        if name == "Derived.lean":
            content = imports + "\nimport Mathlib.Algebra.BigOperators.Group.Finset.Basic\n" + content
            content = content.replace("end SecondProblem", definitions + "\nend SecondProblem")
        (tmp_path / name).write_text(content, encoding="utf-8")
    return lean_export.export_formalization(tmp_path)[1]


def test_render_elaborated_equations_and_operators(tmp_path):
    formulas = export_definitions(tmp_path, """
def fee : Nat → Nat
  | 1 => 0
  | _ => 5
def batch {unit : Nat} (x : Nat) := x % unit = 0
def pairs (x : Nat) := batch (unit := 2) x ∧ batch (unit := 3) x
def finite := (5 : Fin 5) = 0 ∧ (5 : Fin 6) = 0
def difference (a b c : Nat) := a - (b - c)
def quotient (a b c : Nat) := (a + b) / c
def choose (a b : Nat) := if a ≤ b then a else b
def allowed (p : Nat × Nat) (l : Option Nat) (xs : List Nat) :=
  if p.1 ∣ p.2 then
    l.isSome = (p.1 == 1) ∧ xs.getD p.2 0 = l.getD 0 ∧
    (∀ n : Nat, n ∈ xs → n ∣ p.1 ∨ n ∣ p.2) ∧ p.1 + p.2 = l.getD (xs.getD p.1 p.2)
  else False
def total (s : Finset Nat) := ∑ i ∈ s, (i + 1) * 2
def witness (n : Nat) := ∃ i : Nat, i < n ∧ ¬ (n = 0)
""")
    derived = {symbol: formula for category, symbol, formula in formulas if category == "Derived"}
    assert [f for _, symbol, f in formulas if symbol == "fee"] == [
        r"\mathrm{fee}(1) = 0",
        r"∀ (x : ℕ), (x = 1 → \mathrm{False}) → \mathrm{fee}(x) = 5",
    ]
    assert r"\mathrm{batch}(\mathrm{unit}, x)" in derived["batch"]
    assert r"\mathrm{batch}(2, x) ∧ \mathrm{batch}(3, x)" in derived["pairs"]
    for n in (5, 6):
        assert rf"(α := \mathrm{{Fin}}({n})), 5, 0" in derived["finite"]
    assert r"∀ (a b c : ℕ), \mathrm{difference}(a, b, c) = a - (b - c)" in derived["difference"]
    assert r"∀ (a b c : ℕ), \mathrm{quotient}(a, b, c) = (a + b) / c" in derived["quotient"]
    assert r"\mathrm{if} a ≤ b \mathrm{then} a \mathrm{else} b" in derived["choose"]
    allowed = derived["allowed"]
    assert max(len(line.encode()) for line in allowed.splitlines()) <= 256
    assert r"\begin{gathered}" in allowed
    assert r"\mathrm{if} p.1 ∣ p.2 \mathrm{then}" in allowed
    assert r"\mathrm{Option.isSome}(l) = (p.1 == 1)" in allowed
    assert r"\mathrm{List.getD}(\mathrm{xs}, p.2, 0) = \mathrm{Option.getD}(l, 0)" in allowed
    assert r"\mathrm{else} \mathrm{False}" in allowed
    assert r"∑ i ∈ s, (i + 1) * 2" in derived["total"]
    assert r"∃ i < n, ¬ n = 0" in derived["witness"]


def test_external_names_and_project_declarations_are_not_filtered_by_spelling(tmp_path):
    formulas = export_definitions(tmp_path, r"""
def common (a b : Nat) := Nat.gcd a b
def multiple (a b : Nat) := Nat.lcm a b
def proof_cost (n : Nat) := n
private def quiet (n : Nat) := n + 1
def match_test (n : Option Nat) := match n with
  | some v => quiet v
  | none => 7
inductive Size where
  | big (k : Nat)
  | small
structure Bag where
  totalN : Nat := 9
  limitN : Nat := totalN + 2
  width : {n : Nat // 0 < n} := ⟨3, by decide⟩
def fold (xs : List Nat) := xs.foldl (fun a b => 2 * a + b) 0
noncomputable def select (P : Nat → Prop) [Decidable (∃ n, P n)] :=
  if h : ∃ n, P n then some (Classical.choose h) else none
def symbolText := "a_#%&$^~{b}\\ ⏎"
""")
    derived = {}
    for category, name, formula in formulas:
        if category == "Derived":
            derived.setdefault(name, []).append(formula)
    assert set(derived) == {
        "value", "common", "multiple", "proof_cost", "quiet", "match_test",
        "Size", "totalN", "limitN", "width", "fold", "select", "symbolText",
    }
    assert r"\mathrm{Nat.gcd}(a, b)" in derived["common"][0]
    assert r"\mathrm{Nat.lcm}(a, b)" in derived["multiple"][0]
    assert r"\mathrm{quiet}(v)" in derived["match_test"][0]
    assert len(derived["match_test"]) == 2
    assert len(derived["Size"]) == 3
    assert r"\mathrm{totalN} : ℕ := 9" in derived["totalN"][0]
    assert r":= \mathrm{totalN} + 2" in derived["limitN"][0]
    assert r"\{n : ℕ // 0 < n\} := 3" in derived["width"][0]
    assert r"\mathrm{fun} (a b : ℕ) => 2 * a + b" in derived["fold"][0]
    assert r"\mathrm{if} h :" in derived["select"][0]
    assert r"\mathrm{Classical.choose}" in derived["select"][0]
    assert r"\textbackslash{}\textbackslash{} ⏎" in derived["symbolText"][0]


def test_mathlib_notation_and_higher_order_functions(tmp_path):
    formulas = export_definitions(tmp_path, """
noncomputable section
open scoped RealInnerProductSpace
def pairing (x y : EuclideanSpace ℝ (Fin 4)) := ‖x - y‖ + ⟪x, y⟫
def area (f : ℝ → ℝ) (b : ℝ) := ∫ t in 0..b, f (Real.sin t)
def frontier (f : ℝ → ℝ) (x : ℝ) := Filter.limUnder (nhdsWithin x (Set.Ioi x)) f
def trans (m : Matrix (Fin 2) (Fin 3) ℤ) := m.transpose
def fixed := (7 : Fin 3)
def pick {α : Type} (s : Set α) (a : α) := {a} ∪ s
def collapse (n : Nat) := (List.range n).foldl Nat.gcd 0
def pre (s : Set ℕ) (f : ℕ → ℕ) := f ⁻¹' s
def vacant : Set ℕ := ∅
def project {n : ℕ} (p : Σ i : Fin n, Fin (i.val + 1)) := p.2
end
""", imports="""import Mathlib.Analysis.InnerProductSpace.PiL2
import Mathlib.MeasureTheory.Integral.IntervalIntegral.Basic
import Mathlib.Analysis.SpecialFunctions.Trigonometric.Basic
import Mathlib.Data.Matrix.Basic""")
    derived = {name: formula for category, name, formula in formulas if category == "Derived"}
    assert "EuclideanSpace" in derived["pairing"] and "inner" in derived["pairing"]
    assert "∫" in derived["area"] and "Real.sin" in derived["area"]
    assert "Filter.limUnder" in derived["frontier"] and "Set.Ioi" in derived["frontier"]
    assert "Matrix.transpose" in derived["trans"]
    assert r": \mathrm{Fin}(3) := 7" in derived["fixed"]
    assert r"\mathrm{pick}(α, s, a) = \{a\} ∪ s" in derived["pick"]
    assert r"\mathrm{List.foldl}(\mathrm{Nat.gcd}, 0, \mathrm{List.range}(n))" in derived["collapse"]
    assert r"⁻¹{}^{\prime}" in derived["pre"]
    assert rf"{{\char{ord('∅')}}}" in derived["vacant"]
    assert "β :=" not in derived["project"] and "p" in derived["project"]


def test_deriving_and_custom_notation_do_not_create_document_entries(tmp_path):
    formulas = export_definitions(tmp_path, """
inductive Counter where
  | uninitialized
  | tick (prev : Nat)
  deriving DecidableEq, Inhabited, Repr
def issue (s : Counter) : Bool := decide (s = .tick 10)
def fuse (x y : Nat) := (x + y) * 2
infixl:58 " ⊹₁ " => fuse
def combine (a b c : Nat) := a ⊹₁ b ⊹₁ c
def message : String := "%s"
""" % ("r_^9{}" * 63))
    derived = {name: formula for category, name, formula in formulas if category == "Derived"}
    assert set(derived) == {"value", "Counter", "issue", "fuse", "combine", "message"}
    assert r"\mathrm{fuse}(\mathrm{fuse}(a, b), c)" in derived["combine"]
    assert max(len(line.encode()) for line in derived["message"].splitlines()) <= 256
    assert derived["message"].count(r"\_") == 63
    assert derived["message"].count(r"\textasciicircum") == 63


def test_unproved_definition_still_fails_export(tmp_path):
    with pytest.raises(lean_export.ExportError, match="Incomplete semantic declaration"):
        export_definitions(tmp_path, "def unfinished : Nat := sorry")
