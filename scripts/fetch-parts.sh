#!/usr/bin/env bash
# The large parts that are kept out of git: the Kannada and Assamese voices and the cloning server.
#   scripts/fetch-parts.sh          downloads them from the releases page and checks them
#   scripts/fetch-parts.sh pack     makes the archive from the parts in this folder, for uploading
set -euo pipefail
cd "$(dirname "$0")/.."
NAME=openavatar-parts-1.tar.gz
URL=${PARTS_URL:-https://github.com/asrivastava-curatorial-ws/openavatar-studio/releases/download/parts-1/$NAME}
SHA=b3c6d26978555234c970ffcf81cb06af178d35b5376574a6a388b5df1cef7fc1
FILES=(packs/voice-{kn,as}-indictts/{encoder,decoder,vocoder}.onnx bin/zonos3-server)
[[ $(uname -s) == Linux ]] || unset 'FILES[6]' # the server is for Linux; tools/build-zonos.sh makes it for other systems
check() { if command -v sha256sum > /dev/null; then sha256sum -c -; else shasum -a 256 -c -; fi; }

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
echo "$SHA  release/$NAME" | check
tar -xzf "release/$NAME" -- "${FILES[@]}"
ls -lh "${FILES[@]}"
