# 《最短路径》验证器方案实现映射

方案：`shortest-path-verifier-proposal.md`

## A0 EvaluatePath

函数：`../scripts/shortest_path_verifier_example.py::evaluate_path`

| 方向 | 方案变量 | 代码变量 |
|---|---|---|
| 输入 | 通行网络 | `graph` |
| 输入 | 边权 | `weights` |
| 输入 | 候选路径 | `path` |
| 输出 | 路径长度 | `return[0]` |
| 输出 | 约束判定 | `return[1]` |
| 输出 | 无候选状态 | `return[2]` |

## A1 HasDuplicatePrefix

函数：`../scripts/shortest_path_verifier_example.py::has_duplicate_prefix`

| 方向 | 方案变量 | 代码变量 |
|---|---|---|
| 输入 | 候选路径 | `path` |
| 输入 | 检查位置 | `index` |
| 输出 | 重复判定 | `return` |
