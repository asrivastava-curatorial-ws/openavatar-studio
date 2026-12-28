#!/usr/bin/env python3
"""Writes docs/THIRD_PARTY.md: everything the app is built from, who made it, and under which licence.

    python3 scripts/licenses.py [folder with the engine's Python packages]
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else next(iter(sorted((ROOT / "desktop/build/engine/python").glob("[lL]ib/**/site-packages"))), None)

INSIDE = [  # name, what for, owner, licence, address
    ("Electron 45", "window and kiosk mode", "OpenJS Foundation and contributors", "MIT; Chromium parts: see LICENSES.chromium.html in the app folder", "https://github.com/electron/electron"),
    ("Python 3.12, on Windows 3.13, python-build-standalone", "runs the engine", "Python Software Foundation; Astral and contributors", "PSF-2.0 and the licences of its libraries", "https://github.com/astral-sh/python-build-standalone"),
    ("Silero VAD 6", "notices speech", "Silero Team", "MIT", "https://github.com/snakers4/silero-vad"),
    ("Smart Turn 3", "hears whether a question is finished", "Daily", "BSD-2-Clause", "https://github.com/pipecat-ai/smart-turn"),
    ("TalkingHead 1.8", "moves the 3D characters; English letter-to-mouth rules; face shapes and skeleton of the built-in characters", "Mika Suominen", "MIT", "https://github.com/met4citizen/TalkingHead"),
    ("HeadAudio", "acoustic model that times the lips", "Mika Suominen", "MIT", "https://github.com/met4citizen/HeadAudio"),
    ("AI4Bharat Indic-TTS, Kannada and Assamese voices", "Kaveri, Basava, Junaki and Manas, converted to ONNX for this app", "AI4Bhārat", "MIT", "https://github.com/AI4Bharat/Indic-TTS"),
    ("ZONOS3-Mini server and default voices", "cloned voices; the server is C++ and uses ggml", "Zyphra, Inc.; ggml: Georgi Gerganov and contributors", "MIT", "https://github.com/Zyphra/ZONOS3-Mini"),
    ("MakeHuman and MPFB assets", "bodies, hair and clothes of the six built-in 3D characters", "MakeHuman community", "CC0-1.0", "http://www.makehumancommunity.org"),
    ("Lachit, the Assamese spell checker", "Assamese word list that corrects what was heard", "Bhaxa Xahitya Xonmiloni, Axom; from the LibreOffice dictionaries", "GPL-3.0", "https://github.com/LibreOffice/dictionaries"),
    ("Draco and Basis Universal decoders", "open compressed 3D models; they come with three.js", "Google; Binomial LLC", "Apache-2.0", "https://github.com/mrdoob/three.js"),
    ("Arduino AVR core 1.8 and Servo library 1.2", "in the ready board programs for Arduino Uno, Nano and Mega; the source of our part is in board/", "Arduino LLC and contributors", "LGPL-2.1-or-later", "https://github.com/arduino/ArduinoCore-avr"),
    ("Arduino-Pico 4.4 with the Pico SDK", "in the ready board program for the Raspberry Pi Pico", "Earle F. Philhower, III and contributors; Raspberry Pi Ltd", "LGPL-2.1-or-later; Pico SDK: BSD-3-Clause; TinyUSB: MIT", "https://github.com/earlephilhower/arduino-pico"),
    ("Visual C++ runtime libraries", "only in the Windows packages; many parts of the engine need them", "Microsoft Corporation", "Distributable code of Visual Studio", "https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files"),
    ("NSIS", "only in the Windows packages: the set-up program", "Nullsoft and contributors", "zlib/libpng", "https://nsis.sourceforge.io"),
    ("SCOWL word lists", "ordinary English words, so that they are not mistaken for names", "Kevin Atkinson", "SCOWL licence, below", "http://wordlist.aspell.net"),
]
FETCHED = [
    ("Nemotron 3.5 ASR Streaming 0.6B", "listening, English and Hindi", "NVIDIA", "OpenMDW-1.1"),
    ("Omnilingual ASR 300M CTC", "listening, Kannada and Assamese", "Meta", "Apache-2.0"),
    ("Supertonic 3", "voices, English and Hindi", "Supertone", "OpenRAIL-M (weights), MIT (code)"),
    ("Kokoro 82M", "voices, English and Hindi", "hexgrad", "Apache-2.0; its archive contains espeak-ng data, GPL-3.0"),
    ("Pocket TTS", "voice cloning, English", "Kyutai", "CC-BY-4.0, with terms of use: only with the speaker's permission, and never to deceive"),
    ("ZONOS3-Mini", "voice cloning, English, Hindi and Kannada", "Zyphra", "MIT"),
    ("Ollama", "runs answering models", "Ollama", "MIT"),
    ("Gemma 4 12B and E4B", "answers", "Google", "Apache-2.0"),
    ("Qwen 3.5 4B", "answers", "Alibaba Cloud", "Apache-2.0"),
    ("BGE-M3", "search by meaning", "BAAI", "MIT"),
]
JS = ["preact", "three", "@met4citizen/talkinghead", "@pixiv/three-vrm", "@mediapipe/face_mesh", "@fontsource/jetbrains-mono", "@fontsource/noto-sans-devanagari", "@fontsource/noto-sans-kannada", "@fontsource/noto-sans-bengali", "meshoptimizer"]
SCOWL = """The collective work is Copyright 2000-2011 by Kevin Atkinson as well as any of the copyrights mentioned in the SCOWL README.

Permission to use, copy, modify, distribute and sell these word lists, the associated scripts, the output created from the scripts,
and its documentation for any purpose is hereby granted without fee, provided that the above copyright notice appears in all copies and
that both that copyright notice and this permission notice appear in supporting documentation. Kevin Atkinson makes no representations
about the suitability of this array for any purpose. It is provided "as is" without express or implied warranty."""


def table(head: tuple, rows: list[tuple]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(r) + " |" for r in rows)])


def python_parts() -> list[tuple]:
    out = []
    for d in sorted(SITE.glob("*.dist-info"), key=lambda p: p.name.lower()) if SITE else []:
        m = (d / "METADATA").read_text("utf-8", "replace").split("\n\n")[0]
        get = lambda k, m=m: re.findall(rf"^{k}: (.*)$", m, re.MULTILINE)
        name = get("Name")[0]
        if name == "openavatar-engine":
            continue
        out.append((name, get("Version")[0], "; ".join(get("License-Expression") or [c.split("::")[-1].strip() for c in get("Classifier") if c.startswith("License")] or get("License"))[:90]))
    return out


def js_parts() -> tuple[list[tuple], str]:
    import json

    rows, texts = [], []
    for n in JS:
        d = ROOT / "ui/node_modules" / n
        p = json.loads((d / "package.json").read_text())
        rows.append((n, p["version"], str(p.get("license"))))
        f = next((x for x in d.iterdir() if x.name.lower().startswith("licen")), None)
        if f:
            texts.append(f"### {n} {p['version']}\n\n```text\n{f.read_text('utf-8').strip()}\n```")
    return rows, "\n\n".join(texts)


js, js_texts = js_parts()
py = python_parts()
mit = next(t for t in [(ROOT / "ui/node_modules/preact/LICENSE").read_text()]).split("\n\n", 2)[2].strip()
out = f"""# Third-party parts

OpenAvatar Studio itself is free software under the GNU General Public License, version 3 or later. It stands on the work of many others. Thank you.
This file is made by `scripts/licenses.py`.

## Inside the app

{table(("Part", "Used for", "Made by", "Licence"), [(f"[{a}]({e})", b, c, d) for a, b, c, d, e in INSIDE])}

### Interface

{table(("Package", "Version", "Licence"), js)}

The notices of the cloning server and of everything compiled into it are in the folder `LICENSES/zonos3`.
MediaPipe Face Mesh is changed in one respect: functions that its glue code builds from text are replaced by closures (`ui/face-finder.ts`).

### Engine

{table(("Package", "Version", "Licence"), py)}

The full licence texts of these packages are in the app folder, under `resources/engine/python/lib/python3.12/site-packages/`, in each package's `.dist-info` folder.
ONNX Runtime keeps its texts in `onnxruntime/LICENSE` and `onnxruntime/ThirdPartyNotices.txt`. sherpa-onnx, Kaldi and OpenFst parts are under the Apache License 2.0; PDFium is under BSD-3-Clause and Apache-2.0.

## Downloaded by you

These are not part of the app. They are fetched from their makers when you choose them, and their licences apply to your use of them.

{table(("Model or program", "Used for", "Made by", "Licence"), FETCHED)}

OpenRAIL-M allows public and commercial use, and forbids harmful uses such as impersonating people without their consent. The full terms are on the page of each model; the Studio links to it.

## Licence texts

### MIT, for Silero VAD, TalkingHead, HeadAudio, Indic-TTS, ZONOS3-Mini and ggml

```text
Copyright (c) 2020-present Silero Team
Copyright (c) 2023-2024 Mika Suominen (TalkingHead)
Copyright (c) 2025 Mika Suominen (HeadAudio)
Copyright (c) 2023 AI4Bhārat
Copyright (c) 2026 Zyphra, Inc.
Copyright (c) 2023-2026 The ggml authors

{mit}
```

### BSD-2-Clause, for Smart Turn

```text
Copyright (c) 2024-2025, Daily

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### SCOWL

```text
{SCOWL}
```

{js_texts}

### Apache-2.0, for MediaPipe Face Mesh, sherpa-onnx and others

```text
{(ROOT / "LICENSES/Apache-2.0.txt").read_text().strip()}
```
"""
(ROOT / "docs/THIRD_PARTY.md").write_text(out, "utf-8")
print(f"docs/THIRD_PARTY.md: {len(js)} interface packages, {len(py)} Python packages, {len(out) // 1000} KB")
