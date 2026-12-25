"""Check the bus-bay detection of stop_layout.py by eye, with the prediction hidden.

    python src/stop_layout_check.py draw  --table outputs/stops_geo.csv --out <folder> --n 120 --seed 20261224 [--skip <old key.csv>]
    python src/stop_layout_check.py score --table outputs/stops_geo.csv --out <folder> --labels <folder>/labels.csv

``draw`` takes a random sample with a fixed seed from the stops that were not used to build the rules: 40% predicted
bays, 40% in-lane, 20% unclear, each spread evenly over road types. It shuffles them and draws numbered pictures from
LTA's kerb and marking lines only. The pictures carry a number, not the stop code and not the prediction. The key that
ties numbers to stops also shows the predictions, so it stays closed until the labels are written. ``--skip`` leaves out
the stops of an earlier sample: when a check has led to a change, the change is tested on stops nobody has looked at.
``score`` joins labels and predictions and writes score.json. It also compares kerb_type with LTA's paint on all stops
that were not used to build the rules. An AI reviewer's labels are not a site visit.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

import stop_layout as sl

COLOUR = {"A": "#1f8fff", "A4": "#00a8a8", "K": "#00a8a8", "S": "#c49b00", "Y": "#009a00", "D1": "#009a00", "L": "#ff7f0e",
          "A1": "#ff7f0e", "A3": "#ff7f0e", "Q": "#d62728", "Q1": "#d62728", "Q2": "#d62728", "A6": "#d62728", "J": "#ff00ff",
          "D": "#ff00ff", "M": "#999999", "I": "#e0c000", "G": "#e0c000", "N": "#d2b48c"}
SHARE = {"bay": 0.4, "in-lane": 0.4, "unclear": 0.2}   # of the sample, by predicted class
KEY = "key_closed_until_labelled.csv"


def road_group(c):
    c = str(c).replace("_link", "")
    return "main road" if c in ("motorway", "trunk", "primary") else "middle road" if c in ("secondary", "tertiary") else "small road"


def sample(t, n, seed, used=()):
    """Stops for the check: SHARE per predicted class, equal numbers per road type within it (all of a small group),
    evaluation stops only and none of ``used``, in random order. group_size: such stops in the table, for weighting."""
    e = t[(t.status == "ok") & t.kerb_type.isin(list(SHARE)) & ~t.stop.map(sl.is_development) & ~t.stop.isin(list(used))].copy()
    e["group"] = e.kerb_type + " / " + e.road_class.map(road_group); size = e.groupby("group").size()
    rng = np.random.default_rng(seed); whole = sum(SHARE[k] for k in e.kerb_type.unique()); pick = []
    for k in [k for k in SHARE if (e.kerb_type == k).any()]:
        want = int(round(n * SHARE[k] / whole)); g = [x for x in size.index if x.startswith(k + " / ")]; take = dict.fromkeys(g, 0)
        while sum(take.values()) < min(want, size[g].sum()):
            for x in g:
                if take[x] < size[x] and sum(take.values()) < want:
                    take[x] += 1
        pick += [e[e.group == x].sort_values("stop").sample(take[x], random_state=int(rng.integers(2 ** 31))) for x in g]
    pick = pd.concat(pick).sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)
    pick["number"] = np.arange(1, len(pick) + 1); pick["group_size"] = pick.group.map(size)
    return pick[["number", "stop", "group", "group_size"]]


def picture(ax, kerb, mark, at, heading, lta=None, osm=None, along=(-75, 65), side=20, title=""):
    """Raw kerb and marking lines around ``at``, turned so that the bus travels to the right. Black cross: the position
    judged; red dot: LTA's pole; blue triangle: the OpenStreetMap stop."""
    a = np.radians(90 - heading); R = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]); at = np.asarray(at, float)
    for layer, is_kerb in ((mark, False), (kerb, True)):
        for i in layer.tree.query(shapely.box(*(at - 90), *(at + 90))):
            q = (shapely.get_coordinates(layer.piece[i]) - at) @ R.T; code = "" if is_kerb else layer.code[layer.src[i]]
            c = "k" if is_kerb else COLOUR.get(code, "#8f7fd0")
            ax.plot(q[:, 0], q[:, 1], "-", color=c, lw=1.6 if is_kerb else 1.0, zorder=3 if is_kerb else 2)
            m = (q[:, 0] > along[0]) & (q[:, 0] < along[1]) & (np.abs(q[:, 1]) < side)
            if not is_kerb and m.any() and code not in ("F", "I", "M") and np.ptp(q[:, 0]) + np.ptp(q[:, 1]) > 4:
                ax.text(*q[np.flatnonzero(m)[m.sum() // 2]], code, fontsize=6, color=c)
    for p, style in ((lta, "ro"), (osm, "b^")):
        if p is not None:
            q = R @ (np.asarray(p, float) - at); ax.plot(q[0], q[1], style, ms=6, zorder=5)
    ax.plot(0, 0, "k+", ms=13, mew=1.6, zorder=6)
    ax.annotate("", xy=(along[0] + 16, -side + 3), xytext=(along[0] + 3, -side + 3), arrowprops=dict(arrowstyle="->", color="red", lw=1.5))
    ax.set_xlim(*along); ax.set_ylim(-side, side); ax.set_aspect("equal"); ax.set_title(title, fontsize=10, loc="left")
    ax.set_xticks(range(-70, 66, 10)); ax.set_yticks(range(-20, 21, 5)); ax.set_yticks(range(-side, side + 1), minor=True); ax.tick_params(labelsize=6)
    ax.grid(alpha=.35, lw=.8); ax.grid(which="minor", axis="y", alpha=.18, lw=.5)


def sheets(layers, items, out, name, per=12, dpi=72):
    """items: list of (title, stop, x, y, heading). Writes name_01.png, name_02.png ..."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = Path(out); out.mkdir(parents=True, exist_ok=True); files = []
    for n in range(0, len(items), per):
        part = items[n:n + per]; rows = (len(part) + 1) // 2
        fig, axs = plt.subplots(rows, 2, figsize=(22, 3.55 * rows + .3), squeeze=False)
        for ax in axs.flat[len(part):]:
            ax.axis("off")
        for ax, (title, code, x, y, h) in zip(axs.flat, part):
            picture(ax, layers["kerb"], layers["mark"], (x, y), h, layers["lta"].get(code), layers["osm"].get(code), title=title)
        fig.tight_layout(pad=.4); f = out / f"{name}_{n // per + 1:02d}.png"; fig.savefig(f, dpi=dpi); plt.close(fig); files.append(f)
    return files


def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n; m = 1 + z * z / n; c = p + z * z / 2 / n; h = z * np.sqrt(p * (1 - p) / n + z * z / 4 / n / n)
    return (c - h) / m, (c + h) / m


def stratified(ok, group, size):
    """Agreement weighted to all stops in the groups, with a 95% interval from the within-group variance.
    Groups where all or none agree use (k + 1) / (n + 2) for their variance, so that they still add uncertainty."""
    d = pd.DataFrame({"ok": np.asarray(ok, float), "g": np.asarray(group), "N": np.asarray(size)}); N = d.groupby("g").N.first(); W = N / N.sum()
    s = d.groupby("g").ok.agg(["sum", "count"]); p = s["sum"] / s["count"]; q = (s["sum"] + 1) / (s["count"] + 2)
    est = float((W * p).sum()); se = float(np.sqrt((W ** 2 * q * (1 - q) / s["count"] * (1 - s["count"] / N).clip(lower=0)).sum()))
    return est, max(est - 1.96 * se, 0.0), min(est + 1.96 * se, 1.0)


def score(table, key, labels):
    """Labels: number, label (bay, lane added, lane ends, in-lane or cannot tell), note.

    A stop counts where the table gives an answer (bay or in-lane) and the picture allowed a label. Bay must be labelled
    bay; in-lane must be labelled anything but bay. Done for kerb_type (kerb line alone) and stop_form (kerb and paint).
    """
    d = key.merge(labels, on="number", validate="1:1").merge(table[["stop", "kerb_type", "stop_form", "set_back_m", "road_class"]], on="stop")
    out = {"drawn": len(d), "cannot_tell": int((d.label == "cannot tell").sum()), "labels": d.label.value_counts().to_dict()}
    d = d[d.label != "cannot tell"].copy(); d["bay"] = d.label == "bay"
    for col in ("kerb_type", "stop_form"):
        e = d[d[col].isin(["bay", "in-lane"])]; ok = (e[col] == "bay") == e.bay; k = int(ok.sum()); est, lo, hi = stratified(ok, e.group, e.group_size)
        r = {"answered": len(e), "agree": k, "share": round(k / len(e), 4), "ci95": [round(v, 4) for v in wilson(k, len(e))],
             "weighted_to_all_stops": round(est, 4), "weighted_ci95": [round(lo, 4), round(hi, 4)]}
        for name, m, right in (("called_bay", e[col] == "bay", e.bay), ("called_in_lane", e[col] == "in-lane", ~e.bay)):
            r[name], r[name + "_right"] = int(m.sum()), int((m & right).sum()); r[name + "_ci95"] = [round(v, 4) for v in wilson(r[name + "_right"], r[name])]
        out[col] = r
    out["unclear_kerbs_labelled"] = d[d.kerb_type == "unclear"].label.value_counts().to_dict()
    e = d[d.kerb_type.isin(["bay", "in-lane"])]
    out["disagreements"] = e[(e.kerb_type == "bay") != e.bay][["number", "stop", "kerb_type", "stop_form", "label", "set_back_m", "note"]].to_dict("records")
    return out


def paint_score(t):
    """kerb_type against LTA's paint, on stops not used to build the rules: bays among stops with a line across the mouth
    or a bus priority box, and among stops with a yellow outline (bus zone). Stops with both or neither are left out."""
    e = t[(t.status == "ok") & ~t.stop.map(sl.is_development)]; bay = (e.mouth_line == "yes") | (e.give_way_box == "yes")
    yellow = (e.bus_zone == "yes") | (e.bus_zone_other_code.fillna("") != ""); a, b = e[bay & ~yellow], e[yellow & ~bay]
    k = int((a.kerb_type == "bay").sum() + (b.kerb_type != "bay").sum()); n = len(a) + len(b)
    return {"stops": len(e), "with_bay_paint": len(a), "of_these_bay": int((a.kerb_type == "bay").sum()), "with_yellow_outline": len(b),
            "of_these_not_bay": int((b.kerb_type != "bay").sum()), "both": int((bay & yellow).sum()), "agree": k, "of": n,
            "share": round(k / n, 4) if n else None, "ci95": [round(v, 4) for v in wilson(k, n)]}


def load(a):
    """Only what the pictures need: all kerb lines (small islands too), all markings, both stop positions."""
    import duckdb
    import geopandas as gpd
    from pyproj import Transformer
    one = lambda pattern: next(iter(sorted(Path(a.geo).glob(pattern))))
    m = gpd.read_file(one("LaneMarking/**/LaneMarking.shp"), columns=["TYP_CD"]); s = gpd.read_file(one("BusStopLocation/**/BusStop.shp"))
    with duckdb.connect(str(a.db), read_only=True) as con:
        o = con.execute("select BusStopCode, osm_lat, osm_lon from stops where osm_lat is not null").df()
    x, y = Transformer.from_crs(4326, 3414, always_xy=True).transform(o.osm_lon.values, o.osm_lat.values)
    return {"kerb": sl.Layer(gpd.read_file(one("KerbLine/**/KerbLine.shp"), columns=[]).geometry.values), "mark": sl.Layer(m.geometry.values, m.TYP_CD),
            "lta": {k.strip(): (p.x, p.y) for k, p in zip(s.BUS_STOP_N, s.geometry)}, "osm": dict(zip(o.BusStopCode, zip(x, y)))}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("what", choices=["draw", "score"])
    p.add_argument("--table", default=sl.ROOT / "outputs/stops_geo.csv"); p.add_argument("--out", required=True)
    p.add_argument("--labels"); p.add_argument("--n", type=int, default=120); p.add_argument("--seed", type=int, default=20261224)
    p.add_argument("--skip", nargs="*", default=[], help="keys of earlier samples")
    p.add_argument("--geo", default=sl.ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=sl.ROOT / "data/processed/sgbus.duckdb"); a = p.parse_args(argv)
    t = pd.read_csv(a.table, dtype={"stop": str}, keep_default_na=False, na_values=[""]); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    if a.what == "draw":
        used = {c for f in a.skip for c in pd.read_csv(f, dtype={"stop": str}).stop}; key = sample(t, a.n, a.seed, used); key.to_csv(out / KEY, index=False); q = t.set_index("stop").loc[key.stop]
        files = sheets(load(a), [(f"No. {n}", *v) for n, *v in zip(key.number, key.stop, q.x, q.y, q.heading_deg)], out, "sheet")
        print(f"{len(key)} stops on {len(files)} sheets in {out}")
    else:
        s = score(t, pd.read_csv(out / KEY, dtype={"stop": str}), pd.read_csv(a.labels, keep_default_na=False)); s["against_lta_paint"] = paint_score(t)
        (out / "score.json").write_text(json.dumps(s, indent=1), encoding="utf-8"); print(json.dumps({k: v for k, v in s.items() if k != "disagreements"}, indent=1))


if __name__ == "__main__":
    main()
