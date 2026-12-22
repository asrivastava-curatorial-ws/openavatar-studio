"""openavatar: start the engine, manage models and folders, and find out what is wrong."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from functools import partial
from pathlib import Path

from . import __version__, languages, paths

START = "\r\x1b[K" if sys.stdout.isatty() else ""  # back to the beginning of an empty line


def _progress(name: str, fraction: float, text: str) -> None:
    """One line that is written over again; nothing at all when the output goes into a file."""
    if sys.stdout.isatty():
        print(f"\r{name}: {fraction * 100:5.1f} %  {text[:60]:60}", end="", flush=True)


def _paths(a: argparse.Namespace) -> paths.Paths:
    return paths.Paths(a.projects, a.models)


def cmd_serve(a: argparse.Namespace) -> int:
    from . import server

    p = _paths(a)
    server.set_up_logging(p.logs, a.verbose)
    port = a.port
    if not server.port_free(a.host, port):
        if a.port_fixed:
            print(f"Port {port} is in use by another program. Choose another one with --port.", file=sys.stderr)
            return 1
        port = next((x for x in range(port + 2, port + 60, 2) if server.port_free(a.host, x)), 0)
    code = asyncio.run(server.serve(p, a.host, port, a.open))
    if code == server.RESTART and not os.environ.get("OPENAVATAR_SUPERVISED"):
        args = [x for x in sys.argv[1:] if x != "--open"]
        os.execv(sys.executable, [sys.executable, "-m", "openavatar", *args])  # noqa: S606
    return code


async def _with_core(a: argparse.Namespace, fn):
    from .core import Core

    core = Core(_paths(a))
    core.warm = lambda: asyncio.sleep(0)  # type: ignore[method-assign]
    await core.start()
    try:
        return await fn(core)
    finally:
        await core.stop()


def cmd_models(a: argparse.Namespace) -> int:
    from .runtime import catalog, hardware

    async def run(core) -> int:
        hw = hardware.profile()
        rec = catalog.recommend(hw["gpu_gb"], hw["ram_gb"])
        if a.action == "list":
            for i in catalog.ITEMS:
                mark = "installed" if core.installer.installed(i.id) else "recommended" if i.id in rec else ""
                print(f"{i.id:20} {i.bytes / 1e9:6.2f} GB  {mark:12} {i.title}  [{i.license}]")
            print(f"\nModels folder: {core.paths.models} ({paths.free_gb(core.paths.models):g} GB free)")
            return 0
        wanted = rec if a.names == ["recommended"] else a.names
        if bad := [n for n in wanted if n not in catalog.BY_ID]:
            print(f"Unknown: {', '.join(bad)}. See: openavatar models list", file=sys.stderr)
            return 2
        for n in wanted:
            if a.action == "remove":
                await core.installer.remove(n)
                print(f"removed {n}")
                continue
            if a.action == "add" and a.file:
                await core.installer.add_from_file(n, Path(a.file))
                print(f"installed {n}")
                continue
            if core.installer.installed(n) or (n == "program-ollama" and core.ollama_binary()):
                print(f"{n}: already there")
                continue
            core.installer.start(n)
            while (j := core.installer.jobs[n])["state"] in ("waiting", "working"):
                _progress(n, j["fraction"], j["text"])
                await asyncio.sleep(0.5)
            print(f"{START}{n}: {j['state']} {j['error']}".rstrip())
            if j["state"] != "done":
                return 1
        return 0

    from .runtime.installer import InstallError

    try:
        return asyncio.run(_with_core(a, run))
    except InstallError as e:
        print(e, file=sys.stderr)
        return 1


def cmd_character(a: argparse.Namespace) -> int:
    """Own 3D models without the Studio, for files that can speak already. The running app shows them after a reload."""
    from . import characters

    async def run(core) -> int:
        if a.action == "list":
            for c in [*characters.shipped(), *characters.own(core)]:
                print(f"{c['id']:20} {c['name']:24} {c['kind']:5} {'used by ' + ', '.join(c['used']) if c.get('used') else ''}".rstrip())
            return 0
        if not a.item:
            print(f"Say which one: openavatar character {a.action} {'FILE' if a.action == 'add' else 'ID'}", file=sys.stderr)
            return 2
        if a.action == "remove":
            if used := characters.remove(core, a.item):
                print(f"Still used by {', '.join(used)}. Choose another character there first.", file=sys.stderr)
                return 1
            print("removed")
            return 0
        f = Path(a.item).expanduser()
        c = characters.add(core, f.read_bytes(), f.suffix.lower(), a.name or f.stem, a.gender)
        print(f"added {c['name']} as {c['id']}" + ("" if c["speaks"] else ". Its lips cannot move: it has no mouth shapes."))
        return 0

    try:
        return asyncio.run(_with_core(a, run))
    except (characters.BadModel, OSError) as e:
        print(e, file=sys.stderr)
    except KeyError:
        print(f"There is no own character {a.item}. See: openavatar character list", file=sys.stderr)
    return 1


def cmd_example(a: argparse.Namespace) -> int:
    """Ready-made avatars without the Studio."""
    from . import examples

    async def run(core) -> int:
        if a.action == "list":
            for x in examples.all_examples(core):
                print(f"{x['id']:16} {x['title']:42} {', '.join(x['languages'])}{'   added' if x['avatar'] else ''}")
            return 0
        if not a.item:
            print("Say which one: openavatar example add ID", file=sys.stderr)
            return 2
        done = examples.add(core, a.item)
        await asyncio.wait_for(core.knowledge.settled(), 120)
        print(f"added avatar {done['avatar']} and display {done['stage']}")
        return 0

    try:
        return asyncio.run(_with_core(a, run))
    except KeyError:
        print(f"There is no example {a.item}. See: openavatar example list", file=sys.stderr)
        return 1


def cmd_storage(a: argparse.Namespace) -> int:
    try:
        cur = _paths(argparse.Namespace(projects=None, models=None))
    except paths.StorageError as e:
        if not (a.projects or a.models):
            print(e, file=sys.stderr)
            return 1
        cur = None  # the old drive is gone; start again in the new place
    if not a.projects and not a.models:
        assert cur is not None
        for n in ("projects", "models"):
            f = getattr(cur, n)
            print(f"{n:9} {f}  ({paths.folder_size(f) / 1e9:.2f} GB used, {paths.free_gb(f):g} GB free)")
        return 0
    new = {n: Path(getattr(a, n)).expanduser().resolve() for n in ("projects", "models") if getattr(a, n)}
    for n, f in new.items():
        other = new.get("models" if n == "projects" else "projects") or (getattr(cur, "models" if n == "projects" else "projects") if cur else None)
        c = paths.inspect(str(f), 0.2, other)
        if not c["ok"]:
            print(f"{f}: {c['message']}", file=sys.stderr)
            return 2
    if cur is None:
        kept = json.loads((paths.config_dir() / "storage.json").read_text())
        paths.atomic_write(paths.config_dir() / "storage.json", json.dumps({**{k: kept.get(k) for k in ("projects", "models")}, **{k: str(v) for k, v in new.items()}, "used": {k: k not in new for k in ("projects", "models")}}))
        paths.Paths()
        print("The new folders are ready.")
        return 0
    from .server import port_free

    if not port_free("127.0.0.1", 8765):
        print("Please close OpenAvatar Studio first.", file=sys.stderr)
        return 1
    for n, f in new.items():
        if not a.keep:
            paths.move_folder(getattr(cur, n), f, partial(_progress, n))
            print(f"{START}{n}: moved to {f}")
        cur.remember(**{n: f})
        setattr(cur, n, f)
    print("Done.")
    return 0


def cmd_doctor(a: argparse.Namespace) -> int:
    """One page that says what works and what does not."""
    from .runtime import hardware
    from .runtime.benchmark import benchmark

    async def run(core) -> int:
        hw, ok = hardware.profile(), True

        def line(good: bool | None, what: str, detail: str = "") -> None:
            nonlocal ok
            ok = ok and good is not False
            print(f"  {'ok  ' if good else 'note' if good is None else 'FAIL'}  {what}{': ' + detail if detail else ''}")

        print(f"OpenAvatar Studio {__version__}  ({hw['os']}, Python {hw['python']})\n\nThis PC")
        line(True, "Processor", f"{hw['cpu']}, {hw['cores']} cores")
        line(hw["ram_gb"] >= 12 or None, "Memory", f"{hw['ram_gb']} GB")
        line(bool(hw["gpus"]) or None, "Graphics card", ", ".join(f"{g['name']} {g['vram_gb']} GB ({g['used_gb']} GB used)" for g in hw["gpus"]) or "none found; answers will be slow")
        print("\nFolders")
        for n in ("projects", "models"):
            f = getattr(core.paths, n)
            line(paths.free_gb(f) > 2, n.capitalize(), f"{f}, {paths.free_gb(f):g} GB free")
        print("\nPrograms")
        line(paths.Paths.ui() is not None, "User interface", str(paths.Paths.ui() or "not built"))
        z = paths.Paths.bundled_bin("zonos3-server")
        line(bool(z) or None, "Cloning voice server", str(z or "not bundled"))
        line(bool(shutil.which("tesseract")) or None, "Tesseract", "reads scanned PDFs" if shutil.which("tesseract") else "not installed; scanned PDFs cannot be read (sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-kan)")
        r = core.readiness()
        line(core.ollama.running or core._existing_ollama["running"], "Ollama", core.ollama.detail or (core.ollama_url() or "not installed"))
        print("\nLanguages")
        for x in r["languages"].values():
            line(bool(x["hear"]) and bool(x["speak"]), x["name"], f"hears with {x['hear'] or 'nothing'}, speaks with {', '.join(x['speak']) or 'nothing'}, clones with {x['clone'] or 'nothing'}")
        line(r["answering"]["ready"], "Answers", r["answering"]["model"] or "no model")
        line(r["semantic"] or None, "Search by meaning", r["meaning"])
        if a.speed:
            print("\nSpeed (from the visitor's last word to the avatar's first sound)")
            for x in (await benchmark(core, list(languages.LANGUAGES)))["languages"].values():
                if x.get("problem"):
                    line(False, x["name"], x["problem"])
                else:
                    line(x.get("delay_ms", 9999) < 2500 or None, x["name"], f"{x.get('delay_ms', '?')} ms = hearing {x['hear_ms']}, thinking {x['think_ms']}, voice {x['voice_ms']}; heard “{x['heard']}”")
        print("\n" + ("Everything needed is there." if ok else "Something needs attention; see FAIL above."))
        return 0 if ok else 1

    return asyncio.run(_with_core(a, run))


def cmd_backup(a: argparse.Namespace) -> int:
    """A complete copy of the projects folder's content in one zip file."""
    import zipfile

    from .db import Database

    p = _paths(a)
    db = Database(p.db)
    snap = db.backup("export")
    db.close()
    out = Path(a.file or f"OpenAvatar-backup-{time.strftime('%Y%m%d-%H%M')}.zip").expanduser()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(snap, "openavatar.db")
        for folder in (p.assets, p.voices, p.documents):
            for f in sorted(folder.rglob("*")):
                if f.is_file():
                    z.write(f, f"{folder.name}/{f.relative_to(folder)}")
    snap.unlink()
    print(out)
    return 0


def cmd_restore(a: argparse.Namespace) -> int:
    from fastapi import HTTPException

    from .api.admin import check_backup
    from .server import restore_if_asked

    p = _paths(a)
    try:
        check_backup(Path(a.file))
    except HTTPException as e:
        print(e.detail, file=sys.stderr)
        return 1
    shutil.copy2(a.file, p.backups / "restore-now.zip")
    restore_if_asked(p)
    print("Restored. The former state is kept in the backups folder.")
    return 0


def _sound_environment() -> None:
    """A certificate setting that points nowhere would stop every connection, even those inside this PC."""
    for k in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
        if (v := os.environ.get(k)) and not os.access(v, os.R_OK):
            del os.environ[k]


def main(argv: list[str] | None = None) -> int:
    _sound_environment()
    ap = argparse.ArgumentParser(prog="openavatar", description="OpenAvatar Studio: talking avatars for museums and science centres.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="command")

    def add(name: str, fn, help_: str) -> argparse.ArgumentParser:
        s = sub.add_parser(name, help=help_, description=help_)
        s.add_argument("--projects", metavar="FOLDER", help="projects folder (for avatars, voices, documents)")
        s.add_argument("--models", metavar="FOLDER", help="models folder (for downloads)")
        s.set_defaults(fn=fn)
        return s

    s = add("serve", cmd_serve, "Start the engine and the web pages.")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--port-fixed", action="store_true", help="stop if the port is taken, instead of using the next one")
    s.add_argument("--open", action="store_true", help="open the Studio in the web browser")
    s.add_argument("--verbose", action="store_true")
    s = add("models", cmd_models, "List, download, add or remove models.")
    s.add_argument("action", choices=("list", "get", "add", "remove"))
    s.add_argument("names", nargs="*", help="item names, or: recommended")
    s.add_argument("--file", help="with add: a file downloaded on another PC")
    s = add("character", cmd_character, "List, add or remove your own 3D characters.")
    s.add_argument("action", choices=("list", "add", "remove"))
    s.add_argument("item", nargs="?", help="with add: a .glb or .vrm file; with remove: the id from the list")
    s.add_argument("--name", help="how it is called in the Studio")
    s.add_argument("--gender", choices=("F", "M"), default="F", help="speaks as a woman or a man")
    s = add("example", cmd_example, "List the ready-made avatars, or add one.")
    s.add_argument("action", choices=("list", "add"))
    s.add_argument("item", nargs="?", help="with add: the id from the list")
    s = add("storage", cmd_storage, "Show or change the projects and models folders. Files are moved along.")
    s.add_argument("--keep", action="store_true", help="leave the files where they are and start with empty folders")
    s = add("doctor", cmd_doctor, "Check this PC and the installation.")
    s.add_argument("--speed", action="store_true", help="also measure how long a visitor would wait")
    s = add("backup", cmd_backup, "Save all avatars, voices, documents and settings in one file.")
    s.add_argument("file", nargs="?")
    s = add("restore", cmd_restore, "Bring back a backup file.")
    s.add_argument("file")
    argv = sys.argv[1:] if argv is None else argv
    a = ap.parse_args(argv if argv and argv[0] not in () else ["serve", "--open"])
    if not getattr(a, "fn", None):
        a = ap.parse_args(["serve", *argv])
    try:
        return a.fn(a)
    except paths.StorageError as e:
        print(e, file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
