#!/usr/bin/env bash
# Chooses the versions of all Python packages in the engine, for each system, and writes them with their checksums into engine/locks/.
# So a release contains what was tested, whenever and wherever it is built. Run this to take newer ones, then test, then commit.
set -euo pipefail
cd "$(dirname "$0")/../engine"
export MACOSX_DEPLOYMENT_TARGET=14.0 # what the answering program for Macs needs as well
mkdir -p locks
choose() { printf '%s\n' "${@:4}" | uv pip compile pyproject.toml - --quiet --upgrade --only-binary :all: --generate-hashes --no-annotate --no-header --python-platform "$2" --python-version "$3" -o "locks/$1.txt"; echo "$1: $(grep -c == "locks/$1.txt") packages"; }
choose linux-x64 x86_64-manylinux_2_28 3.12
choose win-x64 x86_64-pc-windows-msvc 3.13 msvc-runtime
choose mac-arm64 aarch64-apple-darwin 3.12
choose mac-x64 x86_64-apple-darwin 3.12
