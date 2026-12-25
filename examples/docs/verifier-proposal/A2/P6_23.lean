import Verifier.A2.P6_21

namespace Verifier.A2

theorem p6_231 : claim6_231 := by
  intro α _ path i
  refine ⟨?_, ?_⟩
  · rcases p6_211 α path i with ⟨_, j, hj, _, _, count⟩ | ⟨_, _, count⟩
    · omega
    · omega
  · intro hi
    have emptyPrefix (target : α) (limit : Nat) (h : limit = 0) :
        scan target limit path = ⟨false, 0⟩ := by subst limit; rfl
    exact emptyPrefix path[i.val] i.val hi

theorem p6_23 : claim6_23 := by
  intro α _ path i
  exact (p6_231 α path i).1

end Verifier.A2
