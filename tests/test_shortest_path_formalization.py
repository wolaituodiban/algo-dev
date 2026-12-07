from pathlib import Path
import subprocess
import sys

from scripts import lean_export


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_formalization.py"
EXAMPLE = ROOT / "examples" / "docs" / "shortest-path-formalization.md"


def test_shortest_path_formalization_builds():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(EXAMPLE)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("OK ")


def test_path_can_run_against_vertex_enumeration(monkeypatch):
    proof = """
namespace ReversedEdge
open ShortestPath
def task : Given where
  V := Bool
  E := fun u v => u = true ∧ v = false
  vertices := ⟨[false, true], by decide, by intro v; cases v <;> decide⟩
  w := ⟨fun _ _ => 1, by intro u v h; change (0 : Rat) ≤ 1; decide⟩
  s := true
  t := false
def path : Decision task := ⟨[true, false]⟩
example : Feasible path := by
  refine ⟨⟨?_, fun v _ => task.vertices.property.2 v⟩, ?_⟩
  · change ([true, false] : List Bool).Nodup
    decide
  · simp [C2, Adjacent, path, task]
example : ¬ C1 (⟨[true, true, false]⟩ : Decision task) := by
  intro h
  exact (by decide : ¬ ([true, true, false] : List Bool).Nodup) h.1
end ReversedEdge
"""
    monkeypatch.setattr(lean_export, "LEAN_EXPORT_SOURCE", lean_export.LEAN_EXPORT_SOURCE + proof)
    lean_export.export_formalization(EXAMPLE.with_suffix(""))
