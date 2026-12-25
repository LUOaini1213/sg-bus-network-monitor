"""The stop screen: every rule on made-up stops, and the committed results against the committed tables."""
import csv
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_facts as sf  # noqa: E402
import stop_layout as sl  # noqa: E402
import stop_screen as ss  # noqa: E402

R, ADVICE = ss.load_rules(), ss.load_measures()
NAN = math.nan


def stop(**changes):
    """A quiet bay on a two-lane road that has everything known and no problem at all: it has a bus priority box."""
    r = dict(stop="10001", stop_name="Blk 1", road_name="Test Rd", lat=1.3, lon=103.8, heading="N", two_way="no", place="street", status="ok",
             osm_gap_m=5.0, osm_same_carriageway="yes", stop_form="bay", paint_check="agrees", set_back_m=3.7, deep_length_m=31.0, lanes=2.0, osm_lanes=2.0, strip_m=7.0,
             bus_lane="none", bus_lane_starts_m=NAN, bus_lane_ends_m=NAN, osm_bus_lane="no", give_way_box="yes", give_way_line="no",
             signal_ahead_m=300.0, signal_ahead_at="junction", stop_line_ahead_m=300.0, crossing_m=-80.0, signal_behind_m=200.0, signal_behind_at="junction", shelter="yes", development="no",
             front_m=30.0, front_from="end of the exit taper", back_m=-40.0, exit_taper_m=20.0, signal_gap_m=270.0, junction_gap_m=270.0,
             junction_from="bus route", junction_seen="LTA+OSM", junction_ways="left straight right", exit_box="no", exit_box_width_m=NAN,
             box_past_exit_m=NAN, room_m=18.0, room_from="bay", spaces=1.0, right_services=NAN, approach_tag=NAN, approach_lanes=NAN, right_lanes=NAN, speed_limit_kmh=50.0, joins_before="no",
             services=3.0, buses_am_per_h=20.0, buses_midday_per_h=15.0, buses_pm_per_h=18.0, terminal_share=0.0, boardings_am_per_bus=2.0,
             alightings_am_per_bus=1.0, boardings_pm_per_bus=1.0, alightings_pm_per_bus=2.0, volume_flag="none", road_matched_share=0.9,
             speed_am_kmh=40.0, speed_am_q1_kmh=38.0, speed_am_q3_kmh=42.0, speed_night_kmh=48.0,
             full_am_1_berth=0.10, full_am_2_berths=0.02, full_am_3_berths=0.0, full_pm_1_berth=0.08, full_pm_2_berths=0.01, full_pm_3_berths=0.0,
             signals_by_eye="", note="", note_on="", b_signal_listed="no", long_stop_listed="no", exit_paint=NAN, exit_paint_from_m=NAN, lane_paint="no")
    r.update({f"{what}_{peak}_per_h": 30.0 for what in ("boardings", "alightings") for peak in ("am", "pm")})
    r.update({f"turn_{way}_{peak}_per_h": 20.0 if way == "straight" else 0.0 for way in ("left", "straight", "right", "none", "unknown") for peak in ("am", "pm")})
    assert not set(changes) - set(r), "unknown field"
    return pd.Series({**r, **changes})


RIGHT = dict(right_services="7 14", turn_right_am_per_h=12.0, turn_right_pm_per_h=9.0)
LANES = dict(approach_tag="through|through|right", approach_lanes=3.0, right_lanes=1.0)
INLANE = dict(stop_form="in-lane", set_back_m=0.2, front_from="front of the yellow outline", front_m=2.0, back_m=-17.0, exit_taper_m=NAN, exit_box=NAN, room_from="outline S")


def judged(**changes):
    return ss.judge(stop(**changes), R, ADVICE)


# ---------------------------------------------------------------- left out
def test_a_stop_without_a_problem_has_no_flag_and_no_text():
    j = judged()
    assert [j[p] for p in ss.PROBLEMS] == ["no"] * 4 and j["left_out"] == "" and j["measures"] == j["not_suggested"] == j["check_on_site"] == j["also_seen"] == j["why_not_sure"] == ""


@pytest.mark.parametrize("changes, reason", [
    ({"place": "interchange or terminal"}, "interchange"), ({"status": "no kerb line at the stop"}, "no kerb"), ({"status": "no road within 45 m"}, "no public road"),
    ({"terminal_share": 0.5}, "at least half"), ({"buses_am_per_h": NAN, "terminal_share": NAN}, "not in the bus network")])
def test_stops_left_out_say_why_and_get_no_flag(changes, reason):
    j = judged(give_way_box="no", **changes)
    assert reason in j["left_out"] and {j[p] for p in ss.PROBLEMS} == {"left out"} == {j["no_help_out_ignoring_yellow_box"]} and "measures" not in j
    assert judged(terminal_share=0.49)["left_out"] == ""


# ---------------------------------------------------------------- no help to pull out
@pytest.mark.parametrize("changes, answer, ignoring", [
    ({}, "yes", "yes"),
    ({"give_way_box": "yes"}, "no", "no"), ({"give_way_line": "yes"}, "no", "no"),
    ({"bus_lane": "normal"}, "no", "no"), ({"bus_lane": "full-day"}, "no", "no"),
    ({"bus_lane": "nearby: normal"}, "yes", "yes"),                      # a bus lane that does not reach the stop is no help
    ({"exit_box": "yes"}, "no", "yes"),                                  # counted twice: with and without the yellow box
    ({"exit_box": "unknown"}, "cannot tell", "yes"),
    ({"stop_form": "in-lane"}, "no", "no"),                              # a bus in the lane drives straight on
    ({"stop_form": "unclear"}, "cannot tell", "cannot tell"),
    ({"stop_form": "unclear", "bus_lane": "normal"}, "no", "no"),        # help there, bay or not
    ({"osm_bus_lane": "yes"}, "cannot tell", "cannot tell"),             # the other source has a bus lane
    ({"osm_bus_lane": "yes", "exit_box": "yes"}, "no", "cannot tell"),
    ({"box_past_exit_m": 9.0}, "cannot tell", "yes"), ({"box_past_exit_m": 10.0}, "yes", "yes"),        # a yellow box just past the way out may help as well
    ({"exit_paint": "a yellow box"}, "cannot tell", "yes"), ({"exit_paint": "a bus priority box"}, "cannot tell", "cannot tell"), ({"exit_paint": "a yellow box; bus lane paint"}, "cannot tell", "cannot tell"),      # the drawing shows what the tables do not count
    ({"lane_paint": "yes"}, "cannot tell", "cannot tell"), ({"exit_paint": "a yellow box", "exit_box": "yes"}, "no", "yes"), ({"exit_paint": "bus lane paint", "exit_box": "yes"}, "no", "cannot tell"),
    ({"exit_paint": "a bus priority box", "give_way_box": "yes"}, "no", "no"), ({"exit_paint": "a yellow box", "stop_form": "in-lane"}, "no", "no")])
def test_no_help_to_pull_out(changes, answer, ignoring):
    j = judged(**{"give_way_box": "no", **changes})
    assert (j["no_help_out"], j["no_help_out_ignoring_yellow_box"]) == (answer, ignoring) and bool(j["no_help_out_why"]) == (answer != "no")


def test_the_reason_is_a_sentence_with_the_numbers():
    j = judged(give_way_box="no", buses_pm_per_h=46.4)
    assert j["no_help_out_why"] == ("The stop is a bay set back 3.7 m, so a bus has to pull out into the traffic lane. LTA's road markings show no bus priority box and no bus lane, "
                                    "and no yellow box beside the way out. About 46 buses an hour stop here in the evening peak.")
    assert ss.stops_here(stop(buses_am_per_h=0.6, buses_pm_per_h=0)) == "Less than 1 bus an hour stops here in the morning peak."
    assert ss.stops_here(stop(buses_am_per_h=1.2, buses_pm_per_h=1)) == "About 1 bus an hour stops here in the morning peak."


def test_paint_that_only_the_drawing_shows_is_named_and_no_measure_repeats_it():
    j = judged(give_way_box="no", exit_paint="a yellow box; bus lane paint", exit_paint_from_m=-9.0, lane_paint="yes", junction_gap_m=60.0); assert j["no_help_out_why"] == "The stop is a bay set back 3.7 m, so a bus has to pull out into the traffic lane. The drawing shows a yellow box and bus lane paint beside the way out that our reading did not count. Look at this first."
    assert j["paint_in_drawing"] == "a yellow box beside the way out; bus lane paint beside the way out; bus lane paint beside the stop" and j["measures"] == "" and "no_help_out_sure" not in j
    assert [judged(give_way_box="no", bus_lane="normal", **c)["paint_in_drawing"] for c in ({"exit_paint": "a yellow box"}, {"lane_paint": "yes"})] == ["", ""]                      # there the tables count help already
    assert "a bus priority box just past the way out that" in judged(give_way_box="no", exit_paint="a bus priority box", exit_paint_from_m=3.0)["no_help_out_why"] and judged(exit_paint="a bus priority box")["paint_in_drawing"] == "" == judged(give_way_box="no", exit_box="yes", exit_paint="a yellow box")["paint_in_drawing"]
    j = judged(give_way_box="no", lane_paint="yes", speed_am_kmh=20.0); assert "The drawing shows bus lane paint beside the way out that our" in j["no_help_out_why"] and j["slow_no_bus_lane_why"].endswith("The drawing shows bus lane paint beside the stop that our reading did not count. Look at this first.") and j["paint_in_drawing"] == "bus lane paint beside the stop"


# ---------------------------------------------------------------- too close to the signals
@pytest.mark.parametrize("form, lanes, need", [("bay", 1, 80), ("bay", 2, 80), ("bay", 3, 120), ("bay", 4, 160), ("bay", 6, 160), ("bay", NAN, 80),
                                               ("in-lane", 2, 40), ("in-lane", 3, 80), ("in-lane", 5, 120)])
def test_distance_where_buses_turn_right(form, lanes, need):
    base = {**(INLANE if form == "in-lane" else {}), **RIGHT, "stop_form": form, "lanes": lanes}
    short, far = judged(**base, junction_gap_m=need - 0.1), judged(**base, junction_gap_m=float(need))
    assert (short["near_signals"], far["near_signals"], short["design_distance_m"]) == ("yes", "no", need) and short["short_by_m"] == pytest.approx(0.1) and math.isnan(far["short_by_m"])


@pytest.mark.parametrize("lanes, approach, right, few, many", [
    (3, 3, 1, 2, 2), (3, 3, 2, 1, 1), (4, 5, 2, 2, 3), (5, 3, 2, 1, 3), (2, 4, 1, 1, 3), (6, 6, 1, 3, 3), (NAN, 4, 2, 2, 2)])
def test_lane_changes_by_the_lanes_at_the_stop_and_at_the_junction(lanes, approach, right, few, many):
    """Too close by both counts: yes, with the shorter distance. By one only: cannot tell."""
    base = {**RIGHT, "lanes": float(lanes), "approach_tag": "x", "approach_lanes": float(approach), "right_lanes": float(right)}; assert ss.lane_changes(stop(**base), R) == sorted({few, many})
    j = judged(**base, junction_gap_m=40.0 * (few + 1) - 0.1); assert (j["near_signals"], j["design_distance_m"], j["lane_changes"]) == ("yes", 40 * (few + 1), few) and j["short_by_m"] == pytest.approx(0.1)
    j = judged(**base, junction_gap_m=40.0 * (few + 1)); assert (j["near_signals"], j["near_signals_sure"] if "near_signals_sure" in j else "") == (("no", "") if few == many else ("cannot tell", "")) and math.isnan(j["design_distance_m"]) == (few != many)
    assert judged(**base, junction_gap_m=40.0 * (many + 1))["near_signals"] == "no" and judged(**base, junction_gap_m=40.0 * (many + 1))["design_distance_m"] == 40 * (many + 1)


def test_the_reason_names_the_lanes_that_were_used():
    two = dict(lanes=3.0, osm_lanes=3.0, approach_tag="through|through;right|right", approach_lanes=3.0, right_lanes=2.0)
    assert "about 12 buses an hour, after changing at least 1 lane (3 lanes at the stop and 3 lanes at the junction, where 2 turn right). For a new bay LTA asks for at least 80 m, so this one is 35 m short." in judged(**RIGHT, **two, junction_gap_m=45.0)["near_signals_why"]
    j = judged(**RIGHT, **{**two, "lanes": 4.0, "osm_lanes": 4.0}, junction_gap_m=100.0)
    assert "after changing 1 or 2 lanes (4 lanes at the stop and 3 lanes at the junction, where 2 turn right). LTA asks for 80 m or for 120 m; which one holds depends on how many lanes the buses change, and the data give two answers." in j["near_signals_why"]
    assert "(3 lanes at the junction, where 1 turns right)" in judged(**RIGHT, **LANES, lanes=NAN, junction_gap_m=45.0)["near_signals_why"]
    j = judged(**RIGHT, approach_tag="through|through", approach_lanes=2.0, right_lanes=0.0, lanes=3.0, junction_gap_m=119.0); assert j["near_signals"] == "yes" and "one was assumed" in j["why_not_sure"]       # arrows without a right turn: as if none were mapped


EVERY = dict(lanes=3.0, osm_lanes=3.0, approach_tag="right|right", approach_lanes=2.0, right_lanes=2.0)                    # every lane at the junction turns right


@pytest.mark.parametrize("changes, gap, answer, need", [
    ({}, 19.0, "yes", 20), ({}, 20.0, "cannot tell", NAN), ({}, 79.0, "cannot tell", NAN), ({}, 80.0, "no", 80), ({"junction_ways": "straight right"}, 29.0, "yes", 30), ({"junction_ways": "straight right"}, 30.0, "cannot tell", NAN),
    ({"lanes": 4.0, "osm_lanes": 4.0}, 100.0, "cannot tell", NAN), ({"lanes": NAN, "osm_lanes": NAN}, 79.0, "cannot tell", NAN), ({"lanes": NAN, "osm_lanes": NAN}, 80.0, "no", 80), ({**INLANE, "stop_form": "in-lane"}, 39.0, "cannot tell", NAN), ({"right_lanes": 1.0}, 79.0, "yes", 80)])
def test_where_every_lane_turns_right_a_bus_may_not_need_to_change(changes, gap, answer, need):
    """Then LTA's distance for buses that do not turn right holds as well, and yes needs both."""
    j = judged(**{**RIGHT, **EVERY, **changes, "junction_gap_m": gap}); assert (j["near_signals"], j["design_distance_m"]) == (answer, pytest.approx(need, nan_ok=True)) and ss.lane_changes(stop(**{**RIGHT, **EVERY}), R) == [0, 1]
    if answer == "cannot tell":
        assert "All 2 lanes at the junction turn right, so these buses may not need to change lanes. LTA asks for" in j["near_signals_why"] and "two answers" not in j["near_signals_why"] and j["lane_changes"] == 0


def test_the_words_for_a_junction_where_every_lane_turns_right():
    j = judged(**RIGHT, **EVERY, junction_gap_m=15.0); assert "about 12 buses an hour. All 2 lanes at the junction turn right, so these buses may not need to change lanes. For a new bay LTA asks for at least 20 m, so this one is 5 m short." in j["near_signals_why"] and "so these buses may not need to cross any lane." in j["measures_against"]
    one = {**EVERY, "approach_tag": "right", "approach_lanes": 1.0, "right_lanes": 1.0}; assert "The one lane at the junction turns right, so these buses may not" in judged(**RIGHT, **one, junction_gap_m=45.0)["near_signals_why"] and "LTA asks for 120 m where buses change 2 lanes to turn right, and for 20 m where no bus turns right." in judged(**RIGHT, **one, junction_gap_m=45.0)["near_signals_why"]
    assert "across the whole carriageway at a bay" in judged(**RIGHT, **EVERY, give_way_box="no", junction_gap_m=79.0)["measures_why"]                            # the yellow box: as for one lane change


# ---------------------------------------------------------------- a stop line that was misread
@pytest.mark.parametrize("gap, answer", [(-4.9, "yes"), (-5.0, "yes"), (-5.1, "cannot tell"), (-28.0, "cannot tell")])
def test_a_way_out_that_ends_inside_the_junction_was_misread(gap, answer):
    j = judged(junction_gap_m=gap, give_way_box="no", buses_pm_per_h=45.0); assert j["near_signals"] == answer and [j[f"{p}_sure"] for p in ("no_help_out", "too_short")] == (["clear", "some doubt"] if answer == "yes" else ["check the data first"] * 2)
    assert ("was read as ending" in j["near_signals_why"]) == (answer != "yes") == ("the end of the bay was misread" in j["why_not_sure"])
    if gap == -28.0:
        assert j["near_signals_why"] == "The way out of the bay was read as ending 28 m past the stop line of the next junction with signals. That cannot be right, so the distance is not known."
        assert judged(**INLANE, junction_gap_m=gap)["near_signals_why"].startswith("The yellow outline of the stop was read as ending 28 m past") and judged(junction_gap_m=gap, front_from="stop position")["near_signals_why"].startswith("The stop pole was read as standing")
        assert judged(**{**INLANE, "full_am_1_berth": 0.2}, junction_gap_m=gap)["too_short_sure"] == "some doubt"                              # its length was read from the paint


@pytest.mark.parametrize("changes, answer, more", [
    ({"signal_gap_m": 20.0}, "cannot tell", None), ({"signal_gap_m": 19.9}, "yes", "20"), ({"signal_gap_m": 19.9, "signal_ahead_at": "crossing only"}, "yes", None), ({"signal_gap_m": 15.0}, "yes", None), ({"signal_gap_m": 45.0}, "cannot tell", None), ({"signal_gap_m": 45.1}, "yes", None), ({"signal_gap_m": NAN}, "yes", None)])
def test_two_readings_of_one_stop_line(changes, answer, more):
    """The two tables put the line of one junction more than 10 m and at most 40 m apart: yes only when both are too near."""
    j = judged(**{"junction_gap_m": 5.0, **changes}); assert j["near_signals"] == answer and ("Read in another way, the stop line lies" in j["why_not_sure"] + j["near_signals_why"]) == (answer != "yes" or more is not None)
    assert answer != "cannot tell" or "LTA asks for 20 m. Read in another way, the stop line lies" in j["near_signals_why"] and j["near_signals_why"].endswith("m ahead, which would be enough.")
    assert more is None or f"the stop line lies {more} m ahead." in j["why_not_sure"] and j["near_signals_sure"] == "some doubt"


def test_the_reason_for_cannot_tell_is_the_one_that_comes_first():
    """Signals that nobody can place go before two answers from the lanes, and these before a bus whose way is not known."""
    between = dict(lanes=4.0, osm_lanes=4.0, approach_tag="x", approach_lanes=3.0, right_lanes=2.0, junction_gap_m=100.0)
    j = judged(**RIGHT, **between, signals_by_eye="cannot tell"); assert j["near_signals"] == "cannot tell" and j["near_signals_why"].startswith("Traffic signals stand")
    j = judged(**RIGHT, **between, turn_unknown_am_per_h=5.0); assert j["near_signals"] == "cannot tell" and "the data give two answers" in j["near_signals_why"] and "worked out" not in j["near_signals_why"]


def test_a_stop_that_may_be_a_bay_or_not_is_judged_by_both_distances():
    unclear = dict(stop_form="unclear"); right = {**RIGHT, **LANES, "lanes": 3.0, "osm_lanes": 3.0}
    assert [judged(**unclear, **right, junction_gap_m=g)["near_signals"] for g in (79.0, 80.0, 119.0, 120.0)] == ["yes", "cannot tell", "cannot tell", "no"]
    assert "80 m or for 120 m; which one holds depends on whether the stop is a bay, and" in judged(**unclear, **right, junction_gap_m=80.0)["near_signals_why"]
    assert [judged(**unclear, junction_ways="straight right", junction_gap_m=g)["near_signals"] for g in (29.0, 30.0, 39.0, 40.0)] == ["yes", "cannot tell", "cannot tell", "no"]


def test_signals_that_only_one_table_takes_for_a_junction():
    skipped = dict(signal_ahead_m=40.0, signal_gap_m=10.0, junction_gap_m=300.0, front_m=30.0); on = lambda **c: ss.signals_passed_over(stop(**{**skipped, **c}), R)
    assert on() and on(junction_gap_m=NAN) and on(junction_gap_m=35.1) and not on(junction_gap_m=35.0) and not on(signal_ahead_at="crossing only") and not on(signal_gap_m=NAN)
    assert on(signal_gap_m=29.0, signal_ahead_m=59.0) and not on(signal_gap_m=30.0, signal_ahead_m=60.0) and on(stop_form="in-lane", signal_gap_m=39.0, signal_ahead_m=69.0) and not on(stop_form="in-lane", signal_gap_m=40.0, signal_ahead_m=70.0)
    assert on(signal_ahead_m=51.9) and not on(signal_ahead_m=52.0)                                      # another signal than the one in the facts table
    far = few({**skipped, **RIGHT, "turn_unknown_am_per_h": 4.0}, skipped, skipped, skipped, {}); by_eye = {s: {"decision": d, "ways_out": "straight right"} for s, d in (("10001", "junction"), ("10002", "crossing only"), ("10003", "cannot tell"), ("10005", "junction"))}
    t = ss.with_looks(far, R, by_eye, {"10002": {"note": "Moved.", "bears_on": "near_signals"}}, ["10004"], ["10005"])
    assert t.signals_by_eye.tolist() == ["junction", "crossing only", "cannot tell", "not looked at", ""] and t.junction_gap_m.tolist() == [10, 300, 300, 300, 270] and t.junction_ways[0] == "straight right"
    assert t.note.tolist() == ["", "Moved.", "", "", ""] and t.note_on[1] == "near_signals" and t.b_signal_listed.tolist() == ["no", "no", "no", "yes", "no"] and t.long_stop_listed.tolist() == ["no", "no", "no", "no", "yes"]
    j = ss.screen(t, R, ADVICE); assert j.near_signals.tolist() == ["yes", "no", "cannot tell", "cannot tell", "no"] and j.design_distance_m[0] == 30 and "No scheduled bus turns right there" in j.near_signals_why[0]
    assert "found by eye" in j.why_not_sure[0] and j.near_signals_sure[0] == "some doubt" and "Traffic signals stand 10 m after the way out, and the drawings do not show" in j.near_signals_why[2] and "nobody has looked yet" in j.near_signals_why[3]
    assert j.crossing_after_m.fillna(-99).tolist() == [-99, 10, -99, -99, -99] and judged(signals_by_eye="cannot tell", junction_gap_m=NAN)["near_signals"] == "cannot tell" and judged(signals_by_eye="cannot tell", junction_gap_m=5.0)["near_signals"] == "yes"


@pytest.mark.parametrize("form, ways, need", [("bay", "straight right", 30), ("in-lane", "straight right", 40),
                                              ("bay", "left straight right", 20), ("in-lane", "left straight right", 20), ("bay", "left straight", 20), ("bay", "left right", 20)])
def test_distance_where_no_bus_turns_right(form, ways, need):
    base = {**(INLANE if form == "in-lane" else {}), "stop_form": form, "junction_ways": ways}
    assert judged(**base, junction_gap_m=need - 1)["near_signals"] == "yes" and judged(**base, junction_gap_m=need)["near_signals"] == "no"


def test_no_junction_ahead_and_a_service_that_turns_only_outside_the_peaks():
    assert judged(junction_gap_m=NAN, signal_gap_m=5.0, signal_ahead_at="crossing only")["near_signals"] == "no"                   # a crossing alone is no junction
    j = judged(junction_gap_m=60.0, right_services="7", turn_right_am_per_h=0.0)                   # LTA's rule: buses turn right, now or later
    assert j["near_signals"] == "yes" and "Service 7 turns right there, but not in the peak hours" in j["near_signals_why"] and j["right_turning_buses_per_h"] == 0


def test_an_unknown_turn_is_no_answer_only_where_it_matters():
    lost = dict(turn_unknown_am_per_h=6.0, turn_straight_am_per_h=0.0)
    assert judged(**lost, junction_gap_m=50.0)["near_signals"] == "cannot tell" and "It could not be worked out which way about 6 buses an hour go at the junction." in judged(**lost, junction_gap_m=50.0)["near_signals_why"]
    assert judged(**lost, junction_gap_m=80.0)["near_signals"] == "no" and judged(**lost, junction_gap_m=19.0)["near_signals"] == "yes"
    assert judged(**lost, **RIGHT, junction_gap_m=90.0)["near_signals"] == "no" and judged(**lost, stop_form="unclear", junction_gap_m=79.0)["near_signals"] == "cannot tell"


def test_distances_are_whole_metres_and_never_hide_a_miss():
    why = lambda gap, **c: judged(**c, junction_gap_m=gap)["near_signals_why"]; assert "ends 15 m before the stop line" in why(14.5) and "so this one is 5 m short." in why(14.5) and "ends just under 20 m before" in why(19.6) and "so this one is less than 1 m short." in why(19.6)
    assert "ends about at the stop line of the next junction with signals. No" in why(1.4) == why(-1.4).replace("21 m", "19 m") and "ends 2 m before" in why(1.5) and "ends 2 m past" in why(-1.6) and ss.metres(-0.4) == "0" and ss.length(29.9) == "29"
    assert "Pace the distance from the end of the way out to the stop line: just under 20 m in the drawing, LTA asks for 20 m." in judged(junction_gap_m=19.6)["check_on_site"]


def test_reason_for_the_signals():
    j = judged(**RIGHT, lanes=3.0, osm_lanes=3.0, junction_gap_m=45.0)
    assert j["near_signals_why"] == ("The way out of the bay ends 45 m before the stop line of the next junction with signals. Services 7, 14 turn right there, about 12 buses an hour, "
                                     "after changing about 2 lanes. For a new bay LTA asks for at least 120 m, so this one is 75 m short.")
    j = judged(**INLANE, junction_gap_m=-4.0)
    assert j["near_signals_why"].startswith("The yellow outline of the stop ends 4 m past the stop line of the next junction with signals.")
    assert "No scheduled bus turns right there. For a new stop in the traffic lane LTA asks for at least 20 m, so this one is 24 m short." in j["near_signals_why"]


# ---------------------------------------------------------------- too short for its buses
@pytest.mark.parametrize("metres, buses", [(0, 1), (29.9, 1), (30, 2), (43.9, 2), (44, 3), (57.9, 3), (58, 4), (71.9, 4), (72, 5), (90, 5)])
def test_buses_that_fit_as_in_the_facts_table(metres, buses):
    assert ss.fits(metres, R) == buses == sf.spaces(metres) and math.isnan(ss.fits(NAN, R))


@pytest.mark.parametrize("n, room", [(39.9, 1), (40, 2), (59.9, 2), (60, 3), (79.9, 3), (80, 4), (99.9, 4), (100, 5), (200, 5)])
def test_size_table(n, room):
    assert ss.asked(n, R) == room


LOW = dict(full_am_1_berth=0.0, full_pm_1_berth=0.0, full_am_2_berths=0.0, full_pm_2_berths=0.0, full_am_3_berths=0.0, full_pm_3_berths=0.0)


ONLY = "our estimate only"


@pytest.mark.parametrize("changes, answer, signs", [
    ({"buses_pm_per_h": 40.0}, "yes", "size table"),
    ({"buses_pm_per_h": 40.0, "room_m": 30.0}, "no", ""),
    ({"full_pm_1_berth": 0.15}, ONLY, "estimate"),                               # its own answer, never a yes
    ({"full_pm_1_berth": 0.149}, "no", ""),
    ({"full_pm_2_berths": 0.2, "room_m": 30.0}, ONLY, "estimate"),               # the column that belongs to the room
    ({"full_pm_1_berth": 0.9, "room_m": 30.0}, "no", ""),
    ({"full_am_3_berths": 0.2, "room_m": 44.0}, ONLY, "estimate"),
    ({"buses_am_per_h": 45.0, "full_am_1_berth": 0.3}, "yes", "strong"),
    ({"full_am_3_berths": 0.2, "room_m": 60.0}, "cannot tell", ""),              # an upper limit cannot raise the sign
    ({"full_am_3_berths": 0.1, "room_m": 60.0}, "no", ""),
    ({"full_am_1_berth": NAN}, "cannot tell", ""),
    ({"full_am_1_berth": NAN, "buses_am_per_h": 0.0}, "no", ""),                 # no bus in that peak
    ({"full_am_1_berth": NAN, "full_pm_1_berth": 0.4}, ONLY, "estimate"),
    ({**INLANE, "buses_pm_per_h": 70.0}, "no", ""),                              # LTA's table is for bays only
    ({**INLANE, "full_pm_1_berth": 0.2}, ONLY, "estimate"),
    ({**INLANE, "room_m": NAN}, "no", ""),                                       # room for one bus is enough
    ({**INLANE, "room_m": NAN, "full_pm_1_berth": 0.2}, "cannot tell", ""),
    ({"room_m": NAN, "buses_pm_per_h": 40.0}, "cannot tell", ""),
    ({"buses_pm_per_h": 40.0, "deep_length_m": 43.0}, "cannot tell", ""),        # with its tapers, less 13 m, the bay has room for 2
    ({"buses_pm_per_h": 40.0, "deep_length_m": 42.9}, "yes", "size table"),
    ({"buses_pm_per_h": 61.0, "deep_length_m": 50.0}, "yes", "size table"),      # room for 2 that way, and the table asks for 3
    ({"buses_pm_per_h": 61.0, "deep_length_m": 57.0}, "cannot tell", ""),
    ({"buses_pm_per_h": 40.0, "deep_length_m": NAN}, "yes", "size table")])
def test_too_short_for_its_buses(changes, answer, signs):
    j = judged(**changes); assert (j["too_short"], j["too_short_signs"]) == (answer, signs) and bool(j["too_short_why"]) == (answer != "no") and ("too_short_sure" in j) == (answer in ("yes", ONLY))


def test_reason_and_numbers_for_the_room():
    j = judged(buses_pm_per_h=46.0, full_pm_1_berth=0.18, room_m=19.4)
    assert j["too_short_why"] == ("About 46 buses an hour stop here in the evening peak. The straight part of the bay is 19 m long, room for 1 bus. LTA's size table asks for room for 2. "
                                  "We estimate that about 20% of the buses in the evening peak find the stop full, about 8 buses an hour.")
    assert (j["fits_buses"], j["asks_for_buses"], j["finds_full_share"]) == (1, 2, 0.18) and j["finds_full_per_h"] == pytest.approx(8.28)
    j = judged(buses_am_per_h=30.0, full_am_1_berth=0.2, buses_pm_per_h=10.0, full_pm_1_berth=0.3)        # most buses, not the largest share
    assert j["finds_full_per_h"] == pytest.approx(6.0) and j["finds_full_share"] == 0.3 and "about 20% of the buses in the morning peak find the stop full, about 6 buses an hour." in j["too_short_why"]
    j2 = judged(buses_am_per_h=45.0, full_am_1_berth=0.1, buses_pm_per_h=30.0, full_pm_1_berth=0.42)                                         # two peaks in one paragraph: the second is named with its buses
    assert "About 45 buses an hour stop here in the morning peak." in j2["too_short_why"] and "about 40% of the buses in the evening peak, when about 30 buses an hour stop here, find the stop full, about 13 buses an hour." in j2["too_short_why"]
    assert math.isnan(judged(**INLANE)["asks_for_buses"]) and j["too_short_why"].startswith("About 30 buses an hour stop here in the morning peak. The straight part of the bay is 18 m long, room for 1 bus. LTA's size table is satisfied. We estimate")
    assert "LTA's size table is for bays only. We estimate" in judged(**INLANE, full_pm_1_berth=0.2)["too_short_why"]
    assert "if buses also stand on the tapers, 2 buses fit." in judged(buses_pm_per_h=40.0, deep_length_m=43.0)["too_short_why"]


@pytest.mark.parametrize("n, room, above", [(45.0, 18.0, 5.0), (70.0, 18.0, 30.0), (70.0, 30.0, 10.0), (100.0, 58.0, 0.0), (20.0, 18.0, NAN)])
def test_buses_above_what_the_size_table_allows(n, room, above):
    assert judged(buses_pm_per_h=n, room_m=room)["above_table_per_h"] == pytest.approx(above, nan_ok=True)


def test_an_estimate_that_fills_the_stop_says_that_more_buses_fit():
    for n in (30.0, 45.0):                                                                               # below and above the size table's limit
        low, high = judged(buses_pm_per_h=n, full_pm_1_berth=0.499), judged(buses_pm_per_h=n, full_pm_1_berth=0.5)
        assert "We estimate that about 50% of the buses" in low["too_short_why"] and low["too_short_sure"] == "some doubt" and "most buses" not in low["why_not_sure"]
        assert high["too_short_why"].endswith("If only 1 bus fits, as the drawing suggests, we estimate that most buses in the evening peak would find the stop full. Buses use it every day, so probably more fit: count them on site.") and "%" not in high["too_short_why"]
        assert high["too_short_sure"] == "check the data first" and "By our estimate most buses would find the stop full, so the room or the estimate is probably wrong here." in high["why_not_sure"]
    j = judged(buses_am_per_h=30.0, full_am_1_berth=0.45, buses_pm_per_h=20.0, full_pm_1_berth=0.6); assert "most buses in the evening peak, when about 20 buses an hour stop here, would find" in j["too_short_why"] and j["finds_full_per_h"] == pytest.approx(13.5)       # the peak with the larger share
    assert "If only 2 buses fit, as" in judged(room_m=31.0, full_pm_2_berths=0.6)["too_short_why"]


# ---------------------------------------------------------------- slow traffic and no bus lane
@pytest.mark.parametrize("changes, answer", [
    ({"speed_am_kmh": 38.0, "speed_am_q3_kmh": 47.9}, "yes"), ({"speed_am_kmh": 38.1}, "no"), ({"speed_am_kmh": 38.0, "speed_am_q3_kmh": 48.0}, "no"),
    ({"speed_am_kmh": 20.0, "lanes": 1.0}, "cannot tell"), ({"speed_am_kmh": 20.0, "bus_lane": "normal"}, "no"), ({"speed_am_kmh": 20.0, "bus_lane": "nearby: normal"}, "yes"),
    ({"speed_am_kmh": NAN}, "cannot tell"), ({"speed_night_kmh": NAN}, "cannot tell"), ({"speed_am_kmh": NAN, "lanes": 1.0, "osm_lanes": 1.0}, "no"),
    ({"speed_am_kmh": 20.0, "lanes": NAN}, "cannot tell"), ({"lanes": NAN}, "no"),
    ({"speed_am_kmh": 20.0, "osm_lanes": 1.0}, "cannot tell"), ({"speed_am_kmh": 20.0, "lanes": 1.0, "osm_lanes": 1.0}, "no"),       # two sources, two answers
    ({"speed_am_kmh": 20.0, "osm_lanes": NAN}, "yes"), ({"speed_am_kmh": 20.0, "osm_lanes": 3.0}, "yes"), ({"speed_am_kmh": 20.0, "osm_bus_lane": "yes"}, "cannot tell"),
    ({"speed_am_kmh": 20.0, "lane_paint": "yes"}, "cannot tell"), ({"speed_am_kmh": 20.0, "lane_paint": "yes", "bus_lane": "normal"}, "no"), ({"lane_paint": "yes"}, "no"), ({"speed_am_kmh": 20.0, "exit_paint": "bus lane paint"}, "yes")])
def test_slow_traffic_and_no_bus_lane(changes, answer):
    j = judged(**changes); assert j["slow_no_bus_lane"] == answer and bool(j["slow_no_bus_lane_why"]) == (answer != "no")


def test_minutes_lost_per_km():
    j = judged(speed_am_kmh=20.0, speed_am_q3_kmh=22.0, speed_night_kmh=40.0)
    assert j["bus_min_lost_per_km_h"] == pytest.approx(20 * (3 - 1.5)) and "moves at 20 km/h, against 40 km/h at night. About 20 buses an hour" in j["slow_no_bus_lane_why"]
    assert "at night speed a bus would need 1.5 minutes less per km" in judged(speed_am_kmh=20.0, speed_am_q3_kmh=22.0, speed_night_kmh=40.0, buses_am_per_h=30.0)["measures_why"].lower()
    assert "LTA's paint shows 2 lanes beside the stop, OpenStreetMap 1, and a bus lane needs at least 2." in judged(speed_am_kmh=20.0, osm_lanes=1.0)["slow_no_bus_lane_why"]


@pytest.mark.parametrize("changes, text", [
    ({"bus_lane": "nearby: normal", "bus_lane_ends_m": -35.0}, "A bus lane ends 35 m before the stop."),
    ({"bus_lane": "nearby: normal", "bus_lane_starts_m": 40.0}, "A bus lane starts 40 m after the stop."),
    ({"bus_lane": "nearby: full-day", "bus_lane_ends_m": -100.0, "bus_lane_starts_m": 100.0}, "A bus lane ends 100 m before the stop and another starts 100 m after it."),
    ({"bus_lane": "nearby: normal", "bus_lane_ends_m": -46.0, "bus_lane_starts_m": -60.0}, "A bus lane ends 46 m before the stop."),
    ({"bus_lane": "nearby: normal", "bus_lane_ends_m": 100.0, "bus_lane_starts_m": -3.0}, ""),
    ({"bus_lane": "normal", "bus_lane_ends_m": 20.0}, ""), ({}, "")])
def test_gap_in_a_bus_lane(changes, text):
    assert ss.bus_lane_gap(stop(**changes), R) == text
    names = judged(speed_am_kmh=20.0, speed_am_q3_kmh=22.0, buses_am_per_h=30.0, **changes)["measures"]
    assert names == ("" if changes.get("bus_lane") == "normal" else "Close the gap in the bus lane" if text else "Bus lane past the stop")


# ---------------------------------------------------------------- how sure
FLAG = {"no_help_out": {"give_way_box": "no"}, "near_signals": {**RIGHT, **LANES, "junction_gap_m": 30.0}, "too_short": {"buses_pm_per_h": 45.0, "full_pm_1_berth": 0.3},
        "slow_no_bus_lane": {"speed_am_kmh": 20.0, "speed_am_q3_kmh": 22.0}}


@pytest.mark.parametrize("changes, expected", [
    ({}, "clear clear some clear"),                                                                        # too short: never better than some doubt
    ({"osm_gap_m": 30.1}, "check check check check"), ({"osm_gap_m": 30.0}, "clear clear some clear"), ({"osm_same_carriageway": "no"}, "check check check check"),
    ({"paint_check": "conflicts"}, "check check check clear"), ({"paint_check": "mixed"}, "some some some clear"), ({"paint_check": "no paint"}, "clear clear some clear"),
    ({"set_back_m": 2.5}, "check clear check clear"), ({"exit_taper_m": 46.0}, "check check some clear"),
    ({"junction_seen": "LTA"}, "clear check some clear"), ({"front_from": "stop position"}, "clear some some clear"),
    ({"right_lanes": NAN}, "clear some some clear"), ({"turn_unknown_am_per_h": 3.0}, "clear some some clear"),
    ({"junction_gap_m": 70.1}, "clear some some clear"), ({"junction_gap_m": 70.0}, "clear clear some clear"),
    ({"volume_flag": "surge"}, "clear clear some clear"), ({"road_matched_share": 0.74}, "clear clear some some"),
    ({"note": "Moved.", "note_on": "near_signals slow_no_bus_lane"}, "clear check some check")])
def test_how_sure(changes, expected):
    got = [judged(**{**FLAG[p], **changes})[f"{p}_sure"].split()[0] for p in ss.PROBLEMS]
    assert " ".join(got) == expected


@pytest.mark.parametrize("changes, sure, said", [
    ({}, "some", "came out too low at most of them"), ({"volume_flag": "surge"}, "check", "jumped in August 2026"), ({"volume_flag": "drop"}, "check", "fell in August 2026"), ({"volume_flag": "not tested"}, "some", ""),
    ({"boardings_am_per_bus": 40.1}, "check", "40 passengers per bus"), ({"alightings_am_per_bus": 41.0}, "check", "41 passengers per bus"), ({"boardings_pm_per_bus": 42.0}, "check", "42 passengers"),
    ({"alightings_pm_per_bus": 43.0}, "check", "43 passengers"), ({"alightings_pm_per_bus": 40.0}, "some", ""),
    ({"room_m": 28.0}, "some", "count for one more bus"), ({"room_m": 27.9}, "some", ""),
    ({"deep_length_m": 43.0, "full_pm_2_berths": 0.1}, "check", "read that way 2 buses fit."), ({"deep_length_m": 42.9}, "some", ""), ({"deep_length_m": 43.0, "full_pm_2_berths": 0.15}, "some", ""), ({"deep_length_m": NAN}, "some", "")])
def test_how_sure_our_own_estimate_is(changes, sure, said):
    j = judged(**{"full_pm_1_berth": 0.3, **changes}); assert j["too_short"] == "our estimate only" and j["too_short_sure"].split()[0] == sure and said in j["why_not_sure"]
    assert said or not any(w in j["why_not_sure"] for w in ("August", "passengers", "one more bus", "that way"))


def test_how_sure_where_the_kind_of_stop_or_the_turn_is_not_known():
    assert judged(stop_form="unclear", **FLAG["near_signals"])["near_signals_sure"] == "check the data first"
    j = judged(junction_gap_m=5.0, turn_unknown_pm_per_h=4.0); assert j["near_signals_sure"] == "check the data first" and "No bus is known to turn right" in j["near_signals_why"]
    j = judged(junction_gap_m=5.0, osm_lanes=3.0); assert j["near_signals_sure"] == "clear"                        # lanes do not matter without a right turn
    j = judged(give_way_box="no", osm_gap_m=80.0, **FLAG["too_short"]); assert j["why_not_sure"].count("80 m apart") == 1 == j["check_on_site"].count("80 m apart")


def test_a_long_stop_on_the_second_hand_list_speaks_against_too_short():
    for changes in ({"buses_pm_per_h": 45.0}, {"full_pm_1_berth": 0.3}):
        j = judged(**changes, long_stop_listed="yes"); assert j["too_short_sure"] == "check the data first" and "names this as a long stop for several buses" in j["why_not_sure"] and "fan website" not in j["also_seen"] and "fan website" not in judged(**changes)["why_not_sure"]
    j = judged(long_stop_listed="yes", give_way_box="no"); assert "names this as a long stop" in j["also_seen"] and j["no_help_out_sure"] == "clear"


def test_traffic_faster_than_the_limit_may_belong_to_another_road():
    said = "is above the speed limit of 50 km/h, so the speeds may belong to the road next to it."; j = judged(speed_am_kmh=60.1); assert j["also_seen"] == f"Morning traffic of 60 km/h {said}" and judged(speed_am_kmh=60.0)["also_seen"] == "" == judged(speed_am_kmh=60.1, speed_limit_kmh=NAN)["also_seen"]
    j = judged(speed_am_kmh=65.0, speed_am_q3_kmh=66.0, speed_night_kmh=80.0); assert (j["slow_no_bus_lane"], j["slow_no_bus_lane_sure"], j["also_seen"]) == ("yes", "check the data first", "") and said in j["why_not_sure"]


def test_two_counts_of_the_lanes_that_differ_are_named():
    base = {**RIGHT, "approach_tag": "x", "approach_lanes": 5.0, "right_lanes": 1.0, "junction_gap_m": 119.0}
    j = judged(**base, lanes=3.0, osm_lanes=4.0); assert (j["near_signals"], j["near_signals_sure"]) == ("yes", "some doubt") and "LTA's paint shows 3 lanes beside the stop, OpenStreetMap 4." in j["why_not_sure"]
    j = judged(**base, lanes=3.0, osm_lanes=2.0); assert (j["near_signals"], j["near_signals_sure"]) == ("yes", "check the data first") and "OpenStreetMap 2; with that number the stop would not surely be too close." in j["why_not_sure"]
    assert "The number of lanes at the stop is not known." in judged(**{**base, "junction_gap_m": 50.0}, lanes=NAN)["why_not_sure"]


# ---------------------------------------------------------------- facts, measures, site check
def test_facts_that_raise_no_flag():
    narrow = {**INLANE, "lanes": 1.0, "strip_m": 6.4}
    assert "cars cannot pass a standing bus. LTA asks for 6.5 m" in judged(**narrow)["also_seen"] and "without crossing the centre line" in judged(**narrow, two_way="yes")["also_seen"]
    assert judged(**{**narrow, "strip_m": 6.5})["also_seen"] == judged(**{**narrow, "strip_m": -1.0})["also_seen"] == judged(lanes=1.0, strip_m=5.0)["also_seen"] == ""
    assert "only 2.5 m deep" in judged(set_back_m=2.5)["also_seen"] and judged(set_back_m=2.6)["also_seen"] == ""
    lane = lambda m: judged(bus_lane="normal", bus_lane_ends_m=m)["also_seen"]; assert "ends 100 m after it" in lane(100.0) and lane(101.0) == lane(-1.0) == lane(NAN) == ""


@pytest.mark.parametrize("changes, metres", [({"signal_behind_m": 69.0}, 29), ({"signal_behind_m": 70.0}, None), ({"signal_behind_m": 20.0}, 0), ({"signal_behind_m": 69.0, "signal_behind_at": "crossing only"}, None),
                                             ({**INLANE, "signal_behind_m": 66.0}, 49), ({**INLANE, "signal_behind_m": 67.0}, None), ({**INLANE, "signal_behind_m": 49.0, "back_m": NAN}, 49)])
def test_stop_just_after_a_junction(changes, metres):
    text = judged(**changes)["also_seen"]; assert (f"starts {metres} m after a junction" in text) if metres is not None else text == ""


@pytest.mark.parametrize("changes, gap, text", [
    ({"signal_gap_m": 4.0}, 4.0, "4 m after the way out."), ({"signal_gap_m": 19.9}, 19.9, "20 m after the way out."), ({"signal_gap_m": 20.0}, 20.0, ""), ({"signal_gap_m": -1.6}, -1.6, "2 m before the end of the way out."), ({"signal_gap_m": -1.4}, -1.4, "about at the end of the way out."),
    ({"signal_gap_m": 1.4}, 1.4, "about at the end of the way out."), ({"signal_gap_m": 1.5}, 1.5, "2 m after the way out."), ({**INLANE, "signal_gap_m": 0.0}, 0.0, "about at the front of the stop."), ({**INLANE, "signal_gap_m": 4.0}, 4.0, "4 m after the front of the stop."), ({**INLANE, "signal_gap_m": -3.0}, -3.0, "3 m before the front of the stop."),
    ({"signal_gap_m": 4.0, "junction_gap_m": 14.0}, NAN, ""), ({"signal_gap_m": 4.0, "junction_gap_m": 14.1}, 4.0, "4 m after"), ({"signal_gap_m": 4.0, "junction_gap_m": NAN}, 4.0, "4 m after"), ({"signal_gap_m": NAN}, NAN, ""),
    ({"signal_gap_m": 4.0, "signals_by_eye": "cannot tell"}, NAN, ""), ({"signal_gap_m": 4.0, "signals_by_eye": "crossing only"}, 4.0, "4 m after")])
def test_a_pedestrian_crossing_at_the_way_out(changes, gap, text):
    j = judged(**changes); assert j["crossing_after_m"] == pytest.approx(gap, nan_ok=True) and j["also_seen"] == ("" if not text else j["also_seen"]) and text in j["also_seen"] and ("A pedestrian crossing with signals is " in j["also_seen"]) == bool(text)


def test_notes_and_the_second_hand_list_are_shown_in_the_row():
    j = judged(note="Moved.", note_on="no_help_out", give_way_box="no"); assert j["also_seen"] == "" and j["why_not_sure"] == "Moved."                         # said once
    j = judged(note="LTA calls this a temporary stop.", note_on="no_help_out", b_signal_listed="yes"); assert j["also_seen"] == "LTA calls this a temporary stop. A second-hand list names a signal for buses (B-signal) at or near this stop."
    assert judged(note="Moved.", note_on="no_help_out", give_way_box="no")["no_help_out_sure"] == "check the data first" and judged(note="Moved.", note_on="too_short", give_way_box="no")["no_help_out_sure"] == "clear"


@pytest.mark.parametrize("changes, room, fits", [
    ({}, 290, True), ({"stop_line_ahead_m": 29.0}, 19, False), ({"stop_line_ahead_m": 30.0}, 20, False), ({"stop_line_ahead_m": 32.0}, 22, True), ({"stop_line_ahead_m": 31.9}, 21.9, False),        # taper of 20 m and 2 m
    ({"crossing_m": 35.0}, 25, True), ({"signal_gap_m": 4.0}, 24, True), ({"signal_gap_m": 1.9}, 21.9, False), ({"junction_gap_m": 3.0}, 23, True),
    ({"exit_taper_m": 10.0, "stop_line_ahead_m": 39.0}, 19, False), ({"exit_taper_m": 10.0, "stop_line_ahead_m": 40.0}, 20, True), ({"exit_taper_m": 28.0, "signal_gap_m": 1.0}, 29, False),
    ({"exit_taper_m": NAN, "stop_line_ahead_m": 40.0}, 30, True), ({"crossing_m": 5.0}, -5, False)])
def test_room_for_a_give_way_box(changes, room, fits):
    assert ss.room_for_box(stop(**changes), R) == pytest.approx(room); j = judged(give_way_box="no", **changes)
    assert ("Bus priority box" in j["measures"]) == fits and ("Bus priority box: it would reach the line painted across the road" in j["not_suggested"]) == (not fits)


@pytest.mark.parametrize("limit, offered, why", [(60.0, True, ""), (40.0, True, ""), (70.0, False, "the speed limit is 70 km/h. LTA's road markings show a box at 1 of 506 bays with a limit above 60 km/h."), (NAN, False, "the speed limit is not known.")])
def test_a_give_way_box_only_up_to_60(limit, offered, why):
    j = judged(give_way_box="no", speed_limit_kmh=limit); assert ("Bus priority box" in j["measures"]) == offered and (f"Bus priority box: {why}" in j["not_suggested"]) == (not offered)


@pytest.mark.parametrize("changes, width", [
    ({"junction_gap_m": 79.0}, "one lane"), ({"junction_gap_m": 80.0}, None), ({"junction_gap_m": -1.0}, None), ({"junction_gap_m": 79.0, **RIGHT}, "the whole carriageway"),
    ({"junction_gap_m": 119.0, "lanes": 3.0, **RIGHT}, "at least one lane"), ({"junction_gap_m": 159.0, "lanes": 4.0, **RIGHT}, "at least two lanes"), ({"junction_gap_m": 159.0, "lanes": 4.0}, "one lane"),
    ({"junction_gap_m": 119.0, "lanes": 3.0, **RIGHT, "approach_lanes": 3.0, "right_lanes": 2.0}, None),       # one lane change by the turn lanes
    ({"junction_gap_m": 100.0, "lanes": 4.0, **RIGHT, "approach_lanes": 3.0, "right_lanes": 2.0}, None)])      # 1 or 2: the fewer count
def test_yellow_box_at_the_bay_exit(changes, width):
    j = judged(give_way_box="no", **changes); assert ("Yellow box at the bay exit" in j["measures"]) == (width is not None) and (width is None or f"across {width} at a bay" in j["measures_why"])


def test_a_road_without_any_line_ahead_has_room():
    assert "Bus priority box: no stop line or crossing is near the way out; the box needs about 20 m." in judged(give_way_box="no", stop_line_ahead_m=NAN, crossing_m=NAN, signal_gap_m=NAN, junction_gap_m=NAN)["measures_why"].replace("No stop", "no stop")


def test_no_yellow_box_that_would_reach_a_crossing():
    assert "Yellow box at the bay exit: it would reach the line painted across the road 2 m before the end of the way out." in judged(give_way_box="no", junction_gap_m=-2.0)["not_suggested"]
    j = judged(give_way_box="no", junction_gap_m=70.0, signal_gap_m=1.0); assert "box" not in j["measures"] and "Yellow box at the bay exit: it would reach the line painted across the road about at the end of the way out." in j["not_suggested"]


@pytest.mark.parametrize("changes, fits", [
    ({}, True), ({"speed_limit_kmh": 60.0}, True), ({"speed_limit_kmh": 70.0}, False), ({"speed_limit_kmh": NAN}, False), ({"lanes": 1.0, "osm_lanes": 1.0}, False), ({"joins_before": "yes"}, False),
    ({"buses_pm_per_h": 40.0, "room_m": 30.0}, False), ({"buses_pm_per_h": 39.9, "room_m": 30.0}, True), ({"buses_pm_per_h": 59.0, "lanes": 3.0, "room_m": 30.0}, True),        # many buses on two lanes
    ({**RIGHT, "lanes": 4.0, "junction_gap_m": 160.0}, True)])
def test_stop_in_the_lane_instead_of_the_bay(changes, fits):
    assert ("Stop in the lane" in judged(give_way_box="no", **changes)["measures"]) == fits and "Stop in the lane" not in judged(full_pm_1_berth=0.3, **{k: v for k, v in changes.items() if k != "junction_gap_m"})["measures"]


def test_why_no_stop_in_the_lane_and_what_to_settle_first():
    j = judged(give_way_box="no", buses_pm_per_h=53.0, room_m=30.0); assert "Stop in the lane instead of the bay: about 53 buses an hour would stand in one of only 2 lanes." in j["not_suggested"]
    j = judged(give_way_box="no", lanes=1.0); assert "Stop in the lane instead of the bay: it needs 2 lanes. LTA's paint shows 1 lane beside the stop, OpenStreetMap 2." in j["not_suggested"]
    no = lambda **c: judged(give_way_box="no", **c)["not_suggested"]; assert "the speed limit is 70 km/h, and LTA has such stops on roads for up to 60 km/h." in no(speed_limit_kmh=70.0) and "Stop in the lane instead of the bay: the speed limit is not known." in no(speed_limit_kmh=NAN)
    assert "another road joins within 50 m before the stop." in no(joins_before="yes") and "Their number is not known." in no(lanes=NAN) and "The road has 1 this way." in no(lanes=1.0, osm_lanes=1.0)
    j = judged(give_way_box="no", osm_lanes=1.0); assert "Stop in the lane" in j["measures"] and "Traffic behind the bus has to wait or change lane. LTA's paint shows 2 lanes beside the stop, OpenStreetMap 1: count them first." in j["measures_against"]
    assert "high roof, as next to a station, so settle that first." in judged(give_way_box="no", stop_name="Opp Clementi Stn Exit A")["measures_against"] and "station" not in judged(give_way_box="no", stop_name="Stnley Rd")["measures_against"]
    near = {**RIGHT, "lanes": 3.0, "osm_lanes": 3.0, "approach_tag": "x", "approach_lanes": 5.0, "right_lanes": 1.0}                                 # 2 or 3 lane changes: a stop in the lane needs 80 or 120 m
    assert "Stop in the lane" in judged(**near, junction_gap_m=100.0)["measures"] and "Stop in the lane instead of the bay: the bus would leave about 119 m before the stop line, and LTA asks for 120 m there." in judged(**near, junction_gap_m=99.0)["not_suggested"]


def test_measures_near_the_signals():
    j = judged(**RIGHT, lanes=3.0, junction_gap_m=60.0)
    assert j["measures"].split("; ") == ["Stop in the lane instead of the bay", "Bus goes first at the signals", "Move the stop"] and j["not_suggested"] == ""
    assert "The bus would leave about 80 m before the stop line, and for a stop in the lane LTA asks for 80 m." in j["measures_why"] and "about 60 m further back" in j["measures_why"]
    j = judged(**RIGHT, lanes=3.0, junction_gap_m=45.0); assert "Stop in the lane" not in j["measures"] and "about 65 m before the stop line, and LTA asks for 80 m there." in j["not_suggested"]
    j = judged(**INLANE, junction_gap_m=5.0); assert j["measures"] == "Move the stop"                       # nobody turns right, and there is no bay
    j = judged(**INLANE, junction_gap_m=10.1); assert j["measures"] == "" and j["not_suggested"] == "Move the stop: less than 10 m are missing, which is within the reading error." and judged(**INLANE, junction_gap_m=10.0)["measures"] == "Move the stop"
    listed = judged(**RIGHT, junction_gap_m=45.0, b_signal_listed="yes")["measures_against"]; assert "A second-hand list already names a B-signal at or near this stop: find out which buses it serves." in listed and "second-hand" not in judged(**RIGHT, junction_gap_m=45.0)["measures_against"]


def test_measures_for_the_room():
    j = judged(buses_pm_per_h=46.0); assert j["measures"].split("; ") == ["Longer stop", "Share the services between two stops"] and "asks for room for 2 buses, which takes about 32 m of straight kerb. Today the straight part is 18 m." in j["measures_why"] and "3 services share room for 1 bus." in j["measures_why"]
    assert "two bays 10 m apart, for 2 and 2 buses" in judged(buses_pm_per_h=85.0)["measures_why"] and "for 2 and 3 buses" in judged(buses_pm_per_h=105.0)["measures_why"] and "Share" not in judged(buses_pm_per_h=46.0, services=1.0)["measures"]
    j = judged(full_pm_1_berth=0.5); assert j["too_short"] == "our estimate only" and j["measures"] == j["not_suggested"] == ""             # our own estimate suggests nothing
    j = judged(full_pm_1_berth=0.5, give_way_box="no"); assert "Bus priority box" in j["measures"] and "Longer stop" not in j["measures"] and "Share" not in j["measures"]


def test_a_bus_lane_only_for_30_buses_and_no_measure_below_10():
    slow = {"speed_am_kmh": 20.0, "speed_am_q3_kmh": 22.0}; j = judged(**slow, buses_am_per_h=30.0); assert j["measures"] == "Bus lane past the stop" and "and about 30 buses an hour stop here." in j["measures_why"]
    j = judged(**slow, buses_am_per_h=29.4); assert j["measures"] == "" and j["not_suggested"] == "Bus lane past the stop: about 29 buses an hour. LTA gives no minimum, but nine in ten stops with a bus lane have 31 or more."
    assert "Close the gap in the bus lane: about 20" in judged(**slow, bus_lane="nearby: normal", bus_lane_ends_m=-35.0)["not_suggested"]
    few_buses = dict(give_way_box="no", buses_am_per_h=9.9, buses_pm_per_h=3.0); j = judged(**few_buses); assert (j["no_help_out"], j["measures"]) == ("yes", "") and j["not_suggested"] == "All measures: fewer than 10 buses an hour stop here in the busier peak."
    assert "Bus priority box" in judged(**{**few_buses, "buses_am_per_h": 10.0})["measures"]


def test_what_speaks_against_each_measure_is_in_the_row():
    j = judged(give_way_box="no", **RIGHT, junction_gap_m=60.0, buses_pm_per_h=46.0, **{"speed_am_kmh": 20.0, "speed_am_q3_kmh": 22.0}, lanes=3.0)
    names = j["measures"].split("; "); assert len(names) == 8 and all(f"{m}: {ADVICE[m][0]}." in j["measures_against"] and f"{m}: " in j["measures_why"] for m in names)


# ---------------------------------------------------------------- the checks on site
def todo(**changes):
    return [t for t in re.split(r"(?:^| )(?=\d\. [A-Z])", judged(**changes)["check_on_site"]) if t]


def test_checks_on_site_are_numbered_and_at_most_five():
    everything = dict(give_way_box="no", **RIGHT, **LANES, junction_gap_m=60.0, signal_gap_m=5.0, buses_pm_per_h=46.0, speed_am_kmh=20.0, speed_am_q3_kmh=22.0, lanes=3.0, set_back_m=2.1, osm_gap_m=45.0, exit_taper_m=50.0)
    t = todo(**everything); assert [x[:2] for x in t] == ["1.", "2.", "3.", "4.", "5."] and "LTA's pole and OpenStreetMap's stop are 45 m apart" in t[0] and "60 m in the drawing, LTA asks for 120 m." in t[1]
    assert "Look for a bus priority box, a yellow box or a bus lane" in t[2] and "18 m in the drawing, room for 1 bus. From 30 m on, 2 buses fit." in t[3] and "Look for bus lane lines and signs: the drawings show none. Count the lanes: 3 in the drawing." in t[4]
    assert judged(osm_gap_m=45.0)["check_on_site"] == "" and todo(full_pm_1_berth=0.2, osm_gap_m=45.0)[0].startswith("1. Make sure this is the place")             # nothing to check where nothing is flagged
    assert ss.numbered(ss.most_telling([(2, "B.", True), (1, "A.", False), (2, "C.", False)], most=2)) == "1. A. 2. B."


def test_each_check_on_site_has_its_reason_and_its_figure():
    said = lambda **c: " ".join(todo(**c)); bay = dict(give_way_box="no")
    assert todo(**bay) == ["1. Look for a bus priority box, a yellow box or a bus lane beside the way out: the drawings of September 2026 show none.", "2. In 15 minutes, time how long each bus waits before it can pull out; about 5 buses should come.",
                           "3. Look for side roads and driveways along the first 20 m of the way out, where a bus priority box would lie.", "4. Look at the shelter and along the road: is it a high roof, and can drivers see a standing bus in time?"]
    assert "From the footpath, see whether a standing bus is clear of the traffic lane: the bay is 2.1 m deep in the drawing, and a bus is up to 2.6 m wide." in said(**bay, set_back_m=2.1) and "crossing 5 m after the way out: do its signals hang on an arm over the road?" in said(**bay, signal_gap_m=5.0)
    assert "Count the lanes beside the stop: 2 by LTA's paint, 3 in OpenStreetMap." in said(**bay, osm_lanes=3.0) and "way out was read as 46 m long." in said(**bay, exit_taper_m=46.0) and "on different roads." in said(**bay, osm_same_carriageway="no", osm_gap_m=NAN)
    near = {**RIGHT, "junction_gap_m": 45.0}; assert "Count the lanes that turn right at the stop line: 1 of 3 in OpenStreetMap." in said(**near, **LANES) and "the map does not say." in said(**near) and "In 15 minutes, watch the buses that turn right (about 3 buses should come)" in said(**near)
    assert ss.quarter(2.9) == "fewer than 1 bus" and ss.quarter(3.0) == "about 1 bus" and ss.quarter(8.0) == "about 2 buses"
    assert "the front of the yellow outline to the stop line: 5 m in the drawing" in said(**INLANE, junction_gap_m=5.0) and "in the drawing the line lies 4 m before that end, LTA asks for 80 m." in said(**{**near, "junction_gap_m": -4.0})
    assert "from the stop pole to" in said(**near, front_from="stop position") and "do not agree" in said(**near, junction_seen="LTA") and "do not agree" in said(junction_gap_m=5.0, signals_by_eye="junction") and "do not agree" not in said(**near)
    assert "In 15 minutes, watch how many buses stand in the bay at once: does one wait behind it?" in said(buses_pm_per_h=46.0) and "Pace the free kerb" in said(buses_pm_per_h=46.0) and "see whether the queue reaches the stop" in said(speed_am_kmh=20.0, speed_am_q3_kmh=22.0) and "Look for a place" in said(**near)
    assert said(full_pm_1_berth=0.4) == "1. In 15 minutes, count the buses that wait behind the stop because it is full: our estimate is about 2 buses." and "our estimate says most of them, so probably more fit." in said(full_pm_1_berth=0.5)


def test_paint_that_only_the_drawing_shows_is_the_first_thing_to_look_at():
    """Also where nothing is flagged: the card says "look at this first", so the form has to ask."""
    j = judged(give_way_box="no", exit_paint="a yellow box"); assert j["check_on_site"] == "1. Look for a yellow box that the drawing shows beside the way out." and j["visit"] == "About 5 minutes, at any time of day." and j["measures"] == ""
    assert judged(speed_am_kmh=20.0, lane_paint="yes")["check_on_site"] == "1. Look for bus lane paint and signs that the drawing shows beside the stop." and judged(speed_am_kmh=NAN, lane_paint="yes")["check_on_site"] == "" == judged(exit_paint="a yellow box")["check_on_site"]
    assert "Look for a yellow box and bus lane paint that" in todo(give_way_box="no", exit_paint="a yellow box; bus lane paint", buses_pm_per_h=46.0)[0] and "Pace the straight part" in todo(give_way_box="no", exit_paint="a yellow box; bus lane paint", buses_pm_per_h=46.0)[1]


def test_all_counts_of_a_stop_belong_to_one_peak_and_one_watch():
    """Traffic speeds are of the morning, the estimate has a peak of its own, and so have the buses that turn right."""
    when = lambda **c: judged(**c)["visit"]; slow = {"speed_am_kmh": 20.0, "speed_am_q3_kmh": 22.0}
    assert when(give_way_box="no") == "About 25 minutes, on a weekday between 07:30 and 08:30. One watch of 15 minutes answers all counts." and "between 17:00 and 19:00" in when(give_way_box="no", buses_pm_per_h=21.0) and when() == ""          # three other checks: 15 + 9 minutes
    assert "07:30" in when(give_way_box="no", buses_pm_per_h=30.0, **slow) and "about 5 buses should come" in " ".join(todo(give_way_box="no", buses_pm_per_h=30.0, **slow)) and "about 8 buses should come" in " ".join(todo(give_way_box="no", buses_pm_per_h=30.0))
    assert "17:00" in when(full_pm_1_berth=0.3) and "07:30" in when(buses_am_per_h=45.0) and "17:00" in when(buses_am_per_h=45.0, full_pm_1_berth=0.4) and "about 10 buses should come" in " ".join(todo(give_way_box="no", buses_am_per_h=60.0, buses_pm_per_h=40.0, full_pm_1_berth=0.3))
    turn = {**RIGHT, "junction_gap_m": 30.0}; assert "07:30" in when(**turn) and "17:00" in when(**{**turn, "turn_right_pm_per_h": 13.0}) and "about 3 buses should come" in " ".join(todo(**{**turn, "turn_right_pm_per_h": 13.0})) and "07:30" in when(**{**turn, "turn_right_pm_per_h": 13.0}, give_way_box="no")
    assert when(**INLANE, junction_gap_m=5.0) == "About 10 minutes, at any time of day." and when(full_pm_1_berth=0.3) .startswith("About 15 minutes, on a weekday between 17:00 and 19:00.") and "17:00" in when(**{**turn, "turn_right_am_per_h": 0.0, "turn_right_pm_per_h": 0.0, "buses_pm_per_h": 21.0})


# ---------------------------------------------------------------- order, checks, counts
def few(*changes):
    return pd.DataFrame([stop(stop=f"1000{i}", **c) for i, c in enumerate(changes, 1)])


def test_ranks_and_ties():
    t = ss.screen(few({"give_way_box": "no"}, {"give_way_box": "no", "buses_am_per_h": 50.0, "room_m": 30.0}, {}, {"give_way_box": "no"}), R, ADVICE)
    assert t.no_help_out_rank.tolist()[:2] == [2, 1] and math.isnan(t.no_help_out_rank[2]) and t.no_help_out_rank[3] == 3
    t = ss.screen(few({**RIGHT, "junction_gap_m": 5.0, "turn_right_am_per_h": 9.5}, {"junction_gap_m": 5.0, "buses_am_per_h": 39.0}, {**RIGHT, "junction_gap_m": 60.0}), R, ADVICE)
    assert t.near_signals_rank.tolist() == [2, 3, 1]                                                     # right-turning buses first, then all buses
    t = ss.screen(few({"buses_pm_per_h": 45.0, "full_pm_1_berth": 0.6}, {"buses_pm_per_h": 65.0, "room_m": 30.0, "full_pm_2_berths": 0.2}, {"buses_pm_per_h": 62.0}, {"full_pm_1_berth": 0.9}, {"buses_pm_per_h": 65.0, "room_m": 44.0}, {"buses_pm_per_h": 85.0, "room_m": 44.0}), R, ADVICE)
    assert t.too_short_rank.fillna(0).tolist() == [4, 3, 1, 0, 0, 2] and t.too_short.tolist()[3:5] == ["our estimate only", "no"]        # buses above the table's limit, not the share: 5, 5, 22, -, -, 5; then all buses


def test_auc_counts_ties_half_and_the_interval_repeats():
    assert ss.auc([3, 4], [1, 2]) == 1 and ss.auc([1], [1]) == 0.5 and ss.auc([2, 0], [1, 1]) == 0.5 and ss.auc([1, 2], [1, 3]) == pytest.approx((0.5 + 1) / 4)
    a = ss.auc_with_interval([5, 6, 7, NAN], [1, 2, 6, 3, 4], draws=200); assert a == ss.auc_with_interval([5, 6, 7], [1, 2, 6, 3, 4], draws=200)
    assert (a["treated"], a["others"], a["auc"], a["median_treated"]) == (3, 5, 0.9, 6.0) and a["ci95"][0] < 0.9 < a["ci95"][1] == 1.0


def test_wilson_interval():
    s = ss.share_with_interval(10, 20); assert s["share"] == 0.5 and s["ci95"] == [0.299, 0.701] and ss.share_with_interval(0, 0)["share"] is None


def test_checks_on_a_handful_of_stops():
    rows = few({"give_way_box": "no"}, {"give_way_box": "no", "exit_box": "yes"}, {**RIGHT, "junction_gap_m": 30.0}, {"junction_gap_m": 90.0, "speed_limit_kmh": 60.0}, {"junction_gap_m": NAN, "speed_limit_kmh": 70.0}, {"place": "interchange or terminal"},
               {"give_way_box": "no", "give_way_line": "yes", "room_m": 46.0}, {**INLANE, "room_m": NAN, "buses_am_per_h": 90.0}, {**INLANE, "buses_am_per_h": 90.0})
    t = ss.tidy(ss.screen(rows, R, ADVICE)); c = ss.checks(t, rows, ["10003", "10004", "10005", "10006", "99999"], ["10007", "10001", "10008"], R); v1, v2, v3, v4 = c.values()
    assert (v1["yellow_box_counts_as_help"], v1["yellow_box_ignored"], v1["cannot_tell"], v1["bays_judged"]) == (1, 2, 0, 6)
    assert v2["boxes_by_speed_limit"] == {"up_to_60": {"bays": 5, "with_a_box": 3}, "above_60": {"bays": 1, "with_a_box": 1}, "not_known": 0} and v2["speed_limit_kmh"]["treated"] == 4
    assert (v3["of_the_flagged_with_right_turning_buses"], v3["listed_where_the_screen_names_a_b_signal"]) == (1, 1)
    assert (v2["buses_per_h"]["treated"], v2["buses_per_h"]["others"]) == (4, 2)                          # the box or its give-way line; stops in the lane and stops left out do not count
    assert (v3["listed"], v3["in_the_screen"]) == (5, 4) and v3["flagged_of_listed"]["yes"] == 1 and v3["flagged_of_listed"]["of"] == 4
    assert v3["flagged_of_listed_with_signals_ahead"]["of"] == 2 and v3["flagged_of_all_with_signals_ahead"]["of"] == 7
    assert list(v3["missed"]) == ["10004", "10005", "10006"] and "90 m to the signals, LTA asks for 20 m; no bus turns right" in v3["missed"]["10004"]
    assert v3["missed_by_reason"] == {"far enough by LTA's distance, no bus turns right in the peaks": 1, "no junction with signals found": 1, "left out": 1}
    assert ss.why_missed(t.iloc[3].replace({0.0: 5.0}))[0] == "far enough by LTA's distance, buses turn right"
    assert "no junction with signals" in v3["missed"]["10005"] and "left out: bus interchange" in v3["missed"]["10006"]
    assert (v4["room_for_3_or_more"], v4["room_not_known"], list(v4["fewer"])) == (1, 1, ["10001", "10008"]) and "length not known" in v4["fewer"]["10008"]
    assert ss.table_for_inlane_too(rows, t, R) == 1                                                      # only where the length is known
    s = ss.summary(t, rows, R, ["10003"], ["10007"], {}); assert s["stops"] == 9 and s["judged"] == 8 and s["left_out"] == {"bus interchange or terminal": 1} and s["stops_with_a_flag"] == 2
    assert s["stops_by_number_of_flags"] == {"0": 6, "1": 2, "2": 0, "3": 0, "4": 0} and s["problems"]["near_signals"]["with_right_turning_buses"] == 1 and s["measures"]["Bus priority box"] == 1
    assert s["problems"]["no_help_out"]["more_than_40_buses"] == 0 and s["problems"]["too_short"]["more_than_40_buses"] == 0 and s["bus_lane_stops_have_at_least"] is None


def test_right_turning_buses_are_counted_only_at_flagged_stops_of_the_list():
    rows = few({**RIGHT, "junction_gap_m": 30.0}, {**RIGHT, "junction_gap_m": 90.0}, {"junction_gap_m": 5.0, "give_way_box": "no"}); v3 = list(ss.checks(ss.tidy(ss.screen(rows, R, ADVICE)), rows, ["10001", "10002", "10003"], [], R).values())[2]
    assert (v3["flagged_of_listed"]["yes"], v3["of_the_flagged_with_right_turning_buses"], v3["listed_where_the_screen_names_a_b_signal"]) == (2, 1, 1)


def test_every_cannot_tell_has_its_reason_counted():
    rows = few({"give_way_box": "no", "exit_box": "unknown"}, {"give_way_box": "no", "box_past_exit_m": 1.0}, {"give_way_box": "no", "osm_bus_lane": "yes"}, {"stop_form": "unclear", "give_way_box": "no"},
               {**RIGHT, "lanes": 3.0, "osm_lanes": 3.0, "approach_lanes": 4.0, "right_lanes": 2.0, "junction_gap_m": 100.0}, {"signals_by_eye": "cannot tell"}, {"turn_unknown_am_per_h": 5.0, "junction_gap_m": 50.0},
               {**RIGHT, **EVERY, "junction_gap_m": 50.0}, {"junction_gap_m": -9.0}, {"junction_gap_m": 5.0, "signal_gap_m": 30.0}, {"give_way_box": "no", "exit_paint": "a yellow box"}, {"speed_am_kmh": 20.0, "lane_paint": "yes"},
               {"buses_pm_per_h": 40.0, "deep_length_m": 50.0}, {"room_m": NAN, "full_am_1_berth": 0.3}, {"full_am_1_berth": NAN}, {"speed_am_kmh": NAN}, {"speed_am_kmh": 20.0, "osm_lanes": 1.0}, {"speed_am_kmh": 20.0, "osm_bus_lane": "yes"}, {"speed_am_kmh": 20.0, "lanes": NAN})
    P = ss.summary(ss.tidy(ss.screen(rows, R, ADVICE)), rows, R, [], [], {})["problems"]; assert all(set(v["cannot_tell_because"].values()) == {1} and sum(v["cannot_tell_because"].values()) == v["cannot tell"] for v in P.values())


def test_more_than_40_buses_and_our_own_estimate_are_counted_apart():
    rows = few({"give_way_box": "no", "buses_am_per_h": 40.0, "room_m": 30.0}, {"give_way_box": "no", "buses_am_per_h": 40.1, "room_m": 30.0}, {"full_pm_1_berth": 0.2}, {**INLANE, "full_pm_1_berth": 0.9}, {"buses_am_per_h": 41.0, "full_pm_1_berth": 0.3})
    s = ss.summary(ss.tidy(ss.screen(rows, R, ADVICE)), rows, R, [], [], {}); a, c = s["problems"]["no_help_out"], s["problems"]["too_short"]
    assert (a["yes"], a["more_than_40_buses"], c["yes"], c["more_than_40_buses"], c["no"]) == (2, 1, 1, 1, 2) and s["stops_with_a_flag"] == 3
    e = c["our_estimate_only"]; assert (e["stops"], e["bays"], e["most_buses_would_find_it_full"]) == (2, 1, 1) and e["sure"] == {"clear": 0, "some doubt": 1, "check the data first": 1} and c["signs"] == {"strong": 1}


def test_the_range_of_our_estimate_comes_from_the_ends_of_the_assumptions():
    """One bus holds a space for 4 + 10 + 20 x 1.78 = 49.6 s; 14 buses an hour fill it for 19%. With all the low ends 28.8 s and 11%, with all the high ends 79.8 s and 31%."""
    base = dict(buses_am_per_h=14.0, buses_pm_per_h=1.0, boardings_am_per_bus=20.0, alightings_am_per_bus=1.0); rows = few(base, {**base, "place": "interchange or terminal"}, {**base, "buses_am_per_h": 9.0}, {"buses_pm_per_h": 45.0, "boardings_pm_per_bus": 20.0})
    assert {end: ss.estimate_at(rows, R, end) for end in ("value", "low", "high")} == {"value": {"our_estimate_only": 1, "with_the_sign": 2}, "low": {"our_estimate_only": 0, "with_the_sign": 1}, "high": {"our_estimate_only": 2, "with_the_sign": 3}}


def test_the_second_look_is_held_against_what_the_tables_count():
    rows = few({"exit_paint": "a bus priority box"}, {}, {"give_way_box": "no", "exit_box": "yes", "exit_paint": "a yellow box; bus lane paint"}, {"bus_lane": "normal", "give_way_box": "no", "lane_paint": "yes"}, {**INLANE, "bus_lane": "full-day"}, {"place": "interchange or terminal", "bus_lane": "normal"}, {**INLANE, "exit_box": "yes"}, {"lane_paint": "yes", "bus_lane": "nearby: normal"}, {"lane_paint": "yes", "give_way_box": "no"})
    assert ss.second_look(rows, R) == {"bus priority box": {"in_the_tables": 3, "seen_again": 1}, "yellow box beside the way out": {"in_the_tables": 1, "seen_again": 1}, "bus lane at the stop": {"in_the_tables": 2, "seen_again": 1}}


def test_the_usual_number_of_buses_at_stops_with_a_bus_lane():
    rows = few(*({"bus_lane": "normal", "buses_am_per_h": float(n)} for n in range(30, 130, 10)), {"buses_am_per_h": 1.0}, {"bus_lane": "normal", "buses_am_per_h": 1.0, "place": "interchange or terminal"}); assert ss.bus_lane_usual(rows.assign(buses_pm_per_h=0.0), R) == pytest.approx(39)


# ---------------------------------------------------------------- files
def rows_of(name, folder="data/reference"):
    with open(ROOT / folder / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_limits_come_from_the_rules_file(tmp_path):
    text = (ROOT / "data/reference/stop_screen_rules.csv").read_text(encoding="utf-8"); (tmp_path / "r.csv").write_text(text.replace("before_other_junction,too close to signals,20", "before_other_junction,too close to signals,25"), encoding="utf-8")
    other = ss.load_rules(tmp_path / "r.csv"); assert ss.near_signals(stop(junction_gap_m=22.0), other)[0] == "yes" and ss.near_signals(stop(junction_gap_m=22.0), R)[0] == "no"


def test_every_lta_figure_is_the_one_in_the_design_rules():
    rules = rows_of("stop_screen_rules.csv"); lta = {r["id"]: r["value"] for r in rows_of("lta_stop_design_rules.csv")}; linked = 0
    assert len({r["id"] for r in rules}) == len(rules) and all(r["source"] and r["rule"] and r["fixed_on"].startswith("2026-12-25") for r in rules)
    for r in rules:
        assert r["kind"] in ("LTA document", "our choice", "outside figure", "counted here") and (r["kind"] != "LTA document" or r["page"] or "drawing" in r["source"]), f"{r['id']}: no page"
        for name in filter(None, r["lta_rule"].split("; ")):
            linked += 1; size = re.fullmatch(r"asks_(\d)_from", r["id"])                  # LTA's size table: buses in the name of the row, places in its value
            assert (name, lta[name]) == (f"bay_size_from_{r['value']}", size[1]) if size else float(lta[name]) == float(r["value"]), r["id"]
    assert linked == 27


def test_measures_file_matches_the_code():
    code = (ROOT / "src" / "stop_screen.py").read_text(encoding="utf-8"); assert all(f'"{m}"' in code for m in ADVICE) and len(ADVICE) == 9
    assert all(against and check for against, check in ADVICE.values())


SECOND_LOOK = ["stop", "exit_paint", "exit_paint_from_m", "lane_paint"]


def test_copies_of_the_tables_hold_only_known_columns():
    import stop_demand
    assert set(ss.LAYOUT) - {"lat", "lon", "deep_length_m"} <= set(sl.COLUMNS) and set(ss.FACTS) <= set(sf.COLUMNS) and set(ss.DEMAND) - {"stop"} <= set(stop_demand.COLUMNS)


def test_from_the_full_tables_to_the_results(tmp_path):
    """Reads the three full tables, writes the copies and the screen."""
    rows = few({"give_way_box": "no"}, {**RIGHT, "junction_gap_m": 30.0}); full = tmp_path / "full"; out = tmp_path / "out"; full.mkdir(); out.mkdir()
    rows.assign(x=29000.0, y=31000.0, lta_x=0.0, lta_y=0.0).assign(x=[29000.0, NAN], lta_x=[0.0, 30000.0], y=[31000.0, NAN], lta_y=[0.0, 32000.0]).drop(columns=["lat", "lon"]).to_csv(full / "stops_geo.csv", index=False)
    rows.to_csv(full / "stops_extra.csv", index=False); rows.rename(columns={"stop": "stop_code"}).to_csv(full / "stops_traffic.csv", index=False)
    rows[["stop"]].assign(exit_paint=["", "a yellow box"], exit_paint_from_m=[NAN, -3.0], lane_paint="no").to_csv(out / ss.PAINT, index=False)
    s = ss.main(["--tables", str(full), "--out", str(out)]); t = ss.read(out / "stop_screen.csv")
    assert t.no_help_out.tolist() == ["yes", "no"] and t.near_signals.tolist() == ["no", "yes"] and s["stops"] == 2
    assert ss.read(out / "stop_layout.csv").deep_length_m.tolist() == [18.0, 18.0]                    # the layout table calls it room_m
    assert t.lat.round(3).tolist() == [1.297, 1.306] and t.lon.round(3).tolist() == [103.842, 103.851]             # LTA's own position where the other is empty
    assert s["inputs"]["stop_layout.csv"]["sha256"] == ss.sha(out / "stop_layout.csv") and s["result_sha256"] == ss.sha(out / "stop_screen.csv")
    before = (out / "stop_screen.csv").read_bytes(); ss.main(["--out", str(out)]); assert (out / "stop_screen.csv").read_bytes() == before        # the copies are enough


def test_tables_must_fit_together(tmp_path):
    rows = few({}, {}); [rows[c].to_csv(tmp_path / n, index=False) for n, (_, c) in ss.TABLES.items()]; rows[SECOND_LOOK].to_csv(tmp_path / ss.PAINT, index=False); assert len(ss.join_tables(tmp_path)) == 2
    pd.concat([rows, rows])[ss.DEMAND].to_csv(tmp_path / "stop_demand.csv", index=False)
    with pytest.raises(ValueError, match="twice"):
        ss.join_tables(tmp_path)
    rows[ss.DEMAND].to_csv(tmp_path / "stop_demand.csv", index=False); rows[:1][ss.FACTS].to_csv(tmp_path / "stop_facts.csv", index=False)
    with pytest.raises(ValueError, match="different stops"):
        ss.join_tables(tmp_path)


# ---------------------------------------------------------------- the check by eye
import stop_screen_check as sc  # noqa: E402


def test_sample_is_half_flagged_repeats_and_leaves_out_what_was_used_before():
    t = pd.DataFrame({"stop": [f"{i:05d}" for i in range(400)], "left_out": [""] * 390 + ["bus interchange or terminal"] * 10})
    for p in ss.PROBLEMS:
        t[p] = "no"
    t.loc[:199, "too_short"] = "yes"; t.loc[200:219, "near_signals"] = "cannot tell"; k = sc.sample(t, ["00001"], skip=["00002", "00300"])
    assert len(k) == 60 and k.flagged.sum() == 30 and k.stop.is_unique and not set(k.stop) & {"00001", "00002", "00300", *t.stop[390:]} and k.number.tolist() == list(range(1, 61))
    assert k.equals(sc.sample(t, ["00001"], skip=["00002", "00300"])) and 5 < k.flagged[:30].sum() < 25 and (k.flagged == (k.stop < "00200")).all()


def test_second_sample_has_twelve_stops_of_each_group_and_repeats():
    kinds = [{"give_way_box": "no"}, {}, {"give_way_box": "no", "give_way_line": "yes"}, {"give_way_box": "no", "exit_box": "yes"}, {"give_way_box": "no", "bus_lane": "normal", "room_m": 30.0}, {"give_way_box": "no", "room_m": 30.0},
             {"give_way_box": "no", "junction_gap_m": 35.0}, {"give_way_box": "no", "junction_gap_m": 35.1}, {"give_way_box": "no", "junction_gap_m": 65.0, **RIGHT}, {"give_way_box": "no", "junction_gap_m": 64.9, **RIGHT}, {"give_way_box": "no", "junction_gap_m": 5.0}, {"give_way_box": "no", "junction_gap_m": 4.9}]
    rows = pd.DataFrame([stop(stop=f"{i:05d}", **kinds[i % 12], **({"place": "interchange or terminal"} if i >= 588 else {"development": "yes"} if i >= 576 else {})) for i in range(600)]); t = ss.tidy(ss.screen(rows, R, ADVICE))
    g = sc.groups(rows[:12]); assert [np.flatnonzero(v).tolist() for v in g.values()] == [[1, 2], [3], [4], [4, 5], [6, 8, 10]]                    # a stop can be in two groups; 15 m from a limit counts, more does not
    skip = [f"{i:05d}" for i in range(200, 600) if i % 12 in (1, 3)]; k = sc.second_sample(t, rows, skip=skip); assert len(k) == 60 == k.stop.nunique() and k.group.value_counts().to_dict() == dict.fromkeys(g, 12) and k.number.tolist() == list(range(1, 61))
    n = k.stop.astype(int); assert not set(k.stop) & set(skip) and n.max() < 576 and all(g[name][i % 12] for name, i in zip(k.group, n)) and k.group[:12].nunique() > 1
    assert k.equals(sc.second_sample(t, rows.sample(frac=1, random_state=2), skip=skip)) and k.flagged.equals(k.stop.map(t.set_index("stop")[list(ss.PROBLEMS)].eq("yes").any(axis=1)).astype(bool)) and not k.flagged.all()


def test_the_page_line_says_how_many_stops_have_the_thing():
    rows = few({"give_way_box": "no"}, {}, {"room_m": 31.0}, {**INLANE, "bus_lane": "normal", "give_way_box": "no"}); lab = [label(give_way_box="no"), label(number=2), label(number=3, room_m="30"), label(number=4, form="in-lane", give_way_box="no", yellow_box="", bus_lane="yes")]
    s = sc.score(rows, pd.DataFrame([{**x, "stop": c, "flagged": "no"} for x, c in zip(lab, rows.stop)]), ADVICE, second=True)
    assert s["labels_that_say_yes"] == {"bus priority box": 2, "yellow box at the bay exit": 0, "bus lane at the stop": 1, "room for two or more buses": 1} and "did not write the screen" in s["labelled_by"] and s["seed"] == 20261227 and s["made_by"].endswith("--second")
    assert sc.line_for_the_page(s) == ("Bay or lane 4 of 4; bus priority box 4 of 4 (only 2 have one); yellow box 3 of 3 (only 0 have one); bus lane 4 of 4 (only 1 has one); lanes 4 of 4; buses that fit 4 of 4 (only 1 has room for two or more); "
                                       "distance to signals 0 of 0. All four answers stay the same at 4 of 4 stops")
    assert "the same AI agent that wrote the screen" in sc.score(rows, pd.DataFrame([{**lab[0], "stop": "10001", "flagged": "no"}]), ADVICE)["labelled_by"]


def label(**changes):
    return {"number": 1, **{**dict(form="bay", give_way_box="yes", yellow_box="no", bus_lane="no", lanes="2", room_m="18", line_gap_m="none", note=""), **changes}}


@pytest.mark.parametrize("fact, changes, ok", [
    ("bay or in the lane", {"form": "in-lane"}, False), ("bus priority box", {"give_way_box": "no"}, False), ("yellow box at the bay exit", {"yellow_box": "yes"}, False), ("bus lane at the stop", {"bus_lane": "yes"}, False),
    ("lanes", {"lanes": "3"}, False), ("buses that fit", {"room_m": "30"}, False), ("buses that fit", {"room_m": "29"}, True), ("length within 5 m", {"room_m": "23.1"}, False), ("length within 5 m", {"room_m": "13"}, True)])
def test_one_wrong_fact_is_counted_once(fact, changes, ok):
    got = sc.agree(stop(), label(**changes)); assert got[fact] == ok and (ok or fact in ("buses that fit", "length within 5 m") or [k for k, v in got.items() if not v] == [fact])
    assert sc.agree(stop(give_way_box="no", give_way_line="yes"), label())["bus priority box"] is True                        # its line alone counts, too
    assert set(sc.agree(stop(), label()).values()) == {True} and fact not in sc.agree(stop(), label(**dict.fromkeys(changes, "cannot tell")))


@pytest.mark.parametrize("table, seen, ok", [(100.0, "110", True), (100.0, "111", False), (30.0, "20", True), (30.0, "19", False), (100.0, "none", False), (NAN, "60", False), (NAN, "none", None), (140.0, "154", True), (140.0, "none", False), (141.0, "none", None),
                                                    (164.0, "164", True), (200.0, "60", False)])       # beyond the picture: compared when the label gives a distance
def test_distance_to_the_signals_by_eye(table, seen, ok):
    assert sc.agree(stop(signal_gap_m=table, junction_gap_m=table), label(line_gap_m=seen)).get("distance to the signals") is ok              # 30 m from the pole to the front, 170 m in the picture


def test_labels_go_through_the_same_rules():
    after = lambda r, **c: ss.judge(sc.with_labels(r, label(**c)), R, ADVICE)
    assert after(stop(give_way_box="no"))["no_help_out"] == "no" and after(stop(), give_way_box="no")["no_help_out"] == "yes" and after(stop(give_way_line="yes"), give_way_box="no")["no_help_out"] == "yes"
    assert after(stop(), give_way_box="no", yellow_box="yes")["no_help_out"] == "no" and after(stop(), give_way_box="no", bus_lane="yes")["no_help_out"] == "no" and after(stop(give_way_box="no"), give_way_box="cannot tell")["no_help_out"] == "yes"
    r = stop(give_way_box="no", lanes=3.0, room_m=31.0); assert sc.with_labels(r, label(**dict.fromkeys(sc.LABELS, "cannot tell"))).equals(r.astype(object))       # nothing told, nothing changed
    near = stop(**RIGHT, signal_gap_m=60.0, junction_gap_m=60.0); assert after(near, line_gap_m="85")["near_signals"] == "no" and after(near)["near_signals"] == "yes" and after(near, line_gap_m="85", lanes="3")["near_signals"] == "yes"
    assert after(stop(**RIGHT, signal_gap_m=20.0, junction_gap_m=60.0), line_gap_m="85")["near_signals"] == "yes"                              # the line ahead is a crossing, not the junction
    assert after(stop(buses_pm_per_h=45.0), room_m="31")["too_short"] == "no" and after(stop(buses_pm_per_h=45.0))["too_short"] == "yes"
    assert after(stop(signal_gap_m=20.0, junction_gap_m=20.0), line_gap_m="5")["near_signals"] == "yes"                                        # the table's own figure is no second reading beside the label
    seen = stop(give_way_box="no", exit_paint="a bus priority box; a yellow box; bus lane paint", lane_paint="yes"); assert after(seen, give_way_box="no")["no_help_out"] == "cannot tell" and sc.with_labels(seen, label(give_way_box="no")).exit_paint == "bus lane paint" and sc.with_labels(seen, label(give_way_box="no")).lane_paint == "no"
    assert sc.with_labels(seen, label(**dict.fromkeys(sc.LABELS, "cannot tell"))).lane_paint == "yes" and after(stop(give_way_box="no", exit_paint="a yellow box"), give_way_box="no")["no_help_out"] == "yes" and after(stop(give_way_box="no", exit_paint="a yellow box"), give_way_box="no", yellow_box="yes")["no_help_out"] == "no"
    assert sc.with_labels(stop(bus_lane="full-day"), label(bus_lane="yes")).bus_lane == "full-day" and sc.with_labels(stop(bus_lane="nearby: normal"), label()).bus_lane == "nearby: normal"


def test_a_line_that_the_reader_did_not_see_is_scored_in_two_ways():
    near = {"junction_gap_m": 5.0, "signal_gap_m": 5.0}; rows = few(near, {"junction_gap_m": 141.0, "signal_gap_m": 141.0}, {}); told = lambda r, **c: ss.judge(sc.with_labels(r, label(), **c), R, ADVICE)["near_signals"]; assert told(stop(**near)) == "yes" and told(stop(**near), none_counts=True) == "no"
    assert sc.with_labels(stop(junction_gap_m=141.0, signal_gap_m=141.0), label(), True).junction_gap_m == 141.0 and math.isnan(sc.with_labels(stop(junction_gap_m=140.0, signal_gap_m=140.0), label(), True).signal_gap_m) and sc.with_labels(stop(junction_gap_m=60.0, signal_gap_m=5.0), label(), True).junction_gap_m == 60.0       # past the picture; a crossing alone
    s = sc.score(rows, pd.DataFrame([{**label(), "number": i, "stop": f"1000{i}", "flagged": "no"} for i in (1, 2, 3)]), ADVICE)
    assert (s["stops_with_all_answers_unchanged"]["yes"], s["if_no_line_seen_means_none"]["stops_with_all_answers_unchanged"]["yes"]) == (3, 2) and s["if_no_line_seen_means_none"]["yes_answers_that_stay"] == ss.share_with_interval(0, 1)


def test_score_counts_facts_and_answers():
    rows = few({"give_way_box": "no"}, {"give_way_box": "no"}, {})
    s = sc.score(rows, pd.DataFrame([{**label(give_way_box="no"), "stop": "10001", "flagged": "yes"}, {**label(note="box seen"), "number": 2, "stop": "10002", "flagged": "yes"},
                                     {**label(), "number": 3, "stop": "10003", "flagged": "no"}]), ADVICE)
    assert s["facts"]["bus priority box"]["yes"] == 2 and s["facts"]["bus priority box"]["of"] == 3 and s["answers_that_stay"]["no help to pull out"] == {"flagged": ss.share_with_interval(1, 2), "not_flagged": ss.share_with_interval(1, 1)}
    assert s["stops_with_all_answers_unchanged"]["yes"] == 2 and s["with_a_flag_when_drawn"] == 2
    assert s["differences"] == [{"number": 2, "stop": "10002", "facts": ["bus priority box"], "answers": ["no help to pull out: yes -> no"], "note": "box seen"}]


def test_the_key_is_joined_to_the_labels_only_when_asked(tmp_path):
    keys = tmp_path / "keys"; keys.mkdir(); (keys / sc.KEY).write_text("number,stop,flagged\n1,01012,True\n2,10002,False\n"); (tmp_path / "labels.csv").write_text("number,form,room_m,note\n2,bay,18,\n1,in-lane,none,a note\n")
    sc.main(["open", "--folder", str(tmp_path), "--key-folder", str(keys), "--labelled", str(tmp_path / "out.csv")]); assert (tmp_path / "out.csv").read_text() == "number,stop,flagged,form,room_m,note\n1,01012,yes,in-lane,none,a note\n2,10002,no,bay,18,\n"
    for folders in (["--folder", str(tmp_path), "--key-folder", str(tmp_path)], ["--folder", str(tmp_path)]):                 # the key never lies beside the pictures
        with pytest.raises(SystemExit):
            sc.main(["draw", *folders])


def test_draw_writes_an_empty_sheet_without_codes_and_the_key_elsewhere(tmp_path, monkeypatch):
    rows = pd.DataFrame([stop(stop=f"{20000 + i}", **([{}, {"exit_box": "yes"}, {"bus_lane": "normal"}, {"room_m": 31.0}, {"junction_gap_m": 25.0}][i % 5])) for i in range(150)]); tables = tmp_path / "tables"; tables.mkdir()
    [rows[c].to_csv(tables / n, index=False) for n, (_, c) in ss.TABLES.items()]; rows[SECOND_LOOK].to_csv(tables / ss.PAINT, index=False); ss.tidy(ss.screen(rows, R, ADVICE)).to_csv(tables / "stop_screen.csv", index=False); rows.assign(x=1.0, y=2.0, heading_deg=90.0).to_csv(tables / "geo.csv", index=False)
    drawn = []; monkeypatch.setattr(sc.lc, "load", lambda a: {}); monkeypatch.setattr(sc, "sheets", lambda layers, items, folder: drawn.extend(items) or ["one"])
    sc.main(["draw", "--second", "--folder", str(tmp_path / "v"), "--key-folder", str(tmp_path / "k"), "--tables", str(tables), "--layout", str(tables / "geo.csv")])
    assert sorted(f.name for f in (tmp_path / "v").iterdir()) == ["labelling_rules.txt", "labels.csv"] and [f.name for f in (tmp_path / "k").iterdir()] == [sc.KEY] and [d[0] for d in drawn] == list(range(1, 61))
    sheet = (tmp_path / "v" / "labels.csv").read_text(); assert sheet.splitlines()[:2] == ["number,form,give_way_box,yellow_box,bus_lane,lanes,room_m,line_gap_m,note", "1,,,,,,,,"] and len(sheet.splitlines()) == 61
    said = (tmp_path / "v" / "labelling_rules.txt").read_text(encoding="utf-8"); assert all(c in said for c in sc.LABELS) and not re.search(r"\b\d{5}\b", sheet + said)


def test_pictures_carry_a_number_and_nothing_else(tmp_path):
    line = lambda *p: shapely.LineString(p); layers = {"kerb": sl.Layer(np.array([line((900, 1005), (1200, 1005)), line((900, 990), (1200, 990))])), "mark": sl.Layer(np.array([line((1050, 990), (1050, 1005))]), pd.Series(["J"]))}
    files = sc.sheets(layers, [(1, 1000.0, 1000.0, 90.0), (2, 1010.0, 1000.0, 90.0)], tmp_path, per=1); assert [f.name for f in files] == ["sheet_01.png", "sheet_02.png"] and all(f.stat().st_size > 5000 for f in files)
