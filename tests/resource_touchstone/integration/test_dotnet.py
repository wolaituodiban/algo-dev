from scripts._internal.environment.dotnet import run_dotnet


def test_dotnet_binding_cpu():
    run_dotnet("build", "tests/resource_touchstone/csharp", "-c", "Release", check=True)
    run_dotnet("tmp/dotnet/bin/ResourceTouchstoneTests/release/ResourceTouchstoneTests.dll", check=True)
