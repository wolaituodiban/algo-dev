from examples.solver.reconstruct_path import ReconstructPathResult, reconstruct_path_impl


def test_reconstruct_path_impl_interface():
    """A2 无试金石；仅展示测试目录镜像，不断言路径结果。"""
    assert reconstruct_path_impl({0: None}, 0) == ReconstructPathResult(path=None)
    assert reconstruct_path_impl([0], 0) == ReconstructPathResult(path=None)
