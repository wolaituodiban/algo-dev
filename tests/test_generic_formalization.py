from pathlib import Path
import subprocess
import sys

from scripts import lean_export


ROOT = Path(__file__).resolve().parents[1]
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
    for result, operator in [(first, r"\leq"), (nested[0], "<")]:
        formula, = [value for category, _, value in result[1] if category == "Constraints"]
        assert f"x(X) {operator} bound(D)" in formula
    assert lean_export.export_snapshot(sources, ROOT, lake, cache) == first
    assert lean_export.export_snapshot(strict, ROOT, lake, cache) == nested[0]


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
    assert r"(\forall i" in rendered[0]
    assert r"(\forall i" not in rendered[1]
    assert rendered[0] != rendered[1]
