import Solver.Frontier
import Solver.A0.P6_02

open ShortestPath
open scoped Classical

namespace Solver.A1

theorem p6_11 : claim6_11 := by
  intro D σ n
  let s := sweep σ n
  let b := batch σ n s
  have a := batchInvariant σ n s (sweepTree σ n)
  have min : Minimum s.m b := (A0.p6_021 s.m (σ n s).val).1
  refine ⟨min, ?_, ?_⟩
  · intro u v g h
    refine ⟨(a.candidates u v g h).1, ?_⟩
    intro hg
    have le := min.candidate u v g h
    have hv : b.m.d v ≠ ⊤ := fun e => hg (top_unique (e ▸ le))
    obtain ⟨k,p,c⟩ := a.tree.chain v hv
    exact ⟨p,c.path,c.lower.trans le⟩
  · change compact b = _
    simp only [compact, min.marked]
    rfl

end Solver.A1
