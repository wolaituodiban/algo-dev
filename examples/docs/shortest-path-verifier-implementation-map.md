# 《最短路径》验证器方案实现映射

方案：`shortest-path-verifier-proposal.md`

## A0 EvaluatePath

函数：`../verifier/shortest_path_verifier_example.py::evaluate_path`
dataclass：`../verifier/shortest_path_verifier_example.py::EvaluatePathResult`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 通行网络 | `graph` |
| 输入 | 边权 | `weights` |
| 输入 | 候选路径 | `path` |
| 输出 | 路径长度 | `length` |
| 输出 | 简单路径判定 | `c1_satisfied` |
| 输出 | 端点及邻接判定 | `c2_satisfied` |
| 输出 | 无候选状态 | `no_candidate` |

| 试金石 | 单元测试 |
|---|---|
| 金1 | `../tests/verifier/shortest_path_verifier_example/test_evaluate_path.py::test_t1_path_length` |
| 金2 | `../tests/verifier/shortest_path_verifier_example/test_evaluate_path.py::test_t2_single_vertex` |
| 金3 | `../tests/verifier/shortest_path_verifier_example/test_evaluate_path.py::test_t3_repeated_vertex` |
| 金4 | `../tests/verifier/shortest_path_verifier_example/test_evaluate_path.py::test_t4_empty_path` |

## A1 HasDuplicatePrefix

函数：`../verifier/shortest_path_verifier_example.py::has_duplicate_prefix`
dataclass：`../verifier/shortest_path_verifier_example.py::HasDuplicatePrefixResult`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 候选路径 | `path` |
| 输入 | 检查位置 | `index` |
| 输出 | 重复判定 | `duplicate` |

| 试金石 | 单元测试 |
|---|---|
| 金5 | `../tests/verifier/shortest_path_verifier_example/test_has_duplicate_prefix.py::test_t5_repeated_prefix` |
| 金6 | `../tests/verifier/shortest_path_verifier_example/test_has_duplicate_prefix.py::test_t6_empty_prefix` |
