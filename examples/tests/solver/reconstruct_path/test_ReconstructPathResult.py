from examples.solver.reconstruct_path import ReconstructPathResult


def test_reconstruct_path_result_path_field():
    path = [0]
    result = ReconstructPathResult(path=path)
    assert result.path is path
