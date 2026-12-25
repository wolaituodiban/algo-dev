import Verifier.A1.P6_11

namespace Verifier.A0

open ShortestPath

theorem p6_011 : claim6_011 := by
  intro D _ _ X empty
  simp [evaluatePath, run, empty, L, C1, C2]

theorem p6_012 : claim6_012 := by
  intro D _ _ X h
  simp only [evaluatePath, run, dite_eq_right h]

theorem p6_01 : claim6_01 := by
  intro D _ _ X feasible
  have h : X.P ≠ [] := fun empty => (p6_011 D X empty).2.2.2 feasible.2
  obtain ⟨lengthEq, connected, repeated⟩ := A1.p6_11 D X h
  have simple := Bool.eq_false_iff.mpr (fun hit => repeated.mp hit feasible.1)
  rw [p6_012 D X h, lengthEq, simple, connected.mpr feasible.2]
  rfl

end Verifier.A0
