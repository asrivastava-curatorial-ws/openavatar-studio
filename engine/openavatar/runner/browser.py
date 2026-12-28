"""Displays in a browser that is already on the PC, for places where the Runner's own window cannot be used.

Chrome, Chromium, Brave, Edge and Vivaldi share the same core as the Runner's window, so sound, echo removal and 3D work the same.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger("openavatar.browser")
NAMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "brave-browser", "brave", "microsoft-edge-stable", "microsoft-edge", "vivaldi-stable", "vivaldi")
FLAGS = ("--no-first-run", "--no-default-browser-check", "--disable-session-crashed-bubble", "--hide-crash-restore-bubble", "--disable-pinch", "--overscroll-history-navigation=0", "--autoplay-policy=no-user-gesture-required",
         "--disable-background-networking", "--disable-component-update", "--password-store=basic", "--disable-features=Translate,MediaRouter,GlobalMediaControls", "--ignore-gpu-blocklist")


def find() -> list[str]:
    """Every suitable browser on this PC, best first. Snap packages come last: they start more slowly."""
    found = [p for n in NAMES if (p := shutil.which(n))]
    if sys.platform == "win32":
        for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")):
            found += [str(f) for x in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe", "BraveSoftware/Brave-Browser/Application/brave.exe") if base and (f := Path(base) / x).is_file()]
    if sys.platform == "darwin":
        found += [str(f) for x in ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser", "Vivaldi") for base in (Path("/Applications"), Path.home() / "Applications") if (f := base / f"{x}.app" / "Contents" / "MacOS" / x).is_file()]
    return sorted(dict.fromkeys(found), key=lambda p: "/snap/" in os.path.realpath(p) or p.startswith("/snap/"))


def profile(exe: str, home: Path, number: int, origin: str) -> Path:
    """A browser profile of our own, in which this display may use the microphone without asking a visitor."""
    snap = re.match(r"/snap/bin/([\w\-]+)", exe)
    folder = (Path.home() / "snap" / snap[1] / "common" / "openavatar-runner" if snap else home / "browser") / str(number)  # a snap sees only its own folder
    prefs = folder / "Default" / "Preferences"
    if not prefs.exists():
        prefs.parent.mkdir(parents=True, exist_ok=True)
        allow = {f"{origin},*": {"last_modified": "13390000000000000", "setting": 1}}
        prefs.write_text(json.dumps({"profile": {"content_settings": {"exceptions": {"media_stream_mic": allow, "automatic_fullscreen": allow}}, "exit_type": "Normal"}, "browser": {"has_seen_welcome_page": True}, "translate": {"enabled": False}}))
    return folder


def command(exe: str, url: str, folder: Path, screen: dict, kiosk: bool) -> list[str]:
    m, a = screen.get("monitor") or {}, screen.get("area")
    x, y, w, h = a if isinstance(a, list) else (m.get("x", 0), m.get("y", 0), m.get("width") or 1280, m.get("height") or 800)
    return [exe, *FLAGS, f"--user-data-dir={folder}", f"--window-position={x},{y}", f"--window-size={w},{h}", *(["--kiosk"] if kiosk and not isinstance(a, list) else []), f"--app={url}"]


async def show(url: str, home: Path, screen: dict, number: int, kiosk: bool) -> None:
    """Keeps one display open for as long as the Runner runs."""
    exes, origin = find(), re.sub(r"(https?://[^/]+).*", r"\1", url)
    if not exes:
        log.error("no suitable browser was found; install Chrome or Chromium%s", ": sudo snap install chromium" if sys.platform.startswith("linux") else "")
        return
    falls = 0
    while True:
        exe = exes[min(falls // 2, len(exes) - 1)]  # one that keeps falling over is followed by the next
        began = time.monotonic()
        p = subprocess.Popen(command(exe, url, profile(exe, home, number, origin), screen, kiosk), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=os.name == "posix")  # noqa: ASYNC220  (returns at once)
        log.info("showing a display in %s", exe)
        try:
            while p.poll() is None:  # noqa: ASYNC110
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            p.terminate()
            raise
        falls = falls + 1 if time.monotonic() - began < 5 else 0
        log.warning("the browser window closed (code %s); opening it again", p.returncode)
        await asyncio.sleep(min(20, 1 + falls * 2))


def start_with_pc(on: bool) -> None:
    """The kiosk program has its own way to start with the PC; this is the same for the browser mode."""
    if sys.platform != "linux":
        return
    f = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / "openavatar-runner.desktop"
    if not on:
        f.unlink(missing_ok=True)
        return
    ours = shutil.which("openavatar-runner")
    command = f"{ours} --browser" if ours else f'env OPENAVATAR_APP=runner "{sys.executable}" -m openavatar run --browser'
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"[Desktop Entry]\nType=Application\nName=OpenAvatar Runner\nExec={command}\nX-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=5\n")
