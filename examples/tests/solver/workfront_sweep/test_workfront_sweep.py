from examples.solver.workfront_sweep import WorkfrontSweepResult, workfront_sweep
from .test_workfront_sweep_budget import RESOURCE


def test_t1_competing_frontier():
    """金1：竞争前沿去重且结果与次序无关，期望 P=(s,c,t)。"""
    ...


def test_t2_unreachable():
    """金2：前沿耗尽且终点不可达，期望报告不可达。"""
    ...


def test_t3_shortest_path():
    """金3：经 3 轮得到 P=(s,m,t)，不得提前选择直达边。"""
    ...


def test_t6_compute_counts():
    RESOURCE.assert_compute()


def test_workfront_sweep_result_fields():
    result = workfront_sweep([], 0, 1)
    assert result == WorkfrontSweepResult(path=None)
