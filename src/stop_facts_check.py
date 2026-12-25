"""Check the turns and the boxes at bay exits of stop_facts.py by eye, with the answer hidden.

    python src/stop_facts_check.py draw  --links outputs/stops_extra_links.csv --layout outputs/stops_geo.csv --out <folder>
    python src/stop_facts_check.py score --links outputs/stops_extra_links.csv --layout outputs/stops_geo.csv --out <folder> \\
                                         --labels <folder>/labels.csv
    python src/stop_facts_check.py draw-boxes  --facts outputs/stops_extra.csv --layout outputs/stops_geo.csv --out <folder>
    python src/stop_facts_check.py score-boxes --facts outputs/stops_extra.csv --out <folder> --labels <folder>/labels.csv

``draw`` takes 40 pairs of stops at random (fixed seed) from those with a turn (left, straight or right) and, mixed in with
them, 12 more that the table calls right and 12 that it calls left, because turns are rare in a random sample. It draws
the roads, the signals and the two stops, A and B, and a number: not the way found and not the turn. The key that ties
numbers to stops also shows the answers, so it stays closed until the labels are written. ``--turns none --n 20 --extra 4``
does the same for pairs without a junction with signals. ``score`` joins the two. It also compares every turn with the change
between the headings of the two stops, a much simpler reading that uses no road graph.
``draw-boxes`` draws 10 bays with a yellow box beside the exit taper by the table, and 10 with a box near by that the table
does not count, as kerb and paint without the answer. An AI reviewer's labels are not a site visit.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stop_facts as sf  # noqa: E402
import stop_layout as sl  # noqa: E402
import stop_layout_check as lc  # noqa: E402
from stop_layout_check import wilson  # noqa: E402

KEY = "key_closed_until_labelled.csv"
TURNS = ("left", "straight", "right")


def sample(links, n=40, extra=12, seed=20261226, turns=TURNS):
    """n pairs at random among those with one of ``turns``, and ``extra`` more called right and called left, in random order."""
    order = lambda part: links[links.turn.isin(part)].sort_values(["from_stop", "to_stop", "turn", "services"]).reset_index(drop=True)
    rng = np.random.default_rng(seed); t = order(turns); first = t.iloc[np.sort(rng.choice(len(t), n, replace=False))].assign(part="random")
    rest = t.drop(first.index) if set(turns) == set(TURNS) else order(TURNS); more = []
    for turn in ("right", "left"):
        g = rest[rest.turn == turn]; more.append(g.iloc[np.sort(rng.choice(len(g), min(extra, len(g)), replace=False))].assign(part="extra"))
    out = pd.concat([first, *more]).sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)
    return out.assign(number=np.arange(1, len(out) + 1))


def sample_boxes(facts, n=10, seed=20261226):
    """n bays with a box beside the exit taper, and n where the table names a box near the exit but does not count it."""
    t = facts.sort_values("stop"); yes = t[t.exit_box == "yes"]; near = t[(t.exit_box == "unknown") & t.exit_box_from_m.notna() | (t.exit_box == "no") & t.box_past_exit_m.notna()]
    out = pd.concat([g.sample(n, random_state=seed) for g in (yes, near)]).sample(frac=1, random_state=seed).reset_index(drop=True)
    return out.assign(number=np.arange(1, len(out) + 1))[["number", "stop", "exit_box", "exit_box_from_m", "exit_box_to_m", "box_past_exit_m"]]


def road_map(ax, ctx, stops, box, names=True):
    """Roads, one-way arrows, signals and paint inside ``box`` (x0, y0, x1, y1). ``stops``: [(letter, x, y, heading, colour)].
    Black: public roads (thick: both directions); orange: link roads; grey: service roads. Red square: signal, red ring: signalised
    crossing (OpenStreetMap); magenta: stop line, green-blue: dotted crossing line (LTA)."""
    from matplotlib.collections import LineCollection
    r = ctx.roads; x0, y0, x1, y1 = box; size = max(x1 - x0, y1 - y0); label = {}; e = r.tree.query(shapely.box(*box)); w = r.w[e]
    two = np.array([r.tags[i]["two_way"] for i in w], bool); service, link = r.service[w], r.link[w]; seg = np.stack([r.a[e], r.b[e]], axis=1); mid = seg.mean(axis=1)
    for m, colour, wide in ((service, "0.82", 0.7), (link & ~service, "#e07b00", 1.5), (~service & ~link & ~two, "#333333", 1.5), (~service & ~link & two, "#333333", 2.6)):
        ax.add_collection(LineCollection(seg[m], colors=colour, linewidths=wide, zorder=1 if wide < 1 else 2))
    inside = (mid[:, 0] > x0) & (mid[:, 0] < x1) & (mid[:, 1] > y0) & (mid[:, 1] < y1); m = inside & ~two & ~service & (r.len[e] > size / 90)
    if m.any():
        ax.quiver(*(mid[m] - r.h[e][m] * size / 130).T, *r.h[e][m].T, angles="xy", scale_units="inches", scale=1 / 0.09, width=0.0022, headwidth=5, headlength=5,
                  headaxislength=5, color=np.where(link[m], "#e07b00", "#333333"), zorder=3)
    for i in np.flatnonzero(inside) if names else []:
        name = r.tags[w[i]].get("name")
        if name and r.len[e[i]] > label.get(name, (0,))[0]:
            label[name] = (r.len[e[i]], mid[i], np.degrees(np.arctan2(r.h[e[i]][1], r.h[e[i]][0])))
    for name, (_, at, turn) in label.items():
        ax.text(*at, name, fontsize=7, rotation=(turn + 90) % 180 - 90, ha="center", va="bottom", color="#1a3d7c", clip_on=True, zorder=6)
    ends = {int(n): p for n, p in zip(np.r_[r.u[e], r.v[e]], np.r_[r.a[e], r.b[e]]) if int(n) in r.signal}
    for on, style in ((True, dict(marker="s", color="red")), (False, dict(marker="o", mfc="none", mec="red"))):
        q = np.array([p for n, p in ends.items() if (r.crossing.get(n) != "signals") == on]).reshape(-1, 2); ax.plot(*q.T, ls="none", ms=5, zorder=5, **style)
    i = ctx.cross.tree.query(shapely.box(*box)); code = ctx.cross.code[ctx.cross.src[i]].astype(str) if len(i) else np.empty(0, str)
    for codes, colour in ((("J", "M"), "#ff00ff"), (("A4", "A8"), "#00a8a8")):
        ax.add_collection(LineCollection([shapely.get_coordinates(g) for g in ctx.cross.piece[i[np.isin(code, codes)]]], colors=colour, linewidths=1.1, zorder=4))
    for letter, x, y, h, colour in stops:
        if x0 < x < x1 and y0 < y < y1:
            if h == h:                                     # no arrow for an interchange whose direction is not known
                v = np.array([np.sin(np.radians(h)), np.cos(np.radians(h))]) * size / 16
                ax.annotate("", xy=(x + v[0], y + v[1]), xytext=(x, y), arrowprops=dict(arrowstyle="-|>", color=colour, lw=2, mutation_scale=14), zorder=8)
            ax.plot(x, y, "o", color=colour, ms=9, zorder=9); ax.text(x, y, letter, color="white", fontsize=7, ha="center", va="center", weight="bold", zorder=10)
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])


def link_picture(axs, ctx, a, b, title):
    """Left: the whole way from A to B. Right: 320 m around the first metres after A. a, b: (x, y, heading)."""
    p, q = np.array(a[:2]), np.array(b[:2]); mid, half = (p + q) / 2, max(np.abs(p - q).max() / 2 + 90, 170)
    stops = [("A", *a, "#0a7a2f"), ("B", *b, "#1f4fd8")]; road_map(axs[0], ctx, stops, (*(mid - half), *(mid + half)))
    turn = np.radians(a[2] if a[2] == a[2] else np.degrees(np.arctan2(*(q - p)))); c = p + np.array([np.sin(turn), np.cos(turn)]) * 110; road_map(axs[1], ctx, stops, (*(c - 160), *(c + 160)), names=False)
    axs[0].set_title(title, fontsize=11, loc="left"); axs[1].set_title("320 m x 320 m after A", fontsize=8, loc="left")


def sheets(ctx, items, out, name, per=4, dpi=80):
    """items: [(title, (x, y, heading) of A, of B)] -> numbered PNG files, ``per`` pairs on each."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = Path(out); out.mkdir(parents=True, exist_ok=True); files = []
    for n in range(0, len(items), per):
        part = items[n:n + per]; rows = (len(part) + 1) // 2; fig, axs = plt.subplots(rows, 4, figsize=(20, 5.2 * rows), squeeze=False)
        for ax in axs.flat[2 * len(part):]:
            ax.axis("off")
        for i, (title, a, b) in enumerate(part):
            link_picture(axs.flat[2 * i:2 * i + 2], ctx, a, b, title)
        fig.tight_layout(pad=.3); f = out / f"{name}_{n // per + 1:02d}.png"; fig.savefig(f, dpi=dpi); plt.close(fig); files.append(f)
    return files


def by_headings(links, layout):
    """Every turn against the change between the headings of the two stops (stop_layout.py), with the same limits in degrees."""
    h = layout.set_index("stop").heading_deg; t = links[links.turn.isin(TURNS)]; a, b = t.from_stop.map(h), t.to_stop.map(h); seen = (a.notna() & b.notna()).to_numpy()
    turn, simple = t.turn[seen], [sf.movement(sf.turned(x, y)) for x, y in zip(a[seen], b[seen])]; same = int((turn.to_numpy() == np.array(simple, object)).sum()); n = len(turn)
    table = {k: {s: int(((turn == k) & (np.array(simple, object) == s)).sum()) for s in TURNS} for k in TURNS}
    return {"compared": n, "agree": same, "share": round(same / n, 4) if n else None, "table": {k: {s: v for s, v in row.items() if v} for k, row in table.items()}}


def score(key, labels):
    """Labels: number, label (left, straight, right, none, cannot tell), note. The 40 random pairs give the share right; the pairs called
    right and called left are also counted over both parts. 95% intervals: Wilson."""
    d = key.merge(labels, on="number", validate="1:1"); told = d[d.label != "cannot tell"]; out = {"drawn": len(d), "cannot_tell": int(len(d) - len(told))}

    def share(e):
        k = int((e.turn == e.label).sum()); return {"judged": len(e), "right": k, "share": round(k / len(e), 4) if len(e) else None, "ci95": [round(v, 4) for v in wilson(k, len(e))]}
    out["random"] = share(told[told.part == "random"])
    for turn in ("right", "left"):
        out[f"called_{turn}"] = share(told[told.turn == turn])
    wrong = told[told.turn != told.label]; out["disagreements"] = wrong[["number", "from_stop", "to_stop", "turn", "label", "note"]].to_dict("records")
    return out


def score_boxes(key, labels):
    """Labels: number, label (yes, no, cannot tell), note. unknown in the table counts as not called."""
    d = key.merge(labels, on="number", validate="1:1"); told = d[d.label != "cannot tell"]; same = (told.exit_box == "yes") == (told.label == "yes"); k = int(same.sum())
    return {"drawn": len(d), "judged": len(told), "agree": k, "ci95": [round(v, 4) for v in wilson(k, len(told))], "disagreements": told[~same][["number", "stop", "exit_box", "label", "note"]].to_dict("records")}


def load(a):
    """Roads and stop lines only."""
    import geopandas as gpd
    from types import SimpleNamespace
    roads = sl.Roads(*sl.read_osm(a.osm, sl.ROOT / "data" / "processed")); path = next(iter(sorted(Path(a.geo).glob("LaneMarking/**/LaneMarking.shp"))))
    m = gpd.read_file(path, columns=["TYP_CD"], where="TYP_CD IN ('J', 'M', 'A4', 'A8')"); g = np.asarray(m.geometry.values); keep = shapely.length(g) < 60
    return SimpleNamespace(roads=roads, cross=sl.Layer(g[keep], m.TYP_CD.to_numpy()[keep]))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("what", choices=["draw", "score", "draw-boxes", "score-boxes"]); p.add_argument("--links", default=sl.ROOT / "outputs/stops_extra_links.csv")
    p.add_argument("--facts", default=sl.ROOT / "outputs/stops_extra.csv"); p.add_argument("--layout", default=sl.ROOT / "outputs/stops_geo.csv"); p.add_argument("--out", required=True); p.add_argument("--labels")
    p.add_argument("--n", type=int, default=40); p.add_argument("--extra", type=int, default=12); p.add_argument("--seed", type=int, default=20261226); p.add_argument("--turns", nargs="+", default=list(TURNS))
    p.add_argument("--geo", default=sl.ROOT / "data/raw/lta_geo"); p.add_argument("--osm", default=sl.ROOT / "data/raw/Singapore.osm.gz"); p.add_argument("--db", default=sl.ROOT / "data/processed/sgbus.duckdb"); a = p.parse_args(argv)
    read = lambda f: pd.read_csv(f, dtype={"stop": str, "from_stop": str, "to_stop": str}, keep_default_na=False, na_values=[""]); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    if a.what == "draw":
        layout = read(a.layout); key = sample(read(a.links), a.n, a.extra, a.seed, a.turns); key.to_csv(out / KEY, index=False)
        at = {s: (x, y, h) for s, x, y, h in zip(layout.stop, layout.x.fillna(layout.lta_x), layout.y.fillna(layout.lta_y), layout.heading_deg)}
        files = sheets(load(a), [(f"No. {n}", at[f], at[t]) for n, f, t in zip(key.number, key.from_stop, key.to_stop)], out, "sheet"); print(f"{len(key)} pairs on {len(files)} sheets in {out}")
    elif a.what == "draw-boxes":
        key = sample_boxes(read(a.facts), seed=a.seed); key.to_csv(out / KEY, index=False); q = read(a.layout).set_index("stop").loc[key.stop]
        files = lc.sheets(lc.load(a), [(f"No. {n}", *v) for n, *v in zip(key.number, key.stop, q.x, q.y, q.heading_deg)], out, "sheet", per=10); print(f"{len(key)} bays on {len(files)} sheets in {out}")
    else:
        key, labels = read(out / KEY), read(a.labels); s = score_boxes(key, labels) if a.what == "score-boxes" else {**score(key, labels), "headings_of_the_two_stops": by_headings(read(a.links), read(a.layout))}
        (out / "score.json").write_text(json.dumps(s, indent=1), encoding="utf-8"); print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
