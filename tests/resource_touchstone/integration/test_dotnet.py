import pytest

from scripts._internal.environment.dotnet import run_dotnet


@pytest.fixture(scope="module")
def binding():
    run_dotnet("build", "tests/resource_touchstone/csharp", "-c", "Release", check=True)
    return "tmp/dotnet/bin/ResourceTouchstoneTests/release/ResourceTouchstoneTests.dll"


def test_dotnet_binding_cpu(binding):
    run_dotnet(binding, check=True)


def test_dotnet_binding_cuda(binding):
    result = run_dotnet(binding, "--cuda")
    if result.returncode == 77:
        pytest.skip("CUDA MPS is unavailable")
    result.check_returncode()
