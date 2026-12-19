from pathlib import Path

from examples.solver.reconstruct_path import ReconstructPathResult, reconstruct_path_impl
from scripts.dotnet_env import run_dotnet


def test_reconstruct_path_impl_interface():
    """A2 沿父链回溯，分别支持映射和数组父指针。"""
    assert reconstruct_path_impl({9: 5, 5: None, 2: 9}, 2) == ReconstructPathResult(path=[5, 9, 2])
    assert reconstruct_path_impl([None, 0, 1], 2) == ReconstructPathResult(path=[0, 1, 2])


def test_reconstruct_path_csharp():
    project = Path(__file__).with_name("ReconstructPathTests.csproj")
    run_dotnet("run", "--project", project, check=True)
