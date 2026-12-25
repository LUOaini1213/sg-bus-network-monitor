"""The committed results of the stop screen follow from the committed tables, and the page and the README say the same.

These tests read outputs/ only: no raw files. The rules themselves are tested in test_stop_screen.py.
"""
import hashlib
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
    for name in (*ss.TABLES, ss.PAINT):
        (out / name).write_bytes((OUT / name).read_bytes())
    ss.main(["--out", str(out)]); return out


def test_the_committed_screen_follows_from_the_committed_tables(rebuilt):
    new, old = ss.read(rebuilt / "stop_screen.csv"), ss.read(OUT / "stop_screen.csv"); assert list(old) == list(ss.COLUMNS)
    pd.testing.assert_frame_equal(new, old, check_exact=False, rtol=0, atol=1e-6)


def test_the_committed_summary_follows_from_the_committed_tables(rebuilt):
    new, old = json.loads((rebuilt / "stop_screen_summary.json").read_text(encoding="utf-8")), j("stop_screen_summary.json"); same(new, old)
    assert old["result_sha256"] == ss.sha(OUT / "stop_screen.csv")
    for name, v in old["inputs"].items():
        assert v["sha256"] == ss.sha((OUT if name in (*ss.TABLES, ss.PAINT) else ss.REF) / name), name


@pytest.mark.parametrize("second", [False, True])
def test_the_committed_check_by_eye_follows_from_the_committed_labels(second):
    there = sc.LABELLED[second].exists(); assert there == (OUT / sc.RESULT[second]).exists() and (there or second), "labels and result belong together"
    if not there:                                                       # the second sample waits for its reader; the page has to say so
        assert "**Not labelled yet.**" in next(x for x in text("docs/STOP_SCREEN.md").splitlines() if x.startswith("| V6.")); return
    labelled = pd.read_csv(sc.LABELLED[second], dtype=str, keep_default_na=False); old = j(sc.RESULT[second]); assert len(labelled) == sc.N and old["screen_sha256"] == ss.sha(OUT / "stop_screen.csv") and (second or (labelled.flagged == "yes").sum() == sc.N / 2)
    same(json.loads(json.dumps(sc.score(ss.join_tables(), labelled, ss.load_measures(), second))), {k: v for k, v in old.items() if k != "screen_sha256"})
    assert sc.line_for_the_page(old) in next(x for x in text("docs/STOP_SCREEN.md").splitlines() if x.startswith("| V6." if second else "| V5."))


def test_the_labels_of_the_second_sample_are_those_that_were_closed_before_the_key_was_opened():
    d = pd.read_csv(sc.LABELLED[True], dtype=str, keep_default_na=False); sheet = d.drop(columns=["stop", "flagged", "group"]).to_csv(index=False, lineterminator="\n").encode("utf-8")
    assert hashlib.sha256(sheet).hexdigest() in text("docs/DATA_DICTIONARY.md") and list(d.number.astype(int)) == list(range(1, 61)) and (d.groupby("group").size() == 12).all()


def test_what_the_page_says_about_the_second_sample():
    e = j(sc.RESULT[True]); row = next(x for x in text("docs/STOP_SCREEN.md").splitlines() if x.startswith("| V6.")); d = pd.read_csv(sc.LABELLED[True], dtype=str, keep_default_na=False).set_index("stop"); f = ss.read(OUT / "stop_facts.csv").set_index("stop")
    yes = [v["flagged"] for v in e["answers_that_stay"].values()]; new = sum(v["not_flagged"]["of"] - v["not_flagged"]["yes"] for v in e["answers_that_stay"].values())
    assert f"Of {sum(v['of'] for v in yes)} \"yes\" answers {sum(v['yes'] for v in yes)} stay \"yes\", and {new} new one appears" in row
    k = e["if_no_line_seen_means_none"]; assert f"\"none\" gives {k['stops_with_all_answers_unchanged']['yes']} of {k['stops_with_all_answers_unchanged']['of']} stops and {k['yes_answers_that_stay']['yes']} of {k['yes_answers_that_stay']['of']} \"yes\" answers" in row
    t = ss.read(OUT / "stop_screen.csv").set_index("stop"); assert f"only {(t.no_help_out[d.index] == 'yes').sum()} of the 60 stops were flagged for no help" in row
    other = [x["stop"] for x in e["differences"] if "buses that fit" in x["facts"]]; assert f"At all {len(other)} stops where another number of buses fits, the reader saw less room" in row and all(float(d.room_m[s]) < f.room_m[s] for s in other)


def test_the_figures_of_the_facts_table_and_the_screen_agree():
    t, f = ss.read(OUT / "stop_screen.csv").set_index("stop"), ss.read(OUT / "stop_facts.csv").set_index("stop")
    pd.testing.assert_series_equal(f.spaces.reindex(t.index), t.fits_buses, check_names=False)
    assert len(t) == 5205 and t.index.is_monotonic_increasing and t.lat.between(1.2, 1.5).all() and t.lon.between(103.6, 104.1).all()


def test_reasons_are_plain_sentences():
    t = ss.read(OUT / "stop_screen.csv").fillna(""); assert set(t.too_short) == {"yes", "no", "cannot tell", "left out", "our estimate only"} and all(set(t[p]) == {"yes", "no", "cannot tell", "left out"} for p in ss.PROBLEMS if p != "too_short")
    for p in ss.PROBLEMS:
        why, answer = t[f"{p}_why"], t[p]; assert ((why != "") == answer.isin(["yes", "cannot tell", "our estimate only"])).all() and ((t[f"{p}_sure"] != "") == answer.isin(["yes", "our estimate only"])).all()
        assert sorted(t[f"{p}_rank"][answer == "yes"].astype(int)) == list(range(1, (answer == "yes").sum() + 1)) and (t[f"{p}_rank"][answer != "yes"] == "").all()
    flagged = (t[list(ss.PROBLEMS)] == "yes").any(axis=1); assert ((t.check_on_site != "") == (flagged | (t.too_short == "our estimate only") | (t.no_help_out_why + t.slow_no_bus_lane_why).str.contains("Look at this first"))).all() and not (t.measures != "")[~flagged].any()
    assert ((t.measures != "") | (t.not_suggested != ""))[t[["no_help_out", "too_short", "slow_no_bus_lane"]].eq("yes").any(axis=1)].all()                    # a measure, or why none
    for c in ("measures_why", "measures_against", "not_suggested", "why_not_sure", "check_on_site", "also_seen", *(f"{p}_why" for p in ss.PROBLEMS)):
        said = t[c][t[c] != ""]; assert said.str.endswith((".", "?")).all() and not said.str.contains(r"nan|None|_|  |\binf\b|\.\.", regex=True).any(), c


def test_no_answer_is_stronger_than_the_data():
    """The rules of the second round, on the real stops."""
    t = ss.read(OUT / "stop_screen.csv"); num = lambda c: t[c].astype(float); assert "clear" not in set(t.too_short_sure.dropna())
    steps = t.check_on_site.dropna().str.findall(r"(?:^| )([1-9])\. (?=[A-Z])"); assert steps.map(lambda v: v == [str(i) for i in range(1, len(v) + 1)] and 1 <= len(v) <= 5).all()
    has = lambda m: t.measures.fillna("").str.split("; ").map(lambda v: m in v); assert (num("speed_limit_kmh")[has("Bus priority box")] <= 60).all() and (num("buses_per_h")[t.measures.notna()] >= 10).all()
    assert (num("short_by_m")[has("Move the stop")] >= 10).all() and (t.too_short[has("Longer stop") | has("Share the services between two stops")] == "yes").all() and (num("buses_per_h")[has("Bus lane past the stop") | has("Close the gap in the bus lane")] >= 30).all()
    lane = has("Stop in the lane instead of the bay"); assert not ((num("buses_per_h") >= 40) & (num("lanes") <= 2) & lane).any() and (num("crossing_after_m")[has("Bus priority box") | has("Yellow box at the bay exit")].dropna() >= 2).all()
    assert (num("finds_full_share")[t.too_short_sure == "some doubt"] < 0.5).all() and t.too_short_why.dropna().str.extract(r"about (\d+)% of the buses")[0].dropna().astype(int).between(5, 50).all()


def test_known_stops_have_the_answers_that_the_reviews_and_the_drawings_give():
    t = ss.read(OUT / "stop_screen.csv").set_index("stop"); a = t.near_signals
    assert (a[["58141", "67021", "09179"]] == "yes").all() and a["40101"] == "cannot tell" and a["84201"] == a["53179"] == a["22361"] == a["12111"] == a["78091"] == "no" and a["16081"] == a["10519"] == "cannot tell"       # junctions that were missed; right-turn lanes; bay or not
    for s in ("52129", "76191", "28211", "28461"):
        assert "A pedestrian crossing with signals is" in t.also_seen[s] and "Bus priority box" not in str(t.measures[s]).split("; "), s
    assert "temporary stop" in t.also_seen["17171"] and "LTA announced full-day bus lanes" in t.why_not_sure["28211"] and "LTA announced" not in t.also_seen["28211"] and t.slow_no_bus_lane_sure["28211"] == t.too_short_sure["28211"] == "check the data first"
    assert "another road joins" in t.not_suggested["52129"] and t.lanes["52129"] == 1 and t.lanes_osm["52129"] == 2


def test_the_stops_that_the_third_round_is_about():
    """Named by two reviews, 25 December 2026."""
    t = ss.read(OUT / "stop_screen.csv").set_index("stop"); hubs = [s for s in ss.by_stop("bus_hub_stops_second_hand.csv") if s in t.index]
    assert set(t.near_signals[["52361", "17239", "63399", "44079", "20259", "30091", "82111"]]) == {"cannot tell"} and t.near_signals_why[["52361", "30091"]].str.contains("may not need to change lanes").all()                    # every lane turns right
    assert set(t.near_signals[["21389", "10061", "01629", "46571", "67051", "04223", "29029"]]) == {"cannot tell"} and t.near_signals_why[["21389", "10061"]].str.contains("That cannot be right").all() and t.no_help_out_sure["21389"] == "check the data first"
    assert t.near_signals["07111"] == "yes" and "Read in another way, the stop line lies 16 m ahead." in t.why_not_sure["07111"]
    listed = t.loc[hubs]; short = listed[listed.too_short.isin(["yes", "our estimate only"])]; assert (short.too_short == "yes").sum() == 12 and (short.too_short_sure == "check the data first").all() and short.why_not_sure.str.contains("fan website").all()
    assert not (t.also_seen.fillna("") + " " + t.why_not_sure.fillna("")).map(lambda v: any(v.count(x) > 1 for x in v.split(". ") if len(x) > 40)).any() and "speeds may belong to the road next to it" in t.also_seen["52071"]


def test_distances_along_the_road_are_whole_metres():
    t = ss.read(OUT / "stop_screen.csv").fillna(""); said = " ".join(t[c].str.cat(sep=" ") for c in (*(f"{p}_why" for p in ss.PROBLEMS), "measures_why", "not_suggested", "check_on_site")); import re
    assert not re.search(r"\d\.\d m (?:before|after|past|ahead|short|long|further|in the drawing|to )", said) and re.search(r"set back \d\.\d m,", said)


def test_every_signal_that_only_one_table_takes_for_a_junction_was_looked_at():
    R = ss.load_rules(); rows = ss.join_tables(); judged = rows[[ss.left_out(r, R) == "" for r in rows.itertuples()]]; looks = ss.by_stop("stop_junctions_by_eye.csv")
    assert not (judged.signals_by_eye == "not looked at").any() and set(judged.stop[judged.signals_by_eye != ""]) == set(looks) and len(looks) == 49
    assert all(v["decision"] in ("junction", "crossing only", "cannot tell") and v["seen"] and (v["ways_out"] != "") == (v["decision"] == "junction") for v in looks.values())


def test_figures_quoted_in_the_rows_are_counted_from_the_tables():
    R, s = ss.load_rules(), j("stop_screen_summary.json"); v = s["checks"]["V2 bays with a bus priority box against bays without"]["boxes_by_speed_limit"]["above_60"]
    assert (R["fast_bays"], R["fast_bays_with_box"], R["bus_lane_usual"]) == (v["bays"], v["with_a_box"], int(s["bus_lane_stops_have_at_least"]))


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
        assert row.endswith(f"| {n(p['yes'])} | {n(p['more_than_40_buses'])} | {n(p['cannot tell'])} | " + " / ".join(n(p["sure"][k]) for k in ("clear", "some doubt", "check the data first")) + f" | {p['first_ten'][0]} |"), row
    near, short = P["near_signals"], P["too_short"]; only = short["our_estimate_only"]; eyes = near["signals_looked_at_by_eye"]; R = ss.load_rules()
    has(f"the {near['with_right_turning_buses']} of the {near['yes']} stops too close to signals where buses turn right"); has(f"{near['of_these_bays']} of these are bays.")
    has(f"at {n(only['stops'])} more stops ({only['bays']} bays, {only['stops'] - only['bays']} stops in the lane)"); has(f"at least {100 * R['full_share']:.0f}% of the buses find the stop full. That is no flag.")
    has(f"{n(only['at_the_low_end']['our_estimate_only'])} stops with all times at the low end of their range, {n(only['at_the_high_end']['our_estimate_only'])} at the high end")
    wide = X["of these with a centre line to cross"]; has(f"without crossing the centre line ({wide} stops) or at all ({X['one lane too narrow to pass a standing bus'] - wide}); a shallow bay ({X['shallow bay']}); a bus lane that ends just after the stop ({X['bus lane ends just after the stop']}); "
        f"a stop just after a junction with signals ({X['stop just after a junction with signals']}).")
    has(f"at {X['pedestrian crossing with signals near the way out']} stops a crossing with signals lies beside the way out or less than {R['crossing_near']:.0f} m after it"); assert len(M) == 9
    for name, count in M.items():
        assert next(x for x in page.splitlines() if x.startswith(f"| {name} |")).startswith(f"| {name} | {n(count)} |"), name
    slow, fast = v2["boxes_by_speed_limit"]["up_to_60"], v2["boxes_by_speed_limit"]["above_60"]; has(f"a box at {fast['with_a_box']} of {fast['bays']} bays with a speed limit above {R['box_speed']:.0f} km/h, and at {slow['with_a_box']} of {n(slow['bays'])} with a lower one")
    has(f"have {int(s['bus_lane_stops_have_at_least'])} or more buses an hour"); has(f"{sum(eyes.values())} stops the two tables disagreed"); has(f"{eyes['junction']} junctions, {eyes['crossing only']} pedestrian crossings only, {eyes['cannot tell']} that cannot be told")
    has(f"about {n(v1['taskforce_stops'])} stops without any help"); has(f"{n(v1['yellow_box_counts_as_help'])} if a yellow box counts as help, {n(v1['yellow_box_ignored'])} if not"); has(f"LTA counted {v1['boxes_lta_counted']} bus priority boxes and its map layer has {v1['boxes_in_the_layer']}")
    has(f"a box ({v2['buses_per_h']['treated']}) against bays without ({n(v2['buses_per_h']['others'])})"); has(f"Buses {a('buses_per_h')}, lanes {a('lanes')}, distance to signals {a('distance_to_signals_m')}, morning speed {a('speed_am_kmh')}, speed limit {a('speed_limit_kmh')}")
    k = v3["flagged_of_listed"]; pc = lambda v: f"{100 * v:.0f}"; assert sum(v3["missed_by_reason"].values()) == k["of"] - k["yes"] == len(v3["missed"])
    has(f"Flagged {k['yes']} of {k['of']} ({pc(k['share'])}%, 95% interval {pc(k['ci95'][0])} to {pc(k['ci95'][1])}%), more than the {pc(v3['flagged_of_all_with_signals_ahead']['share'])}% elsewhere. "
        f"But no bus turns right in the peaks at {k['yes'] - v3['of_the_flagged_with_right_turning_buses']} of these {k['yes']}, and the screen names a B-signal at {v3['listed_where_the_screen_names_a_b_signal']} of the {k['of']}")
    has(f"**Failed:** {v4['room_for_3_or_more']} of {v4['listed']} have room for 3 buses or more, {v4['room_for_3_or_more_counting_deep_tapers']} if deep tapers count")
    L2 = s["second_look_at_the_drawings"]; w = lambda k: f"{L2[k]['seen_again']} of {L2[k]['in_the_tables']}"; has(f"found again by the second look at {w('bus priority box')} and {w('yellow box beside the way out')} bays, the bus lane at {w('bus lane at the stop')} stops")
    c1, c2 = P["no_help_out"]["cannot_tell_because"], P["near_signals"]["cannot_tell_because"]; has(f"At {c1['the drawing shows a box or a bus lane that the tables do not count']} bays the answer became \"cannot tell\" for this reason"); has(f"holds as well: {c2['every lane at the junction turns right']} stops are")
    has(f"at {c2['the way of some buses is not known']} stops where the way of some buses"); has(f"at {c2['the way out was read as ending inside the junction']} stops where the way out was read"); has(f"at {c2['two readings of the stop line give two answers']} stop where a second reading"); has(f"at {c2['signals that may belong to a junction']} stops with signals that may belong")
    took = ss.read(OUT / "stop_screen.csv").visit.dropna().str.extract(r"^About (\d+) minutes")[0].astype(int); has(f"**A visit** takes {took.min()} to {took.max()} minutes")
    has(f"the drawings of all {M['Close the gap in the bus lane']} stops were looked at"); has(f"V5. {e['stops']} stops, half of them flagged"); assert e["with_a_flag_when_drawn"] * 2 == e["stops"]
    k = j("schedule_check.json"); has(f"At {k['stops']} stops with live data, {100 * k['seen_over_scheduled']:.1f}% of the scheduled morning-peak buses were seen.")
    has(f"{n(P['slow_no_bus_lane']['cannot_tell_because']['no traffic speeds'])} stops have none"); assert s["site_visits"] == 0; has("No stop has been visited yet.")


def test_counts_before_and_after_the_changes_of_the_rules():
    page, s = text("docs/STOP_SCREEN.md"), j("stop_screen_summary.json"); P, M = s["problems"], s["measures"]; old, mid = ({k: int(v) for k, v in pd.read_csv(ss.REF / f"stop_screen_{r}_count.csv")[["what", "stops"]].itertuples(index=False)} for r in ("first", "second"))
    names = ("Bus priority box", "Stop in the lane instead of the bay", "Bus lane past the stop", "Move the stop"); four = lambda c: [n(c[f"measure: {m}"]) for m in names]; paint = P["no_help_out"]["cannot_tell_because"]["the drawing shows a box or a bus lane that the tables do not count"]
    for row in (f"| {n(old['no_help_out_yes'])} yes | {n(mid['no_help_out_yes'])} yes |", f"| {old['near_signals_with_right_turning_buses']} yes where buses turn right in the peaks | {mid['near_signals_with_right_turning_buses']} yes |",
                f"| {old['near_signals_yes']} yes, {old['near_signals_cannot_tell']} cannot tell in all | {mid['near_signals_yes']} yes, {mid['near_signals_cannot_tell']} cannot tell in all |",
                f"| {n(old['too_short_yes'])} yes, {old['too_short_by_the_estimate_alone']} of them by our estimate alone | {mid['too_short_yes']} yes;", f"| {old['slow_no_bus_lane_yes']} yes | {mid['slow_no_bus_lane_yes']} yes |", f"| {n(old['too_short_rated_best'])} of {n(old['too_short_yes'])} \"good\" | 0 of {mid['too_short_yes']} \"clear\" |",
                "| bus priority box {}, stop in the lane {}, bus lane {}, move the stop {} | {}, {}, {}, {} |".format(*four(old), *four(mid)), f"| {n(old['stops_with_a_flag'])} | {n(mid['stops_with_a_flag'])} |", f"(Distance to signals was {old['check V5: distance to signals, right readings of 32']} of 32 at first:",
                # the third round
                f"| {n(mid['no_help_out_yes'])} yes and {mid['slow_no_bus_lane_yes']} yes | {n(P['no_help_out']['yes'])} yes and {P['slow_no_bus_lane']['yes']} yes | 16 of the {paint} bays", f"| {mid['measure: Close the gap in the bus lane']} gaps to close | {M['Close the gap in the bus lane']} gaps to close |",
                f"| {mid['near_signals_yes']} yes, {mid['near_signals_cannot_tell']} cannot tell | {P['near_signals']['yes']} yes, {P['near_signals']['cannot tell']} cannot tell |", f"| {mid['too_short_rated_lowest']} of {mid['too_short_yes']} | {P['too_short']['sure']['check the data first']} of {P['too_short']['yes']} |", f"| {n(mid['stops_with_a_flag'])} | {n(s['stops_with_a_flag'])} |"):
        assert row in page, row


def test_limits_on_the_page_are_those_of_the_rules_file():
    page, R = text("docs/STOP_SCREEN.md"), {k: f"{v:g}" for k, v in ss.load_rules().items()}; three = lambda stem: " / ".join(R[f"{stem}_{i}"] for i in (1, 2, 3))
    for what in (f"| {three('before_bay_right')} m | {three('before_inlane_right')} m |", f"side road on the right | {R['before_bay_t_right_side']} m | {R['before_inlane_t_right_side']} m |", f"any other junction | {R['before_other_junction']} m | {R['before_other_junction']} m |",
                 f"room for 2, 3, 4 or 5 buses from {R['asks_2_from']}, {R['asks_3_from']}, {R['asks_4_from']} or {R['asks_5_from']} buses an hour", f"at least {100 * float(R['full_share']):g}% of the buses are estimated", f"From {100 * float(R['fills_up']):g}% on", f"At least {R['slow_lanes']} lanes, no bus lane at the stop, and morning traffic at least {R['slow_by']} km/h slower than at night on a typical morning, and still slower",
                 f"differ on whether there are {R['slow_lanes']} lanes", f"more than {R['pole_gap']} m apart", f"less than {R['shallow_bay']} m deep (no help", f"reads longer than {R['long_taper']} m", f"more than {R['people_per_bus']} people per bus", f"starts less than {R['box_just_past']} m past the way out", f"a shortfall under {R['near_design_distance']} m",
                 f"less than {R['near_next_size']} m too short", f"less than {100 * float(R['speed_cover']):g}% of the road", f"less the {R['standard_tapers']} m of LTA's standard tapers", f"nearer than {three('yellow_box_within')} m for 1 / 2 / 3 lane changes;", f"more than {R['start_with']} buses an hour",
                 f"speed limit {R['inlane_speed']} km/h or less, {R['inlane_lanes']} lanes or more, no other road joins within {R['inlane_join']} m", f"ends or starts within {R['lane_reach']} m", f"no help; speed limit {R['box_speed']} km/h or less", f"not from {R['inlane_many_buses']} buses an hour on {R['inlane_many_lanes']} lanes",
                 f"at least {R['move_from']} m are missing", f"slow traffic; {R['bus_lane_buses']} buses an hour or more", f"fewer than {R['measure_buses']} buses an hour in the busier peak get none", f"from {R['paint_before']} m before the stop to {R['paint_after']} m after it. At least {R['paint_long']} m of it", f"at most {R['paint_across']} m from the edge of the lanes",
                 f"from the start of the way out to {R['box_just_past']} m after its end", f"ending more than {R['past_line']} m past the stop line. A bay", f"puts the stop line {R['near_design_distance']} to {R['same_junction']} m further on", f"more than {R['speed_over_limit']} km/h faster than the speed limit", f"the {R['bay_gap']} m between them",
                 f"One watch of {R['watch_minutes']} minutes answers all counts, and each other check gets {R['check_minutes']} minutes", f"paced within {100 * float(R['paced_margin']):g}% of LTA's distance"):
        assert what in page, what


def test_numbers_in_the_readme():
    page, s, e = text("README.md"), j("stop_screen_summary.json"), j("stop_screen_by_eye.json"); P = s["problems"]; part = page.split("### Which bus stops need a look\n")[1].split("\n### ")[0]
    assert len(part.strip().splitlines()) <= 13 and f"checks {n(s['judged'])} street stops" in part and "no stop has been visited yet" in part and "same AI agent that wrote the screen" in part
    assert [r.split("| ")[2:] for r in part.splitlines() if r.startswith("| ")][1:] == [[f"{n(P[p]['yes'])} ", f"{n(P[p]['more_than_40_buses'])} |"] for p in ss.PROBLEMS]
    k, v = e["stops_with_all_answers_unchanged"], s["checks"]["V4 long stops (second-hand list)"]; k2 = j("stop_screen_by_eye_2.json")["stops_with_all_answers_unchanged"]; assert f"Another one read {k2['of']} harder cases, and there it was {k2['yes']}." in part
    assert f"read {k['of']} of the drawings again without seeing the answers; at {k['yes']} all four answers stayed the same" in part and f"only {v['room_for_3_or_more']} of {v['listed']} stops on a list of long stops came out as long" in part


def test_the_data_dictionary_lists_every_column_of_the_screen():
    assert "\n".join(f"| `{c}` | {m} | {u} |" for c, (m, u) in ss.COLUMNS.items()) in text("docs/DATA_DICTIONARY.md") and all(name in text("docs/DATA_DICTIONARY.md") for name in ss.TABLES)
