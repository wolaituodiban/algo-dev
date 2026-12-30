import Mathlib.Data.List.Nodup
import Mathlib.Data.Nat.Find
import Verifier.A2.P6_21

namespace Verifier.A1

open ShortestPath

theorem c1_iff_nodup (D : Given) (X : Decision D) : C1 X ↔ X.P.Nodup :=
  ⟨And.left, fun nodup => ⟨nodup, fun v _ => D.vertices.2.2 v⟩⟩

theorem nodup_iff_no_duplicate {α : Type} (path : List α) :
    path.Nodup ↔ ¬ DuplicateBefore path path.length := by
  rw [List.nodup_iff_injective_getElem]
  constructor
  · rintro injective ⟨i, _, j, less, equal⟩
    have same : j = i := injective equal
    exact (Nat.ne_of_lt less) (congrArg Fin.val same)
  · intro noDuplicate i j equal
    apply Fin.ext
    rcases lt_trichotomy i.val j.val with less | same | greater
    · exact (noDuplicate ⟨j, j.isLt, i, less, equal⟩).elim
    · exact same
    · exact (noDuplicate ⟨i, i.isLt, j, greater, equal.symm⟩).elim

theorem exists_first_duplicate {α : Type} (path : List α) (duplicates : DuplicateBefore path path.length) :
    ∃ i : Fin path.length, A2.DuplicateAt path i ∧
      ∀ j : Fin path.length, j.val < i.val → ¬ A2.DuplicateAt path j := by
  classical
  have existsIndex : ∃ n : Nat, ∃ i : Fin path.length, i.val = n ∧ A2.DuplicateAt path i := by
    obtain ⟨i, _, duplicate⟩ := duplicates
    exact ⟨i.val, i, rfl, duplicate⟩
  obtain ⟨i, index, duplicate⟩ := Nat.find_spec existsIndex
  refine ⟨i, duplicate, ?_⟩
  intro j less earlier
  rw [index] at less
  exact Nat.find_min existsIndex less ⟨j, rfl, earlier⟩

end Verifier.A1
