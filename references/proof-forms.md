# proof-forms：证明形式与证明义务（S4 求解器方案强制件）

> 本文件是 S4（求解器方案）的证明纪律全文。**不剪枝**——技能上下文的
> 成本远低于代理凭错误世界知识即兴发挥的成本。起草/评审 S4 前必读本文件；
> S2（验证器方案）的论证同样适用本文件的形式分类。
>
> 来源：2026-09-29 用户裁决——①证明方法与参考文献进技能且全文保留；
> ②每个算法对五项证明义务**一对五**落格，宁可写"显然"也不许空格。

## 一、一对五规则（S4 硬门）

每个算法（A0…An，含主流程与子过程）必须对以下**五项证明义务**逐项落格，
构成"算法 × 义务"矩阵，**无空格**：

| 义务 | 含义 | 落格形态 |
|---|---|---|
| 健全性 Soundness | 每个输出都是原问题的可行解 | 引理引用，或"显然"+ 一行理由 |
| 完备性 Completeness | 原问题有解（带余量）时必找到 | 引理引用，或 N/A + 理由（如纯簿记算法） |
| 终止性 Termination | 有限步返回 | 引理引用（良基测度），或"显然" |
| 最优性 Optimality | 输出在声称的序/度量下最优 | 引理引用，或明示不承诺 + 理由 |
| 资源上界 Resource | 状态数/时间 = 参数化上界；**内存/显存 = 精确到字节且可对拍验证的公式**（§四） | 引理引用或定式；**"实测入监控"不算证明** |

落格三选一，不许留空：
1. **引理引用**：指向方案内某引理/定理（带编号）；
2. **"显然"**：一行理由（如"输出由 F 形构造性逐件拼装，见 A?-L??"）——
   **"显然"是合法占位但属评审靶子**：冷读评审可质疑，被质疑的"显然"
   必须展开成完整证明，不得辩护性坚持；
3. **N/A + 理由**：纯簿记/纯查询类算法可整体豁免某义务，但理由必须
   写明（"只做表维护，不产几何"），不许默认豁免。

**双向无孤儿**（矩阵的两条闭合律）：
- 任何算法的任何已声明义务没有落格 → S4 不出门；
- 任何引理/定理不被至少一个算法消费 → 删除（装饰性数学不进方案）。

**失效模式条款**：每条引理的失效路径必须是硬报错——解不出就报解不出，
禁止软回退/保留旧几何/容差降级/粗链代替（用户铁律"不能兜底"，见
记忆 no-fallback-iron-rule）。

## 二、证明义务分解（Floyd–Hoare 传统）

算法正确性的标准分解（1960s 起固定）：
- **部分正确性**：若终止则输出满足规约；
- **终止性**：必有限步终止；
- **全正确性** = 部分正确性 ∧ 终止性。

"离散搜索产几何输出"的求解器进一步拆为四条（运动规划文献标准，
LaValle 完备性三分法）+ 资源义务（复杂度传统）：
健全性 / 完备性（含分辨率完备性的连续侧）/ 终止性 / 最优性口径 / 资源上界。
**任何一条缺失或含糊 = 方案盲区。**已知的对应教训：位姿盲区 = 完备性
连续侧缺失；档案无上界 = 资源义务未闭环；C6 同支路 = 健全性缺口。

## 三、八种通用证明形式（起草与评审的对照语言）

### A. 循环不变量 + 归纳
性质在循环/递归每步保持；初始化成立、保持成立、退出时 ⟹ 输出性质。
文献：Floyd 1967；Hoare 1969；标准写法见 CLRS；最严格表述 Gries 1981。

### B. 良基变元（终止测度 / variant）
从状态到良序集（ℕ、字典序）的测度每步严格下降 ⟹ 终止。
文献：Dijkstra 1975（guarded commands）。
⚠️ 良基论证证"有限"不证"有界"——终止性证明不提供资源上界，资源
义务必须单独落格。

### C. 交换论证（贪心/支配）
任取最优解，可逐步交换成算法输出而不变差（exchange）；或"始终领先"
（staying ahead）。结构条件：Edmonds 1971（拟阵）。教材：CLRS ch.16、
Korte–Vygen。

### D. 定标论证（label-setting）
状态被定标（settled）时其标号已最优——反证 + 割论证。
文献：**Dijkstra 1959 原文（两页，标准范式）**；A* 推广 Hart–Nilsson–
Raphael 1968（启发式可采纳 ⟹ 最优；一致性 ⟹ 定标即最优）。

### E. 支配 / 剪枝可靠性
每条剪枝规则只剪不可行/有代表保留。文献：Lawler–Wood 1966。
⚠️ **sound（只杀不可行）与 complete（不误杀可行）是两个方向**——
前者证充足不保后者；后者走 G 形式闭环。

### F. 构造性健全（by construction）
输出由逐条满足谓词的原子构造拼成，每步附带谓词保持证明。
文献：Shewchuk 1996（鲁棒几何谓词）。

### G. 分辨率完备性（离散化的连续侧引理）——核心缺口高发区
离散搜索的完备性必须证两层：
- **G-离散侧**：搜索穷尽全部离散态；
- **G-连续侧（离散化引理）**：若连续问题存在余量 ≥ ε 的可行解，
  则分辨率 δ 下存在离散可行解——**必须给出 ε 与 δ 的定量关系**。
  证法 = 构造性圆整（连续解逐点取最近离散态 + 运动集生成性桥接）。
文献：LaValle《Planning Algorithms》2006（完备性三分法，全文免费）；
Kavraki et al. 1994（PRM 概率完备）；Karaman & Frazzoli 2011（渐近
最优）；**Pivtoraiko & Kelly 2005/2009 状态格点（微分约束，与本仓
最同构）**；Yap 2017（resolution-exact 双向口径）。
**任何"格点/航向档/桶量化"类算法，G-连续侧引理是 S4 硬门**——没有
它，"位姿盲区"式失败只是时间问题。

### H. 契约式前置条件
定理写成 前置条件 ⟹ 后置条件；不满足前置条件的行为显式声明（硬报错），
不埋在"工程口径/保守/登记"脚注里。文献：Meyer 契约式设计；Hoare 三元组。
**审方案核对法**：每出现"口径/登记/保守/监控"字样，检查它是否已被
吸收进某定理的显式前置条件；没有 = 未闭环的例外清单。

## 四、复杂度与资源义务的标准形态

- 标准形式：状态数 × 每状态代价，对输入规模的多项式性；
- 无输入多项式上界时的两种诚实写法：**(a) 参数化上界**（把自由参数
  显式化，如 档案行数 ≤ 槽位数 × (1 + k_reopen)，k_reopen = 每格键
  改进次数 ≤ 账本通道取值数——可证的有限量）；(b) 实测监控。
  **只有 (a) 算证明；(b) 是补偿，不算资源义务落格。**

### 内存/显存上界：字节精确公式 + 对拍件（2026-09-30 用户裁决）

- **必须且只写精确到字节的公式**：峰值 = Σ(持久量) + max(瞬态量)，
  逐项 = 元素数 × 单位字节，单位字节逐字段展开到 dtype 宽度
  （如 int64 = 8B/元素；档案 = 行数 × 12 字段各自宽度之和）。量级估计
  （"≈X GiB""与 X 同量级"）与 O(·) 渐近式**不算内存上界落格**——
  OOM 是字节精确现象，分配失败发生在具体字节数上，量级式承载不了
  归因。时间/状态数上界仍取上条 (a) 形态。
- **公式必须可被验证（对拍件）**：实现侧按同一公式复算（分配量断言
  或显存画像脚本），方案公式与实际分配量的差值**逐项解释**（哪一项、
  差多少、归谁）；无对拍件的公式 = 未落格。
- **OOM 归因只许建立在公式对拍之上**：先对账"公式预测 vs 实际分配"
  再谈机理——猜测归因与错误归因（把仪表污染或无关机制当根因）由此
  被结构性排除；归因结论 = 对拍差值 + 机理，缺一即回 S4 补公式。

## 五、定理写作模板（每个引理/定理的骨架）

```
定理 N（名称）
  前置条件 P₁…Pₖ（参数域、分辨率条件、余量假设——显式列出）
  结论 Q（输出性质 / 资源界 / 完备性）
证明：
  形式引用（A–H 中的哪一种）
  逐步论证（每步标注依据：前置条件编号 / 前引理 / 定义）
  最坏案例核对（至少一个边界实例验证条件紧不紧）
失效模式：前置条件不满足 → 硬报错（无静默路径）
消费方：本定理被算法 A?-L?? 消费（双向无孤儿的反向锚）
```

## 六、S4 评审用核对清单（冷读评审与用户自审通用）

- [ ] 算法 × 五义务矩阵在案、无空格？"显然"均带一行理由？
- [ ] 每条引理前置条件全显式（无"口径/登记/保守"埋雷）？
- [ ] 证明形式属于 A–H 且用对方向（sound ≠ complete）？
- [ ] 离散化算法有 G-连续侧引理（ε–δ 定量关系）？
- [ ] 资源义务：时间/状态数 = 参数化上界（不是"实测监控"）；内存/显存 = 精确到字节的公式（逐量 × 单位字节、dtype 宽度逐字段展开）且已声明对拍件（不是量级估计、不是 O(·)）？
- [ ] 失效模式 = 硬报错（无兜底路径）？
- [ ] 双向无孤儿：无未消费引理、无未落格义务？
- [ ] 被质疑的"显然"已展开或撤回？

## 七、文献总表（17 条，已核实）

1. Floyd, R.W. (1967). "Assigning Meanings to Programs." Proc. Symp.
   Applied Mathematics 19.
2. Hoare, C.A.R. (1969). "An Axiomatic Basis for Computer Programming."
   CACM 12(10).
3. Dijkstra, E.W. (1959). "A Note on Two Problems in Connexion with
   Graphs." Numerische Mathematik 1.
4. Dijkstra, E.W. (1975). "Guarded Commands, Nondeterminacy and Formal
   Derivation of Programs." CACM 18(8).
5. Hart, P., Nilsson, N., Raphael, B. (1968). "A Formal Basis for the
   Heuristic Determination of Minimum Cost Paths." IEEE Trans. SSC 4(2).
6. Edmonds, J. (1971). "Matroids and the Greedy Algorithm." Math.
   Programming 1.
7. Lawler, E., Wood, D. (1966). "Branch-and-Bound Methods: A Survey."
   Operations Research 14(4).
8. Gries, D. (1981). The Science of Programming. Springer.
9. Meyer, B. (1997). Object-Oriented Software Construction, 2nd ed.
10. Cormen, Leiserson, Rivest, Stein. Introduction to Algorithms（循环
    不变量/交换论证的标准写法）.
11. Korte, B., Vygen, J. Combinatorial Optimization. Springer.
12. Shewchuk, J.R. (1996). "Adaptive Precision Floating-Point Arithmetic
    and Fast Robust Geometric Predicates." DCG 18.
13. LaValle, S.M. (2006). Planning Algorithms. Cambridge Univ. Press
    （全文免费 lavalle.pl，§5–6 完备性三分法）.
14. Kavraki, L. et al. (1994). "Probabilistic Roadmaps for Robot
    Navigation." IEEE ICRA.
15. Karaman, S., Frazzoli, E. (2011). "Sampling-based Algorithms for
    Optimal Motion Planning." IJRR 30(7).
16. Pivtoraiko, M., Kelly, A. (2005/2009). "Differentially constrained
    mobile robot motion planning in state lattices." J. Field Robotics
    26:308–333.
17. Yap, C. et al. (2017). "Resolution-Exact Planner for Thick
    Non-Crossing 2-Link."（resolution-exact 双向口径）.
