"""The front desk: opening hours, tickets, shows and places. The curator fills them in; the avatar always knows all of them.

They are not searched like documents, because "are you open tomorrow?" has to be right every time. What depends on the
clock (open now, next show) is worked out here instead of being left to the answering model.
"""

from __future__ import annotations

import re
import time

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_NAMES = dict(zip(DAYS, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"), strict=True))
DEFAULT: dict = {"on": False, "hours": {}, "last_entry": "", "closed": "", "tickets": [], "shows": [], "places": [], "contact": "", "notice": ""}
_TIME = re.compile(r"^\s*(\d{1,2})[:.](\d{2})\s*$")


def _minutes(t: str) -> int | None:
    m = _TIME.match(str(t or ""))
    return int(m[1]) * 60 + int(m[2]) if m and int(m[1]) < 24 and int(m[2]) < 60 else None


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def clock(m: int) -> str:
    """The way people say it: 5:30 pm."""
    h, r = divmod(m, 60)
    return f"{(h - 1) % 12 + 1}{f':{r:02d}' if r else ''} {'am' if h < 12 else 'pm'}"


def times(text: str) -> list[int]:
    """'11:00, 13:30 and 16:00' as minutes since midnight."""
    return sorted({m for x in re.findall(r"\d{1,2}[:.]\d{2}", text or "") if (m := _minutes(x)) is not None})


def check(d: dict | None) -> dict:
    d = {**DEFAULT, **(d or {})}

    def t(v, n: int) -> str:
        return str(v or "").replace("\x00", "").strip()[:n]

    hours = {}
    for day in DAYS:
        v = (d["hours"] or {}).get(day)
        if v == []:
            hours[day] = []
        elif isinstance(v, list | tuple) and len(v) == 2 and (a := _minutes(v[0])) is not None and (b := _minutes(v[1])) is not None and a < b:
            hours[day] = [_hhmm(a), _hhmm(b)]
    last = _minutes(d["last_entry"])
    pairs = lambda rows, n: [[t(x[0], 80), t(x[1], n)] for x in rows or [] if isinstance(x, list | tuple) and len(x) == 2 and t(x[0], 80)][:40]  # noqa: E731
    shows = [{"name": t(s.get("name"), 120), "times": ", ".join(_hhmm(m) for m in times(str(s.get("times") or "")))[:200], "where": t(s.get("where"), 120), "price": t(s.get("price"), 60),
              "about": t(s.get("about"), 240), "days": [x for x in DAYS if x in (s.get("days") or [])]} for s in d["shows"] or [] if isinstance(s, dict) and t(s.get("name"), 120)][:20]
    return {"on": bool(d["on"]), "hours": hours, "last_entry": _hhmm(last) if last is not None else "", "closed": t(d["closed"], 300), "tickets": pairs(d["tickets"], 80), "shows": shows,
            "places": pairs(d["places"], 200), "contact": t(d["contact"], 300), "notice": t(d["notice"], 500)}


def _hours(hours: dict) -> str:
    """Monday closed; Tuesday to Sunday 10 am to 5:30 pm."""
    said = {d: "closed" if hours[d] == [] else f"{clock(_minutes(hours[d][0]))} to {clock(_minutes(hours[d][1]))}" for d in DAYS if d in hours}  # type: ignore[arg-type]
    runs: list[tuple[str, str, str]] = []
    for d in DAYS:
        if d not in said:
            continue
        if runs and runs[-1][2] == said[d] and DAYS.index(d) == DAYS.index(runs[-1][1]) + 1:
            runs[-1] = (runs[-1][0], d, said[d])
        else:
            runs.append((d, d, said[d]))
    return "; ".join((_NAMES[a] if a == b else f"{_NAMES[a]} {'and' if DAYS.index(b) == DAYS.index(a) + 1 else 'to'} {_NAMES[b]}") + f" {v}" for a, b, v in runs)


def facts(d: dict) -> str:
    """Everything the desk knows, for the model's fixed instructions."""
    out, empty = [], []

    def add(label: str, text: str, missing: str = "") -> None:
        if text:
            out.append(f"- {label}: {text}.")
        elif missing:
            empty.append(missing)

    add("Opening hours", _hours(d["hours"]), "opening hours")
    if d["last_entry"]:
        add("Last entry", clock(_minutes(d["last_entry"])))  # type: ignore[arg-type]
    add("Also closed on", d["closed"])
    add("Tickets", "; ".join(f"{a} {b}" if b else a for a, b in d["tickets"]), "ticket prices")
    for s in d["shows"]:
        when = ", ".join(clock(m) for m in times(s["times"])) or "times not filled in"
        days = " on " + ", ".join(_NAMES[x] for x in s["days"]) if s["days"] else ""
        add(f"Show “{s['name']}”", f"{when}{days}" + (f", in {s['where']}" if s["where"] else "") + (f", {s['price']}" if s["price"] else "") + (f". {s['about'].rstrip('.')}" if s["about"] else ""))
    if not d["shows"]:
        empty.append("show times")
    add("Where to find things", "; ".join(f"{a}: {b}" for a, b in d["places"] if b), "directions inside the building")
    add("Contact", d["contact"])
    text = "Front desk facts, kept up to date by the staff. They come before anything in the notes:\n" + "\n".join(out) if out else "The front desk facts have not been filled in yet."
    if empty:
        text += f"\n- Not known: {', '.join(empty)}. If you are asked about these, say kindly that the ticket counter will tell them. Do not guess."
    return text


def now(d: dict, at: float | None = None) -> str:
    """What is true at this moment."""
    t = time.localtime(at if at is not None else time.time())
    m, today = t.tm_hour * 60 + t.tm_min, DAYS[t.tm_wday]
    said = []
    h = d["hours"].get(today)
    if h is not None:
        later = next((x for i in range(1, 8) if d["hours"].get(x := DAYS[(t.tm_wday + i) % 7])), None)
        again = f"; the next open day is {_NAMES[later]}, from {clock(_minutes(d['hours'][later][0]))}" if later else ""  # type: ignore[arg-type]
        if not h:
            said.append(f"The place is closed today{again}.")
        elif m < (a := _minutes(h[0]) or 0):
            said.append(f"The place opens today at {clock(a)}.")
        elif m < (b := _minutes(h[1]) or 0):
            last = _minutes(d["last_entry"])
            said.append(f"The place is open now, until {clock(b)}." + (f" Last entry today was at {clock(last)}." if last is not None and m > last else ""))
        else:
            said.append(f"The place has closed for today{again}.")
    for s in d["shows"]:
        if s["days"] and today not in s["days"] or h == []:
            continue
        left = [x for x in times(s["times"]) if x > m]
        if left:
            said.append(f"Next “{s['name']}”: {clock(left[0])}, in {left[0] - m} minutes.")
        elif s["times"]:
            said.append(f"“{s['name']}” has no more shows today.")
    if d["notice"]:
        said.append(f"Notice for today: {d['notice'].rstrip('.')}.")
    return " ".join(said)
