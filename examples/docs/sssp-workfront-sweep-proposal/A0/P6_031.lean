import Solver.Frontier
import Solver.A1.P6_13

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_031 : claim6_031 := by
  intro D σ
  refine ⟨List.length_erase_of_mem (D.vertices.property.2 D.s), byLimit σ, ?_, ?_⟩
  · intro n hn
    exact ⟨fun e => Nat.find_min (limit σ) hn (Or.inl e), A1.p6_13 σ n⟩
  · intro h
    simp [result, h]

end Solver.A0
