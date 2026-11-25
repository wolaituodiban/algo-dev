# 《SSSP 前沿松弛》求解器方案实现映射

方案：`sssp-workfront-sweep-proposal.md`

## A0 WorkfrontSweep

函数：`../solver/workfront_sweep.py::workfront_sweep`
dataclass：`../solver/workfront_sweep.py::WorkfrontSweepResult`
预算函数：`../solver/workfront_sweep.py::workfront_sweep_budget`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 图 | `graph` |
| 输入 | 起点 | `source` |
| 输入 | 终点 | `target` |
| 输出 | 路径 | `path` |

| 试金石 | 单元测试 |
|---|---|
| 金1 | `../tests/solver/workfront_sweep/test_workfront_sweep.py::test_t1_competing_frontier` |
| 金2 | `../tests/solver/workfront_sweep/test_workfront_sweep.py::test_t2_unreachable` |
| 金3 | `../tests/solver/workfront_sweep/test_workfront_sweep.py::test_t3_shortest_path` |
| 金4 | `../tests/solver/workfront_sweep/test_workfront_sweep_budget.py::test_t4_minimum_memory` |
| 金5（预算字节对拍） | `../tests/solver/workfront_sweep/test_workfront_sweep_budget.py::test_t5_budget_bytes` |
| 金5（上限成功） | `../tests/solver/workfront_sweep/test_workfront_sweep.py::test_t5_upper_limit_success` |
| 金5（下限指定错误） | `../tests/solver/workfront_sweep/test_workfront_sweep.py::test_t5_lower_limit_cuda_error` |
| 金6 | `../tests/solver/workfront_sweep/test_workfront_sweep.py::test_t6_compute_counts` |

## A1 RelaxFrontier

函数：`../solver/relax_frontier.py::relax_frontier`
dataclass：`../solver/relax_frontier.py::RelaxFrontierResult`
预算函数：`../solver/relax_frontier.py::relax_frontier_budget`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 图 | `graph` |
| 输入 | 距离 | `distance` |
| 输入 | 父指针 | `parent` |
| 输入 | 前沿 | `frontier` |
| 输出 | 距离 | `distance` |
| 输出 | 父指针 | `parent` |

| 试金石 | 单元测试 |
|---|---|
| 金7 | `../tests/solver/relax_frontier/test_relax_frontier.py::test_t7_relax_frontier` |
| 金8 | `../tests/solver/relax_frontier/test_relax_frontier_budget.py::test_t8_minimum_memory` |
| 金9（预算字节对拍） | `../tests/solver/relax_frontier/test_relax_frontier_budget.py::test_t9_budget_bytes` |
| 金9（上限成功） | `../tests/solver/relax_frontier/test_relax_frontier.py::test_t9_upper_limit_success` |
| 金9（下限指定错误） | `../tests/solver/relax_frontier/test_relax_frontier.py::test_t9_lower_limit_cuda_error` |
| 金10 | `../tests/solver/relax_frontier/test_relax_frontier.py::test_t10_compute_counts` |

## A2 ReconstructPathImpl

函数：`../solver/reconstruct_path.py::reconstruct_path_impl`
dataclass：`../solver/reconstruct_path.py::ReconstructPathResult`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 父指针 | `parent` |
| 输入 | 终点 | `target` |
| 输出 | 路径 | `path` |
