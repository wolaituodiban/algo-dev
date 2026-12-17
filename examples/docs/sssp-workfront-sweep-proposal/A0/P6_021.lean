import Solver.Atomic
import Mathlib.Data.List.Nodup

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_021 : claim6_021 := by
  intro D m es
  have a := minimum m es
  exact ⟨a, D.vertices.property.1.filter _, fun v => mem_compact.trans (a.marked v)⟩

end Solver.A0
