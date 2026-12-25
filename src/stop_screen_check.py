"""Check by eye, blind: do the drawings show the facts that the flags of stop_screen.py rest on?

    python src/stop_screen_check.py draw  --folder <folder> --key-folder <other folder> [--second] [--skip <csv with a column stop>]
    python src/stop_screen_check.py open  --folder <folder> --key-folder <other folder> [--second]    # joins the key to the final labels.csv
    python src/stop_screen_check.py score [--second]                                                  # outputs/stop_screen_by_eye.json or _2.json

Two samples, both drawn with a fixed seed from judged stops that were not used to build the reading rules:
  first (check V5)    60 stops, half with a flag and half without
  second (check V6)   60 stops from those where the first sample had almost none: 12 each with a bus priority box, a yellow box at the bay exit, a
                      bus lane, room for two or more buses, and a distance to the signals within 15 m of a limit

``draw`` draws LTA's kerb lines and road markings around each stop. A picture carries a number: no stop code, no answer. Beside the pictures it
writes an empty sheet, labels.csv, and the rules for filling it in; the key goes to its own folder and stays closed until all labels are
written. ``open`` writes the stops with their labels to data/reference/. ``score`` compares each fact, then puts the labelled facts into the rules
and counts how many answers stay the same. Where the stop is and which way the bus runs come from the layout table, so a drawing cannot check
them. Turns, buses, passengers and speeds cannot be seen either. The labels come from AI agents. That is not a site visit.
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

KEY, SEED, N = "key_closed_until_labelled.csv", 20261226, 60
SECOND_SEED, NEAR_LIMIT = 20261227, 15.0                    # the second sample; how near to a limit of "too close to signals" its last group lies
WHO = {False: "the same AI agent that wrote the screen, from numbered drawings without stop codes or answers; no site visit",
       True: "an AI agent that did not write the screen, from numbered drawings without stop codes or answers; no site visit"}
LABELLED = {False: ss.REF / "stop_screen_labels_by_eye.csv", True: ss.REF / "stop_screen_labels_by_eye_2.csv"}
RESULT = {False: "stop_screen_by_eye.json", True: "stop_screen_by_eye_2.json"}
NEAR_M, NEAR_SHARE = 10.0, 0.1       # a distance agrees within 10 m or a tenth of it; fixed before the pictures were drawn
SEEN = 170.0                         # a line further ahead than this may lie outside the picture; it is compared only when the label gives one
R = ss.load_rules()
LABELS = ("form", "give_way_box", "yellow_box", "bus_lane", "lanes", "room_m", "line_gap_m")


def sample(t, development, n=N, seed=SEED, skip=()):
    """n judged stops, half of them with at least one flag, in random order."""
    e = t[(t.left_out == "") & ~t.stop.isin(list(development)) & ~t.stop.isin(list(skip))].sort_values("stop")
    flagged = (e[list(ss.PROBLEMS)] == ss.YES).any(axis=1); rng = np.random.default_rng(seed)
    pick = pd.concat([g.sample(n // 2, random_state=int(rng.integers(2 ** 31))) for g in (e[flagged], e[~flagged])])
    pick = pick.sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)
    return pd.DataFrame({"number": np.arange(1, len(pick) + 1), "stop": pick.stop, "flagged": (pick[list(ss.PROBLEMS)] == ss.YES).any(axis=1)})


def groups(joined):
    """The five groups of the second sample: {name: is the stop in it}."""
    def near(r):
        need = ss.design_distances(r, R)[0 if ss.turns_right(r) else 1]; return ss.known(r.junction_gap_m) and any(abs(r.junction_gap_m - v) <= NEAR_LIMIT for v in need)
    j = joined; return {"bus priority box": (j.give_way_box == ss.YES) | (j.give_way_line == ss.YES), "yellow box at the bay exit": j.exit_box == ss.YES, "bus lane": pd.Series([ss.has_bus_lane(r) for r in j.itertuples()], j.index),
                        "room for two or more buses": j.room_m >= R["fits_2_from"], "near a limit of the distance to signals": pd.Series([near(r) for _, r in j.iterrows()], j.index)}


def second_sample(t, joined, skip=(), each=12, seed=SECOND_SEED):
    """``each`` judged stops of every group, none twice, in random order. ``t``: the screen."""
    j = joined[joined.stop.isin(t.stop[t.left_out == ""]) & (joined.development != ss.YES) & ~joined.stop.isin(list(skip))].sort_values("stop"); rng = np.random.default_rng(seed); taken, pick = set(), []
    for name, inside in groups(j).items():
        g = j[inside & ~j.stop.isin(taken)].sample(each, random_state=int(rng.integers(2 ** 31))).stop; taken |= set(g); pick += [(s, name) for s in g]
    pick = pd.DataFrame(pick, columns=["stop", "group"]).sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True); flagged = t.set_index("stop")[list(ss.PROBLEMS)].eq(ss.YES).any(axis=1)
    return pd.DataFrame({"number": np.arange(1, len(pick) + 1), "stop": pick.stop, "flagged": pick.stop.map(flagged).astype(bool), "group": pick.group})


RULES = """How to fill in labels.csv. One line per picture, by its number. Please do not look up which stops these are.

Each picture has two parts. Left: 75 m before to 65 m after the stop. Right: 200 m of road ahead. The bus travels from left to right and keeps to
the left, so its kerb is the upper one. The cross marks the stop. One square is 10 m long and 5 m high. Black: kerb. Coloured: road markings, with
LTA's code beside them where there is room:
  A, B, C, E (purple, blue A)      lines between lanes            F        centre line of a two-way road
  S, G, L (yellow, orange)         yellow outline of a stop, drawn as a box
  L, A1, A3 (orange)               line of a bus lane             Q, Q1, Q2, A6 (red)    line of a full-day bus lane
  Y, D1 (green)                    bus priority box for buses and its lines
  N (light brown)                  crossed yellow box: keep clear
  J (pink), M (grey, no letter)    stop line where it runs across the lanes; ignore it where it runs along the road
  A4 (green-blue)                  dotted lines of a pedestrian crossing with signals
  D (pink)                         give-way line: at the mouth of a side road, or just before a bus priority box for buses
Ignore all other codes.

form          bay: the kerb at the cross steps back 2 m or more behind the edge of the through lane, and returns. in-lane: it does not.
give_way_box  yes: a green line (Y or D1) lies beside the way out of the stop. Else no.
yellow_box    bays only: yes: a crossed box (N) lies in the lane next to the bay, beside the slanted way out. A box that starts after the way out is no.
bus_lane      yes: a bus lane line runs along the road beside the cross, about one lane from the edge. A yellow line on the kerb itself is none.
lanes         number of lanes in the direction of the bus at the cross; the bay does not count.
room_m        metres. Bay: the flat, deepest part only, without the slanted ends. In-lane: length of the yellow outline; none where there is no outline.
line_gap_m    metres from the front of the stop to the first stop line of traffic signals ahead (a stop line with crossing lines behind it, or crossing
              lines alone). Front: end of the slanted way out of a bay, front of the yellow outline, else the cross. Below 0 when the line lies before
              that front. none: no such line in the right-hand part.
note          anything odd, in a few words.
Write "cannot tell" where the drawing does not show it. Leave yellow_box empty for a stop in the lane. The labels are final before the key is opened.
"""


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


def with_labels(r, label, none_counts=False):
    """The input row of a stop with the facts read by eye in place of the computed ones. "cannot tell" keeps the computed fact. So does "none" for the
    distance to the signals, because the reader may have overlooked the line; with ``none_counts`` it means that no signals lie within the picture."""
    told = {k: v for k, v in label.items() if k in LABELS and str(v) not in ("", "nan", "cannot tell")}; r = pd.Series({**r}, dtype=object)
    if "form" in told:
        r["stop_form"] = told["form"]
    if "give_way_box" in told:
        r["give_way_box"], r["give_way_line"] = told["give_way_box"], "no"; r["exit_paint"] = without(r.exit_paint, "a bus priority box", "give-way lines")
    if "yellow_box" in told:
        r["exit_box"] = told["yellow_box"]; r["exit_paint"] = without(r.exit_paint, "a yellow box")
    if "bus_lane" in told and (told["bus_lane"] == "yes") != ss.has_bus_lane(r):
        r["bus_lane"] = "normal" if told["bus_lane"] == "yes" else "none"
    if "bus_lane" in told:
        r["lane_paint"] = "no"
    if "lanes" in told:
        r["lanes"] = float(told["lanes"])
    if "room_m" in told:
        r["room_m"] = np.nan if told["room_m"] == "none" else float(told["room_m"])
    if "line_gap_m" in told and told["line_gap_m"] != "none" and r.junction_gap_m == r.signal_gap_m:       # the line ahead is the junction's
        r["junction_gap_m"] = r["signal_gap_m"] = float(told["line_gap_m"])
    if none_counts and told.get("line_gap_m") == "none" and r.junction_gap_m == r.signal_gap_m and r.signal_gap_m + r.front_m <= SEEN:
        r["junction_gap_m"] = r["signal_gap_m"] = np.nan; r["signals_by_eye"] = ""
    return r


def without(paint, *names):
    """What the second look at the drawing found, less what the reader was asked about."""
    return "; ".join(v for v in str(paint).split("; ") if v not in names) if ss.known(paint) else paint


def agree(r, label):
    """{fact: agrees or not} for the facts that both the table and the label give."""
    fits = lambda v: ss.fits(float(v), R); out = {}; told = {k: str(label[k]) for k in LABELS if str(label[k]) not in ("", "nan", "cannot tell")}
    if "form" in told and r.stop_form in ("bay", "in-lane"):
        out["bay or in the lane"] = told["form"] == r.stop_form
    if "give_way_box" in told:
        out["bus priority box"] = told["give_way_box"] == ("yes" if "yes" in (r.give_way_box, r.give_way_line) else "no")
    if "yellow_box" in told and r.stop_form == "bay" and r.exit_box in ("yes", "no"):
        out["yellow box at the bay exit"] = told["yellow_box"] == r.exit_box
    if "bus_lane" in told:
        out["bus lane at the stop"] = (told["bus_lane"] == "yes") == ss.has_bus_lane(r)
    if "lanes" in told and ss.known(r.lanes):
        out["lanes"] = float(told["lanes"]) == r.lanes
    if told.get("room_m", "none") != "none" and ss.known(r.room_m):
        out["buses that fit"] = fits(told["room_m"]) == ss.fits(r.room_m, R); out["length within 5 m"] = abs(float(told["room_m"]) - r.room_m) <= 5
    if "line_gap_m" in told:
        there, seen = ss.known(r.signal_gap_m), told["line_gap_m"] != "none"
        if seen or there and r.signal_gap_m + r.front_m <= SEEN:
            out["distance to the signals"] = bool(there and seen and abs(float(told["line_gap_m"]) - r.signal_gap_m) <= max(NEAR_M, NEAR_SHARE * abs(r.signal_gap_m)))
    return out


def with_the_thing(labels):
    """How many labels say that there is something to be read wrongly: 60 right answers mean little where only one stop has a box."""
    metres = pd.to_numeric(labels.room_m, errors="coerce")
    return {**{name: int((labels[c] == "yes").sum()) for name, c in (("bus priority box", "give_way_box"), ("yellow box at the bay exit", "yellow_box"), ("bus lane at the stop", "bus_lane"))}, "room for two or more buses": int((metres >= R["fits_2_from"]).sum())}


def score(joined, labelled, advice, second=False):
    """``labelled``: number, stop, flagged when drawn (yes or no), the labels and a note."""
    d = labelled; rows = joined.set_index("stop", drop=False); facts, answers, wrong, strict = [], [], [], []
    for x in d.to_dict("records"):
        r = rows.loc[x["stop"]]; f = agree(r, x); facts.append(f); before, after = ss.judge(r, R, advice), ss.judge(with_labels(r, x), R, advice)
        answers.append({p: (before[p], after[p]) for p in ss.PROBLEMS}); hard = ss.judge(with_labels(r, x, True), R, advice); strict.append({p: (before[p], hard[p]) for p in ss.PROBLEMS})
        bad = [k for k, ok in f.items() if not ok]; moved = [f"{title}: {before[p]} -> {after[p]}" for p, title in ss.PROBLEMS.items() if before[p] != after[p]]
        if bad or moved:
            wrong.append({"number": int(x["number"]), "stop": x["stop"], "facts": bad, "answers": moved, "note": x.get("note", "")})
    names = [n for n in ("bay or in the lane", "bus priority box", "yellow box at the bay exit", "bus lane at the stop", "lanes", "buses that fit", "length within 5 m", "distance to the signals")]
    out = {"made_by": "python src/stop_screen_check.py score" + " --second" * second, "labelled_by": WHO[second], "seed": SECOND_SEED if second else SEED, "stops": len(d), "with_a_flag_when_drawn": int((d.flagged == "yes").sum()),
           "labels_that_say_yes": with_the_thing(d),
           "facts": {n: ss.share_with_interval(sum(f[n] for f in facts if n in f), sum(n in f for f in facts)) for n in names}, "answers_that_stay": {}}
    for p, title in ss.PROBLEMS.items():
        pairs = [a[p] for a in answers]; yes = [b == a for b, a in pairs if b == ss.YES]; other = [a != ss.YES for b, a in pairs if b != ss.YES]
        out["answers_that_stay"][title] = {"flagged": ss.share_with_interval(sum(yes), len(yes)), "not_flagged": ss.share_with_interval(sum(other), len(other))}
    whole = [all(b == a for b, a in v.values()) for v in answers]; out["stops_with_all_answers_unchanged"] = ss.share_with_interval(sum(whole), len(whole))
    again = [v for s in strict for v in s.values()]; same = [all(b == a for b, a in v.values()) for v in strict]                       # "no stop line seen" taken at its word
    out["if_no_line_seen_means_none"] = {"stops_with_all_answers_unchanged": ss.share_with_interval(sum(same), len(same)), "yes_answers_that_stay": ss.share_with_interval(sum(b == a for b, a in again if b == ss.YES), sum(b == ss.YES for b, _ in again))}
    return {**out, "differences": wrong}


def line_for_the_page(s):
    """The counts of a check as docs/STOP_SCREEN.md gives them; a test compares the two."""
    f, has, k = s["facts"], s["labels_that_say_yes"], s["stops_with_all_answers_unchanged"]; of = lambda name: f"{f[name]['yes']} of {f[name]['of']}"
    some = lambda name, what="one": f"({'only ' * (has[name] < 5)}{has[name]} {'has' if has[name] == 1 else 'have'} {what})"
    return (f"Bay or lane {of('bay or in the lane')}; bus priority box {of('bus priority box')} {some('bus priority box')}; yellow box {of('yellow box at the bay exit')} {some('yellow box at the bay exit')}; "
            f"bus lane {of('bus lane at the stop')} {some('bus lane at the stop')}; lanes {of('lanes')}; buses that fit {of('buses that fit')} {some('room for two or more buses', 'room for two or more')}; "
            f"distance to signals {of('distance to the signals')}. All four answers stay the same at {k['yes']} of {k['of']} stops")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("what", choices=["draw", "open", "score"]); p.add_argument("--folder", help="pictures and labels"); p.add_argument("--key-folder", help="where the key goes; not the folder of the pictures")
    p.add_argument("--second", action="store_true", help="the second sample, check V6"); p.add_argument("--tables", default=ss.OUT, help="folder of the committed tables and of stop_screen.csv"); p.add_argument("--skip", nargs="*", default=[]); p.add_argument("--labelled")
    p.add_argument("--layout", default=sl.ROOT / "outputs/stops_geo.csv", help="full layout table: the exact position and heading, for the pictures")
    p.add_argument("--geo", default=sl.ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=sl.ROOT / "data/processed/sgbus.duckdb"); a = p.parse_args(argv); labelled = Path(a.labelled or LABELLED[a.second])
    if a.what != "score" and (not a.folder or not a.key_folder or Path(a.folder).resolve() == Path(a.key_folder).resolve()):
        p.error("give --folder for the pictures and another --key-folder for the key")
    if a.what == "draw":
        joined = ss.join_tables(a.tables); folder, keys = Path(a.folder), Path(a.key_folder); [f.mkdir(parents=True, exist_ok=True) for f in (folder, keys)]
        t = ss.read(Path(a.tables) / "stop_screen.csv"); t["left_out"] = t.left_out.fillna(""); skip = {c for f in a.skip for c in ss.read(f).stop}
        key = second_sample(t, joined, skip) if a.second else sample(t, joined[joined.development == "yes"].stop, skip=skip)
        key.to_csv(keys / KEY, index=False); g = ss.read(a.layout).set_index("stop").loc[key.stop]
        pd.DataFrame({"number": key.number, **{c: "" for c in (*LABELS, "note")}}).to_csv(folder / "labels.csv", index=False, lineterminator="\n"); (folder / "labelling_rules.txt").write_text(RULES, encoding="utf-8", newline="\n")
        files = sheets(lc.load(SimpleNamespace(geo=a.geo, db=a.db)), list(zip(key.number, g.x, g.y, g.heading_deg)), folder); print(f"{len(key)} stops on {len(files)} sheets in {folder}")
    elif a.what == "open":
        key = pd.read_csv(Path(a.key_folder) / KEY, dtype=str); key["flagged"] = key.flagged.map({"True": "yes", "False": "no"})
        key.merge(pd.read_csv(Path(a.folder) / "labels.csv", dtype=str, keep_default_na=False), on="number", validate="1:1").to_csv(labelled, index=False, lineterminator="\n")
    else:
        s = score(ss.join_tables(a.tables), pd.read_csv(labelled, dtype=str, keep_default_na=False), ss.load_measures(), a.second); s["screen_sha256"] = ss.sha(Path(a.tables) / "stop_screen.csv")
        (Path(a.tables) / RESULT[a.second]).write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"); print(json.dumps({k: v for k, v in s.items() if k != "differences"}, indent=1)); print(line_for_the_page(s)); return s


if __name__ == "__main__":
    main()
