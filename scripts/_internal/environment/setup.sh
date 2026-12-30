#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)
cd "$ROOT"
export ELAN_HOME="$ROOT/.elan"
export UV_CACHE_DIR="$ROOT/.cache/uv"
source "$ROOT/elan-release.env"
TOOLCHAIN=$(tr -d '[:space:]' < "$ROOT/lean-toolchain")

uv sync --frozen
uv run --frozen python -m scripts._internal.environment.dotnet
uv run --frozen python -m scripts._internal.environment.native

if [[ -f examples/CMakeLists.txt ]]; then
  (
    cd examples
    uv run --frozen cmake --preset release
    uv run --frozen cmake --build --preset release
  )
fi

for project in examples/tests/solver/reconstruct_path/ReconstructPathTests.csproj \
               examples/tests/verifier/duplicate/DuplicateTests.csproj; do
  [[ -f "$project" ]] || continue
  export DOTNET_CLI_HOME="$ROOT/.cache/dotnet"
  export NUGET_HTTP_CACHE_PATH="$ROOT/.cache/nuget"
  export DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1
  if ! dotnet --version >/dev/null 2>&1; then
    export PATH="$ROOT/.dotnet:$PATH"
  fi
  dotnet build "$project" --configuration Release
done
git --version

install_elan() {
  local system machine platform arch asset id digest archive url member
  system=$(uname -s)
  machine=$(uname -m)
  case "$system" in
    MINGW*|MSYS*|CYGWIN*) platform=WINDOWS ;;
    Linux) platform=LINUX ;;
    Darwin) platform=DARWIN ;;
    *) echo "Unsupported system: $system" >&2; return 1 ;;
  esac
  case "$machine" in
    x86_64|amd64) arch=X86_64 ;;
    aarch64|arm64) arch=AARCH64 ;;
    *) echo "Unsupported architecture: $machine" >&2; return 1 ;;
  esac
  if [[ "$platform" == WINDOWS && "$arch" == AARCH64 ]]; then
    echo "Unsupported platform: $system $machine" >&2
    return 1
  fi
  if [[ "$platform" == WINDOWS ]]; then
    arch=AMD64
  elif [[ "$platform" == DARWIN && "$arch" == AARCH64 ]]; then
    arch=ARM64
  fi
  asset="ELAN_${platform}_${arch}_ASSET"
  id="ELAN_${platform}_${arch}_ID"
  digest="ELAN_${platform}_${arch}_SHA256"
  asset="${!asset}"
  id="${!id}"
  digest="${!digest}"
  archive="$ROOT/tmp/$asset"
  url="https://api.github.com/repos/leanprover/elan/releases/assets/$id"
  mkdir -p "$ROOT/tmp" "$ELAN_HOME/bin"
  curl --fail --location --retry 3 --connect-timeout 30 --max-time 600 \
    --header "Accept: application/octet-stream" --output "$archive" "$url"
  echo "$digest  $archive" | sha256sum --check -
  if [[ "$platform" == WINDOWS ]]; then
    member=elan-init.exe
    unzip -p "$archive" "$member" > "$ROOT/tmp/$member"
  else
    member=elan-init
    tar -xOf "$archive" "$member" > "$ROOT/tmp/$member"
    chmod +x "$ROOT/tmp/$member"
  fi
  "$ROOT/tmp/$member" -y --no-modify-path --default-toolchain none
  rm -f "$archive" "$ROOT/tmp/$member"
}

if [[ ! -s "$ELAN_HOME/bin/elan" ]]; then
  install_elan
fi
export PATH="$ELAN_HOME/bin:$PATH"
elan run --install "$TOOLCHAIN" lake exe cache get
elan run "$TOOLCHAIN" lake build Mathlib.Data.Real.Basic Mathlib.Data.ENNReal.Basic
printf 'Isolated environment is ready.\n'
