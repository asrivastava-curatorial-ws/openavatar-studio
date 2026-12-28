#!/usr/bin/env bash
# Builds OpenAvatar Studio, Runner and Animator for the system it runs on: interface, engine with its own Python, then the installers in release/.
#   scripts/build.sh                                       everything
#   scripts/build.sh ui|engine|packs|app|runner|animator   only these steps (app: the Studio)
#   TARGET=win scripts/build.sh                            the installers for Windows, on Linux
# Linux    .deb and AppImage   needs Node 22+, uv (https://docs.astral.sh/uv/), dpkg and fakeroot
# Windows  set-up programs     needs Node 22+, uv and Git for Windows; start it in Git Bash
# macOS    .dmg                needs Node 22+, uv and Xcode's command-line tools; the result is for the kind of processor it was made on
# The packs folder must hold the Kannada and Assamese voices (scripts/fetch-parts.sh); see docs/BUILDING.md.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd -W 2>/dev/null || pwd) B=$ROOT/desktop/build STEPS=" ${*:-ui engine packs app runner animator} "
[[ $STEPS != " all " ]] || STEPS=" ui engine packs app runner animator "
case ${TARGET:-$(uname -s)} in
  win|MINGW*|MSYS*) OS=win PYTHON=3.13.14 ;; # older ones measure time in steps of 16 ms there, too coarse for a conversation and for motors
  mac|Darwin) OS=mac PYTHON=3.12.13 ;;
  linux|Linux) OS=linux PYTHON=3.12.13 ;;
  *) echo "TARGET can be linux, win or mac."; exit 1 ;;
esac
PYV=${PYTHON%.*}
case $(uname -s) in MINGW*|MSYS*) HERE=win ;; Darwin) HERE=mac ;; *) HERE=linux ;; esac
[[ $OS == "$HERE" || $OS-$HERE == win-linux ]] || { echo "Packages for this system can only be made on the system itself."; exit 1; }
say() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
does() { [[ $STEPS == *" $1 "* ]]; }
sums() { if [[ $HERE == mac ]]; then shasum -a 256 "$@"; else sha256sum "$@"; fi; }

if does ui; then
  say "Interface"
  (cd ui && npm ci --no-audit --no-fund && npm run build)
fi

if does engine; then
  say "Engine with its own Python for $OS"
  rm -rf "$B/engine" && mkdir -p "$B/engine"
  P=$B/engine/python
  ID=$PYTHON PY=$P/bin/python3 L=$P/lib/python$PYV
  case $OS-$(uname -m) in
    win-*) ID=cpython-$PYTHON-windows-x86_64-none PY=$P/python.exe L=$P/Lib LOCK=win-x64 FOR=x86_64-pc-windows-msvc ;;
    linux-x86_64) LOCK=linux-x64 FOR=x86_64-manylinux_2_28 ;;
    mac-arm64) LOCK=mac-arm64 FOR=aarch64-apple-darwin ;;
    mac-x86_64) LOCK=mac-x64 FOR=x86_64-apple-darwin ;;
    *) echo "There is no list of packages for this kind of processor yet; see scripts/lock.sh."; exit 1 ;;
  esac
  export MACOSX_DEPLOYMENT_TARGET=14.0
  S=$L/site-packages
  uv python install "$ID" --install-dir "$B/.python-$OS" --no-bin >/dev/null
  cp -a "$(find "$B/.python-$OS" -maxdepth 1 -type d -name "cpython-$PYTHON-*" | head -1)" "$P"
  rm -f "$L/EXTERNALLY-MANAGED"
  cp docs/THIRD_PARTY.md engine/openavatar/data/THIRD_PARTY.md
  rm -rf engine/openavatar/animator/firmware/OpenAvatarBoard && cp -r board/OpenAvatarBoard engine/openavatar/animator/firmware/ # the source, for the Arduino IDE
  rm -rf "$B/wheel" && uv build --quiet --wheel engine -o "$B/wheel"
  [[ $OS == win ]] && TO=(--target "$S" --python-version $PYV) || TO=(--python "$PY") # Windows packages can be put together on Linux
  # exactly the versions that were tested, see scripts/lock.sh
  uv pip install --quiet --no-cache --link-mode copy --only-binary :all: --python-platform $FOR "${TO[@]}" --require-hashes -r engine/locks/$LOCK.txt
  uv pip install --quiet --no-cache --link-mode copy --only-binary :all: --python-platform $FOR "${TO[@]}" --no-deps "$B"/wheel/*.whl
  if [[ $OS == win ]]; then
    # Microsoft's libraries, which speech and language programs need and a new PC does not have, belong beside python.exe
    for d in concrt140 msvcp140 msvcp140_1 msvcp140_2 msvcp140_atomic_wait msvcp140_codecvt_ids vcomp140 vcruntime140 vcruntime140_1; do mv -f "$S/Scripts/$d.dll" "$P/"; done
    rm -rf "$S"/msvc_runtime* "$S"/*.dll "$S"/onnxruntime/capi/onnxruntime.dll # the Python module has the last one inside
  fi

  # leave out what a museum PC never needs, and second copies for programs in other languages
  # (on Windows and most Macs "lib" and "Lib" are one folder; on Windows that is where Python itself lives, threading.py for example)
  [[ $OS == win ]] || rm -rf "$P"/lib/{tcl*,tk*,itcl*,thread*,pkgconfig,libtcl*,libtk*}
  rm -rf "$P"/{include,share,libs,tcl,Scripts} "$P"/DLLs/{tcl,tk,_tkinter,_test,_ctypes_test,sqlite3_test}* "$L"/{test,idlelib,tkinter,turtledemo,ensurepip,venv,lib2to3,config-*,turtle.py} "$L"/lib-dynload/{_tkinter,_test,_ctypes_test}* "$S"/{pip,setuptools}* "$S"/{bin,Scripts,share}
  if [[ -L $P/python ]]; then rm "$P/python"; fi
  rm -rf "$S"/onnxruntime/{transformers,tools,quantization,datasets,backend} "$S"/numpy/{_core,lib,linalg,fft,ma,random,polynomial,typing,testing}/tests "$S"/numpy/{f2py,doc} "$S"/sherpa_onnx/bin
  rm -f "$S"/onnxruntime/capi/libonnxruntime.{so.*,*.dylib} "$S"/sherpa_onnx/lib/{libsherpa-onnx-c*-api.*,sherpa-onnx-c*-api.*} "$P"/bin/{2to3,idle3,pip,pydoc3}* "$P"/bin/python*-config
  case $OS in
    linux) rm -f "$P"/lib/libpython3*.so* ;;
    mac) if ! otool -L "$P/bin/python$PYV" | grep -q libpython; then rm -f "$P"/lib/libpython3*.dylib; fi ;;
  esac
  find "$P" -name '__pycache__' -type d -prune -exec rm -rf {} +
  find "$P" \( -name '*.a' -o -name '*.lib' -o -name '*.pdb' \) -delete
  find "$S" \( -name '*.pyi' -o -name '*.c' -o -name '*.pyx' \) -delete
  if [[ $OS == linux ]]; then find "$P" \( -name '*.so' -o -name '*.so.*' \) -type f -exec strip --strip-unneeded {} + 2>/dev/null || true; fi

  # translated for the machine now, because the folder of a program is read-only later
  if [[ $OS == "$HERE" ]]; then "$PY" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$L" || true
  else uv run --quiet --no-project --python $PYV python -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$P" "$L" || true; fi
  if [[ $OS == "$HERE" ]]; then
    "$PY" -I -B - <<'PY'
import numpy as np, onnxruntime, openavatar.server, sherpa_onnx, pypdfium2, cryptography, PIL, serial
from pathlib import Path
s = onnxruntime.InferenceSession(str(Path(openavatar.__file__).parent / "data" / "silero_vad.onnx"), providers=["CPUExecutionProvider"])
assert s.get_inputs(), "the speech detector does not load"
print("engine", openavatar.__version__, "works")
PY
  else echo "The engine for Windows has been put together. It cannot be tried on this system."; fi
  du -sh "$P"
fi

if does packs; then
  say "Characters, voices and helper programs"
  rm -rf "$B/packs" "$B/bin" && mkdir -p "$B/packs" "$B/bin"
  cp -a packs/avatars packs/voices-zonos3 "$B/packs/"
  for v in voice-kn-indictts voice-as-indictts; do
    if [[ -f packs/$v/vocoder.onnx ]]; then cp -a "packs/$v" "$B/packs/"; else echo "WARNING: without the voice packs/$v"; fi
  done
  EXE=bin/zonos3-server; [[ $OS != win ]] || EXE+=.exe
  KIND=$( (head -c 4 "$EXE" | od -An -tx1 | tr -d ' ') 2>/dev/null || true) # a program for another system does not belong here
  case $OS-$KIND in
    linux-7f454c46|mac-cffaedfe|win-4d5a*) cp "$EXE" "$B/bin/" ;;
    *) echo "WARNING: without the ZONOS3 cloning server for $OS, which speaks Hindi and Kannada with cloned voices. tools/build-zonos.sh makes it." ;;
  esac
fi

if does app || does runner || does animator; then
  say "Installers for $OS"
  case $OS in linux) W=--linux ;; win) W=--win ;; mac) W=--mac ;; esac
  (cd desktop && npm ci --no-audit --no-fund)
  if does app; then (cd desktop && npm run dist -- $W); fi
  if does runner; then (cd desktop && npm run dist:runner -- $W); fi
  if does animator; then (cd desktop && npm run dist:animator -- $W); fi
  shopt -s nullglob
  (cd release && rm -rf builder-* latest*.yml ./*.blockmap && F=(*.deb *.AppImage *.exe *.dmg) && sums "${F[@]}" | tee SHA256SUMS)
fi
say "Done"; ls -lh release 2>/dev/null || true
