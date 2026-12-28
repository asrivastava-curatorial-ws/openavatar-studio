"""What can be downloaded, from where, how big it is and under which licence. Nothing is fetched without a click."""

from __future__ import annotations

import sys
from dataclasses import asdict, dataclass, field

_SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download"


@dataclass(frozen=True)
class Part:
    url: str
    size: int  # bytes
    sha256: str = ""  # empty: taken from the server's own checksum header at download time
    to: str = ""  # file name for single files; archives are unpacked


@dataclass(frozen=True)
class Item:
    id: str
    kind: str  # hear | speak | clone | answer | meaning | program
    title: str
    about: str
    languages: tuple[str, ...]
    license: str
    source: str
    parts: tuple[Part, ...] = ()
    ollama: str = ""  # model name, when it comes through Ollama
    size: int = 0  # for Ollama models: approximate download
    gpu_gb: float = 0.0
    ram_gb: float = 0.0
    note: str = ""
    extras: dict = field(default_factory=dict, hash=False)

    @property
    def bytes(self) -> int:
        return self.size or sum(p.size for p in self.parts)

    def public(self) -> dict:
        d = asdict(self)
        d.pop("parts")
        d.pop("extras")
        return {**d, "bytes": self.bytes, "urls": [p.url for p in self.parts]}


# Ollama for each system, and one checksum over its unpacked files, see carry.tree. Both change with every version.
_OLLAMA = "https://github.com/ollama/ollama/releases/download/v0.40.25"
OLLAMA = {
    "linux": (Part(f"{_OLLAMA}/ollama-linux-amd64.tar.zst", 1756992961, "48dae470e2cf4a5d42d36dcf8a9364facef4bd277bf2a7a5e7518a9991d4ef99"), "4e953043509cb40c471c7b20ae01b3cac23456116a21934683293e6d11af690e"),
    "win32": (Part(f"{_OLLAMA}/ollama-windows-amd64.zip", 1808745969, "200af8fb0c11526e1f35fff6302edd18908e571da77d30a228eeed49a73b0ec1"), "8154287cb8e22f6dc6431b84bb76e9b38e06ca6b7a07bae06f4aa677f814cacd"),
    "darwin": (Part(f"{_OLLAMA}/ollama-darwin.tgz", 195338844, "156f23311c9c6fe4c103f9f8dcbb9333856993d670991ab77205cfe23eadd988"), "41a98387728e0fb14e7a5c3bbd2952790eec903ef42cd3aaf018321977247873"),
}
_HERE = OLLAMA.get(sys.platform, OLLAMA["linux"])


_ZONOS = "https://huggingface.co/Zyphra/ZONOS3-Mini/resolve/main/gguf"

ITEMS: tuple[Item, ...] = (
    Item("hear-nemotron", "hear", "Live listening: English and Hindi", "Writes down speech while the visitor is still talking, which makes answers start sooner.", ("en", "hi"),
         "OpenMDW-1.1", "https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b",
         (Part(f"{_SHERPA}/asr-models/sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-160ms-int8-2026-06-11.tar.bz2", 475273363, "a81909a1780d84cff16d73c15e13e67d9d81d8839faf14870d507d8499f7a61a"),),
         ram_gb=1.0),
    Item("hear-omnilingual", "hear", "Listening: Kannada and Assamese", "Meta's recogniser for 1600 languages, kept to the script of the visitor's language. Also a spare for Hindi and English.", ("kn", "as", "hi", "en"),
         "Apache-2.0", "https://github.com/facebookresearch/omnilingual-asr",
         (Part(f"{_SHERPA}/asr-models/sherpa-onnx-omnilingual-asr-1600-languages-300M-ctc-int8-2025-11-12.tar.bz2", 292571207, "cdcd0559c7c73efed54209a926e321afc914d046c5fdbf3665f00dc78180e5ed"),),
         ram_gb=0.7),
    Item("speak-supertonic", "speak", "Fast voices: English and Hindi", "Ten voices that start speaking almost at once, even without a graphics card.", ("en", "hi"),
         "OpenRAIL-M (weights), MIT (code)", "https://huggingface.co/Supertone/supertonic-3",
         (Part(f"{_SHERPA}/tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2", 128774318, "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"),),
         ram_gb=0.4, note="OpenRAIL-M allows public and commercial use, and forbids harmful uses such as impersonation."),
    Item("speak-kokoro", "speak", "Expressive voices: English and Hindi", "Eight warmer voices. Best on a fast processor; answers start a little later.", ("en", "hi"),
         "Apache-2.0", "https://huggingface.co/hexgrad/Kokoro-82M",
         (Part(f"{_SHERPA}/tts-models/kokoro-multi-lang-v1_0.tar.bz2", 349886476, "60703707bc05ccd48d60e1eb723f38b07d6e474795a0b6a588d7220400e0f7a4"),),
         ram_gb=0.6),
    Item("clone-pocket", "clone", "Voice cloning: English", "Copies a voice from a short recording. Works without a graphics card.", ("en",),
         "CC-BY-4.0", "https://huggingface.co/kyutai/pocket-tts",
         (Part(f"{_SHERPA}/tts-models/sherpa-onnx-pocket-tts-int8-2026-01-26.tar.bz2", 98337865, "f4da7c7bd465f7b91e89191487fe90504396a51d6f0bcf94d0787633e2657293"),),
         ram_gb=0.4, note="Kyutai's terms: only with the speaker's clear permission, and never to deceive."),
    Item("clone-zonos", "clone", "Voice cloning: English, Hindi and Kannada", "ZONOS3-Mini copies a voice from a few seconds of speech and speaks all three languages with it.", ("en", "hi", "kn"),
         "MIT", "https://huggingface.co/Zyphra/ZONOS3-Mini",
         (Part(f"{_ZONOS}/backbone-ptq.gguf", 0, to="backbone-ptq.gguf"), Part(f"{_ZONOS}/zac-keep2.gguf", 0, to="zac-keep2.gguf"), Part(f"{_ZONOS}/spk-encoder.gguf", 0, to="spk-encoder.gguf")),
         size=1_600_000_000, gpu_gb=1.5, ram_gb=2.0),
    Item("answer-gemma4-12b", "answer", "Gemma 4 12B", "Best answers that fit a 16 GB graphics card, with good Hindi and Kannada; Assamese is less tested.", ("en", "hi", "kn", "as"), "Apache-2.0", "https://ollama.com/library/gemma4",
         ollama="gemma4:12b", size=8_000_000_000, gpu_gb=9.0, ram_gb=10.0),
    Item("answer-gemma4-e4b", "answer", "Gemma 4 E4B", "Lighter and quicker, for 8 GB graphics cards. Answers are a little simpler.", ("en", "hi", "kn", "as"), "Apache-2.0", "https://ollama.com/library/gemma4",
         ollama="gemma4:e4b", size=6_600_000_000, gpu_gb=7.0, ram_gb=8.0),
    Item("answer-qwen35-4b", "answer", "Qwen 3.5 4B", "Small and fast, for PCs with little graphics memory. Weaker in Kannada.", ("en", "hi"), "Apache-2.0", "https://ollama.com/library/qwen3.5",
         ollama="qwen3.5:4b", size=3_400_000_000, gpu_gb=4.5, ram_gb=6.0),
    Item("meaning-bge-m3", "meaning", "Search by meaning (BGE-M3)", "Lets a Hindi, Kannada or Assamese question find the right page of an English PDF.", ("en", "hi", "kn", "as"), "MIT", "https://ollama.com/library/bge-m3",
         ollama="bge-m3", size=1_200_000_000, gpu_gb=1.2, ram_gb=1.5),
    Item("program-ollama", "program", "Ollama", "The program that runs answering models on this PC. Skipped if you already have it.", (), "MIT", "https://github.com/ollama/ollama",
         (_HERE[0],), ram_gb=0.2, extras={"tree": _HERE[1]}),
)
# These come with the Studio's installer. To a kiosk they travel inside the project file.
CARRIED: tuple[Item, ...] = (
    Item("voice-kn-indictts", "speak", "Kannada voices: Kaveri and Basava", "Comes with a project that speaks Kannada.", ("kn",), "MIT", "https://github.com/AI4Bharat/Indic-TTS", size=124_100_000, ram_gb=0.4),
    Item("voice-as-indictts", "speak", "Assamese voices: Junaki and Manas", "Comes with a project that speaks Assamese.", ("as",), "MIT", "https://github.com/AI4Bharat/Indic-TTS", size=124_100_000, ram_gb=0.4),
)
BY_ID = {i.id: i for i in (*ITEMS, *CARRIED)}


def recommend(gpu_gb: float, ram_gb: float, cloning: bool = True) -> list[str]:
    """The set to install in one click, matched to the PC. `cloning`: the server for ZONOS3 is part of this app."""
    base = ["hear-nemotron", "hear-omnilingual", "speak-supertonic", "clone-pocket"]
    if ram_gb >= 12 and cloning:
        base.append("clone-zonos")
    if gpu_gb >= 14:
        answer = "answer-gemma4-12b"
    elif gpu_gb >= 7.5:
        answer = "answer-gemma4-e4b"
    else:
        answer = "answer-qwen35-4b"
    return [*base, "program-ollama", answer, "meaning-bge-m3"]
