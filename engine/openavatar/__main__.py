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


APP = os.environ.get("OPENAVATAR_APP", "studio")  # the commands of the Runner and the Animator set this to "runner" and "animator"
PORT = {"studio": 8765, "runner": 8775}


def _paths(a: argparse.Namespace) -> paths.Paths:
    if APP == "runner":
        from .runner.library import RunnerPaths

        return RunnerPaths(a.projects, a.models)
    return paths.Paths(a.projects, a.models)


def _port(a: argparse.Namespace) -> int:
    from . import server

    if server.port_free(a.host, a.port):
        return a.port
    return 0 if a.port_fixed else next((x for x in range(a.port + 2, a.port + 60, 2) if server.port_free(a.host, x)), 0)


def cmd_serve(a: argparse.Namespace) -> int:
    from . import server

    p = _paths(a)
    server.set_up_logging(p.logs, a.verbose)
    port = _port(a)
    if not port:
        print(f"Port {a.port} is in use by another program. Choose another one with --port.", file=sys.stderr)
        return 1
    code = asyncio.run(server.serve(p, a.host, port, a.open))
    if code == server.RESTART and not os.environ.get("OPENAVATAR_SUPERVISED"):
        _again([x for x in sys.argv[1:] if x != "--open"])
    return code


def _again(args: list[str]) -> None:
    os.execv(sys.executable, [sys.executable, "-m", "openavatar", *args])  # noqa: S606


def _take(p: paths.Paths, file: str) -> int:
    """Open a project file or a models file on this kiosk, while the Runner itself is closed."""
    from .project import BadProject
    from .runner.core import RunnerCore
    from .runtime import carry
    from .runtime.installer import InstallError

    f = Path(file).expanduser()
    core = RunnerCore(p)  # type: ignore[arg-type]
    try:
        if f.suffix.lower() == carry.SUFFIX:
            with f.open("rb") as x:
                print(f"{START}installed: {', '.join(carry.unpack(x, p, core.installer.folder, partial(_progress, 'models')))}")
        else:
            d = core.library.add(f, partial(_progress, f.name))
            print(f"{START}opened “{d['name']}”, version {d['version']}: {', '.join(a['name'] for a in d['avatars'])}")
        return 0
    except (BadProject, InstallError) as e:
        print(f"{START}{e}", file=sys.stderr)
    except OSError as e:
        print(f"{START}{f}: {e.strerror}", file=sys.stderr)
    finally:
        core.db.close()
    return 1


def cmd_run(a: argparse.Namespace) -> int:
    """Play a project, as the Runner does."""
    from . import server
    from .runner import browser
    from .runner.library import RunnerPaths

    p = RunnerPaths(a.projects, a.models)
    if a.file:
        if code := _take(p, a.file):
            return code
        p = RunnerPaths(a.projects, a.models)  # the project that is played decides about the folders
    server.set_up_logging(p.logs, a.verbose)
    port = _port(a)
    if not port:
        print(f"Port {a.port} is in use by another program. Choose another one with --port.", file=sys.stderr)
        return 1

    def ready(control) -> None:
        core = control.core
        control.desk.gate.at_home = True
        control.desk.autostart = browser.start_with_pc
        screens = [s for s in core.site["screens"] if not s["display"].startswith("link:")] or [{"display": s["id"], "monitor": None, "area": None} for s in core.stages()[:1]]
        for i, x in enumerate(screens):
            if s := core.stage(x["display"]):
                core.spawn(browser.show(f"http://127.0.0.1:{port}/stage/{s['id']}#t={s['token']}", p.projects, x, i, core.site["kiosk"]), "browser")

    code = asyncio.run(server.serve(p, a.host, port, a.setup, ready if a.browser else None))
    if code == server.RESTART and not os.environ.get("OPENAVATAR_SUPERVISED"):
        _again([x for x in sys.argv[1:] if x not in ("--setup", a.file)])
    return code


def cmd_open(a: argparse.Namespace) -> int:
    from .server import port_free

    if not port_free("127.0.0.1", PORT["runner"]):
        print("The Runner is open. Close it first, or open the file in its set-up (F10).", file=sys.stderr)
        return 1
    return _take(_paths(a), a.file)


def cmd_project(a: argparse.Namespace) -> int:
    """Projects for the Runner without the Studio's window."""
    from . import project
    from .runtime import carry, catalog

    async def run(core) -> int:
        every = project.every(core)
        if a.action == "list":
            for p in every:
                o = project.overview(core, p)
                print(f"{p['id']}  {p['name'][:40]:40} version {p['version']}{' (changed since)' if o['changed'] else ''}, about {o['bytes'] / 1e6:,.0f} MB: {', '.join(s['name'] for s in o['stages']) or 'no display yet'}")
            if not every:
                print("Nothing has been set up for publishing yet. Open the Studio, Publish, or: openavatar project new \"NAME\"")
            return 0
        if a.action == "new":
            p = project.save(core, None, {"name": a.item or "My project", "displays": [s["id"] for s in core.stages()]})
            print(f"{p['id']}  {p['name']}, with all displays")
            return 0
        p = next((p for p in every if a.item in (p["id"], p["name"])), None)
        if not p:
            print(f"There is no project {a.item or ''}. See: openavatar project list".replace("  ", " "), file=sys.stderr)
            return 1
        await asyncio.wait_for(core.knowledge.settled(), 600)
        if a.action == "save":
            from .api.publish import file_name

            out = Path(a.file or file_name(p["name"], project.SUFFIX)).expanduser().resolve()
            await project.speak_answers(core, p, partial(_progress, "voices"))
            head = await asyncio.to_thread(project.write, core, p, out, partial(_progress, out.name))
            project.noted(core, head)
            print(f"{START}{out}  version {head['version']}, {out.stat().st_size / 1e6:,.0f} MB")
            return 0
        n = project.needs(core, project.content(core, p)["avatars"])
        ids = [i for i in n["items"] if catalog.BY_ID[i] not in catalog.CARRIED] + (["program-ollama", n["answer"], *(["meaning-bge-m3"] if n["documents"] else [])] if a.answers and n["answer"] else [])
        files = carry.files_of(core, ids)
        if lack := [i for i in ids if i not in files]:
            print(f"Not on this PC: {', '.join(lack)}. Get them first: openavatar models get {' '.join(lack)}", file=sys.stderr)
            return 1
        out = Path(a.file or f"Models for {p['name']}{carry.SUFFIX}").expanduser().resolve()
        with out.open("wb") as f:
            await asyncio.to_thread(carry.pack, files, f, partial(_progress, out.name))
        print(f"{START}{out}  {out.stat().st_size / 1e9:.1f} GB: {', '.join(files)}")
        return 0

    try:
        return asyncio.run(_with_core(a, run))
    except (project.BadProject, OSError) as e:
        print(f"{START}{e}", file=sys.stderr)
        return 1


async def _with_core(a: argparse.Namespace, fn):
    from .core import Core

    p = _paths(a)
    if p.APP == "runner":
        from .runner.core import RunnerCore

        core: Core = RunnerCore(p)  # type: ignore[arg-type]
    else:
        core = Core(p)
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
        rec = catalog.recommend(hw["gpu_gb"], hw["ram_gb"]) if APP == "studio" else core.wanted()["items"]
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
            for c in [*characters.shipped(core.paths), *characters.own(core)]:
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
        cur: paths.Paths | None = _paths(argparse.Namespace(projects=None, models=None))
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
        kept = json.loads((paths.config_dir(APP) / "storage.json").read_text())
        paths.atomic_write(paths.config_dir(APP) / "storage.json", json.dumps({**{k: kept.get(k) for k in ("projects", "models")}, **{k: str(v) for k, v in new.items()}, "used": {k: k not in new for k in ("projects", "models")}}))
        _paths(argparse.Namespace(projects=None, models=None))
        print("The new folders are ready.")
        return 0
    from .server import port_free

    if not port_free("127.0.0.1", PORT[APP]):
        print(f"Please close {paths.TITLES[APP]} first.", file=sys.stderr)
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

        print(f"{paths.TITLES[APP]} {__version__}  ({hw['os']}, Python {hw['python']})\n\nThis PC")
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
        if core.app == "studio":  # the Runner gets documents that were read already
            line(bool(shutil.which("tesseract")) or None, "Tesseract", "reads scanned PDFs" if shutil.which("tesseract") else "not installed; scanned PDFs cannot be read (sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-kan)")
        r = core.readiness()
        line(bool(core.ollama_url()) or core._existing_ollama["running"], "Ollama", core.ollama.detail or (core.ollama_url() or "not installed"))
        if APP == "runner":
            print("\nProject")
            h = core.head
            line(bool(h), f"“{h['name']}”, version {h['version']}" if h else "None is open yet", ", ".join(a["name"] for a in h["avatars"]) if h else "openavatar-runner open FILE.oav")
            for i in core.wanted()["missing"] if h else ():
                line(False, "Missing", f"{i}, get it with: openavatar-runner models get {i}")
        print("\nLanguages")
        spoken = {c for x in core.avatars() for c in x["languages"]} if APP == "runner" else set(r["languages"])  # a kiosk needs only those of its project
        for x in (x for c, x in r["languages"].items() if c in spoken):
            line(bool(x["hear"]) and bool(x["speak"]), x["name"], f"hears with {x['hear'] or 'nothing'}, speaks with {', '.join(x['speak']) or 'nothing'}, clones with {x['clone'] or 'nothing'}")
        line(r["answering"]["ready"], "Answers", r["answering"]["model"] or "no model")
        line(r["semantic"] or None, "Search by meaning", r["meaning"])
        if a.speed:
            print("\nSpeed (from the visitor's last word to the avatar's first sound)")
            for x in (await benchmark(core, [c for c in languages.LANGUAGES if c in spoken]))["languages"].values():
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
    if APP == "animator":
        from .animator.cli import main as animator

        return animator(sys.argv[1:] if argv is None else argv)
    studio = APP == "studio"
    ap = argparse.ArgumentParser(prog="openavatar" if studio else "openavatar-runner", description=f"{paths.TITLES[APP]}: {'talking avatars for museums and science centres' if studio else 'plays projects from OpenAvatar Studio on kiosks'}.",
                                 epilog=None if studio else "Without a command, the Runner itself opens. It also takes a project file, --setup and --browser.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="command")

    def add(name: str, fn, help_: str) -> argparse.ArgumentParser:
        s = sub.add_parser(name, help=help_, description=help_)
        s.add_argument("--projects", metavar="FOLDER", help="projects folder (for avatars, voices, documents)" if studio else "projects folder (for opened projects, settings, questions)")
        s.add_argument("--models", metavar="FOLDER", help="models folder (for downloads)")
        s.set_defaults(fn=fn)
        return s

    def doors(s: argparse.ArgumentParser, port: int) -> None:
        s.add_argument("--host", default="127.0.0.1")
        s.add_argument("--port", type=int, default=port)
        s.add_argument("--port-fixed", action="store_true", help="stop if the port is taken, instead of using the next one")
        s.add_argument("--verbose", action="store_true")

    s = add("serve", cmd_serve, "Start the engine and the web pages.")
    doors(s, PORT[APP])
    s.add_argument("--open", action="store_true", help="open the first page in the web browser")
    s = add("run", cmd_run, "Play a project file as the Runner does.")
    doors(s, PORT["runner"])
    s.add_argument("file", nargs="?", help="a project (.oav) or models (.oam) file; without one, the last project is played")
    s.add_argument("--browser", action="store_true", help="show the displays in a browser that is on this PC (Chrome, Chromium, Brave, Edge)")
    s.add_argument("--setup", action="store_true", help="open the set-up page in the web browser")
    if not studio:
        s = add("open", cmd_open, "Open a project (.oav) or models (.oam) file while the Runner is closed.")
        s.add_argument("file")
    s = add("models", cmd_models, "List, download, add or remove models.")
    s.add_argument("action", choices=("list", "get", "add", "remove"))
    s.add_argument("names", nargs="*", help="item names, or: recommended")
    s.add_argument("--file", help="with add: a file downloaded on another PC")
    s = add("storage", cmd_storage, "Show or change the projects and models folders. Files are moved along.")
    s.add_argument("--keep", action="store_true", help="leave the files where they are and start with empty folders")
    s = add("doctor", cmd_doctor, "Check this PC and the installation.")
    s.add_argument("--speed", action="store_true", help="also measure how long a visitor would wait")
    if studio:
        _studio_commands(add)
    argv = sys.argv[1:] if argv is None else argv
    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        a = ap.parse_args(["serve", *(["--open"] if not argv else argv)])
    try:
        return a.fn(a)
    except paths.StorageError as e:
        print(e, file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 130


def _studio_commands(add) -> None:
    s = add("project", cmd_project, "List projects for the Runner, make one, or save one with its models.")
    s.add_argument("action", choices=("list", "new", "save", "models"))
    s.add_argument("item", nargs="?", help="name or id of the project")
    s.add_argument("file", nargs="?", help="where to save")
    s.add_argument("--answers", action="store_true", help="with models: also Ollama and the answering model")
    s = add("character", cmd_character, "List, add or remove your own 3D characters.")
    s.add_argument("action", choices=("list", "add", "remove"))
    s.add_argument("item", nargs="?", help="with add: a .glb or .vrm file; with remove: the id from the list")
    s.add_argument("--name", help="how it is called in the Studio")
    s.add_argument("--gender", choices=("F", "M"), default="F", help="speaks as a woman or a man")
    s = add("example", cmd_example, "List the ready-made avatars, or add one.")
    s.add_argument("action", choices=("list", "add"))
    s.add_argument("item", nargs="?", help="with add: the id from the list")
    s = add("backup", cmd_backup, "Save all avatars, voices, documents and settings in one file.")
    s.add_argument("file", nargs="?")
    s = add("restore", cmd_restore, "Bring back a backup file.")
    s.add_argument("file")


if __name__ == "__main__":
    sys.exit(main())
