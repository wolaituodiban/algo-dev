from examples.solver.workfront_sweep import WorkfrontSweepResult


def test_workfront_sweep_result_path_field():
    path = [0, 1]
    result = WorkfrontSweepResult(path=path)
    assert result.path is path
