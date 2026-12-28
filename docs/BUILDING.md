# Building

## Get the source

```bash
git clone https://github.com/asrivastava-curatorial-ws/openavatar-studio.git
cd openavatar-studio
scripts/fetch-parts.sh
```

Two large parts are kept out of git: the Kannada voice (124 MB) and the cloning server (74 MB). `fetch-parts.sh` takes them from the releases page and checks them. You can also make them yourself, see below.

You need Node 22 or newer and [uv](https://docs.astral.sh/uv/):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Work on it

```bash
# the engine, in one terminal
cd engine
uv venv --python 3.12 && uv pip install -r locks/linux-x64.txt && uv pip install -e '.[dev]'
uv run --no-sync openavatar serve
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
cd engine && uv run --no-sync ruff check . && uv run --no-sync pytest -q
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

## Make the packages on GitHub

This needs no PC of each kind: GitHub builds all three programs for Linux, Windows and macOS, installs and starts every package on the system it is for, and drafts one release with all of them.

```bash
python3 scripts/version.py 1.4.0        # writes the number into every file that names it
sed -i '2r /dev/stdin' CHANGELOG.md <<'EOF'
## 1.4.0 (January 2027)

- What is new; this becomes the text of the release

EOF
git commit -am "Version 1.4.0"
git tag v1.4.0
git push origin main v1.4.0
gh run watch                            # about an hour the first time, less later
gh release edit v1.4.0 --draft=false --latest
```

To get the packages without a release, for example to try a change:

```bash
gh workflow run release.yml
gh run watch
gh run download --pattern "packages-*"  # or only packages-windows, packages-mac-arm64 ...
```

If a package does not pass its try-out, it is left out of the draft, and the run says so. `gh run view --log-failed` shows why; `gh run rerun --failed` tries again and adds it to the draft. The packages, and pictures of the programs while they were tried, stay with the run for a week.

## Make the packages yourself

`scripts/build.sh` makes the packages for the system it runs on. Results are in `release/`.

**On Ubuntu 24.04**

```bash
sudo apt install fakeroot dpkg
scripts/fetch-parts.sh
scripts/build.sh
```

**On Windows.** In PowerShell:

```powershell
winget install Git.Git
winget install OpenJS.NodeJS.LTS
winget install astral-sh.uv
```

Then in **Git Bash**:

```bash
git clone https://github.com/asrivastava-curatorial-ws/openavatar-studio.git
cd openavatar-studio
scripts/fetch-parts.sh
scripts/build.sh
```

**On a Mac.** The result is for the kind of processor that this Mac has.

```bash
xcode-select --install
brew install node uv
git clone https://github.com/asrivastava-curatorial-ws/openavatar-studio.git
cd openavatar-studio
scripts/fetch-parts.sh
scripts/build.sh
```

**For Windows, on Ubuntu.** The packager needs Wine for the uninstaller:

```bash
sudo dpkg --add-architecture i386 && sudo apt update
sudo apt install wine64 wine32:i386
TARGET=win scripts/build.sh
```

Single steps, after a change:

```bash
scripts/build.sh ui             # the pages
scripts/build.sh engine         # the engine with its own Python
scripts/build.sh app            # only the Studio's packages; runner and animator likewise
```

The engine gets a Python of its own, so the packages need nothing on the PC. On Linux they run with glibc 2.39 or newer (Ubuntu 24.04); build on an older system to support older ones.

**The cloning server** that speaks Hindi and Kannada with cloned voices comes with `fetch-parts.sh` for Linux only. On Windows and on Macs with Apple's processor, build it once with `tools/build-zonos.sh`; what it needs is written at its top. Without it everything else works.

### Versions of the libraries

`engine/locks/` names every Python package in the engine with its version and checksum, for each system, so that a build next month contains what was tested today. To take newer ones:

```bash
scripts/lock.sh
```

Then test and commit. `ui/package-lock.json` and `desktop/package-lock.json` do the same for the pages and the desktop programs; `npm update` in those folders takes newer ones.

### Signed packages

Unsigned packages work, but Windows and macOS warn when they are opened. With certificates the warnings go away. Give them to GitHub as secrets, and the next build signs by itself:

```bash
base64 -w0 windows.pfx | gh secret set WIN_CERTIFICATE
gh secret set WIN_CERTIFICATE_PASSWORD
base64 -w0 developer-id.p12 | gh secret set MAC_CERTIFICATE          # "Developer ID Application", from the Apple Developer Program
gh secret set MAC_CERTIFICATE_PASSWORD
gh secret set APPLE_ID
gh secret set APPLE_APP_SPECIFIC_PASSWORD                            # from account.apple.com
gh secret set APPLE_TEAM_ID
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
