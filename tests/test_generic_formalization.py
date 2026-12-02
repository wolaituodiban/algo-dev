from pathlib import Path
import subprocess
import sys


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

## 2. 术语与符号表

| 术语 | 符号 | 精确含义 |
|---|---|---|
| 上界 | $bound$ | 可选自然数的上界 |
| 决策值 | $x$ | 一个自然数 |
| 目标值 | $value$ | 决策值本身 |
| 可行 | $Feasible$ | 决策值不超过上界 |
| 最优 | $Optimal$ | 可行且不大于任何可行决策 |

## 3. 形式化

待生成。

## 4. 算法无关性自检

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
