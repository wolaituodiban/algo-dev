import json
from subprocess import CompletedProcess

import pytest

from examples.solver import reconstruct_path as module
from examples.solver.reconstruct_path import ReconstructPathResult, reconstruct_path_impl


def test_reconstruct_path_impl_interface():
    """A2 沿父链回溯，分别支持映射和数组父指针。"""
    assert reconstruct_path_impl({9: 5, 5: None, 2: 9}, 2) == ReconstructPathResult(path=[5, 9, 2])
    assert reconstruct_path_impl([None, 0, 1], 2) == ReconstructPathResult(path=[0, 1, 2])


def test_missing_assembly_reports_path(monkeypatch, tmp_path):
    assembly = tmp_path / "ReconstructPath.dll"
    monkeypatch.setattr(module, "_ASSEMBLY", assembly)

    def unexpected_run(*args, **kwargs):
        pytest.fail("dotnet was started with a missing assembly")

    monkeypatch.setattr(module.subprocess, "run", unexpected_run)
    with pytest.raises(FileNotFoundError) as error:
        reconstruct_path_impl([None], 0)
    assert str(assembly) in str(error.value)


@pytest.mark.parametrize("local_host", [False, True])
def test_launches_prebuilt_assembly_and_requires_json_stdout(monkeypatch, tmp_path, local_host):
    assembly = tmp_path / "ReconstructPath.dll"
    assembly.touch()
    local_dotnet = tmp_path / module._LOCAL_DOTNET.name
    if local_host:
        local_dotnet.touch()
    monkeypatch.setattr(module, "_ASSEMBLY", assembly)
    monkeypatch.setattr(module, "_LOCAL_DOTNET", local_dotnet)

    def run(args, *, input, text, capture_output, check):
        assert args == [local_dotnet if local_host else "dotnet", assembly, "1"]
        assert json.loads(input) == [None, 0]
        assert text and capture_output and check
        return CompletedProcess(args, 0, stdout="diagnostic\n[0,1]\n")

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises(json.JSONDecodeError):
        reconstruct_path_impl([None, 0], 1)
