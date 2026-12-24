"""Check by eye, blind: do the drawings show the facts that the flags of stop_screen.py rest on?

    python src/stop_screen_check.py draw  --folder <folder> [--skip <csv with a column stop>]   # pictures and a closed key
    python src/stop_screen_check.py open  --folder <folder>       # joins the key to <folder>/labels.csv, once the labels are final
    python src/stop_screen_check.py score                         # outputs/stop_screen_by_eye.json

``draw`` takes 60 random street stops with a fixed seed, half with a flag and half without, none of them used to build the
reading rules, and draws LTA's kerb lines and road markings around each. A picture carries a number: no stop code, no answer.
The key stays closed until all labels are written. ``open`` writes data/reference/stop_screen_labels_by_eye.csv: the stops with
their labels. ``score`` compares each fact, then puts the labelled facts into the rules
and counts how many answers stay the same. Turns, buses, passengers and speeds cannot be seen in a drawing and are not checked.
The labels come from an AI reviewer. That is not a site visit.
"""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import shapely

import stop_layout as sl
import stop_layout_check as lc
import stop_screen as ss

LABELLED = ss.REF / "stop_screen_labels_by_eye.csv"
KEY, SEED, N = "key_closed_until_labelled.csv", 20261226, 60
NEAR_M, NEAR_SHARE = 10.0, 0.1       # a distance agrees within 10 m or a tenth of it; fixed before the pictures were drawn
SEEN = 170.0                         # a line further ahead than this may lie outside the picture and is not compared
R = ss.load_rules()
LABELS = ("form", "give_way_box", "yellow_box", "bus_lane", "lanes", "room_m", "line_gap_m")


def sample(t, development, n=N, seed=SEED, skip=()):
    """n judged stops, half of them with at least one flag, in random order."""
    e = t[(t.left_out == "") & ~t.stop.isin(list(development)) & ~t.stop.isin(list(skip))].sort_values("stop")
    flagged = (e[list(ss.PROBLEMS)] == ss.YES).any(axis=1); rng = np.random.default_rng(seed)
    pick = pd.concat([g.sample(n // 2, random_state=int(rng.integers(2 ** 31))) for g in (e[flagged], e[~flagged])])
    pick = pick.sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)
    return pd.DataFrame({"number": np.arange(1, len(pick) + 1), "stop": pick.stop, "flagged": (pick[list(ss.PROBLEMS)] == ss.YES).any(axis=1)})


def draw_one(ax, layers, at, heading, along, side):
    """Kerb and markings around ``at``, turned so that the bus travels to the right."""
    a = np.radians(90 - heading); turn = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]); at = np.asarray(at, float); reach = max(map(abs, along)) + side
    for name in ("mark", "kerb"):
        layer = layers[name]
        for i in layer.tree.query(shapely.box(*(at - reach), *(at + reach))):
            q = (shapely.get_coordinates(layer.piece[i]) - at) @ turn.T; code = "" if name == "kerb" else layer.code[layer.src[i]]
            c = "k" if name == "kerb" else lc.COLOUR.get(code, "#8f7fd0"); ax.plot(q[:, 0], q[:, 1], "-", color=c, lw=1.7 if name == "kerb" else 1.1)
            m = (q[:, 0] > along[0]) & (q[:, 0] < along[1]) & (np.abs(q[:, 1]) < side)
            if code and m.any() and code not in ("F", "I", "M") and np.ptp(q[:, 0]) + np.ptp(q[:, 1]) > 4:
                ax.text(*q[np.flatnonzero(m)[m.sum() // 2]], code, fontsize=7, color=c)
    ax.plot(0, 0, "k+", ms=13, mew=1.6); ax.set_xlim(*along); ax.set_ylim(-side, side); ax.set_aspect("equal")
    ax.set_xticks(range(int(np.ceil(along[0] / 10)) * 10, along[1] + 1, 10)); ax.set_yticks(range(-side // 5 * 5 + 5, side, 5)); ax.tick_params(labelsize=6); ax.grid(alpha=.35, lw=.7)


def sheets(layers, items, folder, per=4, dpi=72):
    """items: (number, x, y, heading). Left: 75 m before to 65 m after the stop. Right: the road ahead."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    files = []
    for k in range(0, len(items), per):
        part = items[k:k + per]; fig, axs = plt.subplots(len(part), 2, figsize=(24, 4.2 * len(part)), squeeze=False, gridspec_kw={"width_ratios": [1.25, 1]})
        for (left, right), (number, x, y, heading) in zip(axs, part):
            draw_one(left, layers, (x, y), heading, (-75, 65), 20); draw_one(right, layers, (x, y), heading, (0, 200), 40); left.set_title(f"No. {number}", fontsize=11, loc="left")
        fig.tight_layout(pad=.4); f = Path(folder) / f"sheet_{k // per + 1:02d}.png"; fig.savefig(f, dpi=dpi); plt.close(fig); files.append(f)
    return files


def with_labels(r, label):
    """The input row of a stop with the facts read by eye in place of the computed ones. "cannot tell" keeps the computed fact."""
    told = {k: v for k, v in label.items() if k in LABELS and str(v) not in ("", "nan", "cannot tell")}; r = pd.Series({**r}, dtype=object)
    if "form" in told:
        r["stop_form"] = told["form"]
    if "give_way_box" in told:
        r["give_way_box"], r["give_way_line"] = told["give_way_box"], "no"
    if "yellow_box" in told:
        r["exit_box"] = told["yellow_box"]
    if "bus_lane" in told and (told["bus_lane"] == "yes") != ss.has_bus_lane(r):
        r["bus_lane"] = "normal" if told["bus_lane"] == "yes" else "none"
    if "lanes" in told:
        r["lanes"] = float(told["lanes"])
    if "room_m" in told:
        r["room_m"] = np.nan if told["room_m"] == "none" else float(told["room_m"])
    if "line_gap_m" in told and told["line_gap_m"] != "none" and r.junction_gap_m == r.signal_gap_m:       # the line ahead is the junction's
        r["junction_gap_m"] = float(told["line_gap_m"])
    return r


def agree(r, label):
    """{fact: agrees or not} for the facts that both the table and the label give."""
    fits = lambda v: ss.fits(float(v), R); out = {}; told = {k: str(label[k]) for k in LABELS if str(label[k]) not in ("", "nan", "cannot tell")}
    if "form" in told and r.stop_form in ("bay", "in-lane"):
        out["bay or in the lane"] = told["form"] == r.stop_form
    if "give_way_box" in told:
        out["give-way box"] = told["give_way_box"] == ("yes" if "yes" in (r.give_way_box, r.give_way_line) else "no")
    if "yellow_box" in told and r.stop_form == "bay" and r.exit_box in ("yes", "no"):
        out["yellow box at the bay exit"] = told["yellow_box"] == r.exit_box
    if "bus_lane" in told:
        out["bus lane at the stop"] = (told["bus_lane"] == "yes") == ss.has_bus_lane(r)
    if "lanes" in told and ss.known(r.lanes):
        out["lanes"] = float(told["lanes"]) == r.lanes
    if told.get("room_m", "none") != "none" and ss.known(r.room_m):
        out["buses that fit"] = fits(told["room_m"]) == ss.fits(r.room_m, R); out["length within 5 m"] = abs(float(told["room_m"]) - r.room_m) <= 5
    if "line_gap_m" in told:
        there, seen = ss.known(r.signal_gap_m) and r.signal_gap_m + r.front_m <= SEEN, told["line_gap_m"] != "none"
        if there or seen:
            out["distance to the signals"] = bool(there and seen and abs(float(told["line_gap_m"]) - r.signal_gap_m) <= max(NEAR_M, NEAR_SHARE * abs(r.signal_gap_m)))
    return out


def score(joined, labelled, advice):
    """``labelled``: number, stop, flagged when drawn (yes or no), the labels and a note."""
    d = labelled; rows = joined.set_index("stop", drop=False); facts, answers, wrong = [], [], []
    for x in d.to_dict("records"):
        r = rows.loc[x["stop"]]; f = agree(r, x); facts.append(f); before, after = ss.judge(r, R, advice), ss.judge(with_labels(r, x), R, advice)
        answers.append({p: (before[p], after[p]) for p in ss.PROBLEMS})
        bad = [k for k, ok in f.items() if not ok]; moved = [f"{title}: {before[p]} -> {after[p]}" for p, title in ss.PROBLEMS.items() if before[p] != after[p]]
        if bad or moved:
            wrong.append({"number": int(x["number"]), "stop": x["stop"], "facts": bad, "answers": moved, "note": x.get("note", "")})
    names = [n for n in ("bay or in the lane", "give-way box", "yellow box at the bay exit", "bus lane at the stop", "lanes", "buses that fit", "length within 5 m", "distance to the signals")]
    out = {"made_by": "python src/stop_screen_check.py score", "labelled_by": "an AI reviewer (Claude), from LTA's drawings; no site visit", "seed": SEED, "stops": len(d), "with_a_flag": int((d.flagged == "yes").sum()),
           "facts": {n: ss.share_with_interval(sum(f[n] for f in facts if n in f), sum(n in f for f in facts)) for n in names}, "answers_that_stay": {}}
    for p, title in ss.PROBLEMS.items():
        pairs = [a[p] for a in answers]; yes = [b == a for b, a in pairs if b == ss.YES]; other = [a != ss.YES for b, a in pairs if b != ss.YES]
        out["answers_that_stay"][title] = {"flagged": ss.share_with_interval(sum(yes), len(yes)), "not_flagged": ss.share_with_interval(sum(other), len(other))}
    whole = [all(b == a for b, a in v.values()) for v in answers]; out["stops_with_all_answers_unchanged"] = ss.share_with_interval(sum(whole), len(whole))
    return {**out, "differences": wrong}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("what", choices=["draw", "open", "score"]); p.add_argument("--folder", help="pictures, key and labels")
    p.add_argument("--tables", default=ss.OUT, help="folder of the committed tables and of stop_screen.csv"); p.add_argument("--skip", nargs="*", default=[]); p.add_argument("--labelled", default=LABELLED)
    p.add_argument("--layout", default=sl.ROOT / "outputs/stops_geo.csv", help="full layout table: the exact position and heading, for the pictures")
    p.add_argument("--geo", default=sl.ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=sl.ROOT / "data/processed/sgbus.duckdb"); a = p.parse_args(argv)
    if a.what == "draw":
        joined = ss.join_tables(a.tables); folder = Path(a.folder); folder.mkdir(parents=True, exist_ok=True)
        t = ss.read(Path(a.tables) / "stop_screen.csv"); t["left_out"] = t.left_out.fillna(""); key = sample(t, joined[joined.development == "yes"].stop, skip={c for f in a.skip for c in ss.read(f).stop})
        key.to_csv(folder / KEY, index=False); g = ss.read(a.layout).set_index("stop").loc[key.stop]
        files = sheets(lc.load(SimpleNamespace(geo=a.geo, db=a.db)), list(zip(key.number, g.x, g.y, g.heading_deg)), folder); print(f"{len(key)} stops on {len(files)} sheets in {folder}")
    elif a.what == "open":
        key = pd.read_csv(Path(a.folder) / KEY, dtype=str); key["flagged"] = key.flagged.map({"True": "yes", "False": "no"})
        key.merge(pd.read_csv(Path(a.folder) / "labels.csv", dtype=str, keep_default_na=False), on="number", validate="1:1").to_csv(a.labelled, index=False, lineterminator="\n")
    else:
        s = score(ss.join_tables(a.tables), pd.read_csv(a.labelled, dtype=str, keep_default_na=False), ss.load_measures()); s["screen_sha256"] = ss.sha(Path(a.tables) / "stop_screen.csv")
        (Path(a.tables) / "stop_screen_by_eye.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"); print(json.dumps({k: v for k, v in s.items() if k != "differences"}, indent=1)); return s


if __name__ == "__main__":
    main()
