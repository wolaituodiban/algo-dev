import Verifier.PathProofs
import Verifier.RepeatProofs

namespace Verifier.A0

theorem p6_012 : claim6_012 := by
  intro D _ _ X
  refine ⟨?_, scanEdges_repeated D X.P⟩
  rw [c1_iff_nodup]
  by_cases empty : X.P = []
  · simp [evaluatePath, run, empty]
  · let i := lastIndex X.P empty
    let state := scanEdges D X.P (endpoints D X.P) i.val i.isLt
    have marked : (checkRepeat X.P i state).repeated = true ↔ DuplicateBefore X.P X.P.length := by
      rw [checkRepeat_iff, scanEdges_repeated D X.P (endpoints D X.P) i.val i.isLt,
        ← duplicateBefore_succ X.P i, lastIndex_complete X.P empty]
    rw [nodup_iff_no_duplicate, ← marked]
    simp only [evaluatePath, run, dite_eq_right empty]
    change (!(checkRepeat X.P i state).repeated) = true ↔ (checkRepeat X.P i state).repeated ≠ true
    cases (checkRepeat X.P i state).repeated <;> simp

end Verifier.A0
