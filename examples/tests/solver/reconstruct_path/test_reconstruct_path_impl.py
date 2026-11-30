from examples.solver.reconstruct_path import ReconstructPathResult, reconstruct_path_impl


def test_reconstruct_path_impl_interface():
    """A2 沿父链回溯，分别支持映射和数组父指针。"""
    assert reconstruct_path_impl({0: None, 1: 0, 2: 1}, 2) == ReconstructPathResult(
        path=[0, 1, 2]
    )
    assert reconstruct_path_impl([None, 0, 1], 2) == ReconstructPathResult(path=[0, 1, 2])
    assert reconstruct_path_impl({0: None}, 0) == ReconstructPathResult(path=[0])
