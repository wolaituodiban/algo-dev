"""Prepare an isolated Python and Lean environment inside this skill."""

import os
from pathlib import Path
import hashlib
import platform
import subprocess
import sys
import tarfile
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
ELAN_HOME = ROOT / ".elan"
TOOLCHAIN = (ROOT / "lean-toolchain").read_text(encoding="utf-8").strip()
ELAN_VERSION = "v4.5.0"
ELAN_ASSETS = {
    ("Windows", "amd64"): (
        "elan-x86_64-pc-windows-msvc.zip",
        "299606d5465efeb44be5601366c4867e668ca0bad96cf3d4e25654f8e271853c",
        812150351,
    ),
    ("Linux", "x86_64"): (
        "elan-x86_64-unknown-linux-gnu.tar.gz",
        "797beeb1244d07a6887942f85b32b5c03339c5a69adbb24ffa6ca747eb6bd5e4",
        812116735,
    ),
    ("Linux", "aarch64"): (
        "elan-aarch64-unknown-linux-gnu.tar.gz",
        "bcbd317af7c5b6a14c55cbaa601045f4bd2513ec36ae38cc0764bd894e270695",
        812118134,
    ),
    ("Darwin", "x86_64"): (
        "elan-x86_64-apple-darwin.tar.gz",
        "bc2d0b6e303237480fe03080469f758748775a3f84d84c979e6ecce0517f425e",
        812130009,
    ),
    ("Darwin", "arm64"): (
        "elan-aarch64-apple-darwin.tar.gz",
        "168e74a381e01c4d6d322f04dc72ab08fec416cbfb3aaa7805f209231f61acf6",
        812112812,
    ),
}


def run(command, env=None, timeout=600):
    printable = " ".join(str(part) for part in command)
    print(f"+ {printable}", flush=True)
    subprocess.run(
        [str(part) for part in command],
        cwd=ROOT,
        env=env,
        check=True,
        timeout=timeout,
    )


def local_lake():
    executable = "lake.exe" if os.name == "nt" else "lake"
    version = TOOLCHAIN.rsplit(":v", 1)[-1]
    candidates = sorted(ELAN_HOME.glob(f"toolchains/lean-{version}-*/bin/{executable}"))
    candidates += sorted(ELAN_HOME.glob(f"toolchains/leanprover--lean4---v{version}/bin/{executable}"))
    return candidates[-1] if candidates else None


def install_elan(env):
    key = (platform.system(), platform.machine().lower())
    if key not in ELAN_ASSETS:
        raise RuntimeError(f"Unsupported platform: {key}")
    asset, expected_digest, asset_id = ELAN_ASSETS[key]
    archive = ROOT / "tmp" / asset
    url = f"https://api.github.com/repos/leanprover/elan/releases/assets/{asset_id}"
    archive.parent.mkdir(parents=True, exist_ok=True)
    destination = None
    try:
        print(f"Downloading Elan {ELAN_VERSION} from {url}", flush=True)
        request = urllib.request.Request(
            url,
            headers={"Accept": "application/octet-stream", "User-Agent": "algo-dev-setup"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            archive.write_bytes(response.read())
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != expected_digest:
            raise RuntimeError("Elan archive checksum mismatch")
        member = "elan-init.exe" if os.name == "nt" else "elan-init"
        destination = ROOT / "tmp" / member
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as output:
            if asset.endswith(".zip"):
                with zipfile.ZipFile(archive) as package:
                    output.write(package.read(member))
            else:
                with tarfile.open(archive, "r:gz") as package:
                    output.write(package.extractfile(member).read())
        if os.name != "nt":
            destination.chmod(0o755)
        run([destination, "-y", "--no-modify-path", "--default-toolchain", "none"], env=env)
    finally:
        archive.unlink(missing_ok=True)
        if destination is not None:
            destination.unlink(missing_ok=True)


def prepare_lean():
    if local_lake() is not None:
        return
    env = os.environ.copy()
    env["ELAN_HOME"] = str(ELAN_HOME)
    executable = "elan.exe" if os.name == "nt" else "elan"
    elan = ELAN_HOME / "bin" / executable
    if not elan.is_file() or elan.stat().st_size == 0:
        install_elan(env)
    run([elan, "--version"], env=env)
    run([elan, "toolchain", "install", TOOLCHAIN], env=env)
    if local_lake() is None:
        raise RuntimeError("Local Lean toolchain installation did not produce Lake")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    run(["uv", "sync"])
    run(["git", "--version"])
    prepare_lean()
    executable = ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
    run([
        ROOT / executable,
        "scripts/check_formalization.py",
        "examples/docs/shortest-path-formalization.md",
    ])
    print("Isolated environment is ready.")


if __name__ == "__main__":
    main()
