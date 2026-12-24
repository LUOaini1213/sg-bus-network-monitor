"""The scheduled bus counts against the buses seen at the 41 live stops, weekday morning peak (06:30-08:30).

    git worktree add ../dc 1aad772           # or origin/data-collect for every morning so far
    python src/schedule_check.py --data ../dc/data/raw/busarrival --from 2026-10-16 --to 2026-11-06

- Watched time: the unbroken runs of Bus Arrival answers at a stop inside the morning peak, without the last two
  minutes of a run (a bus without GPS may have come and still be listed).
- Scheduled: timetable.buses_between over exactly the watched minutes, for every service that goes on from the stop
  (data/reference/busarrival_services.csv). The two-hour average of the link table would not do: most mornings are
  watched only from some time between 07:10 and 08:00 on, and more buses run then than at 06:30.
- Seen: the arrivals that busarrival_analysis.track infers, when the middle of the arrival interval lies in the
  watched time.

Writes outputs/schedule_check.json: all services together, then apart those that run through the whole peak and those
that do not. If the rule for the second group is right, both are seen to the same degree. The same comparison for the
earlier rule, in which every service ran through the whole peak, stands beside it. Only the morning peak is checked: the
live sample ends at 10:00.
"""
import argparse
import bisect
import datetime as dt
import hashlib
import json
from collections import Counter
from pathlib import Path

import pandas as pd

import busarrival_analysis as live
from timetable import BANDS, buses_between, calls_at_stops

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OPENS, CLOSES = BANDS["AM_Peak_Freq"]
END_CUT = dt.timedelta(seconds=120)
TRIP = ["ServiceNo", "Direction"]


def read_services(path=live.SERVICES_CSV):
    return pd.read_csv(path, dtype={"BusStopCode": str, "ServiceNo": str, "WD_FirstBus": str, "WD_LastBus": str})


def calls_going_on(services, always=False):
    """One row per live stop and service that goes on from there, as timetable.buses_between needs it. These are the
    buses the link table counts on the links that leave the stop; a trip that ends at the stop uses none."""
    routes = services.loc[~services.trip_ends_here, [*TRIP, "StopSequence", "BusStopCode", "WD_FirstBus", "WD_LastBus"]]
    return calls_at_stops(routes, services.drop_duplicates(TRIP), always)


def minute(t):
    """Minutes after midnight, Singapore time."""
    t = t.astimezone(live.SGT)
    return t.hour * 60 + t.minute + t.second / 60


def watched(times):
    """[(from, to)] in minutes after midnight: the unbroken runs of one morning's answer times (sorted) that lie in the
    morning peak, each without its last END_CUT."""
    ends = live.run_ends(times)
    starts = [times[0], *(times[bisect.bisect_right(times, end)] for end in ends[:-1])]
    spans = [(max(minute(a), OPENS), min(minute(b - END_CUT), CLOSES)) for a, b in zip(starts, ends)]
    return [(lo, hi) for lo, hi in spans if hi > lo]


def watched_at_stops(lines):
    """{stop: watched time} from one morning's answers, for the stops that were watched in the peak."""
    times = {}
    for x in lines:
        if x.get("status") == "ok" and x.get("t") and not live.blank(x):
            times.setdefault(x["stop"], []).append(live._ts(x["t"]))
    spans = {stop: watched(sorted(t)) for stop, t in times.items()}
    return {stop: s for stop, s in spans.items() if s}


def scheduled(calls, spans):
    """Buses of every call in the watched time of its stop."""
    out = pd.Series(0.0, index=calls.index)
    for stop, c in calls.groupby("BusStopCode"):
        for lo, hi in spans.get(stop, []):
            out[c.index] += buses_between(c, lo, hi)
    return out


def seen(lines, spans):
    """{(stop, service): buses that reached the stop in its watched time}."""
    out = Counter()
    for (stop, service), answers in live.answers_by_group(lines).items():
        for bus in live.track(answers)[0]:
            if bus["how"] in ("zero", "gone"):
                middle = minute(bus["lo"] + (bus["hi"] - bus["lo"]) / 2)
                out[stop, service] += any(lo <= middle < hi for lo, hi in spans.get(stop, []))
    return out


def share(rows, buses="scheduled"):
    return {"buses_seen": int(rows.seen.sum()), "buses_scheduled": float(rows[buses].sum()),
            "seen_over_scheduled": float(rows.seen.sum() / rows[buses].sum())}


def compare(calls):
    """Buses seen over buses scheduled. calls: calls_going_on with the columns scheduled, earlier_rule and seen."""
    headway = calls.AM_Peak_Freq > 0
    whole = headway & (calls["first"] <= OPENS) & (calls["last"] >= CLOSES)
    part = headway & ~whole
    at_stop = calls.groupby("BusStopCode")[["seen", "scheduled"]].sum()
    ratio = (at_stop.seen / at_stop.scheduled).sort_values()
    return {**share(calls), "services_through_the_whole_peak": share(calls[whole]),
            "services_for_part_of_the_peak": share(calls[part]),
            "lowest_stop": {"stop": ratio.index[0], "seen_over_scheduled": float(ratio.iloc[0])},
            "highest_stop": {"stop": ratio.index[-1], "seen_over_scheduled": float(ratio.iloc[-1])},
            "earlier_rule": {**share(calls, "earlier_rule"),
                             "services_for_part_of_the_peak": share(calls[part], "earlier_rule")}}


def run(data, out=OUT, first=None, last=None, services=live.SERVICES_CSV):
    table = read_services(services)
    calls, always = calls_going_on(table), calls_going_on(table, always=True)
    calls["scheduled"], calls["earlier_rule"], calls["seen"] = 0.0, 0.0, 0
    row = calls.reset_index().groupby(["BusStopCode", "ServiceNo"])["index"].first()
    days, hours = [], 0.0
    for folder in sorted(p.name for p in Path(data).iterdir() if p.is_dir()):       # one morning at a time: memory
        if (first and folder < first) or (last and folder > last):
            continue
        lines = live.read_sweeps(data, days=[folder])
        spans = watched_at_stops(lines)
        if not spans:
            continue
        days.append(folder)
        hours += sum(hi - lo for s in spans.values() for lo, hi in s) / 60
        calls["scheduled"] += scheduled(calls, spans)
        calls["earlier_rule"] += scheduled(always, spans)
        for key, buses in seen(lines, spans).items():
            if key in row.index:
                calls.loc[row[key], "seen"] += buses
    result = {"period": "weekday morning peak, 06:30-08:30", "days": days, "mornings": len(days),
              "stops": int(calls.BusStopCode[calls.scheduled > 0].nunique()), "stop_hours": hours, **compare(calls),
              "services_sha256": hashlib.sha256(Path(services).read_bytes()).hexdigest()}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "schedule_check.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="the data/raw/busarrival folder of a data-collect checkout")
    ap.add_argument("--from", dest="first", help="first YYYY-MM-DD folder to use")
    ap.add_argument("--to", dest="last", help="last YYYY-MM-DD folder to use")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    print(json.dumps(run(a.data, a.out, a.first, a.last), indent=1))
