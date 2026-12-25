"""Check the drawings of stop_plan.py against LTA's layers: is a line lost, moved, mirrored or given the wrong kind?

    python src/stop_plan_check.py lines --geo data/raw/lta_geo                       # all stops -> outputs/stop_plan_check.json
    python src/stop_plan_check.py draw  --geo data/raw/lta_geo --folder <folder>     # 30 random stops side by side, for the eye

This script shares no code with stop_plan.py. It turns every record back to map positions by the formula in the data dictionary
and compares it with the raw files, which it reads by itself.

``lines`` goes through both layers once, a part at a time. For every stop and every raw line in the drawn strip:
  lost    metres of raw line with no drawn line of a fitting kind within NEAR metres. The outer EDGE metres of the strip are
          not looked at, because the strip itself is only known to about 0.1 m
  extra   metres drawn (all kinds together) with no raw line within NEAR metres
A mirrored or wrongly turned drawing would lose most of its lines. ``draw`` writes pairs.html, which shows docs/stop_plan.js next
to a plot of the raw files (matplotlib, own turning), one pair per stop. Look at every pair.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[1]
NEAR, EDGE = 0.25, 0.5           # metres: 0.1 simplified, 0.07 rounded (0.1 m steps both ways), 0.05 for the rounded position and heading, a little more
SEED, N = 20261228, 30
# Kinds that a line with this LTA code may have in a record; written from the data dictionary, not taken from stop_plan.py.
FITS = {**dict.fromkeys(["B", "B1", "B2", "C", "A5"], "w"), **dict.fromkeys(["A", "A2", "C1"], "e"), "E": "c", **dict.fromkeys(["F", "H", "R", "T"], "m"), "K": "z",
        "M": "mt", "J": "tmx", "A4": "x", "A8": "x", "D": "g", "S": "sv", "L": "bsvnf", "A1": "bf", "A3": "bf", **dict.fromkeys(["Q", "Q1", "Q2", "A6", "A7"], "f"), "Y": "p", "D1": "q", "N": "nv"}
YELLOW = "G"                     # drawn only where it outlines a stop or lies on its kerb; elsewhere it is a parking line
NOT_DRAWN = ("I", "O", "P", "U", "V", "W", "X", "Z")


def metres(numbers):
    """A line of a record in metres."""
    return np.cumsum(np.reshape(numbers, (-1, 2)), axis=0) / 10.0


def to_map(xy, record):
    """Drawing metres -> SVY21: x along the travel of the bus, y to its left, turned by ``deg`` (clockwise from north) at ``at``."""
    a = np.radians(record["deg"]); xy = np.asarray(xy, float).reshape(-1, 2); e, n = record["at"]
    return np.c_[e + xy[:, 0] * np.sin(a) - xy[:, 1] * np.cos(a), n + xy[:, 0] * np.cos(a) + xy[:, 1] * np.sin(a)]


def load(folder):
    out = {}
    for f in sorted(Path(folder).glob("[0-9][0-9][0-9].json")):
        out.update(json.loads(f.read_text(encoding="utf-8"))["stops"])
    return out


def strip(record):
    """The drawn strip on the map: one rectangle beside each piece of the road line. (The wedges on the outer side of a bend are not looked at.)"""
    way, (left, right) = metres(record["way"]), record["side"]; out = []
    for p, q in zip(way[:-1], way[1:]):
        n = np.array([p[1] - q[1], q[0] - p[0]]) / np.hypot(*(q - p)); out.append(shapely.Polygon(to_map([p + n * left, q + n * left, q + n * right, p + n * right], record)))
    return shapely.union_all(out)


def parts(path, column, part):
    """The raw lines of a layer in parts: (lines, code per line, level per line)."""
    import pyogrio
    for skip in range(0, pyogrio.read_info(path)["features"], part):
        t = pyogrio.read_dataframe(path, columns=[column, "LVL_NUM"] if column else [], skip_features=skip, max_features=part); t = t[t.geometry.notna()]
        yield np.asarray(t.geometry.values), (t[column].to_numpy(str) if column else np.full(len(t), "kerb"))


def in_strips(layers, strips, say=None):
    """The pieces of the raw lines inside the strips and up to EDGE metres outside, sorted by strip: number of the strip, code, line. Kept as plain coordinates to save memory."""
    wide = shapely.buffer(strips, EDGE); shapely.prepare(wide); tree = shapely.STRtree(wide); stop, codes, size, xy = [], [], [], []
    for n, (lines, code) in enumerate(layers):
        i, j = tree.query(lines, predicate="intersects"); piece, src = shapely.get_parts(shapely.intersection(lines[i], wide[j]), return_index=True); some = shapely.get_dimensions(piece) == 1
        stop.append(j[src[some]]); codes.append(np.asarray(code).astype("U4")[i[src[some]]]); size.append(shapely.get_num_coordinates(piece[some])); xy.append(shapely.get_coordinates(piece[some]))
        if say:
            say(f"part {n + 1}", flush=True)
    stop, codes, size, xy = map(np.concatenate, (stop, codes, size, xy)); order = np.argsort(stop, kind="stable"); start = np.r_[0, np.cumsum(size)]
    lines = lambda a, b: np.array([shapely.linestrings(xy[start[k]:start[k + 1]]) for k in order[a:b]], object)
    return stop[order], codes[order], lines


def one_stop(record, code, raw, inner):
    """-> ([metres of raw line, lost, drawn, extra], {code: [metres in the strip, metres that are not drawn on purpose]})"""
    once = np.unique(np.char.add(code.astype(str), shapely.to_wkt(shapely.normalize(raw), rounding_precision=3).astype(str)), return_index=True)[1] if len(raw) else []; code, raw = code[once], raw[once]      # a line stored twice counts once
    kind = {k: shapely.union_all(shapely.linestrings([p for v in lines for p in to_map(metres(v), record)], indices=np.repeat(np.arange(len(lines)), [len(v) // 2 for v in lines]))) for k, lines in record["lines"].items()}
    near = lambda kinds: shapely.buffer(shapely.union_all([kind[k] for k in kinds if k in kind]), NEAR, quad_segs=2); long = shapely.length(shapely.intersection(raw, inner)); total = lost = 0.0; per = {}
    for c in sorted(set(code)):
        here, m = raw[code == c], long[code == c]; per[c] = [float(m.sum()), 0.0]; fits = "k" if c == "kerb" else "svo" if c == YELLOW else FITS[c] + "o" if c in FITS else ""
        if not fits:
            per[c][1] = float(m.sum()); continue
        gone = shapely.length(shapely.intersection(shapely.difference(here, near(fits)), inner))
        if c == YELLOW:                                                           # mostly not drawn: a parking line
            parking = gone > 0.5 * m; per[c][1] = float(m[parking].sum()); gone, m = gone[~parking], m[~parking]
        total += m.sum(); lost += gone.sum()
    drawn = shapely.intersection(shapely.union_all(list(kind.values())), inner); extra = shapely.difference(drawn, shapely.buffer(shapely.multilinestrings(shapely.get_parts(raw)), NEAR, quad_segs=2)) if len(raw) else drawn
    return [total, lost, shapely.length(drawn), shapely.length(extra)], per


def compare(plans, layers, say=None):
    """``layers``: iterable of (lines, codes). -> per stop: metres of raw line in the strip, metres lost, metres drawn, metres extra; and per code:
    metres in the strips, metres not drawn on purpose."""
    strips = np.array([strip(r) for r in plans.values()]); inner = shapely.buffer(strips, -EDGE); stop, code, lines = in_strips(layers, strips, say); cut = np.searchsorted(stop, np.arange(len(plans) + 1)); rows, codes = [], {}
    for n, r in enumerate(plans.values()):
        row, per = one_stop(r, code[cut[n]:cut[n + 1]], lines(cut[n], cut[n + 1]), inner[n]); rows.append(row)
        for c, v in per.items():
            codes[c] = [x + y for x, y in zip(codes.get(c, [0.0, 0.0]), v)]
        if say and n % 1000 == 999:
            say(f"{n + 1:,} stops", flush=True)
    return pd.DataFrame(rows, index=list(plans), columns=["raw_m", "lost_m", "drawn_m", "extra_m"]), codes


def paint_beside(record):
    """Metres of road paint within 12 m to the right and to the left of the kerb side of the drawn bus. Traffic keeps left, so the road with its
    paint must be on the right; a mirrored drawing would show it on the left."""
    _, x, y, turn = record["bus"]; u = np.array([np.cos(np.radians(turn)), np.sin(np.radians(turn))]); n = np.array([-u[1], u[0]]); paint = [shapely.linestrings(metres(p)) for k, v in record["lines"].items() if k not in "kvo" for p in v]
    field = lambda a, b: shapely.Polygon([[x, y] + u * s + n * d for s, d in ((-25, a), (10, a), (10, b), (-25, b))]); return tuple(float(shapely.length(shapely.intersection(paint, field(*w))).sum()) if paint else 0.0 for w in ((-12, -0.5), (0.8, 12)))


def report(per, codes, plans, folder):
    """The figures that go to outputs/stop_plan_check.json."""
    size = [f.stat().st_size for f in sorted(Path(folder).glob("[0-9][0-9][0-9].json"))]; bad = per[(per.lost_m > 1) | (per.extra_m > 1)].sort_values("lost_m", ascending=False)
    side = [paint_beside(r) for r in plans.values()]
    return {"made_by": "python src/stop_plan_check.py lines", "stops": len(per), "near_m": NEAR, "raw_line_in_the_strips_km": round(per.raw_m.sum() / 1000, 1), "lost_m": round(per.lost_m.sum(), 1),
            "extra_m": round(per.extra_m.sum(), 1), "stops_with_more_than_1_m_lost_or_extra": len(bad), "these_stops": {k: [round(v.lost_m, 1), round(v.extra_m, 1)] for k, v in bad.iterrows()},
            "stops_with_more_paint_right_of_the_kerb": sum(a > b for a, b in side), "stops_with_more_paint_left_of_the_kerb": sum(b > a for a, b in side), "km_per_code": {c: round(v[0] / 1000, 2) for c, v in sorted(codes.items())},
            "km_not_drawn_per_code": {c: round(v[1] / 1000, 2) for c, v in sorted(codes.items()) if v[1] > 0}, "bytes_all_plans": sum(size), "bytes_largest_file": max(size)}


# ============================================================ side by side
COLOUR = {"A": "#1f8fff", "A2": "#1f8fff", "A4": "#00a8a8", "A8": "#00a8a8", "K": "#00a8a8", "S": "#c49b00", "Y": "#009a00", "D1": "#009a00", "L": "#ff7f0e", "A1": "#ff7f0e", "A3": "#ff7f0e",
          "Q": "#d62728", "Q1": "#d62728", "Q2": "#d62728", "A6": "#d62728", "J": "#ff00ff", "D": "#ff00ff", "M": "#999999", "I": "#e8dcaa", "G": "#d4b400", "N": "#b8860b"}


def raw_picture(path, kerb, mark, row, wide=11.0):
    """The raw files around a stop, turned so that the bus travels to the right, with LTA's own code on each line."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pyogrio
    box = (row.x - 230, row.y - 230, row.x + 230, row.y + 230); k = pyogrio.read_dataframe(kerb, columns=[], bbox=box); m = pyogrio.read_dataframe(mark, columns=["TYP_CD", "LVL_NUM"], bbox=box)
    fx, fy = np.sin(np.radians(row.heading_deg)), np.cos(np.radians(row.heading_deg)); fig, ax = plt.subplots(figsize=(wide, wide * 80 / 240))
    for g, code, level in [(g, "", 2) for g in k.geometry] + list(zip(m.geometry, m.TYP_CD, m.LVL_NUM)):
        for p in getattr(g, "geoms", [g]):
            c = np.asarray(p.coords)[:, :2] - (row.x, row.y); s, t = c @ (fx, fy), c @ (-fy, fx); ax.plot(s, t, "-" if level == 2 else ":", color=COLOUR.get(code, "#8f7fd0") if code else "k", lw=1.0 if code else 1.4)
            seen = np.flatnonzero((np.abs(s - 60) < 120) & (np.abs(t + 12) < 38))
            if code and len(seen) and np.ptp(s) + np.ptp(t) > 5:
                ax.text(s[seen[len(seen) // 2]], t[seen[len(seen) // 2]], code, fontsize=6, color=COLOUR.get(code, "#8f7fd0"), clip_on=True)
    ax.plot(0, 0, "r+", ms=10); ax.set_xlim(-60, 180); ax.set_ylim(-55, 25); ax.set_aspect("equal"); ax.tick_params(labelsize=6); ax.grid(alpha=.25, lw=.5); fig.tight_layout(pad=.3); fig.savefig(path, dpi=80); plt.close(fig)


def pairs(plans, layout, facts, geo, folder, n=N, seed=SEED, only=None):
    """pairs.html and one picture of the raw files per stop. The distance marked is the table's: front of the stop to the next signals."""
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True); one = lambda p: next(iter(sorted(Path(geo).glob(p))))
    pick = list(only) if only else sorted(np.random.default_rng(seed).choice(sorted(plans), n, replace=False).tolist()); body = []
    for code in pick:
        r, f = layout.loc[code], facts.loc[code]; raw_picture(folder / f"raw_{code}.png", one("KerbLine/**/KerbLine.shp"), one("LaneMarking/**/LaneMarking.shp"), r)
        marks = [{"from": f.front_m, "to": f.front_m + f.signal_gap_m, "label": f"{f.signal_gap_m:.0f} m to the next signals"}] if 0 < f.signal_gap_m < 175 - f.front_m else []
        opt = {"stop": code, "width": 880, "from": -60, "to": 180, "distances": marks}
        body.append(f"<h2>{code}: {r.stop_form}, lanes {r.lanes}, bus lane {r.bus_lane}, bus priority box {r.give_way_box}, position {r.position_from}</h2><div id=p{code}></div><img src=raw_{code}.png width=880>"
                    f"<script>document.getElementById('p{code}').innerHTML=StopPlan.svg({json.dumps(plans[code], separators=(',', ':'))},{json.dumps(opt)})</script>")
    js = (ROOT / "docs/stop_plan.js").read_text(encoding="utf-8")
    (folder / "pairs.html").write_text(f"<!doctype html><meta charset=utf-8><title>Drawings beside the raw files</title><style>body{{font:13px sans-serif;margin:8px;background:#fff}}h2{{font-size:14px;margin:18px 0 4px}}</style><script>{js}</script>" + "\n".join(body), encoding="utf-8")
    return pick


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("what", choices=["lines", "draw"]); p.add_argument("--plans", default=ROOT / "docs/plans"); p.add_argument("--geo", default=ROOT / "data/raw/lta_geo")
    p.add_argument("--layout", default=ROOT / "outputs/stops_geo.csv"); p.add_argument("--facts", default=ROOT / "outputs/stops_extra.csv"); p.add_argument("--folder"); p.add_argument("--n", type=int, default=N); p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--only", nargs="*"); p.add_argument("--out", default=ROOT / "outputs/stop_plan_check.json"); p.add_argument("--part", type=int, default=20_000); a = p.parse_args(argv); plans = load(a.plans)
    if a.what == "draw":
        t, f = (pd.read_csv(x, dtype={"stop": str}).set_index("stop") for x in (a.layout, a.facts)); print(" ".join(pairs(plans, t, f, a.geo, a.folder, a.n, a.seed, a.only)))
        return
    one = lambda q: next(iter(sorted(Path(a.geo).glob(q))))
    both = (x for path, column in ((one("KerbLine/**/KerbLine.shp"), None), (one("LaneMarking/**/LaneMarking.shp"), "TYP_CD")) for x in parts(path, column, a.part)); per, codes = compare(plans, both, print)
    r = report(per, codes, plans, a.plans); Path(a.out).write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8", newline="\n"); print(json.dumps(r, indent=1)[:4000])


if __name__ == "__main__":
    main()
