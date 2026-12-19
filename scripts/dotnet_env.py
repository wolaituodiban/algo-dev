"""Select the SDK pinned by this skill, independently of the inspected project."""

from functools import cache
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
HOST = "dotnet.exe" if os.name == "nt" else "dotnet"


def sdk_version(root: Path) -> str:
    return json.loads((root / "global.json").read_text(encoding="utf-8"))["sdk"]["version"]


def dotnet_env(root: Path, host: Path) -> dict[str, str]:
    overrides = {"MSBUILDSDKSPATH", "DOTNET_HOST_PATH", "MSBUILD_EXE_PATH"}
    env = {k: v for k, v in os.environ.items() if k.upper() not in overrides
           and not k.upper().startswith(("DOTNET_ROOT_", "DOTNET_MSBUILD_SDK_RESOLVER_"))}
    env.update(
        DOTNET_ROOT=str(host.parent),
        DOTNET_CLI_HOME=str(root / ".cache/dotnet"),
        DOTNET_NOLOGO="1",
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        NUGET_HTTP_CACHE_PATH=str(root / ".cache/nuget"),
        NUGET_PACKAGES=str(root / ".nuget/packages"),
    )
    return env


@cache
def dotnet_executable(root: Path) -> Path:
    version = sdk_version(root)
    system = shutil.which(HOST)
    candidates = [root / ".dotnet" / HOST]
    if system:
        candidates.insert(0, Path(system).resolve())
    for host in candidates:
        if not host.is_file():
            continue
        result = subprocess.run(
            [host, "--version"], cwd=root, env=dotnet_env(root, host),
            capture_output=True, encoding="utf-8", errors="replace",
        )
        if result.returncode == 0 and result.stdout.strip() == version:
            return host
    raise FileNotFoundError(f"缺少 .NET SDK {version}，请运行 bash scripts/setup_environment.sh")


def run_dotnet(*args, **kwargs) -> subprocess.CompletedProcess:
    host = dotnet_executable(ROOT)
    return subprocess.run([host, *args], cwd=ROOT, env=dotnet_env(ROOT, host), **kwargs)


def install_sdk(root: Path) -> None:
    """Install the matching Microsoft archive only during environment setup."""
    version = sdk_version(root)
    channel = version.rsplit(".", 1)[0]
    system = {"Windows": "win", "Darwin": "osx", "Linux": "linux"}[platform.system()]
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[platform.machine().lower()]
    suffix = ".zip" if system == "win" else ".tar.gz"
    name = f"dotnet-sdk-{version}-{system}-{arch}{suffix}"
    metadata = f"https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/{channel}/releases.json"
    with urlopen(metadata, timeout=60) as response:
        releases = json.load(response)["releases"]
    files = (f for release in releases for sdk in release.get("sdks", []) if sdk["version"] == version
             for f in sdk["files"])
    asset = next((f for f in files if f["url"].endswith("/" + name)), None)
    if not asset:
        raise RuntimeError(f"未找到 .NET SDK 安装包 {name}")
    (root / "tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root / "tmp") as tmp:
        archive = Path(tmp) / name
        with urlopen(asset["url"], timeout=180) as remote, archive.open("wb") as output:
            shutil.copyfileobj(remote, output)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha512").hexdigest() != asset["hash"].lower():
                raise RuntimeError(f"{name} SHA-512 校验失败")
        options = {} if system == "win" else {"filter": "data"}
        shutil.unpack_archive(archive, root / ".dotnet", **options)


if __name__ == "__main__":
    try:
        dotnet_executable(ROOT)
    except FileNotFoundError:
        install_sdk(ROOT)
    print(f".NET SDK {sdk_version(ROOT)}  {dotnet_executable(ROOT)}", flush=True)
    for project in ("scripts/CSharpInventory.csproj", "examples/tests/solver/reconstruct_path/ReconstructPathTests.csproj"):
        run_dotnet("restore", project, "--locked-mode", check=True)
