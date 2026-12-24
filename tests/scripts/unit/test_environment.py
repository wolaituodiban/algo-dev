import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tomllib
from zipfile import ZipFile

import pytest

from scripts._internal.environment import dotnet as dotnet_env
from scripts._internal.lean import export as lean_export


ROOT = Path(__file__).resolve().parents[3]


def test_environment_configuration_is_centralized():
    assert (ROOT / "lakefile.toml").is_file()
    assert (ROOT / "lean-toolchain").is_file()
    assert (ROOT / "lake-manifest.json").is_file()
    assert (ROOT / "scripts" / "setup_environment.sh").is_file()
    assert (ROOT / "elan-release.env").is_file()
    assert (ROOT / "Directory.Build.props").is_file()
    assert (ROOT / "Directory.Packages.props").is_file()
    assert json.loads((ROOT / "global.json").read_text())["sdk"]["rollForward"] == "disable"
    assert not (ROOT / "scripts" / "setup_environment.py").exists()
    assert not (ROOT / "scripts" / "lean_formalization").exists()


def test_skill_dotnet_ignores_target_project_settings(tmp_path, monkeypatch):
    (tmp_path / "global.json").write_text('{"sdk":{"version":"1.0.000","rollForward":"disable"}}')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NUGET_PACKAGES", str(tmp_path))
    monkeypatch.setenv("MSBuildSDKsPath", str(tmp_path))
    result = dotnet_env.run_dotnet("--version", capture_output=True, text=True, check=True)
    assert result.stdout.strip() == dotnet_env.sdk_version(ROOT)
    result = dotnet_env.run_dotnet(
        "msbuild", "scripts/_internal/implementation/csharp/CSharpInventory.csproj", "-nologo",
        "-getProperty:RestoreLockedMode,RestorePackagesPath,ArtifactsPath",
        capture_output=True, text=True, check=True,
    )
    props = json.loads(result.stdout)["Properties"]
    assert props["RestoreLockedMode"] == "true"
    assert Path(props["RestorePackagesPath"]) == ROOT / ".nuget/packages"
    assert Path(props["ArtifactsPath"]) == ROOT / "tmp/dotnet"


@pytest.mark.parametrize("system_matches", [True, False])
def test_sdk_selection_prefers_only_an_exact_system_match(tmp_path, monkeypatch, system_matches):
    (tmp_path / "global.json").write_bytes((ROOT / "global.json").read_bytes())
    host = tmp_path / dotnet_env.HOST
    host.touch()
    local = tmp_path / ".dotnet" / dotnet_env.HOST
    monkeypatch.setattr(dotnet_env.shutil, "which", lambda name: str(host))

    def probe(command, **kwargs):
        assert kwargs["cwd"] == tmp_path
        match = command[0] == local or system_matches
        version = dotnet_env.sdk_version(tmp_path) if match else "1.0.000"
        return subprocess.CompletedProcess(command, 0, stdout=version)

    monkeypatch.setattr(dotnet_env.subprocess, "run", probe)
    if not system_matches:
        with pytest.raises(FileNotFoundError, match="setup_environment"):
            dotnet_env.dotnet_executable(tmp_path)
    local.parent.mkdir()
    local.touch()
    assert dotnet_env.dotnet_executable(tmp_path) == (host if system_matches else local)


def test_sdk_archive_is_verified_before_local_install(tmp_path, monkeypatch):
    (tmp_path / "global.json").write_bytes((ROOT / "global.json").read_bytes())
    version = dotnet_env.sdk_version(tmp_path)
    monkeypatch.setattr(dotnet_env.platform, "system", lambda: "Windows")
    monkeypatch.setattr(dotnet_env.platform, "machine", lambda: "AMD64")
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("dotnet.exe", b"host")
    url = f"https://example.invalid/dotnet-sdk-{version}-win-x64.zip"
    asset = {"url": url, "hash": "bad"}
    sdk = {"version": version, "files": [asset]}

    def fetch(location, timeout):
        if location == url:
            return BytesIO(data.getvalue())
        return BytesIO(json.dumps({"releases": [{"sdks": [sdk]}]}).encode())

    monkeypatch.setattr(dotnet_env, "urlopen", fetch)
    with pytest.raises(RuntimeError, match="SHA-512"):
        dotnet_env.install_sdk(tmp_path)
    assert not (tmp_path / ".dotnet").exists()
    asset["hash"] = hashlib.sha512(data.getvalue()).hexdigest()
    dotnet_env.install_sdk(tmp_path)
    assert (tmp_path / ".dotnet/dotnet.exe").read_bytes() == b"host"


def test_lake_must_come_from_the_skill_local_elan_home(tmp_path):
    (tmp_path / "lean-toolchain").write_bytes((ROOT / "lean-toolchain").read_bytes())
    with pytest.raises(lean_export.ExportError, match="setup_environment"):
        lean_export.lake_executable(tmp_path)


def test_semantic_modules_compile_in_document_order():
    assert lean_export.SEMANTIC_FILES == (
        "Given",
        "Decision",
        "Derived",
        "Constraints",
        "Objective",
    )


def test_mathlib_is_a_pinned_internal_dependency():
    config = tomllib.loads((ROOT / "lakefile.toml").read_text(encoding="utf-8"))
    requirements = [item for item in config["require"] if item["name"] == "mathlib"]
    assert len(requirements) == 1
    assert re.fullmatch(r"[0-9a-f]{40}", requirements[0]["rev"])
    assert (ROOT / "lean-toolchain").read_text().strip() == (
        ROOT / ".lake/packages/mathlib/lean-toolchain"
    ).read_text().strip()


def test_real_and_extended_real_are_available():
    lake = lean_export.lake_executable(ROOT)
    lean = lake.with_name("lean" + lake.suffix)
    result = subprocess.run(
        [str(lake), "env", str(lean), "--stdin"],
        cwd=ROOT,
        input="import Mathlib.Data.Real.Basic\nimport Mathlib.Data.ENNReal.Basic\n#check Real\n#check ENNReal\n",
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Real : Type" in result.stdout
    assert "ENNReal : Type" in result.stdout
