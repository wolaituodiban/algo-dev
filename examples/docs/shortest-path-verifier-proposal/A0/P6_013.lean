import Verifier.PathProofs

namespace Verifier.A0

open ShortestPath

theorem p6_013 : claim6_013 := by
  intro D _ _ X
  by_cases empty : X.P = []
  · simp [evaluatePath, run, C2, empty]
  · let i := lastIndex X.P empty
    have connected := scanEdges_connected D X.P (endpoints D X.P) i.val i.isLt
    rw [lastIndex_complete X.P empty, List.take_length] at connected
    simpa only [evaluatePath, run, dite_eq_right empty, checkRepeat_connected, endpoints,
      Bool.and_eq_true, decide_eq_true_eq, C2, and_assoc] using connected

end Verifier.A0
