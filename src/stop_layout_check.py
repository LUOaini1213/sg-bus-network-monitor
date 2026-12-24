"""Check the bus-bay detection of stop_layout.py by eye, with the prediction hidden.

    python src/stop_layout_check.py draw  --table outputs/stops_geo.csv --out <folder> --n 96 --seed 20261224
    python src/stop_layout_check.py score --table outputs/stops_geo.csv --out <folder> --labels <folder>/labels.csv

``draw`` takes a random sample with a fixed seed from the stops that were not used to build the rules, spread evenly
over predicted class x road type, shuffles it and draws numbered pictures from LTA's kerb and marking lines only. The
pictures carry a number, not the stop code and not the prediction; key.csv ties numbers to stops. ``score`` joins the
labels to the predictions and writes score.json. The labels state who made them: an AI reviewer is not a site visit.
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
CLASSES = ["bay", "lane added", "lane ends", "in-lane"]


def road_group(c):
    c = str(c).replace("_link", "")
    return "main road" if c in ("motorway", "trunk", "primary") else "middle road" if c in ("secondary", "tertiary") else "small road"


def sample(t, n, seed):
    """Equal numbers from every predicted class x road type (all of a small group), evaluation stops only."""
    e = t[(t.status == "ok") & t.kerb_type.isin(CLASSES) & ~t.stop.map(sl.is_development)].copy()
    e["group"] = e.kerb_type + " / " + e.road_class.map(road_group)
    rng = np.random.default_rng(seed); size = e.groupby("group").size(); take = pd.Series(0, index=size.index)
    while take.sum() < min(n, len(e)):
        for g in size.index[(take < size).to_numpy()]:
            if take.sum() < n:
                take[g] += 1
    pick = pd.concat([d.sort_values("stop").sample(take[g], random_state=int(rng.integers(2 ** 31))) for g, d in e.groupby("group")])
    pick = pick.sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)
    pick["number"] = np.arange(1, len(pick) + 1); pick["group_size"] = pick.group.map(size)
    return pick[["number", "stop", "group", "group_size"]]


def picture(ax, kerb, mark, pt, heading, osm=None, along=(-75, 65), side=20, title=""):
    """Raw kerb and marking lines, turned so that the bus travels to the right. Red dot: LTA pole; blue: OSM stop."""
    a = np.radians(90 - heading); R = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    box = shapely.box(pt[0] - 90, pt[1] - 90, pt[0] + 90, pt[1] + 90)
    for layer, is_kerb in ((mark, False), (kerb, True)):
        for i in layer.tree.query(box):
            q = (shapely.get_coordinates(layer.piece[i]) - pt) @ R.T
            c = "k" if is_kerb else COLOUR.get(layer.code[layer.src[i]], "#8f7fd0")
            ax.plot(q[:, 0], q[:, 1], "-", color=c, lw=1.5 if is_kerb else 1.0, zorder=3 if is_kerb else 2)
            m = (q[:, 0] > along[0]) & (q[:, 0] < along[1]) & (np.abs(q[:, 1]) < side)
            if not is_kerb and m.any() and layer.code[layer.src[i]] not in ("F", "I", "M") and np.ptp(q[:, 0]) + np.ptp(q[:, 1]) > 4:
                j = np.flatnonzero(m)[m.sum() // 2]; ax.text(*q[j], layer.code[layer.src[i]], fontsize=6, color=c)
    ax.plot(0, 0, "ro", ms=6, zorder=5)
    if osm is not None:
        q = R @ (np.asarray(osm) - pt); ax.plot(q[0], q[1], "b^", ms=6, zorder=5)
    ax.annotate("", xy=(along[0] + 16, -side + 3), xytext=(along[0] + 3, -side + 3), arrowprops=dict(arrowstyle="->", color="red", lw=1.5))
    ax.set_xlim(*along); ax.set_ylim(-side, side); ax.set_aspect("equal"); ax.grid(alpha=.25); ax.set_title(title, fontsize=10, loc="left")
    ax.set_xticks(range(-70, 66, 10)); ax.set_yticks(range(-20, 21, 5)); ax.tick_params(labelsize=6)


def sheets(ctx, items, out, name, per=12, dpi=70):
    """items: list of (title, stop, heading). Writes name_1.png, name_2.png ..."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = Path(out); out.mkdir(parents=True, exist_ok=True); files = []
    for n in range(0, len(items), per):
        part = items[n:n + per]; rows = (len(part) + 1) // 2
        fig, axs = plt.subplots(rows, 2, figsize=(22, 3.55 * rows + .3), squeeze=False)
        for ax in axs.flat[len(part):]:
            ax.axis("off")
        for ax, (title, code, h) in zip(axs.flat, part):
            picture(ax, ctx.kerb_all, ctx.mark, ctx.lta[code], h, ctx.osm.get(code), title=title)
        fig.tight_layout(pad=.4); f = out / f"{name}_{n // per + 1}.png"; fig.savefig(f, dpi=dpi); plt.close(fig); files.append(f)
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
    """Labels: number, label (one of CLASSES or 'cannot tell'), note. Compared on bay / not a bay, and on all classes."""
    d = key.merge(labels, on="number", validate="1:1").merge(table[["stop", "kerb_type", "set_back_m", "road_class"]], on="stop")
    out = {"drawn": len(key), "labelled": len(d), "cannot_tell": int((d.label == "cannot tell").sum())}
    d = d[d.label != "cannot tell"].copy(); d["bay_pred"], d["bay_label"] = d.kerb_type == "bay", d.label == "bay"
    for name, ok in (("bay_or_not", d.bay_pred == d.bay_label), ("all_classes", d.kerb_type == d.label)):
        lo, hi = wilson(int(ok.sum()), len(d)); e, a, b = stratified(ok, d.group, d.group_size)
        out[name] = {"agree": int(ok.sum()), "of": len(d), "share": round(ok.mean(), 4), "ci95": [round(lo, 4), round(hi, 4)],
                     "weighted_to_all_stops": round(e, 4), "weighted_ci95": [round(a, 4), round(b, 4)]}
    tp, fp, fn = int((d.bay_pred & d.bay_label).sum()), int((d.bay_pred & ~d.bay_label).sum()), int((~d.bay_pred & d.bay_label).sum())
    out["bay"] = {"predicted_and_labelled": tp, "predicted_only": fp, "labelled_only": fn,
                  "precision_ci95": [round(v, 4) for v in wilson(tp, tp + fp)], "recall_ci95": [round(v, 4) for v in wilson(tp, tp + fn)]}
    out["table"] = pd.crosstab(d.kerb_type, d.label).to_dict("index")
    out["disagreements"] = d[d.kerb_type != d.label][["number", "stop", "kerb_type", "label", "set_back_m", "note"]].to_dict("records")
    return out


def load(a):
    ctx = sl.Context(a.geo, a.db, a.osm); import geopandas as gpd
    ctx.kerb_all = sl.Layer(gpd.read_file(next(iter(sorted(Path(a.geo).glob("KerbLine/**/KerbLine.shp")))), columns=[]).geometry.values)
    return ctx


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("what", choices=["draw", "score"])
    p.add_argument("--table", default=sl.ROOT / "outputs/stops_geo.csv"); p.add_argument("--out", required=True)
    p.add_argument("--labels"); p.add_argument("--n", type=int, default=96); p.add_argument("--seed", type=int, default=20261224)
    p.add_argument("--geo", default=sl.ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=sl.ROOT / "data/processed/sgbus.duckdb")
    p.add_argument("--osm", default=sl.ROOT / "data/raw/Singapore.osm.gz"); a = p.parse_args(argv)
    t = pd.read_csv(a.table, dtype={"stop": str}); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    if a.what == "draw":
        key = sample(t, a.n, a.seed); key.to_csv(out / "key.csv", index=False); h = t.set_index("stop").heading_deg
        files = sheets(load(a), [(f"No. {n}", s, h[s]) for n, s in zip(key.number, key.stop)], out, "sheet")
        print(f"{len(key)} stops on {len(files)} sheets in {out}")
    else:
        s = score(t, pd.read_csv(out / "key.csv", dtype={"stop": str}), pd.read_csv(a.labels, keep_default_na=False))
        (out / "score.json").write_text(json.dumps(s, indent=1), encoding="utf-8"); print(json.dumps({k: v for k, v in s.items() if k != "disagreements"}, indent=1))


if __name__ == "__main__":
    main()
