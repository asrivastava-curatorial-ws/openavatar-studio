#!/usr/bin/env bash
# Builds OpenAvatar Studio, Runner and Animator on Linux: interface, bundled engine, then .deb and AppImage in release/.
#   scripts/build.sh            everything
#   scripts/build.sh ui|engine|packs|app|runner|animator   one step (app: the Studio)
# Needs: bash, Node 22+, uv (https://docs.astral.sh/uv/). The packs folder must hold the Kannada voice; see docs/BUILDING.md.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD STEP=${1:-all} B=$ROOT/desktop/build PYV=3.12
say() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }

if [[ $STEP == all || $STEP == ui ]]; then
  say "Interface"
  (cd ui && npm ci --no-audit --no-fund && npm run build)
fi

if [[ $STEP == all || $STEP == engine ]]; then
  say "Engine with its own Python"
  rm -rf "$B/engine" && mkdir -p "$B/engine"
  uv python install "$PYV" --install-dir "$B/.python" >/dev/null
  SRC=$(find "$B/.python" -maxdepth 1 -type d -name "cpython-$PYV.*" | sort -V | tail -1)
  cp -a "$SRC" "$B/engine/python"
  P=$B/engine/python
  rm -f "$P"/lib/python$PYV/EXTERNALLY-MANAGED
  cp docs/THIRD_PARTY.md engine/openavatar/data/THIRD_PARTY.md
  rm -rf engine/openavatar/animator/firmware/OpenAvatarBoard && cp -r board/OpenAvatarBoard engine/openavatar/animator/firmware/  # the source, for the Arduino IDE
  uv pip install --quiet --python "$P/bin/python3" --no-cache --link-mode copy ./engine
  # leave out what a museum PC never needs
  L=$P/lib/python$PYV S=$P/lib/python$PYV/site-packages
  rm -rf "$P"/{include,share} "$P"/lib/{tcl*,tk*,itcl*,thread*,pkgconfig,libtcl*,libtk*} "$L"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,config-*} "$L"/lib-dynload/{_tkinter,_test}* "$L"/turtle.py "$S"/{pip,setuptools}*
  rm -f "$P"/lib/libpython3*.so* "$S"/onnxruntime/capi/libonnxruntime.so.* "$S"/sherpa_onnx/lib/libsherpa-onnx-c*-api.so  # second copies for programs in other languages
  rm -rf "$S"/onnxruntime/{transformers,tools,quantization,datasets,backend} "$S"/numpy/{_core,lib,linalg,fft,ma,random,polynomial,typing,testing}/tests "$S"/numpy/{f2py,doc} "$S"/sherpa_onnx/bin "$S"/bin
  find "$P" -name '__pycache__' -type d -prune -exec rm -rf {} + ; find "$P" -name '*.a' -delete ; find "$S" \( -name '*.pyi' -o -name '*.c' -o -name '*.pyx' \) -delete
  find "$P" \( -name '*.so' -o -name '*.so.*' \) -type f -exec strip --strip-unneeded {} + 2>/dev/null || true
  "$P/bin/python3" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$L" || true
  "$P/bin/python3" -I - <<'PY'
import numpy as np, onnxruntime, openavatar.server, sherpa_onnx, pypdfium2, cryptography, PIL, serial
from pathlib import Path
s = onnxruntime.InferenceSession(str(Path(openavatar.__file__).parent / "data" / "silero_vad.onnx"), providers=["CPUExecutionProvider"])
assert s.get_inputs(), "the speech detector does not load"
print("engine", openavatar.__version__, "works")
PY
fi

if [[ $STEP == all || $STEP == packs ]]; then
  say "Characters, voices and helper programs"
  rm -rf "$B/packs" "$B/bin" && mkdir -p "$B/packs" "$B/bin"
  cp -a packs/avatars packs/voices-zonos3 "$B/packs/"
  for v in voice-kn-indictts voice-as-indictts; do
    if [[ -f packs/$v/vocoder.onnx ]]; then cp -a "packs/$v" "$B/packs/"; else echo "WARNING: without the voice packs/$v"; fi
  done
  if [[ -x bin/zonos3-server ]]; then cp bin/zonos3-server "$B/bin/"; else echo "WARNING: without the ZONOS3 cloning server (bin/zonos3-server)"; fi
fi

if [[ $STEP == all || $STEP == app || $STEP == runner || $STEP == animator ]]; then
  say "Installers"
  (cd desktop && npm ci --no-audit --no-fund)
  [[ $STEP != all && $STEP != app ]] || (cd desktop && npm run dist)
  [[ $STEP != all && $STEP != runner ]] || (cd desktop && npm run dist:runner)
  [[ $STEP != all && $STEP != animator ]] || (cd desktop && npm run dist:animator)
  (cd release && rm -rf builder-* latest*.yml *.blockmap && sha256sum *.deb *.AppImage 2>/dev/null | tee SHA256SUMS)
fi
say "Done"; ls -lh release 2>/dev/null || true
