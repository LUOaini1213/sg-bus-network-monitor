"""What was seen at the stops, beside what the stop screen said about them.

    python src/stop_visits.py        # reads data/reference/stop_visits.csv, writes outputs/stop_visits.json

The site check form of docs/stops.html makes one row per visit in the columns below; add such rows to stop_visits.csv. The file has no rows
until someone has stood at a stop. src/stop_page.py then shows the comparison on the card of the stop.

A visit is compared with the flags of the stop only: a "yes" of the screen, and what the street says about it. The four rules were fixed on
25 December 2026, before the first visit; docs/STOP_SCREEN.md gives them in words.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

import pandas as pd

import stop_screen as ss

VISITS, CHECKS = ss.REF / "stop_visits.csv", ss.REF / "stop_visit_checks.csv"
MOST = 5                                                                # checks per stop
COUNTS = ("minutes_watched", "buses_came", "waited_to_pull_out", "could_not_enter")
COLUMNS = ["stop", "visited_on", "start_time", *COUNTS, *(f"{what}_{i}" for i in range(1, MOST + 1) for what in ("check", "answer", "measured")), "note", "screen"]
ANSWERS = ("", "yes", "no", "could not see")
AGREES, DIFFERS, OPEN = "agrees", "differs", "not told"


def load_checks(path=CHECKS):
    """{id: row}: how each check of the screen is asked on the form. ``phrase`` stands in the sentences of one kind of check only."""
    return {r["id"]: r for r in pd.read_csv(path, dtype=str, keep_default_na=False).to_dict("records")}


def check_id(text, checks):
    """The kind of check that a sentence of the column check_on_site belongs to."""
    found = [k for k, c in checks.items() if c["phrase"] in text]
    if len(found) != 1:
        raise ValueError(f"{len(found)} kinds of check fit this sentence: {text}")
    return found[0]


def split_checks(text):
    """"1. Look. 2. Pace." -> ["Look.", "Pace."]"""
    return [v for v in re.split(r"(?:^| )[1-9]\. (?=[A-Z])", text) if v]


# ------------------------------------------------------------------------------------------- the rows
def metres(value, what):
    if value == "":
        return None
    try:
        v = float(value)
    except ValueError:
        v = -1.0
    if not 0 <= v < 1e5:
        raise ValueError(f"{what} is not a number of 0 or more: {value}")
    return v


def read_visits(path=VISITS, stops=None, checks=None):
    """The rows as dicts, checked. A code that lost its leading zeros in a spreadsheet gets them back."""
    checks = checks or load_checks(); t = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if list(t.columns) != COLUMNS:
        raise ValueError(f"{Path(path).name} needs these columns: {', '.join(COLUMNS)}")
    out = []
    for line, r in enumerate(t.to_dict("records"), 2):
        r = {k: v.strip() for k, v in r.items()}; r["stop"] = r["stop"].zfill(5); where = f"line {line}, stop {r['stop']}"
        if stops is not None and r["stop"] not in stops:
            raise ValueError(f"{where}: no such stop in the screen")
        try:
            dt.date.fromisoformat(r["visited_on"])
        except ValueError:
            raise ValueError(f"{where}: visited_on must look like 2026-12-31, not {r['visited_on']}") from None
        for k in (*COUNTS, *(f"measured_{i}" for i in range(1, MOST + 1))):
            r[k] = metres(r[k], f"{where}: {k}")
        for k in ("waited_to_pull_out", "could_not_enter"):
            if r[k] is not None and r["buses_came"] is not None and r[k] > r["buses_came"]:
                raise ValueError(f"{where}: {k} is larger than buses_came")
        for i in range(1, MOST + 1):
            if r[f"answer_{i}"] not in ANSWERS:
                raise ValueError(f"{where}: answer_{i} must be one of {', '.join(ANSWERS[1:])} or empty")
            if r[f"check_{i}"] not in ("", *checks):
                raise ValueError(f"{where}: unknown check {r[f'check_{i}']}")
        out.append(r)
    return out


def seen(visit):
    """{kind of check: (answer, measured)}"""
    return {visit[f"check_{i}"]: (visit[f"answer_{i}"], visit[f"measured_{i}"]) for i in range(1, MOST + 1) if visit[f"check_{i}"]}


# ------------------------------------------------------------------------------------------- the comparison
def said(answer, yes, no):
    return {"yes": yes, "no": no}.get(answer, (OPEN, ""))


def compare(row, visit, R):
    """{problem: (agrees, differs or not told, sentence)} for the flags of one stop. ``row``: the stop in stop_screen.csv."""
    here, out = seen(visit), {}; look = lambda kind: here.get(kind, ("", None))
    if row.no_help_out == ss.YES:
        out["no_help_out"] = said(look("help")[0], (DIFFERS, "There is a give-way box, a yellow box or a bus lane beside the way out."), (AGREES, "No box and no bus lane was seen beside the way out."))
    if row.near_signals == ss.YES:
        answer, paced = look("distance"); need = row.design_distance_m; asked = f"LTA asks for {need:.0f} m"
        if look("junction")[0] == "no":
            out["near_signals"] = DIFFERS, "The signals ahead do not control a junction."
        elif paced is not None and row.gap_to_signals_m >= 0:
            out["near_signals"] = (AGREES if paced < need else DIFFERS), f"{ss.number(paced)} m paced, {asked}."
        else:                                                          # no figure, or a stop line beside the way out: then the answer counts
            out["near_signals"] = said(answer, (AGREES, f"The distance is about as in the drawing, {asked}."), (OPEN, "The distance is not as in the drawing, but no figure was noted."))
    if row.too_short == ss.YES:
        answer, paced = look("room"); want = f"LTA's size table asks for room for {row.asks_for_buses:.0f}"
        if paced is not None:
            places = ss.fits(paced, R); out["too_short"] = (AGREES if places < row.asks_for_buses else DIFFERS), f"{ss.number(paced)} m paced, room for {ss.some(places, 'bus')}; {want}."
        else:
            out["too_short"] = said(answer, (AGREES, f"The straight part is about as long as in the drawing; {want}."), (OPEN, "The straight part is not as in the drawing, but no figure was noted."))
    if row.slow_no_bus_lane == ss.YES:
        lane, queue = look("bus_lane")[0], look("queue")[0]
        if lane == "yes":
            out["slow_no_bus_lane"] = DIFFERS, "There is a bus lane."
        elif lane == "no":
            out["slow_no_bus_lane"] = said(queue, (AGREES, "No bus lane, and the queue reaches the stop."), (DIFFERS, "No bus lane, but the queue did not reach the stop."))
            if queue not in ("yes", "no"):
                out["slow_no_bus_lane"] = OPEN, "No bus lane was seen; nothing is known about the queue."
        else:
            out["slow_no_bus_lane"] = OPEN, ""
    return out


def result(visits, screen, R, current):
    """The content of outputs/stop_visits.json. ``current``: start of the SHA-256 of stop_screen.csv."""
    rows = screen.set_index("stop", drop=False); out = []
    for v in sorted(visits, key=lambda v: (v["stop"], v["visited_on"], v["start_time"])):
        c = compare(rows.loc[v["stop"]], v, R)
        out.append({**{k: v[k] for k in ("stop", "visited_on", "start_time", *COUNTS, "note")}, "older_screen": v["screen"] not in ("", current), "flags": {p: {"street": a, "why": why} for p, (a, why) in c.items()}})
    told = [f["street"] for v in out for f in v["flags"].values()]
    return {"made_by": "python src/stop_visits.py", "rules_fixed_on": "2026-12-25", "visits": len(out), "stops": len({v["stop"] for v in out}),
            "flags_looked_at": {k: told.count(k) for k in (AGREES, DIFFERS, OPEN)}, "by_visit": out}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--visits", default=VISITS); p.add_argument("--out", default=ss.OUT); a = p.parse_args(argv)
    table = Path(a.out) / "stop_screen.csv"; t = ss.read(table)
    r = result(read_visits(a.visits, set(t.stop)), t, ss.load_rules(), ss.sha(table)[:12])
    (Path(a.out) / "stop_visits.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{r['visits']} visits to {r['stops']} stops -> {Path(a.out) / 'stop_visits.json'}"); return r


if __name__ == "__main__":
    main()
