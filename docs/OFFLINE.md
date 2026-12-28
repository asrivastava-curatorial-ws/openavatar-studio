# PCs that never see the internet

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

| Item | Name on the command line | Size | For a 16 GB card |
|---|---|---|---|
| Live listening: English and Hindi | `hear-nemotron` | 475 MB | yes |
| Listening: Kannada and Assamese | `hear-omnilingual` | 293 MB | yes |
| Fast voices: English and Hindi | `speak-supertonic` | 129 MB | yes |
| Expressive voices: English and Hindi | `speak-kokoro` | 350 MB |  |
| Voice cloning: English | `clone-pocket` | 98 MB | yes |
| Voice cloning: English, Hindi and Kannada | `clone-zonos` | 1.6 GB | yes |
| Gemma 4 12B | `answer-gemma4-12b` | 8.0 GB | yes |
| Gemma 4 E4B | `answer-gemma4-e4b` | 6.6 GB |  |
| Qwen 3.5 4B | `answer-qwen35-4b` | 3.4 GB |  |
| Search by meaning (BGE-M3) | `meaning-bge-m3` | 1.2 GB | yes |
| Ollama | `program-ollama` | 1.8 GB | yes |

## File by file

The speech models and Ollama are ordinary files. Download them on another PC. Of the last three, take the one for the system of the exhibit's PC:

```bash
wget -c https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-160ms-int8-2026-06-11.tar.bz2
wget -c https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-omnilingual-asr-1600-languages-300M-ctc-int8-2025-11-12.tar.bz2
wget -c https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2
wget -c https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2
wget -c https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/sherpa-onnx-pocket-tts-int8-2026-01-26.tar.bz2
wget -c https://github.com/ollama/ollama/releases/download/v0.40.25/ollama-linux-amd64.tar.zst
wget -c https://github.com/ollama/ollama/releases/download/v0.40.25/ollama-windows-amd64.zip
wget -c https://github.com/ollama/ollama/releases/download/v0.40.25/ollama-darwin.tgz
```

Check them:

```bash
tee SHA256SUMS <<'END'
a81909a1780d84cff16d73c15e13e67d9d81d8839faf14870d507d8499f7a61a  sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-160ms-int8-2026-06-11.tar.bz2
cdcd0559c7c73efed54209a926e321afc914d046c5fdbf3665f00dc78180e5ed  sherpa-onnx-omnilingual-asr-1600-languages-300M-ctc-int8-2025-11-12.tar.bz2
82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427  sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2
60703707bc05ccd48d60e1eb723f38b07d6e474795a0b6a588d7220400e0f7a4  kokoro-multi-lang-v1_0.tar.bz2
f4da7c7bd465f7b91e89191487fe90504396a51d6f0bcf94d0787633e2657293  sherpa-onnx-pocket-tts-int8-2026-01-26.tar.bz2
48dae470e2cf4a5d42d36dcf8a9364facef4bd277bf2a7a5e7518a9991d4ef99  ollama-linux-amd64.tar.zst
200af8fb0c11526e1f35fff6302edd18908e571da77d30a228eeed49a73b0ec1  ollama-windows-amd64.zip
156f23311c9c6fe4c103f9f8dcbb9333856993d670991ab77205cfe23eadd988  ollama-darwin.tgz
END
sha256sum -c SHA256SUMS --ignore-missing
```

Then, on the exhibit's PC, press **From file** beside each item under **Engines, Downloads**, or:

```bash
openavatar models add hear-nemotron --file sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-160ms-int8-2026-06-11.tar.bz2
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
sudo apt install --no-download ./debs/*.deb ./OpenAvatar-Studio-1.2.0-amd64.deb
```

The Runner needs only the last two of these packages and `./OpenAvatar-Runner-1.2.0-amd64.deb`. The Animator needs no models and only `libvulkan1`.
