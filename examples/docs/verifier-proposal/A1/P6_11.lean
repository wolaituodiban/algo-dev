import Verifier.PrefixProofs

namespace Verifier.A1

theorem p6_111 : claim6_111 := by
  intro α _ path i
  exact scan_exits path[i.val] i.val path (Nat.le_of_lt i.isLt)

theorem p6_11 : claim6_11 := by
  intro α _ path i
  rcases p6_111 α path i with ⟨found, j, hj, hitAt, _, _⟩ | ⟨found, misses, _⟩
  · have hj' := Nat.lt_trans hj i.isLt
    have equal : path[j] = path[i.val] := by
      simpa only [List.getElem?_eq_getElem hj', Option.some.injEq] using hitAt
    exact ⟨fun _ => ⟨⟨j, hj'⟩, hj, equal⟩, fun _ => found⟩
  · constructor
    · simp [found]
    · rintro ⟨j, hj, equal⟩
      exact (misses j.val hj (by rw [List.getElem?_eq_getElem j.isLt, equal])).elim

end Verifier.A1
