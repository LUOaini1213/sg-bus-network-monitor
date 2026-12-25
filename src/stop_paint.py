"""A second look at the paint: what the scale drawing of a stop shows beside the way out and beside the stop.

    python src/stop_paint.py          # outputs/stop_paint.csv from docs/plans/ and the two committed tables; under a minute, no raw files

stop_layout.py and stop_facts.py look for a bus lane or a box in one place: the lane next to the edge of the road as they read it. Where that edge
is read wrongly, or the paint carries another code, they answer "none" although the drawing on the card shows it. A reader sees that at once.
So this script looks at the drawing itself, with wider limits:

  beside the way out of a bay    a bus priority box, a yellow box or bus lane paint, from the start of the way out to 10 m after its end
  beside the stop                bus lane paint, from 15 m before the stop to 3 m after it

It counts when at least 3 m of it lie along the road there, on this side of the road and at most 11.1 m from the edge of the lanes. This side ends at the
first kerb or centre line, which is taken to run on across an opening in it, and where the lanes of the layout table end. The limits are in
data/reference/stop_screen_rules.csv (paint_..., box_just_past). They were fixed on 25 December 2026, before the stops found by them were counted.
The first run found 42 bays. Drawn and looked at, 20 of them had their box on the other side of the road, seen through an opening in the median, so
"this side" was then defined as above; no other limit was changed. stop_screen.py never says "yes" where this look finds what the tables did not: then
the answer is "cannot tell".
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

import stop_layout as sl

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"p": "a bus priority box", "q": "give-way lines", "n": "a yellow box", "b": "bus lane paint", "f": "bus lane paint"}      # kinds of line in docs/plans/, in the order in which they are named
LANE = ("b", "f")
STEP = 1.0                       # the drawing is read once per metre of road, as in stop_layout.py
INSIDE = 0.5                     # paint up to this far behind the kerb lies on it, metres
KERB_STEP = 1.5                  # from one metre to the next the kerb moves at most this far sideways, metres
OPENING = 40                     # a kerb or centre line that is there at most this many metres before and after a place runs on between the two: an opening for turning
NARROW = 2.5                     # a lane is at least this wide, metres: nearer lines are islands in the bay; a strip with less for each lane, by either count, was cut short
BAR = 12.0                       # on a road drawn as one line for both directions a solid white line this long is a centre line, metres
COLUMNS = {
    "stop": ("LTA bus stop code, 5 characters", "text"),
    "exit_paint": ("What the drawing shows beside the way out of the bay, from its start to 10 m after its end; empty: nothing, or no bay", "text"),
    "exit_paint_from_m": ("Where the first of it starts, from the end of the way out, positive after it", "m"),
    "lane_paint": ("Does the drawing show bus lane paint beside the stop: yes, no", "text"),
}


def crossings(lines, frame, lo, hi):
    """Where lines cross the whole metres lo to hi of the road. -> metre, metres to the left of the road line, sideways metres per metre"""
    lines = [v for v in lines if len(v) >= 4]
    if not lines:
        return np.empty(0, int), np.empty(0), np.empty(0)
    shape = shapely.segmentize([shapely.linestrings(np.cumsum(np.reshape(v, (-1, 2)), axis=0) / 10) for v in lines], STEP); xy, piece = shapely.get_coordinates(shape, return_index=True)
    s, d = frame.sd(xy); k, off, slope, _ = sl.cross_stations(piece, s, d, lo, hi)
    return k, off, slope


def frame_of(record):
    """Metres along the road and to its left, as in the stop tables: the road line of the drawing begins at ``from``."""
    f = sl.Frame(np.cumsum(np.reshape(record["way"], (-1, 2)), axis=0) / 10, (0.0, 0.0)); f.zero = -float(record["from"]); return f


def lanes_edge(record, frame, lo, hi):
    """Left edge of the lanes and the kerb behind it for each metre from lo to hi: at a bay the two long sides of its outline; elsewhere the kerb of
    the stop, followed from metre to metre. Where that kerb is not drawn (a side road) its last place holds."""
    a, b = min(lo, 0), max(hi, 0); low = np.full(b - a + 1, np.nan); high = low.copy(); outline = [record["bay"]] if "bay" in record else []
    for q, d in zip(*crossings(outline, frame, a, b)[:2]):
        low[q - a], high[q - a] = np.fmin(low[q - a], d), np.fmax(high[q - a], d)
    if np.isnan(low).all():
        low[-a] = high[-a] = record["side"][0] - 10.0                       # the kerb at the stop: LEFT = 10 m in stop_plan.py
    kerb = {}; [kerb.setdefault(int(q), []).append(d) for q, d in zip(*crossings(record["lines"].get("k", []), frame, a, b)[:2])]; there = np.flatnonzero(~np.isnan(low))
    for first, last, step in ((there[-1] + 1, len(low), 1), (there[0] - 1, -1, -1)):
        for i in range(first, last, step):
            now = low[i - step]; near = min(kerb.get(i + a, []), key=lambda d: abs(d - now), default=now); low[i] = high[i] = near if abs(near - now) <= KERB_STEP else now
    x = np.arange(len(low)); there = ~np.isnan(low); low, high = np.interp(x, x[there], low[there]), np.interp(x, x[there], high[there]); return low[lo - a:hi - a + 1], high[lo - a:hi - a + 1]


def lines_of(record, kinds):
    return [v for c in kinds for v in record["lines"].get(c, [])]


def this_side(record, frame, lo, hi, row):
    """How far this side of the road reaches for each metre from lo to hi, metres from the edge of the lanes: to the nearest kerb or centre line, across
    openings, and no further than the lanes that the layout table counted (strip_m)."""
    a, b = lo - OPENING, hi + OPENING; edge = lanes_edge(record, frame, a, b)[0]; far = np.full(b - a + 1, np.inf)
    walls = lines_of(record, "kc") + [v for v in lines_of(record, "m") if row.two_way == "yes" and np.hypot(*np.reshape(v, (-1, 2))[1:].T).sum() / 10 >= BAR]
    for q, d in zip(*crossings(walls, frame, a, b)[:2]):
        if edge[q - a] - d >= NARROW:
            far[q - a] = min(far[q - a], edge[q - a] - d)
    before = np.array([far[i:i + OPENING + 1].min() for i in range(hi - lo + 1)]); after = np.array([far[i + OPENING:i + 2 * OPENING + 1].min() for i in range(hi - lo + 1)])
    lanes = max([n for n in (row.lanes, row.osm_lanes) if n == n], default=1.0); whole = row.strip_m >= NARROW * lanes                # missing: False
    return np.minimum(np.maximum(before, after), row.strip_m if whole else np.inf)


def beside(record, frame, kinds, lo, hi, R, row):
    """Metres of road between lo and hi beside which paint of these kinds lies on this side of the road. -> the metres, sorted"""
    lo, hi = math.ceil(lo), math.floor(hi)
    if hi < lo:
        return np.empty(0, int)
    k, d, slope = crossings(lines_of(record, kinds), frame, lo, hi); keep = np.abs(slope) <= 0.3 if set(kinds) <= set(LANE) else np.full(len(k), True); k, d = k[keep], d[keep]
    if not len(k):
        return k
    edge, kerb = lanes_edge(record, frame, lo, hi); reach = np.minimum(this_side(record, frame, lo, hi, row), R["paint_across"])
    return np.unique(k[(d >= edge[k - lo] - reach[k - lo]) & (d <= kerb[k - lo] + INSIDE)])


def look(record, row, R):
    """The row of one stop. ``row``: stop_form, two_way, lanes, osm_lanes, strip_m, front_m and exit_taper_m of the stop tables."""
    frame = frame_of(record); out = {"stop": row.stop, "exit_paint": "", "exit_paint_from_m": np.nan, "lane_paint": "no"}; long = R["paint_long"]
    if row.stop_form == "bay":
        start = row.front_m - (row.exit_taper_m if row.exit_taper_m == row.exit_taper_m else R["exit_taper"]); found = {}
        for kind, name in NAMES.items():
            at = beside(record, frame, (kind,), start, row.front_m + R["box_just_past"] + long, R, row)
            if len(at) >= long and at[0] < row.front_m + R["box_just_past"]:
                found[name] = min(found.get(name, math.inf), float(at[0]))
        if found:
            out.update(exit_paint="; ".join(found), exit_paint_from_m=min(found.values()) - row.front_m)
    out["lane_paint"] = "yes" if len(beside(record, frame, LANE, -R["paint_before"], R["paint_after"], R, row)) >= long else "no"
    return out


def build(plans, layout, facts, R):
    """The table for every stop that has a drawing. ``layout``, ``facts``: outputs/stop_layout.csv and stop_facts.csv."""
    t = layout[["stop", "stop_form", "two_way", "lanes", "osm_lanes", "strip_m"]].merge(facts[["stop", "front_m", "exit_taper_m"]], on="stop", validate="1:1")
    return pd.DataFrame([look(plans[r.stop], r, R) for r in t.sort_values("stop").itertuples(index=False) if r.stop in plans], columns=list(COLUMNS))


def read_plans(folder=ROOT / "docs" / "plans"):
    return {stop: r for f in sorted(Path(folder).glob("[0-9][0-9][0-9].json")) for stop, r in json.loads(f.read_text(encoding="utf-8"))["stops"].items()}


def main(argv=None):
    import stop_screen as ss
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--tables", default=ss.OUT, help="folder of stop_layout.csv and stop_facts.csv"); p.add_argument("--plans", default=ROOT / "docs" / "plans")
    p.add_argument("--out", default=ss.OUT); a = p.parse_args(argv); t = build(read_plans(a.plans), *(ss.read(Path(a.tables) / f"stop_{n}.csv") for n in ("layout", "facts")), ss.load_rules()); t["exit_paint_from_m"] = t.exit_paint_from_m.round(0) + 0.0
    t.to_csv(Path(a.out) / "stop_paint.csv", index=False, lineterminator="\n"); print(f"{len(t):,} drawings -> {Path(a.out) / 'stop_paint.csv'}"); return t


if __name__ == "__main__":
    main()
