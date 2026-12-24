"""The clockwork: starting, following, resting, dozing, and every way of stopping."""

import time

import pytest

from openavatar.animator import templates
from openavatar.animator.boards import BoardError, Reading, simulated
from openavatar.animator.drive import Drive
from openavatar.animator.signals import INDEX, REST


def until(ok, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ok():
            return True
        time.sleep(0.01)
    return False


def figure(name="sir-table", **more):
    f = templates.make(name)
    for b in f["boards"]:
        b["kind"] = "simulated"
    return {**f, **more}


@pytest.fixture
def drive():
    d = Drive()
    d.begin()
    yield d
    d.end()


def pose(**more):
    v = list(REST)
    for k, x in more.items():
        v[INDEX[k]] = x
    return v


class Sender:
    """A display that sends movements."""

    def __init__(self, d, **more):
        import threading

        self.d, self.v, self.on = d, pose(**more), True
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        while self.on:
            self.d.live.put(time.monotonic() + 500, self.v, time.monotonic())
            time.sleep(0.02)

    def stop(self):
        self.on = False
        self.t.join()


def ready(d, f):
    d.load(f)
    assert until(lambda: all(x.connected for x in d.links.values()))


def test_follows_the_avatar_and_rests(drive):
    ready(drive, figure())
    s = Sender(drive, turn=30, speaking=1)
    time.sleep(0.1)
    assert drive.view()["motors"] == {} and drive.state == "off", "nothing moves before somebody presses Start"
    drive.start()
    assert until(lambda: drive.state == "on")
    want = drive.goal("turn", 30 * 0.95)
    assert until(lambda: abs(drive.positions.get("turn", 0) - want) < 5)
    assert drive.view()["shown"][INDEX["turn"]] == pytest.approx(28.5, abs=1)
    s.v = pose(turn=-20, speaking=1)
    assert until(lambda: abs(drive.positions.get("turn", 0) - drive.goal("turn", -19)) < 5)
    drive.stop()
    assert drive.state == "resting" and drive.positions, "it glides to rest"
    assert until(lambda: drive.state == "off") and drive.positions == {}
    assert drive.moved["turn"] > 40
    s.stop()


def test_a_lost_display_brings_the_figure_to_rest_and_not_to_a_halt(drive):
    ready(drive, figure())
    s = Sender(drive, turn=40, speaking=1)
    drive.start()
    assert until(lambda: abs(drive.positions.get("turn", 0) - drive.goal("turn", 38)) < 5)
    s.stop()
    assert until(lambda: abs(drive.positions["turn"] - drive.goal("turn", 0)) < 5), "back to the middle"
    assert drive.state == "on"


def test_emergency_stop_is_immediate_and_lasts(drive):
    ready(drive, figure())
    s = Sender(drive, turn=40, speaking=1)
    drive.start()
    assert until(lambda: drive.state == "on")
    link = next(iter(drive.links.values()))
    t = time.monotonic()
    drive.halt()
    assert until(lambda: link.driver.state == "halted", 0.5) and time.monotonic() - t < 0.15
    assert drive.positions == {} and all(v is None for v in link.out[0].values()) or link.out[0] == {}
    time.sleep(0.3)
    assert drive.state == "halted", "messages of the avatar do not start it again"
    with pytest.raises(BoardError):
        drive.hand({"turn": 1500})
    drive.release()
    assert drive.state == "off"
    drive.start()
    assert until(lambda: drive.state == "on")
    s.stop()


def test_button_on_the_board(drive, monkeypatch):
    pressed = {"on": False, "buttons": 0}
    monkeypatch.setattr(simulated.Simulated, "read", lambda self: Reading(state=self.state, pressed=pressed["on"], buttons=pressed["buttons"]))
    told = []
    drive._tell = lambda what, more: told.append((what, more)) if what == "button" else None
    ready(drive, figure())
    drive.start()
    assert until(lambda: drive.state == "on")
    pressed["buttons"] = 2
    assert until(lambda: ("button", ("a", 1)) in told)
    pressed["on"] = True
    assert until(lambda: drive.state == "halted", 0.5) and "button" in drive.why
    with pytest.raises(BoardError, match="pressed"):
        drive.release()
    pressed["on"] = False
    time.sleep(0.1)
    drive.release()


def test_dozes_when_nobody_is_there_and_wakes_up(drive):
    ready(drive, figure(rest_after=1))
    s = Sender(drive, turn=20)
    drive.start()
    assert until(lambda: drive.state == "dozing", 8)
    assert until(lambda: drive.positions == {}, 8), "the motors are let go"
    s.v = pose(turn=20, listening=1)
    assert until(lambda: drive.state == "on", 3)
    s.v = pose(awake=0, listening=1)
    assert until(lambda: drive.state == "dozing", 8), "outside the opening hours it rests at once"
    s.stop()


def test_setting_up_moves_one_motor_only_and_lets_go_by_itself(drive):
    ready(drive, figure())
    drive.hand({"turn": 1600})
    assert until(lambda: abs(drive.positions.get("turn", 0) - 1600) < 3) and list(drive.positions) == ["turn"]
    drive.hand({"turn": 1300})
    assert drive.positions["turn"] > 1500, "slowly"
    assert until(lambda: abs(drive.positions["turn"] - 1300) < 3)
    with pytest.raises(BoardError):
        drive.hand({"nobody": 1})
    assert until(lambda: drive.state == "off", 6), "the page has gone silent"


def test_changes_of_the_set_up(drive):
    ready(drive, figure())
    link = drive.links["a"]
    drive.start()
    assert until(lambda: drive.state == "on")
    f = figure()
    f["motors"][1]["points"] = [[-60, 1000], [0, 1500], [60, 1900]]
    drive.load(f)
    assert drive.links["a"] is link and drive.state == "on", "new points are taken at once"
    f["motors"][1]["port"] = "D12"
    drive.load(f)
    assert drive.links["a"] is not link and drive.state == "off" and "again" in drive.why
    assert until(lambda: drive.links["a"].connected)


def test_a_board_that_is_missing(drive):
    f = templates.make("sir-table")
    f["boards"][0]["port"] = "/dev/there-is-no-such-port"
    f["boards"][0]["kind"] = "maestro"
    drive.load(f)
    assert until(lambda: drive.links["a"].error)
    with pytest.raises(BoardError):
        drive.start()
