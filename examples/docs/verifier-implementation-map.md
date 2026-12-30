# 《最短路径》验证器方案实现映射

方案：`verifier-proposal.md`

## A0 EvaluatePath

函数：`../verifier/shortest_path_verifier_example.py::evaluate_path`
dataclass：`../verifier/shortest_path_verifier_example.py::EvaluatePathResult`
预算函数：`../verifier/shortest_path_verifier_example.py::evaluate_path_budget`
资源适配：`../tests/verifier/shortest_path_verifier_example/evaluate_path_resources.py`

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

## A1 ScanPath

函数：`../verifier/shortest_path_verifier_example.py::scan_path`
dataclass：`../verifier/shortest_path_verifier_example.py::ScanPathResult`
预算函数：`../verifier/shortest_path_verifier_example.py::scan_path_budget`
资源适配：`../tests/verifier/shortest_path_verifier_example/scan_path_resources.py`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 通行网络 | `graph` |
| 输入 | 边权 | `weights` |
| 输入 | 候选路径 | `path` |
| 输出 | 路径长度 | `length` |
| 输出 | 端点及邻接判定 | `c2_satisfied` |
| 输出 | 重复标记 | `duplicate` |

| 试金石 | 单元测试 |
|---|---|
| 金8 | `../tests/verifier/shortest_path_verifier_example/test_scan_path.py::test_t8_single_vertex_wrong_target` |
| 金9 | `../tests/verifier/shortest_path_verifier_example/test_scan_path.py::test_t9_non_edge_weight` |
| 金10 | `../tests/verifier/shortest_path_verifier_example/test_scan_path.py::test_t10_repeated_last_vertex` |

## A2 HasDuplicate

函数：`../verifier/HasDuplicate.cs::Examples.Verifier.Duplicate.HasDuplicate`
预算函数：`../verifier/HasDuplicate.cs::Examples.Verifier.Duplicate.Budget`
资源适配：`../tests/verifier/duplicate/DuplicateResources.cs`

| 方向 | 方案变量 | 代码变量 |
|---|---|---|
| 输入 | 候选路径 | `path` |
| 输入 | 顶点数 | `vertexCount` |
| 输出 | 重复判定 | `return` |

| 试金石 | 单元测试 |
|---|---|
| 金14 | `../tests/verifier/duplicate/DuplicateTests.cs::DuplicateTests::T14LastVertex` |
| 金15 | `../tests/verifier/duplicate/DuplicateTests.cs::DuplicateTests::T15DistinctWords` |
