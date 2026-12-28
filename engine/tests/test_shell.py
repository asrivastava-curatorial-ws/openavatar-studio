"""The engine as a child of the desktop program: it closes when it is asked to, and does not stay behind alone."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psutil
import pytest

from openavatar.runtime.processes import free_port
from openavatar.server import port_free

TOKEN = "testtoken-testtoken-testtoken-1234"


def begin(tmp_path, parent: int, app: str = "animator"):
    port = free_port()
    env = {**os.environ, "OPENAVATAR_APP": app, "OPENAVATAR_SUPERVISED": "1", "OPENAVATAR_TOKEN": TOKEN, "OPENAVATAR_CONFIG": str(tmp_path / "config"), "OPENAVATAR_PROJECTS": str(tmp_path / "p"),
           "OPENAVATAR_PARENT": str(parent), "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")])}
    out = (tmp_path / "engine.txt").open("w")
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "openavatar", "serve", "--port", str(port), "--port-fixed"], env=env, stdout=out, stderr=out, stdin=subprocess.DEVNULL)
    end = time.monotonic() + 60
    while "READY" not in (tmp_path / "engine.txt").read_text():
        assert p.poll() is None and time.monotonic() < end, (tmp_path / "engine.txt").read_text()
        time.sleep(0.1)
    return p, f"http://127.0.0.1:{port}"


def test_it_closes_when_asked(tmp_path):
    p, url = begin(tmp_path, os.getpid())
    try:
        assert httpx.post(url + "/api/quit", trust_env=False).status_code == 401  # only the owner of this PC
        assert httpx.post(url + "/api/quit", headers={"Authorization": f"Bearer {TOKEN}"}, trust_env=False).json() == {"ok": True}
        assert p.wait(20) == 0
    finally:
        p.kill()


def test_it_does_not_stay_behind_alone(tmp_path):
    shell = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    p, _ = begin(tmp_path, shell.pid)
    try:
        time.sleep(3)
        assert p.poll() is None
        shell.kill()  # the desktop program has crashed
        assert p.wait(20) == 0
    finally:
        shell.kill()
        p.kill()


@pytest.mark.skipif(sys.platform not in ("win32", "linux"), reason="there, a helper that was left behind is used again at the next start")
def test_helper_programs_end_with_the_engine(tmp_path):
    """Even if the engine crashes. Otherwise a large model would stay in the graphics card."""
    code = f"""
import asyncio, sys
from pathlib import Path
from openavatar.runtime.processes import Program
serve = "import http.server as h, sys; h.HTTPServer(('127.0.0.1', int(sys.argv[1])), h.SimpleHTTPRequestHandler).serve_forever()"
async def go():
    p = Program("helper", lambda port: ([sys.executable, "-c", serve, str(port)], {{}}), "/", Path({str(tmp_path)!r}))
    await p.start()
    print(p._p.pid, flush=True)
    await asyncio.sleep(60)
asyncio.run(go())
"""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")])}
    engine = subprocess.Popen([sys.executable, "-X", "utf8", "-c", code], env=env, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)
    helper = psutil.Process(int(engine.stdout.readline()))
    assert helper.is_running()
    engine.kill()
    psutil.wait_procs([helper], timeout=15)
    assert not helper.is_running() or helper.status() == psutil.STATUS_ZOMBIE


@pytest.mark.parametrize("where", ["127.0.0.1", "0.0.0.0"])
def test_a_port_is_taken_while_somebody_listens_and_free_after_a_restart(where):
    with socket.socket() as other:
        if sys.platform != "win32":
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as every server does there, ours too
        other.bind((where, 0))
        other.listen()
        port = other.getsockname()[1]
        page = socket.create_connection(("127.0.0.1", port))
        ours, _ = other.accept()
        assert not port_free("127.0.0.1", port) and not port_free("0.0.0.0", port)
        ours.close()  # the engine closes first, while the page is still there
    assert port_free("127.0.0.1", port)
    page.close()
