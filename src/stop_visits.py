"""What was seen at the stops, beside what the stop screen said about them.

    python src/stop_visits.py        # reads data/reference/stop_visits.csv, writes outputs/stop_visits.json

The site check form of docs/stops.html makes one row per visit in the columns below; add such rows to stop_visits.csv. The file has no rows
until someone has stood at a stop. src/stop_page.py then shows the comparison on the card of the stop.

A visit is compared with the flags of the stop only. Two things are kept apart: was the drawing right (right, wrong or not told), and what was seen of the
problem itself, such as how many buses had to wait. A right drawing does not mean that there is a problem. The rules were fixed on 25 December 2026
and changed once on that day, before the first visit; docs/STOP_SCREEN.md gives them in words.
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
RIGHT, WRONG, OPEN = "right", "wrong", "not told"                      # the drawing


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
        for k in COUNTS:
            if r[k] is not None and r[k] != int(r[k]):
                raise ValueError(f"{where}: {k} must be a whole number, not {r[k]}")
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
    """What a yes or a no to a check means; nothing is told by "could not see"."""
    return {"yes": yes, "no": no}.get(answer, (OPEN, ""))


def close(paced, limit, R):
    """Is a paced length so near to the limit that pacing cannot decide?"""
    return abs(paced - limit) <= R["paced_margin"] * limit


def share_of(visit, what, words):
    """"3 of 24 buses had to wait to pull out." from the counts of the visit; empty when they were not made."""
    n, came = visit[what], visit["buses_came"]; return "" if n is None or not came else f"{n:.0f} of {came:.0f} buses {words}."


def compare(row, visit, R):
    """{problem: (was the drawing right: right, wrong or not told; why; what was seen of the problem)} for the flags of one stop. ``row``: the stop in
    stop_screen.csv."""
    here, out = seen(visit), {}; look = lambda kind: here.get(kind, ("", None)); told = lambda kind, yes, no: {"yes": yes, "no": no}.get(look(kind)[0], "")
    if row.no_help_out == ss.YES:
        out["no_help_out"] = *said(look("help")[0], (WRONG, "There is a bus priority box, a yellow box or a bus lane beside the way out."), (RIGHT, "No box and no bus lane was seen beside the way out.")), \
            share_of(visit, "waited_to_pull_out", "had to wait to pull out") or told("pull_out", "A bus had to wait for a gap.", "No bus had to wait for a gap.")
    if row.near_signals == ss.YES:
        answer, paced = look("distance"); need = row.design_distance_m; asked = f"LTA asks for {need:.0f} m"
        if look("junction")[0] == "no":
            found = WRONG, "The signals ahead do not control a junction."
        elif paced is not None and row.gap_to_signals_m >= 0:
            found = (OPEN, f"{ss.metres(paced)} m paced, {asked}: too near to it to tell.") if close(paced, need, R) else (RIGHT if paced < need else WRONG, f"{ss.metres(paced)} m paced, {asked}.")
        elif answer == "yes" and close(row.gap_to_signals_m, need, R):
            found = OPEN, f"The distance is about as in the drawing, but that is too near to the {need:.0f} m that LTA asks for."
        else:                                                          # no figure, or a stop line beside the way out: then the answer counts
            found = said(answer, (RIGHT, f"The distance is about as in the drawing, {asked}."), (OPEN, "The distance is not as in the drawing, but no figure was noted."))
        out["near_signals"] = *found, told("right_turns", "The buses that turn right reached their lane before the stop line.", "Buses that turn right did not reach their lane before the stop line.")
    if row.too_short == ss.YES:
        answer, paced = look("room"); want = f"LTA's size table asks for room for {row.asks_for_buses:.0f}"
        if paced is not None:
            places = ss.fits(paced, R); found = (OPEN, f"{ss.metres(paced)} m paced, too near to the length for {row.asks_for_buses:.0f} buses to tell; {want}.") if close(paced, R[f"fits_{row.asks_for_buses:.0f}_from"], R) else \
                (RIGHT if places < row.asks_for_buses else WRONG, f"{ss.metres(paced)} m paced, room for {ss.some(places, 'bus')}; {want}.")
        else:
            found = said(answer, (RIGHT, f"The straight part is about as long as in the drawing; {want}."), (OPEN, "The straight part is not as in the drawing, but no figure was noted."))
        out["too_short"] = *found, share_of(visit, "could_not_enter", "could not enter the stop") or told("buses_at_once", "A bus waited behind the bay.", "No bus waited behind the bay.")
    if row.slow_no_bus_lane == ss.YES:
        out["slow_no_bus_lane"] = *said(look("bus_lane")[0], (WRONG, "There is a bus lane."), (RIGHT, "No bus lane was seen.")), told("queue", "The queue reached the stop.", "The queue did not reach the stop.")
    return out


def result(visits, screen, R, current):
    """The content of outputs/stop_visits.json. ``current``: start of the SHA-256 of stop_screen.csv."""
    rows = screen.set_index("stop", drop=False); out = []
    for v in sorted(visits, key=lambda v: (v["stop"], v["visited_on"], v["start_time"])):
        c = compare(rows.loc[v["stop"]], v, R)
        out.append({**{k: v[k] for k in ("stop", "visited_on", "start_time", *COUNTS, "note")}, "older_screen": v["screen"] not in ("", current), "flags": {p: {"drawing": a, "why": why, "seen": what} for p, (a, why, what) in c.items()}})
    told = [f["drawing"] for v in out for f in v["flags"].values()]
    return {"made_by": "python src/stop_visits.py", "rules_fixed_on": "2026-12-25", "visits": len(out), "stops": len({v["stop"] for v in out}),
            "drawing_at_the_flags": {k: told.count(k) for k in (RIGHT, WRONG, OPEN)}, "by_visit": out}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--visits", default=VISITS); p.add_argument("--out", default=ss.OUT); a = p.parse_args(argv)
    table = Path(a.out) / "stop_screen.csv"; t = ss.read(table)
    r = result(read_visits(a.visits, set(t.stop)), t, ss.load_rules(), ss.sha(table)[:12])
    (Path(a.out) / "stop_visits.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{r['visits']} visits to {r['stops']} stops -> {Path(a.out) / 'stop_visits.json'}"); return r


if __name__ == "__main__":
    main()
