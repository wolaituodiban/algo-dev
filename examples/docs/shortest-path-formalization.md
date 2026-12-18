# 完整范例：《最短路径》问题形式化

**Lean 语义源**：`shortest-path-formalization/`

## 1. 背景与动机

钣金车间的拣选机器人需要在两个工位之间移动。给定通行网络，如何判定一条路线合规，并比较两条合规路线的长度？

## 2. 形式化

### 2.1 给定

术语：顶点类型 V

精确含义：通行网络中的顶点类型。

$$V : \mathrm{Type}. \tag{1}$$

术语：邻接关系 E

精确含义：有序顶点对之间的有向边关系。

$$E : V → V → \mathrm{Prop}. \tag{2}$$

术语：顶点枚举 vertices

精确含义：通行网络全部顶点的有限无重复枚举。

$$\begin{gathered}
\mathrm{vertices} : \{\mathrm{xs} : \mathrm{List}(V) // \mathrm{List.Nodup}(\mathrm{xs}) ∧ ∀ (v : V), \\
\quad v ∈ \mathrm{xs}\}
\end{gathered}. \tag{3}$$

术语：边权 w

精确含义：每个有序顶点对赋一个有理数，单位为米。只有构成边的顶点对要求非负。

$$w : \{f : V → V → ℚ // ∀ (u v : V), E(u, v) → 0 ≤ f(u, v)\}. \tag{4}$$

术语：起点 s

精确含义：路径起点。

$$s : V. \tag{5}$$

术语：终点 t

精确含义：路径终点。

$$t : V. \tag{6}$$

### 2.2 决策变量

术语：路径 P

精确含义：候选顶点序列。

$$P : \mathrm{List}(V_{D}). \tag{7}$$

### 2.3 辅助定义

术语：路径长度 L

精确含义：由递归方程定义的相邻边权之和。

$$\begin{gathered}
∀ (D : \mathrm{Given}), L(D, []) = 0 \\
∀ (D : \mathrm{Given}) (\mathrm{head} : V_{D}), L(D, [\mathrm{head}]) = 0 \\
∀ (D : \mathrm{Given}) (u v : V_{D}) (\mathrm{vs} : \mathrm{List}(V_{D})), \\
\quad L(D, (u :: v :: \mathrm{vs})) = ↑ w_{D}(u, v) + L(D, (v :: \mathrm{vs}))
\end{gathered}. \tag{8}$$

### 2.4 约束

术语：相邻关系 Adjacent

精确含义：顶点序列中相邻顶点之间均有边。

$$\begin{gathered}
∀ (D : \mathrm{Given}), \mathrm{Adjacent}(D, []) ↔ \mathrm{False} \\
∀ (D : \mathrm{Given}) (\mathrm{head} : V_{D}), \\
\quad \mathrm{Adjacent}(D, [\mathrm{head}]) ↔ \mathrm{True} \\
∀ (D : \mathrm{Given}) (u v : V_{D}) (\mathrm{vs} : \mathrm{List}(V_{D})), \\
\quad \mathrm{Adjacent}(D, (u :: v :: \mathrm{vs})) \\
\quad ↔ E_{D}(u, v) ∧ \mathrm{Adjacent}(D, (v :: \mathrm{vs}))
\end{gathered}. \tag{9}$$

术语：简单路径约束 C1

精确含义：路径不重复经过顶点，且全部顶点均来自给定枚举。

$$\begin{gathered}
∀ \{D : \mathrm{Given}\} (X : \mathrm{Decision}(D)), \mathrm{C1}(D, X) \\
\quad ↔ \mathrm{List.Nodup}(P_{X}) ∧ ∀ (v : V_{D}), \\
\quad v ∈ P_{X} → v ∈ ↑ \mathrm{vertices}_{D}
\end{gathered}. \tag{10}$$

术语：路径约束 C2

精确含义：路径以 $s$ 为起点、$t$ 为终点且满足相邻关系。

$$\begin{gathered}
∀ \{D : \mathrm{Given}\} (X : \mathrm{Decision}(D)), \mathrm{C2}(D, X) \\
\quad ↔ \mathrm{List.head?}(P_{X}) = \mathrm{some}(s_{D}) \\
\quad ∧ \mathrm{List.getLast?}(P_{X}) = \mathrm{some}(t_{D}) ∧ \mathrm{Adjacent}(D, P_{X})
\end{gathered}. \tag{11}$$

### 2.5 优化目标

术语：可行路径 Feasible

精确含义：同时满足 C1 和 C2 的候选路径。

$$\begin{gathered}
∀ \{D : \mathrm{Given}\} (X : \mathrm{Decision}(D)), \\
\quad \mathrm{Feasible}(D, X) ↔ \mathrm{C1}(D, X) ∧ \mathrm{C2}(D, X)
\end{gathered}. \tag{12}$$

术语：最优性 Optimal

精确含义：可行且长度不大于任何其他可行路径。

$$\begin{gathered}
∀ (D : \mathrm{Given}) (X : \mathrm{Decision}(D)), \mathrm{Optimal}(D, X) \\
\quad ↔ \mathrm{Feasible}(D, X) ∧ ∀ (Y : \mathrm{Decision}(D)), \\
\quad \mathrm{Feasible}(D, Y) → L(D, P_{X}) ≤ L(D, P_{Y})
\end{gathered}. \tag{13}$$

## 3. 算法无关性自检

给定任意候选，式(8)沿有限序列递归，式(10)和式(11)只用给定数据及候选。
因此式(12)能判定可行性，式(13)能比较解，无须取得求解器内部状态。
