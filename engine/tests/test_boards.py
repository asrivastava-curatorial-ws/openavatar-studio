"""Every driver against an imitation of its device, down to the bytes on the cable."""

import json
import os
import select
import socket
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

from openavatar.animator import boards, figures, templates
from openavatar.animator.boards import BoardError, bus
from openavatar.animator.boards import own as own_board

pty, tty = pytest.importorskip("pty", reason="imitated serial ports need Linux or macOS"), pytest.importorskip("tty")


class Port:
    """The other end of a serial cable. `answer` gets every byte that arrives and returns what the device says."""

    def __init__(self, answer):
        self.fd, self.other = pty.openpty()
        tty.setraw(self.fd)
        tty.setraw(self.other)
        self.name, self.answer, self.on = os.ttyname(self.other), answer, True
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()

    def _run(self):
        while self.on:
            if select.select([self.fd], [], [], 0.05)[0]:
                try:
                    data = os.read(self.fd, 4096)
                except OSError:
                    return
                if back := self.answer(data):
                    os.write(self.fd, back)

    def close(self):
        self.on = False
        self.t.join(1)
        os.close(self.fd)
        os.close(self.other)


def board(kind, port="", **more):
    if kind == "feetech" and sys.platform == "darwin":
        more = {"baud": 115200, **more}  # an imitated cable on a Mac knows only the speeds of terminals; a real one runs at 1,000,000
    return figures.check({"boards": [{"id": "b", "kind": kind, "port": port, **more}]})["boards"][0]


def motors(kind, servo, *sockets):
    f = figures.check({"boards": [{"id": "b", "kind": kind}], "motors": [{"id": f"m{i}", "name": f"Motor {i}", "board": "b", "port": s, "servo": servo, "follows": [["jaw", 1]], "points": [[0, figures.span(kind)[0] + 40], [1, figures.span(kind)[1] - 40]]} for i, s in enumerate(sockets)]})
    return [{**m, "rest": m["points"][0][1]} for m in f["motors"]]


def lamp(port):
    return [{"id": "l", "name": "Lamp", "port": port}]


# ---------------------------------------------------------------- Maestro
class FakeMaestro:
    def __init__(self):
        self.buf, self.targets, self.mute = bytearray(), [0] * 24, False

    def __call__(self, data):
        self.buf += data
        out = b""
        while self.buf:
            c = self.buf[0]
            need = {0x84: 4, 0xA1: 1, 0x9F: 3 + 2 * self.buf[1] if len(self.buf) > 1 else 99}.get(c, 1)
            if len(self.buf) < need:
                break
            p = self.buf[:need]
            del self.buf[:need]
            assert all(b < 128 for b in p[1:])
            if c == 0x84:
                self.targets[p[1]] = p[2] | p[3] << 7
            elif c == 0x9F:
                for i in range(p[1]):
                    self.targets[p[2] + i] = p[3 + 2 * i] | p[4 + 2 * i] << 7
            elif c == 0xA1 and not self.mute:
                out += b"\0\0"
        return out


def test_maestro():
    dev = FakeMaestro()
    port = Port(dev)
    try:
        ms = motors("maestro", "mg996r", "0", "1", "5")
        d = boards.make(board("maestro", port.name), ms, lamp("8"))
        d.open()
        d.send({"m0": 1500}, {"l": 1})
        time.sleep(0.1)
        assert dev.targets[0] == 0 and dev.targets[8] == 8000, "a motor moves only after go; a lamp needs no go"
        d.go()
        d.send({"m0": 1500, "m1": 1000.25, "m2": 2000}, {"l": 0})
        time.sleep(0.1)
        assert dev.targets[:2] == [6000, 4001] and dev.targets[5] == 8000 and dev.targets[8] == 4000
        d.halt()
        time.sleep(0.1)
        assert dev.targets[:6] == [0] * 6
        d.close()
        dev.mute = True
        with pytest.raises(BoardError, match="USB Dual Port"):
            boards.make(board("maestro", port.name), ms, []).open()
    finally:
        port.close()


# ---------------------------------------------------------------- motors on a data line
class FakeFeetech:
    def __init__(self, ids, echo=False):
        self.mem = {i: bytearray(80) for i in ids}
        self.buf, self.echo = bytearray(), echo
        for i, m in self.mem.items():
            struct.pack_into("<H", m, 56, 1000 + 10 * i)
            m[62], m[63] = 74, 31

    def __call__(self, data):
        self.buf += data
        out = bytes(data) if self.echo else b""
        while len(self.buf) >= 4:
            assert self.buf[:2] == b"\xff\xff"
            n = self.buf[3]
            if len(self.buf) < 4 + n:
                break
            p = bytes(self.buf[: 4 + n])
            del self.buf[: 4 + n]
            assert ~sum(p[2:-1]) & 255 == p[-1]
            i, order, a = p[2], p[4], p[5:-1]
            if order == 0x83:
                size = a[1]
                for k in range(2, len(a), size + 1):
                    if a[k] in self.mem:
                        self.mem[a[k]][a[0] : a[0] + size] = a[k + 1 : k + 1 + size]
                        if a[0] == 41 and self.mem[a[k]][40]:
                            self.mem[a[k]][56:58] = a[k + 2 : k + 4]  # it gets there at once
            elif i in self.mem:
                back = b""
                if order == 2:
                    back = bytes(self.mem[i][a[0] : a[0] + a[1]])
                elif order == 3:
                    self.mem[i][a[0] : a[0] + len(a) - 1] = a[1:]
                    if a[0] == 5 and not self.mem[i][55]:  # its number, only while its memory is open
                        self.mem[a[1]] = self.mem.pop(i)
                body = bytes((i, len(back) + 2, 0)) + back
                out += b"\xff\xff" + body + bytes((~sum(body) & 255,))
        return out


@pytest.mark.parametrize("echo", [False, True])
def test_feetech(echo):
    dev = FakeFeetech([1, 2, 7], echo)
    port = Port(dev)
    try:
        d = boards.make(board("feetech", port.name), motors("feetech", "sts3215", "1", "7"), [])
        d.open()
        at = d.go()
        time.sleep(0.05)
        assert at["m0"] == pytest.approx(1010 / 4096 * 360) and dev.mem[1][40] == 1 and dev.mem[2][40] == 0
        assert struct.unpack_from("<H", dev.mem[7], 42)[0] == 1070, "before torque comes, the goal is where the motor already is"
        d.send({"m0": 180, "m1": 90}, {})
        time.sleep(0.05)
        assert struct.unpack_from("<H", dev.mem[1], 42)[0] == 2048 and struct.unpack_from("<H", dev.mem[7], 42)[0] == 1024
        for _ in range(4):
            r = d.read()
        assert r.motors["m0"]["pos"] == pytest.approx(180) and r.motors["m0"]["volts"] == 7.4 and r.motors["m0"]["temp"] == 31 and not r.trouble
        dev.mem[7][65] = 32
        for _ in range(2):
            r = d.read()
        assert "Motor 1" in r.trouble and "overload" in r.trouble
        d.halt()
        time.sleep(0.05)
        assert dev.mem[1][40] == dev.mem[7][40] == 0
        with pytest.raises(BoardError, match="Another program"):
            boards.make(board("feetech", port.name), motors("feetech", "sts3215", "1"), []).open()
        d.close()
        with pytest.raises(BoardError, match="Motor 1"):
            boards.make(board("feetech", port.name), motors("feetech", "sts3215", "1", "9"), []).open()
    finally:
        port.close()


@pytest.mark.parametrize("kind", ["feetech", "dynamixel"])
def test_a_new_motor_gets_its_number(kind, monkeypatch):
    monkeypatch.setattr(bus, "serial_open", lambda port, baud, wait: boards.serial_open(port, baud, 0.002))
    make = FakeFeetech if kind == "feetech" else FakeDynamixel
    for ids, new, says in (([1], 12, None), ([40], 3, None), ([5], 5, None), ([1, 30], 7, "More than one"), ([], 7, "No motor")):
        dev = make(ids)
        port = Port(dev)
        d = boards.make(board(kind, port.name), [], [])
        d._take = lambda n, wait, d=d: type(d)._take(d, n, min(wait, 0.004) if n < 30 else wait)
        try:
            if says:
                with pytest.raises(BoardError, match=says):
                    d.renumber(port.name, new)
                assert sorted(dev.mem) == ids
            else:
                assert d.renumber(port.name, new) == ids[0] and list(dev.mem) == [new]
                assert kind == "dynamixel" or ids == [new] or dev.mem[new][55] == 1
        finally:
            d.close()
            port.close()


class FakeDynamixel:
    def __init__(self, ids):
        self.mem = {i: bytearray(150) for i in ids}
        self.buf = bytearray()
        for i, m in self.mem.items():
            m[11] = 4
            struct.pack_into("<i", m, 132, 2000 + i)
            struct.pack_into("<HB", m, 144, 118, 36)

    def __call__(self, data):
        self.buf += data
        out = b""
        while len(self.buf) >= 7:
            assert self.buf[:4] == b"\xff\xff\xfd\x00"
            n = struct.unpack_from("<H", self.buf, 5)[0]
            if len(self.buf) < 7 + n:
                break
            p = bytes(self.buf[: 7 + n])
            del self.buf[: 7 + n]
            assert struct.unpack("<H", p[-2:])[0] == bus._crc(p[:-2])
            i, order, a = p[4], p[7], p[8:-2].replace(b"\xff\xff\xfd\xfd", b"\xff\xff\xfd")
            if order == 0x83:
                at, size = struct.unpack("<HH", a[:4])
                for k in range(4, len(a), size + 1):
                    if (m := self.mem.get(a[k])) is not None:
                        m[at : at + size] = a[k + 1 : k + 1 + size]
                        if at == 112 and m[64]:
                            m[132:136] = m[116:120]
            elif i in self.mem:
                m, back, error = self.mem[i], b"", 0
                if order == 1:
                    back = b"\x24\x04\x2d"
                elif order == 2:
                    at, size = struct.unpack("<HH", a)
                    back = bytes(m[at : at + size])
                elif order == 3:
                    at = struct.unpack("<H", a[:2])[0]
                    if at < 64 and m[64]:
                        error = 7  # the lasting memory is closed while torque is on
                    else:
                        m[at : at + len(a) - 2] = a[2:]
                        if at == 7:  # its number
                            self.mem[a[2]] = self.mem.pop(i)
                body = bytes((0x55, error)) + back
                q = b"\xff\xff\xfd\x00" + bytes((i,)) + struct.pack("<H", len(body) + 2) + body
                out += q + struct.pack("<H", bus._crc(q))
        return out


def test_dynamixel():
    # an example from the maker's description of protocol 2.0: ping of motor 1
    assert bus.Dynamixel.packet(1, 1).hex() == "fffffd000103000119" + "4e"
    dev = FakeDynamixel([1, 2])
    port = Port(dev)
    try:
        d = boards.make(board("dynamixel", port.name), motors("dynamixel", "xl430", "1", "2"), [])
        d.open()
        assert dev.mem[1][11] == 3, "position mode"
        at = d.go()
        time.sleep(0.05)
        assert at["m1"] == pytest.approx(2002 / 4096 * 360) and dev.mem[2][64] == 1 and dev.mem[2][98] == 25
        d.send({"m0": 90, "m1": 270}, {})
        time.sleep(0.05)
        assert struct.unpack_from("<i", dev.mem[1], 116)[0] == 1024 and struct.unpack_from("<i", dev.mem[2], 116)[0] == 3072
        r = [d.read() for _ in range(4)][-1]
        assert r.motors["m1"]["pos"] == pytest.approx(270) and r.motors["m1"]["volts"] == 11.8 and r.motors["m1"]["temp"] == 36
        d.off()
        time.sleep(0.05)
        assert dev.mem[1][64] == 0
    finally:
        port.close()


# ---------------------------------------------------------------- lighting cables and own controllers
def test_dmx_pro():
    got = []
    port = Port(lambda data: got.append(data) or b"")
    try:
        d = boards.make(board("dmxpro", port.name), motors("dmxpro", "other", "1", "10/11"), lamp("512"))
        d.open()
        d.go()
        d.send({"m0": 100, "m1": 50}, {"l": 0.5})
        time.sleep(0.1)
        x = b"".join(got)
        assert x[:5] == b"\x7e\x06\x01\x02\x00" and x[-1] == 0xE7 and len(x) == 518
        assert x[5] == 255 and x[14] == 0x80 and x[15] == 0x00 and x[5 + 511] == 128
    finally:
        port.close()


def test_artnet_and_osc():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(1)
    b = {"host": "127.0.0.1", "net_port": s.getsockname()[1]}
    d = boards.make(board("artnet", universe=258, **b), motors("artnet", "other", "3"), [])
    d.open()
    d.go()
    d.send({"m0": 20}, {})
    x = s.recv(2000)
    assert x[:8] == b"Art-Net\0" and x[8:12] == b"\x00\x50\x00\x0e" and x[14] == 2 and x[15] == 1 and x[16:18] == b"\x02\x00" and x[18 + 2] == 51
    with pytest.raises(BoardError, match="1 to 512"):
        boards.make(board("artnet", **b), motors("artnet", "other", "600"), []).open()
    o = boards.make(board("osc", **b), motors("osc", "other", "/figure/jaw"), [])
    o.open()
    o.go()
    assert b"/figure/on" in s.recv(2000)
    o.send({"m0": 25}, {})
    x = s.recv(2000)
    assert x.startswith(b"#bundle\0") and x.endswith(b"/figure/jaw\0,f\0\0" + struct.pack(">f", 0.25))
    s.close()


# ---------------------------------------------------------------- our own board program, running in an imitated Arduino Uno
SIM = Path(os.environ.get("OPENAVATAR_UNO") or "uno_sim")  # see docs/BUILDING.md
BOOT = Path(os.environ.get("OPENAVATAR_OPTIBOOT") or "optiboot_atmega328.hex")


class Uno:
    def __init__(self, link, chips=2, boot=None):
        import subprocess

        hexfile = Path(own_board.__file__).parent.parent / "firmware" / "uno-nano.hex"
        what = ["--boot", boot] if boot else [str(hexfile)]
        self.p = subprocess.Popen([str(SIM), *what, "--link", str(link), "--chips", str(chips)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        while not self.p.stdout.readline().startswith("/dev/"):
            pass
        self.link = str(link)

    def ask(self, text):
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()
        return self.p.stdout.readline().strip()

    def us(self, port):
        d = json.loads(self.ask("pulses"))
        return d["pins"][port] if port[0] == "D" else d["boards"][int(port[0]) - 1][int(port[2:])]

    def stop(self):
        self.p.kill()
        self.p.wait()


@pytest.fixture
def uno(tmp_path):
    if not SIM.is_file():
        pytest.skip("the imitated Arduino is not built (tools/board/uno_sim.c)")
    u = Uno(tmp_path / "ttyUNO")
    yield u
    u.stop()


def own(uno, name):
    f = templates.make(name)
    b = {**f["boards"][0], "port": uno.link}
    ms = [{**m, "rest": m["points"][len(m["points"]) // 2][1]} for m in f["motors"]]
    return boards.make(b, ms, f["lamps"]), ms


def keep(d, want, seconds, lamps=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        d.send(want, lamps or {})
        d.read()
        time.sleep(0.02)


def until(d, want, ok, lamps=None, seconds=6.0):
    """Goes on sending until `ok` holds: a busy test machine slows the imitated board down."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        keep(d, want, 0.2, lamps)
        if ok():
            return True
    return False


def test_own_board_moves_every_motor_and_keeps_its_ends(uno):
    uno.ask("pin 2 0")  # the emergency stop button is not pressed
    d, ms = own(uno, "jonaki-full")
    d.open()
    assert d.info["expanders"] == [1, 2] and d.info["kind"] == "arduino"
    assert all(uno.us(m["port"]) == 0 for m in ms), "no pulses before go"
    d.go()
    rest = {m["id"]: m["rest"] for m in ms}
    until(d, rest, lambda: all(uno.us(m["port"]) for m in ms), {"ear": 1})
    for m in ms:
        assert uno.us(m["port"]) == pytest.approx(m["rest"], abs=6), m["name"]
    by = {m["id"]: m for m in ms}
    far = {**rest, "jaw": 2600, "forwardL": 300}
    until(d, far, lambda: uno.us(by["forwardL"]["port"]) <= by["forwardL"]["ends"][0] + 6)
    keep(d, far, 0.5)
    assert uno.us(by["jaw"]["port"]) == pytest.approx(by["jaw"]["ends"][1], abs=6)
    assert uno.us(by["forwardL"]["port"]) == pytest.approx(by["forwardL"]["ends"][0], abs=6)


def test_ends_can_be_changed_while_the_motors_move(uno):
    d, ms = own(uno, "sir-table")
    d.open()
    d.go()
    rest = {m["id"]: m["rest"] for m in ms}
    jaw = ms[0]
    far = {**rest, "jaw": 2500}
    assert until(d, far, lambda: uno.us("D3") > jaw["ends"][1] - 5)
    keep(d, far, 0.3)
    assert uno.us("D3") <= jaw["ends"][1] + 8
    seen = []
    d.change([{**jaw, "ends": [500, 2400]}, *ms[1:]])
    for _ in range(40):
        d.send(far, {})
        seen.append((uno.us("D3"), uno.us("D4")))
        time.sleep(0.01)
    assert all(a > 0 and b > 0 for a, b in seen), "no motor is let go meanwhile"
    assert until(d, far, lambda: uno.us("D3") > 2390) and uno.us("D3") <= 2403
    with pytest.raises(BoardError, match="did not accept"):
        d.change([{**jaw, "ends": [100, 2400]}, *ms[1:]])
    keep(d, far, 0.2)
    assert uno.us("D3") > 2390, "nonsense changes nothing"


def test_own_board_goes_to_rest_when_the_pc_falls_silent(uno):
    d, ms = own(uno, "sir-table")
    d.open()
    d.go()
    keep(d, {m["id"]: m["ends"][1] for m in ms}, 1.5)
    assert uno.us("D4") == pytest.approx(ms[1]["ends"][1], abs=3)
    time.sleep(1.1)
    middle = uno.us("D4")
    assert ms[1]["rest"] - 3 <= middle < ms[1]["ends"][1] - 20, "it glides back, it does not jump"
    time.sleep(5)
    assert all(uno.us(m["port"]) == 0 for m in ms), "and then lets go"
    d._hear(0.3)
    assert d.last.state == "off" and d.info["tripped"]


def test_emergency_stop_button(uno):
    uno.ask("pin 2 0")
    d, ms = own(uno, "sir-full")
    d.open()
    d.go()
    rest = {m["id"]: m["rest"] for m in ms}
    assert until(d, rest, lambda: all(uno.us(m["port"]) for m in ms))
    uno.ask("pin 2 1")  # the button opens its contact; a broken wire does the same
    time.sleep(0.02)
    assert all(uno.us(m["port"]) == 0 for m in ms)
    r = d.read()
    assert r.pressed and r.state == "halted"
    with pytest.raises(BoardError, match="pressed"):
        d.go()
    uno.ask("pin 2 0")
    time.sleep(0.05)
    keep(d, rest, 0.3)
    assert uno.us("1.0") == 0, "releasing the button alone moves nothing"
    d.go()
    assert until(d, rest, lambda: uno.us("1.0") > 0)


def test_servo_board_that_loses_its_supply_comes_back(uno):
    uno.ask("pin 2 0")
    d, ms = own(uno, "sir-full")
    d.open()
    d.go()
    rest = {m["id"]: m["rest"] for m in ms}
    assert until(d, rest, lambda: all(uno.us(m["port"]) for m in ms))
    uno.ask("sag 0")
    assert uno.us("1.0") == 0
    assert until(d, rest, lambda: uno.us("1.0") > 0)
    uno.ask("gone 1")
    assert until(d, rest, lambda: "does not answer" in d.last.trouble)
    uno.ask("back 1")
    assert until(d, rest, lambda: not d.last.trouble and uno.us("2.0") > 0)


def test_installing_the_program(tmp_path):
    from openavatar.animator import firmware

    if not SIM.is_file() or not BOOT.is_file():
        pytest.skip("needs the imitated Arduino and its start program")
    u = Uno(tmp_path / "ttyNEW", boot=str(BOOT))
    try:
        steps = []
        assert firmware.install(u.link, "arduino", lambda f, t: steps.append(f), reset=lambda: u.ask("reset")) == "arduino"
        assert steps == sorted(steps) and steps[-1] == 1.0
        d, _ = own(u, "sir-table")
        d.open()
        assert d.info["program"] == "1.0"
    finally:
        u.stop()
