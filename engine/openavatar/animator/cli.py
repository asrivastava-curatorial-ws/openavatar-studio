"""openavatar-animator: the commands of the Animator."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import sys
from pathlib import Path

from .. import __version__, paths
from .core import AnimatorPaths

PORT = 8785


def cmd_serve(a: argparse.Namespace) -> int:
    from .. import server

    p = AnimatorPaths(a.projects)
    server.set_up_logging(p.logs, a.verbose)
    port = a.port if server.port_free(a.host, a.port) else 0 if a.port_fixed else next((x for x in range(a.port + 2, a.port + 60, 2) if server.port_free(a.host, x)), 0)
    if not port:
        print(f"Port {a.port} is in use by another program. Choose another one with --port.", file=sys.stderr)
        return 1
    code = asyncio.run(server.serve(p, a.host, port, a.open))
    if code == server.RESTART and not os.environ.get("OPENAVATAR_SUPERVISED"):
        server.start_again([x for x in sys.argv[1:] if x != "--open"])
    return code


def cmd_boards(a: argparse.Namespace) -> int:
    """What is plugged in, and which program runs on it."""
    from . import boards
    from .boards import BoardError, own

    found = boards.ports()
    for p in found:
        print(f"{p['port']:16} {p['name']}{'' if p['allowed'] else '  (this user may not use it' + (': sudo usermod -aG dialout $USER, then sign in again)' if sys.platform.startswith('linux') else ')')}")
        if p["allowed"] and p["kind"] in ("arduino", "mega", "pico", "esp32", ""):
            d = own.Own({"serial": "", "port": p["port"], "estop": "none", "relay": False, "hz": 50, "expanders": 0, "kind": "arduino", "name": ""}, [], [])
            try:
                d._meet(p["port"])
                print(f"{'':16} OpenAvatar program {d.info['program']} on {d.info['name']}, servo boards found: {', '.join(map(str, d.info['expanders'])) or 'none'}")
            except BoardError as e:
                print(f"{'':16} {e}")
            finally:
                d.close()
    if not found:
        print("No board is connected.")
    return 0


def cmd_install(a: argparse.Namespace) -> int:
    from . import boards, firmware
    from .boards import BoardError

    def tell(f: float, t: str) -> None:
        print(f"\r{f * 100:3.0f} %  {t[:60]:60}", end="", flush=True)

    try:
        if a.kind == "pico":
            drives = firmware.pico_drives()
            if not drives:
                raise BoardError("No Pico was found. Hold its BOOTSEL button while you plug it in.")
            firmware.install_pico(a.port or drives[0], tell)
        else:
            port = a.port or next((p["port"] for p in boards.ports() if p["kind"] == a.kind), "") or next((p["port"] for p in boards.ports()), "")
            if not port:
                raise BoardError("No board was found. Connect it with its USB cable.")
            firmware.install(port, a.kind, tell)
    except BoardError as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    print("\nThe board is ready.")
    return 0


def cmd_add(a: argparse.Namespace) -> int:
    """Figures and shows from files, for a PC without a screen."""
    from .figures import ENDING, BadFigure, Figures
    from .shows import BadShow, Shows
    from .site import FILE, Site

    p = AnimatorPaths(a.projects)
    for name in a.files:
        f = Path(name).expanduser()
        try:
            raw = f.read_bytes()
            if f.suffix.lower() == ENDING:
                d = Figures(p.figures).take(raw)
                Site(p.projects / FILE).change(figure=d["id"])
            else:
                d = Shows(p.shows).take(raw)
            print(f"added: {d['name']}")
        except (BadFigure, BadShow) as e:
            print(f"{f}: {e}", file=sys.stderr)
            return 1
        except OSError as e:
            print(f"{f}: {e.strerror}", file=sys.stderr)
            return 1
    return 0


def cmd_storage(a: argparse.Namespace) -> int:
    from ..server import port_free

    cur = AnimatorPaths()
    if not a.projects:
        print(f"{cur.projects}  ({paths.folder_size(cur.projects) / 1e6:.1f} MB used, {paths.free_gb(cur.projects):g} GB free)")
        return 0
    new = Path(a.projects).expanduser().resolve()
    c = paths.inspect(str(new), 0.05, None)
    if not c["ok"]:
        print(f"{new}: {c['message']}", file=sys.stderr)
        return 2
    if not port_free("127.0.0.1", PORT):
        print("Please close OpenAvatar Animator first.", file=sys.stderr)
        return 1
    if not a.keep:
        paths.move_folder(cur.projects, new, lambda f, t: None)
    cur.remember(projects=new, models=new)
    print(f"The folder is now {new}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="openavatar-animator", description="OpenAvatar Animator: a physical figure that does what an avatar of the Studio or the Runner does.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="command")

    def add(name: str, fn, help_: str) -> argparse.ArgumentParser:
        s = sub.add_parser(name, help=help_, description=help_)
        s.set_defaults(fn=fn)
        return s

    s = add("serve", cmd_serve, "Start the engine and its pages.")
    s.add_argument("--projects", metavar="FOLDER", help="folder for figures, shows and settings")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=PORT)
    s.add_argument("--port-fixed", action="store_true", help="stop if the port is taken, instead of using the next one")
    s.add_argument("--verbose", action="store_true")
    s.add_argument("--open", action="store_true", help="open the Animator in the web browser")
    add("boards", cmd_boards, "Show which boards are connected and what runs on them.")
    s = add("install", cmd_install, "Put the OpenAvatar program on a board.")
    s.add_argument("kind", choices=("arduino", "mega", "pico"))
    s.add_argument("--port", help="its USB port, for example /dev/ttyUSB0 or COM3; for a Pico, its drive")
    s = add("add", cmd_add, "Add figures (.oaf) or shows (.oas) from files.")
    s.add_argument("files", nargs="+")
    s.add_argument("--projects", metavar="FOLDER", help=argparse.SUPPRESS)
    s = add("storage", cmd_storage, "Show or change the folder for figures and shows.")
    s.add_argument("--projects", metavar="FOLDER", help="the new folder; the files are moved along")
    s.add_argument("--keep", action="store_true", help="leave the files where they are and start with an empty folder")
    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        a = ap.parse_args(["serve", "--open"])
    try:
        return a.fn(a)
    except paths.StorageError as e:
        print(e, file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        with contextlib.suppress(Exception):
            print()
        return 130
