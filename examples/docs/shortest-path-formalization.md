# 完整范例：《最短路径》问题形式化

**Lean 语义源**：`shortest-path-formalization/`（`Given.lean`、`Decision.lean`、`Derived.lean`、`Constraints.lean`、`Objective.lean`）

## 1. 背景与动机

物流拣选机器人在钣金车间内移动，需要给出两点之间的行走路径。现状实现“看起来绕得合理”，
但无法机械比较两个候选谁更优，也无法判定一条路径是否合规。本文档把“选路”钉成可判定的数学问题。

## 2. 形式化

### 2.1 给定

术语：顶点类型 V

精确含义：通行网络中的顶点类型。

$$V : \mathbf{Type}. \tag{1}$$

术语：邻接关系 E

精确含义：有序顶点对之间的有向边关系。

$$E : V \to (V \to \mathbf{Prop}). \tag{2}$$

术语：顶点枚举 vertices

精确含义：全部顶点的有限无重复枚举；类型同时保证枚举不重复和完备。

$$vertices : \{xs : List_{V} \mid Nodup(xs) \\
\land \\
\forall v : V,\ v \in xs\}. \tag{3}$$

术语：边权 w

精确含义：有序顶点对对应的有理数长度参数；类型同时保证有边相连的边权非负。

$$w : \{f : V \to (V \to \mathbb{Q}) \mid \\
\forall u : V,\ \\
\forall v : V,\ E(u, v) \\
\implies 0 \leq f(u, v)\}. \tag{4}$$

术语：起点 s

精确含义：路径起点。

$$s : V. \tag{5}$$

术语：终点 t

精确含义：路径终点。

$$t : V. \tag{6}$$

### 2.2 决策变量

术语：路径 P

精确含义：候选顶点序列。

$$P : List_{V_{D}}. \tag{7}$$

### 2.3 辅助定义

术语：路径长度 L

精确含义：由递归方程定义的相邻边权之和。

$$\begin{gathered}
L(D, []) = 0 \\
L(D, head :: []) = 0 \\
L(D, u :: v :: vs) = val(w(D), u, v) + L(D, v :: vs)
\end{gathered}. \tag{8}$$

### 2.4 约束

术语：相邻关系 Adjacent

精确含义：顶点序列中相邻顶点之间均有边。

$$\begin{gathered}
Adjacent(D, []) ⇔ \bot \\
Adjacent(D, head :: []) \\
Adjacent(D, u :: v :: vs) ⇔ E(D, u, v) \\
\land Adjacent(D, v :: vs)
\end{gathered}. \tag{9}$$

术语：简单路径约束 C1

精确含义：路径不重复经过顶点，且全部顶点均来自给定枚举。

$$C1(X) ⇔ Nodup(P(X)) \\
\land \\
\forall v : V_{D},\ v \in P(X) \\
\implies v \in val(vertices(D)). \tag{10}$$

术语：路径约束 C2

精确含义：路径以 $s$ 为起点、$t$ 为终点且满足相邻关系。

$$C2(X) ⇔ head?(P(X)) = some(s(D)) \\
\land getLast?(P(X)) = some(t(D)) \\
\land Adjacent(D, P(X)). \tag{11}$$

### 2.5 优化目标

术语：可行路径 Feasible

精确含义：同时满足 C1 和 C2 的候选路径。

$$Feasible(X) ⇔ C1(X) \\
\land C2(X). \tag{12}$$

术语：最优性 Optimal

精确含义：可行且长度不大于任何其他可行路径。

$$Optimal(D, X) ⇔ Feasible(X) \\
\land \\
\forall Y : Decision_{D},\ Feasible(Y) \\
\implies L(D, P(X)) \leq L(D, P(Y)). \tag{13}$$

## 3. 算法无关性自检

- 本文档只定义路径、目标与约束，未写入具体解法、数据结构、流程或伪代码。
- 枚举全部简单路径并取式（13）的最小值即得到暴力解，因此上述定义足以指导暴力实现。
