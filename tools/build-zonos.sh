#!/usr/bin/env bash
# Builds bin/zonos3-server, the small C++ server that speaks with cloned voices, for the system it runs on.
#   tools/build-zonos.sh [work folder]
# Linux    processors and Vulkan graphics cards
#   sudo apt install build-essential cmake ninja-build git libvulkan-dev glslc spirv-headers
#   Ubuntu 24.04's glslc works, but a newer one (from the Vulkan SDK, or conda-forge's shaderc) lets graphics cards run faster:
#   GLSLC=/path/to/glslc tools/build-zonos.sh
# Windows  processors and Vulkan graphics cards
#   Visual Studio with C++, CMake, Ninja, and the Vulkan SDK (https://vulkan.lunarg.com). Start it in Git Bash from the "x64 Native Tools" prompt.
# macOS    Apple's own processors with Metal
#   xcode-select --install; brew install cmake ninja
# Everywhere, its text rules need Rust: https://rustup.rs
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd -W 2>/dev/null || pwd) WORK=${1:-$ROOT/desktop/build/zonos3} JOBS=${JOBS:-$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo "${NUMBER_OF_PROCESSORS:-4}")}
ZONOS=77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74 VULKAN=v1.4.372   # the versions this app was tested with
mkdir -p "$WORK" "$ROOT/bin"

if [[ ! -d $WORK/src/.git ]]; then
  git init -q "$WORK/src"
  git -C "$WORK/src" remote add origin https://github.com/Zyphra/ZONOS3-Mini.git
fi
git -C "$WORK/src" fetch -q --depth 1 --filter=blob:limit=400k origin $ZONOS
git -C "$WORK/src" checkout -q FETCH_HEAD
git -C "$WORK/src" submodule update --init --depth 1 servers/ggml/ggml third_party/zyphra-textnorm

EXE=zonos3-server
# made for any processor with AVX2, not only for this one
AVX=(-DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON)
case $(uname -s) in
  Darwin)
    [[ $(uname -m) == arm64 ]] || { echo "On a Mac with an Intel processor this voice would be far too slow, so it is not made there."; exit 1; }
    FLAGS=(-DCMAKE_OSX_DEPLOYMENT_TARGET=14.0) ;;
  MINGW*|MSYS*)
    command -v cl > /dev/null || { echo "Microsoft's compiler is not here. Open \"x64 Native Tools Command Prompt\" and start Git Bash from it."; exit 1; }
    PATH="$(dirname "$(command -v cl)"):$PATH" # Git Bash has a "link" of its own, which is something else
    EXE=zonos3-server.exe FLAGS=("${AVX[@]}" -DGGML_VULKAN=ON -DCMAKE_C_COMPILER=cl -DCMAKE_CXX_COMPILER=cl) ;;
  *)
    # Ubuntu's Vulkan headers are older than ggml likes; headers alone do no harm
    [[ -d $WORK/vulkan ]] || git clone -q --depth 1 -b $VULKAN https://github.com/KhronosGroup/Vulkan-Headers.git "$WORK/vulkan"
    FLAGS=("${AVX[@]}" -DGGML_VULKAN=ON -DVulkan_INCLUDE_DIR="$WORK/vulkan/include" ${GLSLC:+-DVulkan_GLSLC_EXECUTABLE="$GLSLC"}) ;;
esac
cmake -S "$WORK/src/servers/ggml" -B "$WORK/out" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DZONOS3_APP=OFF "${FLAGS[@]}"
[[ ${CONFIGURE_ONLY:-} ]] && exit 0
cmake --build "$WORK/out" --target zonos3-server -j "$JOBS"
cp "$(find "$WORK/out" -name $EXE -type f | head -1)" "$ROOT/bin/$EXE"
[[ $(uname -s) != Linux ]] || strip "$ROOT/bin/$EXE"
mkdir -p "$ROOT/LICENSES/zonos3" && cp "$WORK/src/LICENSE" "$WORK/src/NOTICE" "$WORK/src"/third_party/licenses/*.txt "$ROOT/LICENSES/zonos3/"
"$ROOT/bin/$EXE" --help 2>&1 | head -3 || true
ls -lh "$ROOT/bin/$EXE"
