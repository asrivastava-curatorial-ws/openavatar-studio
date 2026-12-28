#!/usr/bin/env python3
"""Writes docs/OFFLINE.md from the catalogue, so that addresses and checksums in the guide are always the ones the app uses.

    PYTHONPATH=engine python3 scripts/offline_guide.py
"""

from pathlib import Path

from openavatar.runtime.catalog import ITEMS, OLLAMA

TEXT = """# PCs that never see the internet

The app needs no connection once its models are installed. Nothing is looked up, reported or updated in the background. There are three ways to bring the models in.
This page is made by `scripts/offline_guide.py`.

## For a kiosk with the Runner: one file

In the Studio, open **Publish**, choose the project and press **For a kiosk without internet**. That saves the programs and models which this project needs into one file ending in `.oam`. Open it on the kiosk like a project, or:

```bash
openavatar-runner "Models for Entrance hall.oam"
```

The kiosk needs it only once. More in [The Runner](RUNNER.md).

## For the Studio: copy the models folder

1. Install the app on any PC with internet and the same system (Linux, Windows or macOS). For **Models**, choose a folder on a USB drive or an external SSD, for example `/media/$USER/SSD/openavatar/models`.
2. Under Engines, download what the exhibit's PC needs. For a 16 GB graphics card these are the items marked in the table below.
3. Close the app, connect the drive to the exhibit's PC, and copy the folder:

```bash
rsync -a --info=progress2 "/media/$USER/SSD/openavatar/models/" /projects/OpenAvatar-Studio/models/
openavatar storage --models /projects/OpenAvatar-Studio/models --keep
openavatar doctor
```

The folder contains everything: speech models, voices, Ollama and the answering models.

{table}

## File by file

The speech models and Ollama are ordinary files. Download them on another PC. Of the last three, take the one for the system of the exhibit's PC:

```bash
{wget}
```

Check them:

```bash
tee SHA256SUMS <<'END'
{sums}
END
sha256sum -c SHA256SUMS --ignore-missing
```

Then, on the exhibit's PC, press **From file** beside each item under **Engines, Downloads**, or:

```bash
openavatar models add {first} --file {first_file}
```

Answering models and ZONOS3-Mini cannot be added as single files. Use one of the ways above for them.

## The installer

The `.deb` needs a few packages that a fresh Ubuntu may not have. On a PC with the same version of Ubuntu and internet, collect them:

```bash
mkdir debs && cd debs
sudo apt install --download-only -y -o Dir::Cache::archives="$PWD" --reinstall tesseract-ocr tesseract-ocr-eng tesseract-ocr-osd tesseract-ocr-hin tesseract-ocr-kan tesseract-ocr-asm libtesseract5 liblept5 libvulkan1 libgomp1
```

Copy this folder and the app's `.deb`. The packages for Windows and macOS need nothing else. On the exhibit's PC with Ubuntu:

```bash
sudo apt install --no-download ./debs/*.deb ./OpenAvatar-Studio-1.3.0-amd64.deb
```

The Runner needs only the last two of these packages and `./OpenAvatar-Runner-1.3.0-amd64.deb`. The Animator needs no models and only `libvulkan1`.
"""

FOR_16_GB = {"hear-nemotron", "hear-omnilingual", "speak-supertonic", "clone-pocket", "clone-zonos", "program-ollama", "answer-gemma4-12b", "meaning-bge-m3"}


def size(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


rows = ["| Item | Name on the command line | Size | For a 16 GB card |", "|---|---|---|---|"]
rows += [f"| {i.title} | `{i.id}` | {size(i.bytes)} | {'yes' if i.id in FOR_16_GB else ''} |" for i in ITEMS]
files = [(i, i.parts[0]) for i in ITEMS if len(i.parts) == 1 and i.id != "program-ollama"] + [(None, p) for p, _ in OLLAMA.values()]
name = lambda p: p.url.rsplit("/", 1)[-1]
(Path(__file__).resolve().parent.parent / "docs/OFFLINE.md").write_text(TEXT.format(
    table="\n".join(rows), wget="\n".join(f"wget -c {p.url}" for _, p in files), sums="\n".join(f"{p.sha256}  {name(p)}" for _, p in files),
    first=files[0][0].id, first_file=name(files[0][1])), "utf-8")
