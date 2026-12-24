"""The committed results of the stop screen follow from the committed tables, and the page and the README say the same.

These tests read outputs/ only: no raw files. The rules themselves are tested in test_stop_screen.py.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_screen as ss  # noqa: E402
import stop_screen_check as sc  # noqa: E402

OUT = ROOT / "outputs"


def j(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def text(name):
    return (ROOT / name).read_text(encoding="utf-8")


def same(a, b, where=""):
    """Equal, with room for the last digit of a figure."""
    if isinstance(a, dict):
        assert list(a) == list(b), where; [same(a[k], b[k], f"{where}/{k}") for k in a]
    elif isinstance(a, list):
        assert len(a) == len(b), where; [same(x, y, where) for x, y in zip(a, b)]
    elif isinstance(a, float):
        assert a == pytest.approx(b, abs=0.0011), where
    else:
        assert a == b, where


@pytest.fixture(scope="module")
def rebuilt(tmp_path_factory):
    out = tmp_path_factory.mktemp("screen")
    for name in ss.TABLES:
        (out / name).write_bytes((OUT / name).read_bytes())
    ss.main(["--out", str(out)]); return out


def test_the_committed_screen_follows_from_the_committed_tables(rebuilt):
    new, old = ss.read(rebuilt / "stop_screen.csv"), ss.read(OUT / "stop_screen.csv"); assert list(old) == list(ss.COLUMNS)
    pd.testing.assert_frame_equal(new, old, check_exact=False, rtol=0, atol=1e-6)


def test_the_committed_summary_follows_from_the_committed_tables(rebuilt):
    new, old = json.loads((rebuilt / "stop_screen_summary.json").read_text(encoding="utf-8")), j("stop_screen_summary.json"); same(new, old)
    assert old["result_sha256"] == ss.sha(OUT / "stop_screen.csv")
    for name, v in old["inputs"].items():
        assert v["sha256"] == ss.sha((OUT if name in ss.TABLES else ss.REF) / name), name


def test_the_committed_check_by_eye_follows_from_the_committed_labels():
    labelled = pd.read_csv(sc.LABELLED, dtype=str, keep_default_na=False); old = j("stop_screen_by_eye.json")
    assert len(labelled) == sc.N and (labelled.flagged == "yes").sum() == sc.N / 2 and old["screen_sha256"] == ss.sha(OUT / "stop_screen.csv")
    same(json.loads(json.dumps(sc.score(ss.join_tables(), labelled, ss.load_measures()))), {k: v for k, v in old.items() if k != "screen_sha256"})


def test_the_figures_of_the_facts_table_and_the_screen_agree():
    t, f = ss.read(OUT / "stop_screen.csv").set_index("stop"), ss.read(OUT / "stop_facts.csv").set_index("stop")
    pd.testing.assert_series_equal(f.spaces.reindex(t.index), t.fits_buses, check_names=False)
    assert len(t) == 5205 and t.index.is_monotonic_increasing and t.lat.between(1.2, 1.5).all() and t.lon.between(103.6, 104.1).all()


def test_reasons_are_plain_sentences():
    t = ss.read(OUT / "stop_screen.csv").fillna("")
    for p in ss.PROBLEMS:
        why, answer = t[f"{p}_why"], t[p]; assert ((why != "") == answer.isin(["yes", "cannot tell"])).all() and ((t[f"{p}_sure"] != "") == (answer == "yes")).all()
        assert sorted(t[f"{p}_rank"][answer == "yes"].astype(int)) == list(range(1, (answer == "yes").sum() + 1))
    flagged = (t[list(ss.PROBLEMS)] == "yes").any(axis=1); assert ((t.check_on_site != "") == flagged).all()
    for c in ("measures_why", "why_not_sure", "check_on_site", "also_seen", *(f"{p}_why" for p in ss.PROBLEMS)):
        said = t[c][t[c] != ""]; assert said.str.endswith((".", "?")).all() and not said.str.contains(r"nan|None|_|  |\binf\b", regex=True).any(), c


# ---------------------------------------------------------------- the page and the README
def n(v):
    return f"{v:,}"


def test_numbers_on_the_page():
    page, s, e = text("docs/STOP_SCREEN.md"), j("stop_screen_summary.json"), j("stop_screen_by_eye.json"); P, L, F, M, X = s["problems"], s["left_out"], s["stops_by_number_of_flags"], s["measures"], s["facts_shown_without_a_flag"]
    v1, v2, v3, v4 = s["checks"].values(); a = lambda k: f"{v2[k]['auc']:.2f} ({v2[k]['ci95'][0]:.2f} to {v2[k]['ci95'][1]:.2f})"; of = lambda k: f"{e['facts'][k]['yes']} of {e['facts'][k]['of']}"
    no_kerb = "LTA's drawings show no kerb at this stop"

    def has(what):
        assert what in page, f"not in docs/STOP_SCREEN.md: {what}"
    has(f"the {n(s['stops'])} bus stops"); has(f"{n(s['judged'])} stops were judged. {n(s['stops'] - s['judged'])} were left out: " + ", ".join([
        f"{L[no_kerb]} without a kerb in the drawings", f"{L['bus interchange or terminal']} interchanges and terminals",
        f"{L['at least half of the morning buses start or end their trip here']} where most buses start or end", f"{L['no public road within 45 m']} without a public road", f"{L['not in the bus network of September 2026']} not in the bus network."]))
    has(f"{n(s['stops_with_a_flag'])} stops have at least one flag: {n(F['1'])} have one, {n(F['2'])} two, {n(F['3'])} three and {n(F['4'])} all four.")
    for p in P.values():
        row = next(x for x in page.splitlines() if x.startswith(f"| **{p['problem'].capitalize()}** |"))
        assert row.endswith(f"| {n(p['yes'])} | {n(p['cannot tell'])} | {n(p['sure']['good'])} / {n(p['sure']['fair'])} / {n(p['sure']['look first'])} | {p['first_ten'][0]} |"), row
    near, short = P["near_signals"], P["too_short"]
    has(f"At {near['with_right_turning_buses']} of the {near['yes']} stops too close to signals"); has(f"{near['of_these_bays']} of these are bays."); has(f"{short['signs']['strong']} of the {n(short['yes'])} short stops are strong")
    has(f"{short['signs']['estimate']} rest on the estimate alone"); has(f"give-way box {n(M['Give-way box'])}, stop in the lane instead of the bay {M['Stop in the lane instead of the bay']}, yellow box at the bay exit {M['Yellow box at the bay exit']}, "
        f"bus goes first at the signals {M['Bus goes first at the signals']}, bus lane past the stop {M['Bus lane past the stop']}, close a gap in a bus lane {M['Close the gap in the bus lane']}.")
    has(f"a standing bus ({X['one lane too narrow to pass a standing bus']} stops), a shallow bay ({X['shallow bay']}), a bus lane that ends just after the stop ({X['bus lane ends just after the stop']}), "
        f"a stop just after a junction with signals ({X['stop just after a junction with signals']}).")
    has(f"about {n(v1['taskforce_stops'])} stops without any help"); has(f"{n(v1['yellow_box_counts_as_help'])} if a yellow box counts as help, {n(v1['yellow_box_ignored'])} if not"); has(f"LTA counted {v1['boxes_lta_counted']} give-way boxes and its map layer has {v1['boxes_in_the_layer']}")
    has(f"a box ({v2['buses_per_h']['treated']}) against bays without ({n(v2['buses_per_h']['others'])})"); has(f"Buses {a('buses_per_h')}, lanes {a('lanes')}, distance to signals {a('distance_to_signals_m')}, morning speed {a('speed_am_kmh')}")
    k, m = v3["flagged_of_listed"], v3["missed_by_reason"]; pc = lambda v: f"{100 * v:.0f}"
    has(f"{k['yes']} of {k['of']} are flagged as too close ({pc(k['share'])}%, 95% interval {pc(k['ci95'][0])} to {pc(k['ci95'][1])}%), against {pc(v3['flagged_of_all_with_signals_ahead']['share'])}% of all stops")
    far = "far enough by LTA's distance, "; has(f"{m[far + 'buses turn right']} are far enough by LTA's distance although buses turn right, at {m[far + 'no bus turns right in the peaks']} no bus turns right in the peaks, {m['left out']} was left out, {m['no junction with signals found']} has")
    assert sum(m.values()) == k["of"] - k["yes"]
    has(f"**Failed:** {v4['room_for_3_or_more']} of {v4['listed']} have room for 3 buses or more, {v4['room_for_3_or_more_counting_deep_tapers']} if deep tapers count")
    has(f"{e['stops']} random stops"); has(f"Bay or lane {of('bay or in the lane')}, give-way box {of('give-way box')}, yellow box {of('yellow box at the bay exit')}, bus lane {of('bus lane at the stop')}, lanes {of('lanes')}, "
        f"buses that fit {of('buses that fit')}, distance to signals {of('distance to the signals')}. All four answers stay the same at {e['stops_with_all_answers_unchanged']['yes']} of {e['stops_with_all_answers_unchanged']['of']} stops")
    k = j("schedule_check.json"); has(f"At {k['stops']} stops with live data, {100 * k['seen_over_scheduled']:.1f}% of the scheduled morning-peak buses were seen.")
    has(f"{n(P['slow_no_bus_lane']['cannot tell'])} stops have none"); has(f"{n(short['sure']['good'])} good, {short['sure']['fair']} fair, {short['sure']['look first']} look first |"); assert s["site_visits"] == 0; has("No stop has been visited yet.")


def test_limits_on_the_page_are_those_of_the_rules_file():
    page, R = text("docs/STOP_SCREEN.md"), {k: f"{v:g}" for k, v in ss.load_rules().items()}; three = lambda stem: " / ".join(R[f"{stem}_{i}"] for i in (1, 2, 3))
    for what in (f"| {three('before_bay_right')} m | {three('before_inlane_right')} m |", f"side road on the right | {R['before_bay_t_right_side']} m | {R['before_inlane_t_right_side']} m |", f"any other junction | {R['before_other_junction']} m | {R['before_other_junction']} m |",
                 f"{R['asks_2_from']}, {R['asks_3_from']}, {R['asks_4_from']} or {R['asks_5_from']} buses an hour ask for room for 2, 3, 4 or 5 buses", f"At least {100 * float(R['full_share']):g}% of the buses", f"At least {R['slow_lanes']} lanes, no bus lane at the stop, and morning traffic at least {R['slow_by']} km/h slower",
                 f"more than {R['pole_gap']} m apart", f"less than {R['shallow_bay']} m deep (no help", f"reads longer than {R['long_taper']} m", f"more than {R['people_per_bus']} people per bus", f"a yellow box within {R['box_just_past']} m past the taper", f"a shortfall under {R['near_design_distance']} m",
                 f"less than {R['near_next_size']} m too short", f"less than {100 * float(R['speed_cover']):g}% of the road", f"less the {R['standard_tapers']} m of LTA's standard tapers", f"at least {R['box_room']} m of road from the start of the exit taper", f"nearer than {three('yellow_box_within')} m for 1 / 2 / 3 lane changes |",
                 f"speed limit {R['inlane_speed']} km/h or less, {R['inlane_lanes']} lanes or more, no other road joins within {R['inlane_join']} m", f"ends or starts within {R['lane_reach']} m"):
        assert what in page, what


def test_numbers_in_the_readme():
    page, s, e = text("README.md"), j("stop_screen_summary.json"), j("stop_screen_by_eye.json"); P = s["problems"]; part = page.split("### Which bus stops need a look\n")[1].split("\n### ")[0]
    assert len(part.strip().splitlines()) <= 15 and f"checks {n(s['judged'])} street stops" in part and "no stop has been visited yet" in part
    assert [r.split("| ")[-1].strip(" |") for r in part.splitlines() if r.startswith("| ")][1:] == [n(P[p]["yes"]) for p in ss.PROBLEMS]
    k = e["stops_with_all_answers_unchanged"]; assert f"at {k['yes']} of {k['of']} stops labelled blind. The check against {s['checks']['V4 long stops (second-hand list)']['listed']} long stops failed" in part


def test_the_data_dictionary_lists_every_column_of_the_screen():
    assert "\n".join(f"| `{c}` | {m} | {u} |" for c, (m, u) in ss.COLUMNS.items()) in text("docs/DATA_DICTIONARY.md") and all(name in text("docs/DATA_DICTIONARY.md") for name in ss.TABLES)
