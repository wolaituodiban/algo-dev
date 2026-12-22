import Verifier.A1.P6_11

namespace Verifier.A1

theorem p6_131 : claim6_131 := by
  intro α _ path i
  refine ⟨?_, ?_⟩
  · rcases p6_111 α path i with ⟨_, j, hj, _, _, count⟩ | ⟨_, _, count⟩
    · omega
    · omega
  · intro hi
    have emptyPrefix (target : α) (limit : Nat) (h : limit = 0) :
        scan target limit path = ⟨false, 0⟩ := by subst limit; rfl
    exact emptyPrefix path[i.val] i.val hi

theorem p6_13 : claim6_13 := by
  intro α _ path i
  exact (p6_131 α path i).1

end Verifier.A1
