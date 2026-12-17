import Objective
import Mathlib.Algebra.Order.Field.Rat
import Mathlib.Algebra.Order.Monoid.WithTop
import Mathlib.Data.List.ProdSigma
import Mathlib.Data.List.Perm.Subperm
import Mathlib.Data.List.Induction
import Mathlib.Data.Nat.Find

open ShortestPath
open scoped Classical

namespace Solver

noncomputable section

abbrev Cost := WithTop Rat

-- 时间戳、历史和候选记录只观察执行，不参与 A1-L5 的判定。
structure Memory (D : Given) where
  d : D.V → Cost
  parent : D.V → Option D.V
  stamp : D.V → ℕ
  clock : ℕ

structure State (D : Given) where
  m : Memory D
  front : List D.V

structure Batch (D : Given) where
  m : Memory D
  mark : D.V → Prop
  history : ℕ → D.V → Cost
  sent : D.V → D.V → Cost → Prop

variable {D : Given}

def initial (D : Given) : State D :=
  ⟨⟨fun v => if v = D.s then 0 else ⊤, fun _ => none, fun _ => 0, 0⟩, [D.s]⟩

-- A1-L1。轮初没有更早的读数，故所有历史位置均指向轮初。
def beginRound (m : Memory D) : Batch D :=
  ⟨m, fun _ => False, fun _ => m.d, fun _ _ _ => False⟩

def write (m : Memory D) (u v : D.V) (g : Cost) : Memory D :=
  ⟨Function.update m.d v g, Function.update m.parent v (some u),
   Function.update m.stamp v (m.clock + 1), m.clock + 1⟩

-- A1-L5–7。把同一次成功写入的置真合并到提交处。A1-L8 之前无人读取标记。
def commit (b : Batch D) (u v : D.V) (g : Cost) : Batch D :=
  let won := g < b.m.d v
  let m := if won then write b.m u v g else b.m
  ⟨m, fun x => b.mark x ∨ x = v ∧ won, (fun | 0 => m.d | k + 1 => b.history k),
   fun x y c => b.sent x y c ∨ x = u ∧ y = v ∧ c = g⟩

abbrev Event (D : Given) := (D.V × D.V) × ℕ

-- A1-L4。第三个分量为从读数对应的快照到本次提交之前的提交次数。
def relax (b : Batch D) (e : Event D) : Batch D :=
  commit b e.1.1 e.1.2 (b.history e.2 e.1.1 + ↑(D.w.val e.1.1 e.1.2))

-- 顶点编号取自问题式(3)的枚举次序。边表只规定 A1-L2–3 枚举的集合。
def edges (D : Given) : List (D.V × D.V) :=
  (D.vertices.val.product D.vertices.val).filter fun e => decide (D.E e.1 e.2)

def active (s : State D) : List (D.V × D.V) :=
  (edges D).filter fun e => decide (e.1 ∈ s.front)

-- 允许任意原子提交次序及各次读取的历史位置。
def Schedule (D : Given) :=
  ℕ → (s : State D) → {es : List (Event D) // (es.map Prod.fst).Perm (active s)}

instance : Nonempty (Schedule D) :=
  ⟨fun _ s => ⟨(active s).map (fun e => (e, 0)), by simp [Function.comp_def]⟩⟩

def batch (σ : Schedule D) (n : ℕ) (s : State D) : Batch D :=
  (σ n s).val.foldl relax (beginRound s.m)

def compact (b : Batch D) : List D.V :=
  D.vertices.val.filter fun v => decide (b.mark v)

-- A0-L7–9。轮号从 0 开始，n 表示已完成的轮数。空前沿延拓为空操作。
def sweep (σ : Schedule D) : ℕ → State D
  | 0 => initial D
  | n + 1 =>
    let b := batch σ n (sweep σ n)
    ⟨b.m, compact b⟩

def halted (σ : Schedule D) (n : ℕ) : Prop :=
  (sweep σ n).front = [] ∨ n ≥ D.vertices.val.length + 1

theorem limit (σ : Schedule D) : ∃ n, halted σ n :=
  ⟨D.vertices.val.length + 1, Or.inr le_rfl⟩

def rounds (σ : Schedule D) : ℕ := Nat.find (limit σ)

def finalMemory (σ : Schedule D) : Memory D := (sweep σ (rounds σ)).m

-- A2-L3–6。循环头的 u、P 分别为当前点和 u :: tail，k 计数 A2-L4。
inductive Back (m : Memory D) : D.V → List D.V → ℕ → List D.V → Prop
  | done {u tail} : m.parent u = none → Back m u tail 0 (u :: tail)
  | step {u v tail k p} : m.parent u = some v → Back m v (u :: tail) k p → Back m u tail (k + 1) p

inductive Answer (D : Given)
  | error
  | unreachable
  | path (X : Decision D)

-- A0-L10–13，A2-L1–2。
def result (σ : Schedule D) (a : Answer D) : Prop :=
  if (sweep σ (rounds σ)).front ≠ [] then a = .error
  else if (finalMemory σ).d D.t = ⊤ then a = .unreachable
  else ∃ k p, Back (finalMemory σ) D.t [] k p ∧ a = .path ⟨p⟩

end
end Solver
