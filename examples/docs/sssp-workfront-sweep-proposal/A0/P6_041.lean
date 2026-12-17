import Solver.Frontier

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_041 : claim6_041 := by
  intro D σ n u v h e
  induction n with
  | zero =>
    have ne : u ≠ D.s := by simpa [sweep, initial] using h
    simp [sweep, initial, ne]
  | succ n ih =>
    have stay := le_of_not_gt (mt (front_iff σ n u).mpr h)
    apply le_trans _ (add_le_add_right stay _)
    by_cases active : u ∈ (sweep σ n).front
    · exact expanded σ n active e
    · exact (nonincreasing σ (Nat.le_succ n) v).trans (ih active)

end Solver.A0
