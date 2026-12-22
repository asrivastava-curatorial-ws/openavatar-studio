#!/usr/bin/env bash
# The two large parts that are kept out of git: the Kannada voice and the cloning server.
#   scripts/fetch-parts.sh          downloads them from the releases page and checks them
#   scripts/fetch-parts.sh pack     makes the archive from the parts in this folder, for uploading
set -euo pipefail
cd "$(dirname "$0")/.."
NAME=openavatar-parts-1.tar.gz
URL=${PARTS_URL:-https://github.com/asrivastava-curatorial-ws/openavatar-studio/releases/download/parts-1/$NAME}
SHA=b55a06f980a507e7d1a0062ea53f73ac9a9204a11c261c909a594765806f8c36
FILES=(packs/voice-kn-indictts/encoder.onnx packs/voice-kn-indictts/decoder.onnx packs/voice-kn-indictts/vocoder.onnx bin/zonos3-server)

if [[ ${1:-} == pack ]]; then
  mkdir -p release
  tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - "${FILES[@]}" | gzip -n -6 > "release/$NAME"
  sum=$(sha256sum "release/$NAME" | cut -d' ' -f1)
  sed -i "s/^SHA=.*/SHA=$sum/" scripts/fetch-parts.sh
  ls -lh "release/$NAME"; echo "SHA=$sum (written into scripts/fetch-parts.sh; commit it)"
  exit
fi

missing=0; for f in "${FILES[@]}"; do [[ -f $f ]] || missing=1; done
if (( ! missing )); then echo "The parts are already here."; exit; fi
mkdir -p release
if [[ ! -f release/$NAME ]]; then curl -fL --retry 5 -C - -o "release/$NAME.part" "$URL"; mv "release/$NAME.part" "release/$NAME"; fi
echo "$SHA  release/$NAME" | sha256sum -c -
tar -xzf "release/$NAME" -- "${FILES[@]}"
ls -lh "${FILES[@]}"
