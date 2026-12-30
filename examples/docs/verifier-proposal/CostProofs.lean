import Verifier.PathProofs

namespace Verifier.A1

open ShortestPath

theorem edge_count (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)]
    (path : List D.V) (ends : Bool) (n : Nat) (h : n < path.length) :
    (scanEdges D path ends n h).counts.edgeIterations = n := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [scanEdges, scanEdge]
    rw [ih (by omega)]

end Verifier.A1
