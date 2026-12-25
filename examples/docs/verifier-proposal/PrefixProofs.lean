import Verifier.Claims

namespace Verifier.A2

theorem scan_exits {α : Type} [DecidableEq α] (target : α) :
    ∀ (limit : Nat) (path : List α), limit ≤ path.length → Exits path target limit (scan target limit path)
  | 0, path, _ => by simp [Exits, scan]
  | n + 1, [], h => by simp at h
  | n + 1, v :: vs, h => by
    by_cases hit : v = target
    · exact Or.inl ⟨by simp [scan, hit], 0, by omega, by simpa using hit, by simp, by simp [scan, hit]⟩
    · have hn : n ≤ vs.length := by simpa using h
      rcases scan_exits target n vs hn with ⟨found, j, hj, hitAt, misses, count⟩ | ⟨found, misses, count⟩
      · refine Or.inl ⟨by simpa [scan, hit] using found, j + 1, by omega, by simpa using hitAt, ?_, ?_⟩
        · intro q hq
          cases q with
          | zero => simpa using hit
          | succ q => simpa using misses q (Nat.lt_of_succ_lt_succ hq)
        · simp [scan, hit, count]
      · refine Or.inr ⟨by simpa [scan, hit] using found, ?_, by simp [scan, hit, count]⟩
        intro j hj
        cases j with
        | zero => simpa using hit
        | succ j => simpa using misses j (Nat.lt_of_succ_lt_succ hj)

end Verifier.A2
