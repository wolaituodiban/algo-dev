import examples.solver.workfront_sweep as workfront_sweep_module
from examples.common.graph_io import WeightedGraph
from examples.solver.workfront_sweep import WorkfrontSweepResult, workfront_sweep
from examples.tests.solver import EMPTY_CSR, THREE_VERTEX_CSR
from examples.verifier.shortest_path_verifier_example import EvaluatePathResult, evaluate_path
from .test_workfront_sweep_budget import RESOURCE


COMPETING_FRONTIER_CSR = (0, 2, 3, 4, 4, 1, 2, 3, 3, 1, 2, 3, 1)


def test_t1_competing_frontier():
    """金1：竞争前沿去重且严格最小更新胜出，期望 P=(s,b,c)。"""
    result = workfront_sweep(COMPETING_FRONTIER_CSR, 0, 3)
    assert result == WorkfrontSweepResult(path=[0, 2, 3])


def test_t2_unreachable():
    """金2：前沿耗尽且终点不可达，期望报告不可达。"""
    result = workfront_sweep(EMPTY_CSR, 0, 1)
    assert result == WorkfrontSweepResult(path=None)


def test_t3_shortest_path(monkeypatch):
    """金3：经 3 轮得到 P=(s,m,t)，不得提前选择直达边或终止。"""
    real_relax_frontier = workfront_sweep_module.relax_frontier
    calls = 0

    def counted_relax_frontier(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_relax_frontier(*args, **kwargs)

    monkeypatch.setattr(workfront_sweep_module, "relax_frontier", counted_relax_frontier)
    result = workfront_sweep(THREE_VERTEX_CSR, 0, 2)
    assert result == WorkfrontSweepResult(path=[0, 1, 2])
    assert calls == 3
    graph = WeightedGraph({0: {1, 2}, 1: {2}, 2: set()}, 0, 2)
    verdict = evaluate_path(graph, {(0, 1): 1, (0, 2): 3, (1, 2): 1}, result.path)
    assert verdict == EvaluatePathResult(length=2, c1_satisfied=True, c2_satisfied=True, no_candidate=False)


def test_t6_compute_counts():
    RESOURCE.assert_compute()


def test_workfront_sweep_result_fields():
    result = workfront_sweep(EMPTY_CSR, 0, 1)
    assert result == WorkfrontSweepResult(path=None)
