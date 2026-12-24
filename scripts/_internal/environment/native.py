"""Build the resource library independently of the bundled solver."""

from functools import cache
from pathlib import Path
import subprocess
import sys

from cmake import CMAKE_BIN_DIR

from ..common.paths import ROOT
from .dotnet import run_dotnet


@cache
def build_resources():
    cmake = Path(CMAKE_BIN_DIR) / ("cmake.exe" if sys.platform == "win32" else "cmake")
    tests = ROOT / "tests/resource_touchstone"
    source = tests if (tests / "CMakeLists.txt").is_file() else ROOT / "resource_touchstone"
    build = ROOT / "tmp" / ("resource-build" if source == tests else "resource-library")
    for args in (
        ["-S", source, "-B", build, "-DCMAKE_BUILD_TYPE=Release"],
        ["--build", build, "--config", "Release"],
        ["--install", build, "--config", "Release", "--prefix", ROOT / "tmp/resource-dist"],
    ):
        subprocess.run([cmake, *args], check=True)


if __name__ == "__main__":
    build_resources()
    project = ROOT / "tests/resource_touchstone/csharp/ResourceTouchstoneTests.csproj"
    if project.is_file():
        run_dotnet("restore", project, "--locked-mode", check=True)
