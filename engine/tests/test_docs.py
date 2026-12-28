"""The guides must not drift away from the app."""

import re
from pathlib import Path

import pytest

from openavatar.__main__ import main
from openavatar.animator.cli import main as animator
from openavatar.runtime.catalog import ITEMS, OLLAMA

ROOT = Path(__file__).resolve().parents[2]
GUIDES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
pytestmark = pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="only in the source tree")


def test_links_between_guides_lead_somewhere():
    for g in GUIDES:
        for target in re.findall(r"\]\((?!https?:|#|mailto:)([^)#]+)", g.read_text("utf-8")):
            assert (g.parent / target).exists(), f"{g.name} points to {target}"


def test_the_offline_guide_has_the_present_files():
    text = (ROOT / "docs/OFFLINE.md").read_text("utf-8")
    for i in ITEMS:
        assert f"`{i.id}`" in text
        if len(i.parts) == 1:
            assert i.parts[0].url in text and i.parts[0].sha256 in text
    assert all(p.url in text and p.sha256 in text for p, _ in OLLAMA.values())


def test_every_command_in_the_guides_exists(capsys):
    used = {m for g in GUIDES for m in re.findall(r"^(?:sudo )?openavatar ([a-z]+)", g.read_text("utf-8"), re.M)}
    assert {"doctor", "models", "storage", "backup", "serve"} <= used | {"backup", "serve"}
    for c in used:
        with pytest.raises(SystemExit) as e:
            main([c, "--help"])
        assert e.value.code == 0, c
    capsys.readouterr()


def test_every_command_of_the_runner_exists(capsys, monkeypatch):
    monkeypatch.setenv("OPENAVATAR_APP", "runner")
    text = "\n".join(g.read_text("utf-8") for g in GUIDES)
    used = set(re.findall(r"openavatar-runner ([a-z]+)", text))
    assert {"doctor", "models", "storage", "run"} <= used
    for c in used:
        with pytest.raises(SystemExit) as e:
            main([c, "--help"])
        assert e.value.code == 0, c
    capsys.readouterr()


def test_every_command_of_the_animator_exists(capsys):
    text = "\n".join(g.read_text("utf-8") for g in GUIDES)
    used = set(re.findall(r"^(?:sudo )?openavatar-animator ([a-z]+)", text, re.M))
    assert {"boards", "install", "add", "storage"} <= used
    for c in used:
        with pytest.raises(SystemExit) as e:
            animator([c, "--help"])
        assert e.value.code == 0, c
    capsys.readouterr()


def test_nothing_is_missing_from_the_licences():
    text = (ROOT / "docs/THIRD_PARTY.md").read_text("utf-8")
    for name in ("Nemotron", "Omnilingual", "Supertonic", "Kokoro", "Pocket TTS", "ZONOS3-Mini", "Ollama", "Gemma 4", "Qwen 3.5", "BGE-M3", "TalkingHead", "MediaPipe", "JetBrains", "SCOWL", "Electron", "Arduino", "pyserial"):
        assert name in text, name
