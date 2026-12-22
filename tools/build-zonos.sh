#!/usr/bin/env bash
# Builds bin/zonos3-server, the small C++ server that speaks with cloned voices, for processors and Vulkan graphics cards.
#   sudo apt install build-essential cmake ninja-build git libvulkan-dev glslc spirv-headers
#   curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh        (its text rules are written in Rust)
#   tools/build-zonos.sh [work folder]
# Ubuntu 24.04's glslc works, but a newer one (from the Vulkan SDK, or conda-forge's shaderc) lets graphics cards run faster:
#   GLSLC=/path/to/glslc tools/build-zonos.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD WORK=${1:-$ROOT/desktop/build/zonos3} JOBS=${JOBS:-$(nproc)}
ZONOS=77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74 VULKAN=v1.4.372   # the versions this app was tested with
mkdir -p "$WORK" "$ROOT/bin"

if [[ ! -d $WORK/src/.git ]]; then
  git init -q "$WORK/src"
  git -C "$WORK/src" remote add origin https://github.com/Zyphra/ZONOS3-Mini.git
fi
git -C "$WORK/src" fetch -q --depth 1 --filter=blob:limit=400k origin $ZONOS
git -C "$WORK/src" checkout -q FETCH_HEAD
git -C "$WORK/src" submodule update --init --depth 1 servers/ggml/ggml third_party/zyphra-textnorm
# Ubuntu's Vulkan headers are older than ggml likes; headers alone do no harm
[[ -d $WORK/vulkan ]] || git clone -q --depth 1 -b $VULKAN https://github.com/KhronosGroup/Vulkan-Headers.git "$WORK/vulkan"

# made for any processor with AVX2, not only for this one
cmake -S "$WORK/src/servers/ggml" -B "$WORK/out" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON \
  -DGGML_VULKAN=ON -DZONOS3_APP=OFF -DVulkan_INCLUDE_DIR="$WORK/vulkan/include" ${GLSLC:+-DVulkan_GLSLC_EXECUTABLE="$GLSLC"}
[[ ${CONFIGURE_ONLY:-} ]] && exit 0
cmake --build "$WORK/out" --target zonos3-server -j "$JOBS"
BIN=$(find "$WORK/out" -name zonos3-server -type f -perm -u+x | head -1)
strip -o "$ROOT/bin/zonos3-server" "$BIN"
mkdir -p "$ROOT/LICENSES/zonos3" && cp "$WORK/src/LICENSE" "$WORK/src/NOTICE" "$WORK/src"/third_party/licenses/*.txt "$ROOT/LICENSES/zonos3/"
"$ROOT/bin/zonos3-server" --help 2>&1 | head -3 || true
ls -lh "$ROOT/bin/zonos3-server"
