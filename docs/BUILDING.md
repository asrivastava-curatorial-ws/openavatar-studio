# Building

## Get the source

```bash
git clone https://github.com/asrivastava-curatorial-ws/openavatar-studio.git
cd openavatar-studio
scripts/fetch-parts.sh
```

Two large parts are kept out of git: the Kannada voice (124 MB) and the cloning server (74 MB). `fetch-parts.sh` takes them from the releases page and checks them. You can also make them yourself, see below.

You need Node 22 or newer, [uv](https://docs.astral.sh/uv/) and, for the installers, `dpkg` and `fakeroot`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo apt install fakeroot dpkg
```

## Work on it

```bash
# the engine, in one terminal
cd engine
uv venv --python 3.12 && uv pip install -e '.[dev]'
uv run openavatar serve
```

```bash
# the interface, in another; it reloads as you type
cd ui
npm ci
npm run dev
```

Open the address that the engine prints, with port 5173 instead of 8765. `http://127.0.0.1:5173/dev.html?kind=robot&framing=upper` shows an avatar without the engine.

The desktop apps without packaging:

```bash
cd desktop
npm ci
export OPENAVATAR_PYTHON=$PWD/../engine/.venv/bin/python
npm start             # the Studio
npm run runner        # the Runner; add -- hall.oav to open a project
npm run animator      # the Animator
```

## Test

```bash
cd engine && uv run ruff check . && uv run pytest -q
cd ../ui && npm run check && npm run build
```

The tests need no models, no microphone and no graphics card. They cover the conversation, storage and moving of folders, downloads, documents, permissions and the live connection.

Tests of the board program run it in an imitated Arduino Uno. They are left out if that is not there:

```bash
sudo apt install libsimavr-dev simavr libelf-dev
gcc -O2 -o uno_sim tools/board/uno_sim.c -I/usr/include/simavr -lsimavr -lelf -lutil
export OPENAVATAR_UNO=$PWD/uno_sim
wget https://raw.githubusercontent.com/arduino/ArduinoCore-avr/1.8.6/bootloaders/optiboot/optiboot_atmega328.hex   # the start program of a real Uno, for the test of the installer
export OPENAVATAR_OPTIBOOT=$PWD/optiboot_atmega328.hex
```

## The board program

`board/OpenAvatarBoard` is an ordinary Arduino sketch. After a change, compile it for each board, put the results where the Animator looks for them, and run the tests:

```bash
arduino-cli compile -b arduino:avr:uno --output-dir out/uno board/OpenAvatarBoard
arduino-cli compile -b arduino:avr:mega --output-dir out/mega board/OpenAvatarBoard
arduino-cli compile -b rp2040:rp2040:rpipico --output-dir out/pico board/OpenAvatarBoard
F=engine/openavatar/animator/firmware
cp out/uno/OpenAvatarBoard.ino.hex $F/uno-nano.hex
cp out/mega/OpenAvatarBoard.ino.hex $F/mega2560.hex
cp out/pico/OpenAvatarBoard.ino.uf2 $F/pico.uf2
```

If the orders between PC and board change, raise `VERSION_MINOR` in the sketch and `PROGRAM` in `engine/openavatar/animator/boards/own.py`; the Animator then offers the update.

## Make the installers

```bash
scripts/build.sh          # everything; results are in release/
scripts/build.sh app      # only the Studio's installers, after a change in desktop/
scripts/build.sh runner   # only the Runner's
scripts/build.sh animator # only the Animator's
```

The engine gets a Python of its own, so the result runs on any 64-bit Linux with glibc 2.39 or newer (Ubuntu 24.04). Build on an older system to support older ones.

## Publish a release

```bash
git tag v1.3.0
git push origin main v1.3.0
```

GitHub Actions then tests, builds and drafts the release (`.github/workflows/release.yml`). Check the draft and publish it. By hand:

```bash
scripts/build.sh
gh release create v1.3.0 release/*.deb release/*.AppImage release/SHA256SUMS --title "OpenAvatar Studio 1.2.0" --notes-file CHANGELOG.md
```

## Make the large parts yourself

**The Kannada and Assamese voices** are converted from AI4Bharat's original files:

```bash
python3 -m venv .venv-voice && . .venv-voice/bin/activate
pip install torch onnx onnxruntime sympy
wget -c https://github.com/AI4Bharat/Indic-TTS/releases/download/v1-checkpoints-release/kn.zip && unzip -q kn.zip
python tools/indic_voice.py kn packs/voice-kn-indictts --language kn --female Kaveri --male Basava
wget -c https://github.com/AI4Bharat/Indic-TTS/releases/download/v1-checkpoints-release/as.zip && unzip -q as.zip
python tools/indic_voice.py as packs/voice-as-indictts --language as --female Junaki --male Manas
```

**The cloning server** is Zyphra's C++ server with Vulkan support:

```bash
sudo apt install build-essential cmake ninja-build git libvulkan-dev glslc spirv-headers
tools/build-zonos.sh
```

To put them on the releases page for `fetch-parts.sh`, once for every change:

```bash
scripts/fetch-parts.sh pack       # makes release/openavatar-parts-1.tar.gz and prints its checksum for the script
gh release create parts-1 release/openavatar-parts-1.tar.gz --title "Large parts 1" --notes "Kannada and Assamese voices and cloning server, used by scripts/fetch-parts.sh"
```

**The characters** are made with Blender's Python module from MakeHuman bodies and clothes. One file in `tools/avatars/looks/` describes each character:

```bash
pip install bpy numpy pillow
git clone --depth 1 https://github.com/makehumancommunity/mpfb2.git
git clone --depth 1 https://github.com/met4citizen/TalkingHead.git
python tools/avatars/make_avatar.py tools/avatars/looks/asha.json /tmp/asha.glb --mpfb mpfb2 --makehuman MAKEHUMAN_DATA_FOLDER --talkinghead TalkingHead
cd tools/avatars && npm ci && node finish.mjs /tmp/asha.glb ../../packs/avatars/asha.glb
```

What MakeHuman does not have is modelled in `tools/avatars/extras.py`: turban, spectacles, moustache, gamosa, skirt, bun and jewellery. A look file lists them under `extras`.

**The two examples** are plain files in `engine/openavatar/data/examples/`. Their notes are written by `python tools/example_notes.py engine/openavatar/data/examples`; texts, prepared answers and settings are in `example.json`.

**The Assamese word list** that corrects what was heard comes from LibreOffice's dictionary: `python tools/words_as.py as_IN.dic engine/openavatar/data/words_as.txt.gz`.

## After changing what is inside

```bash
python3 scripts/licenses.py                              # docs/THIRD_PARTY.md
PYTHONPATH=engine python3 scripts/offline_guide.py       # docs/OFFLINE.md
```

## Add a language

1. `engine/openavatar/languages.py`: name, script, ready-made phrases, words that show that a question goes on.
2. `engine/openavatar/tts/speakable.py`: numbers, dates and units. `tts/translit.py`: English words in that script.
3. A recogniser in `stt/engines.py` (Omnilingual knows 1600 languages) and a voice. `tools/indic_voice.py` converts Indic-TTS voices for eleven more Indian languages.
4. `engine/openavatar/lipsync/visemes.py`: mouth shapes for the script's letters.
5. `ui/src/stage/main.tsx`: the few words on the display.
