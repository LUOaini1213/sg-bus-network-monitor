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
    """A quiet bay on a two-lane road that has everything known and no problem at all: it has a give-way box."""
    r = dict(stop="10001", stop_name="Blk 1", road_name="Test Rd", lat=1.3, lon=103.8, heading="N", two_way="no", place="street", status="ok",
             osm_gap_m=5.0, osm_same_carriageway="yes", stop_form="bay", paint_check="agrees", set_back_m=3.7, deep_length_m=31.0, lanes=2.0, osm_lanes=2.0, strip_m=7.0,
             bus_lane="none", bus_lane_starts_m=NAN, bus_lane_ends_m=NAN, osm_bus_lane="no", give_way_box="yes", give_way_line="no",
             stop_line_ahead_m=300.0, crossing_m=-80.0, signal_behind_m=200.0, signal_behind_at="junction", shelter="yes", development="no",
             front_m=30.0, front_from="end of the exit taper", back_m=-40.0, exit_taper_m=20.0, signal_gap_m=270.0, junction_gap_m=270.0,
             junction_from="bus route", junction_seen="LTA+OSM", junction_ways="left straight right", exit_box="no", exit_box_width_m=NAN,
             box_past_exit_m=NAN, room_m=18.0, room_from="bay", spaces=1.0, right_services=NAN, speed_limit_kmh=50.0, joins_before="no",
             services=3.0, buses_am_per_h=20.0, buses_midday_per_h=15.0, buses_pm_per_h=18.0, terminal_share=0.0, boardings_am_per_bus=2.0,
             alightings_am_per_bus=1.0, boardings_pm_per_bus=1.0, alightings_pm_per_bus=2.0, volume_flag="none", road_matched_share=0.9,
             speed_am_kmh=40.0, speed_am_q1_kmh=38.0, speed_am_q3_kmh=42.0, speed_night_kmh=48.0,
             full_am_1_berth=0.10, full_am_2_berths=0.02, full_am_3_berths=0.0, full_pm_1_berth=0.08, full_pm_2_berths=0.01, full_pm_3_berths=0.0)
    r.update({f"{what}_{peak}_per_h": 30.0 for what in ("boardings", "alightings") for peak in ("am", "pm")})
    r.update({f"turn_{way}_{peak}_per_h": 20.0 if way == "straight" else 0.0 for way in ("left", "straight", "right", "none", "unknown") for peak in ("am", "pm")})
    assert not set(changes) - set(r), "unknown field"
    return pd.Series({**r, **changes})


RIGHT = dict(right_services="7 14", turn_right_am_per_h=12.0, turn_right_pm_per_h=9.0)
INLANE = dict(stop_form="in-lane", set_back_m=0.2, front_from="front of the yellow outline", front_m=2.0, back_m=-17.0, exit_taper_m=NAN, exit_box=NAN, room_from="outline S")


def judged(**changes):
    return ss.judge(stop(**changes), R, ADVICE)


# ---------------------------------------------------------------- left out
def test_a_stop_without_a_problem_has_no_flag_and_no_text():
    j = judged()
    assert [j[p] for p in ss.PROBLEMS] == ["no"] * 4 and j["left_out"] == "" and j["measures"] == j["check_on_site"] == j["also_seen"] == j["why_not_sure"] == ""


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
    ({"stop_form": "unclear", "bus_lane": "normal"}, "no", "no")])       # help there, bay or not
def test_no_help_to_pull_out(changes, answer, ignoring):
    j = judged(**{"give_way_box": "no", **changes})
    assert (j["no_help_out"], j["no_help_out_ignoring_yellow_box"]) == (answer, ignoring) and bool(j["no_help_out_why"]) == (answer != "no")


def test_the_reason_is_a_sentence_with_the_numbers():
    j = judged(give_way_box="no", buses_pm_per_h=46.4)
    assert j["no_help_out_why"] == ("The stop is a bay set back 3.7 m, so a bus has to pull out into the traffic lane. LTA's road markings show no give-way box and no bus lane, "
                                    "and no yellow box beside the way out. About 46 buses an hour stop here in the evening peak.")
    assert ss.stops_here(stop(buses_am_per_h=0.6, buses_pm_per_h=0)) == "Less than 1 bus an hour stops here in the morning peak."
    assert ss.stops_here(stop(buses_am_per_h=1.2, buses_pm_per_h=1)) == "About 1 bus an hour stops here in the morning peak."


# ---------------------------------------------------------------- too close to the signals
@pytest.mark.parametrize("form, lanes, need", [("bay", 1, 80), ("bay", 2, 80), ("bay", 3, 120), ("bay", 4, 160), ("bay", 6, 160), ("bay", NAN, 80),
                                               ("in-lane", 2, 40), ("in-lane", 3, 80), ("in-lane", 5, 120), ("unclear", 3, 80)])
def test_distance_where_buses_turn_right(form, lanes, need):
    base = {**(INLANE if form == "in-lane" else {}), **RIGHT, "stop_form": form, "lanes": lanes}
    short, far = judged(**base, junction_gap_m=need - 0.1), judged(**base, junction_gap_m=float(need))
    assert (short["near_signals"], far["near_signals"], short["design_distance_m"]) == ("yes", "no", need) and short["short_by_m"] == pytest.approx(0.1) and math.isnan(far["short_by_m"])


@pytest.mark.parametrize("form, ways, need", [("bay", "straight right", 30), ("in-lane", "straight right", 40), ("unclear", "straight right", 30),
                                              ("bay", "left straight right", 20), ("in-lane", "left straight right", 20), ("bay", "left straight", 20), ("bay", "left right", 20)])
def test_distance_where_no_bus_turns_right(form, ways, need):
    base = {**(INLANE if form == "in-lane" else {}), "stop_form": form, "junction_ways": ways}
    assert judged(**base, junction_gap_m=need - 1)["near_signals"] == "yes" and judged(**base, junction_gap_m=need)["near_signals"] == "no"


def test_no_junction_ahead_and_a_service_that_turns_only_outside_the_peaks():
    assert judged(junction_gap_m=NAN, signal_gap_m=5.0)["near_signals"] == "no"                   # a crossing alone is no junction
    j = judged(junction_gap_m=60.0, right_services="7", turn_right_am_per_h=0.0)                   # LTA's rule: buses turn right, now or later
    assert j["near_signals"] == "yes" and "Service 7 turns right there, but not in the peak hours" in j["near_signals_why"] and j["right_turning_buses_per_h"] == 0


def test_an_unknown_turn_is_no_answer_only_where_it_matters():
    lost = dict(turn_unknown_am_per_h=6.0, turn_straight_am_per_h=0.0)
    assert judged(**lost, junction_gap_m=50.0)["near_signals"] == "cannot tell" and "It could not be worked out which way about 6 buses an hour go at the junction." in judged(**lost, junction_gap_m=50.0)["near_signals_why"]
    assert judged(**lost, junction_gap_m=80.0)["near_signals"] == "no" and judged(**lost, junction_gap_m=19.0)["near_signals"] == "yes"
    assert judged(**lost, **RIGHT, junction_gap_m=90.0)["near_signals"] == "no"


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


@pytest.mark.parametrize("changes, answer, signs", [
    ({"buses_pm_per_h": 40.0}, "yes", "size table"),
    ({"buses_pm_per_h": 40.0, "room_m": 30.0}, "no", ""),
    ({"full_pm_1_berth": 0.15}, "yes", "estimate"),
    ({"full_pm_1_berth": 0.149}, "no", ""),
    ({"full_pm_2_berths": 0.2, "room_m": 30.0}, "yes", "estimate"),              # the column that belongs to the room
    ({"full_pm_1_berth": 0.9, "room_m": 30.0}, "no", ""),
    ({"full_am_3_berths": 0.2, "room_m": 44.0}, "yes", "estimate"),
    ({"buses_am_per_h": 45.0, "full_am_1_berth": 0.3}, "yes", "strong"),
    ({"full_am_3_berths": 0.2, "room_m": 60.0}, "cannot tell", ""),              # an upper limit cannot raise a flag
    ({"full_am_3_berths": 0.1, "room_m": 60.0}, "no", ""),
    ({"full_am_1_berth": NAN}, "cannot tell", ""),
    ({"full_am_1_berth": NAN, "buses_am_per_h": 0.0}, "no", ""),                 # no bus in that peak
    ({"full_am_1_berth": NAN, "full_pm_1_berth": 0.4}, "yes", "estimate"),
    ({**INLANE, "buses_pm_per_h": 70.0}, "no", ""),                              # LTA's table is for bays only
    ({**INLANE, "full_pm_1_berth": 0.2}, "yes", "estimate"),
    ({**INLANE, "room_m": NAN}, "no", ""),                                       # room for one bus is enough
    ({**INLANE, "room_m": NAN, "full_pm_1_berth": 0.2}, "cannot tell", ""),
    ({"room_m": NAN, "buses_pm_per_h": 40.0}, "cannot tell", "")])
def test_too_short_for_its_buses(changes, answer, signs):
    j = judged(**changes); assert (j["too_short"], j["too_short_signs"]) == (answer, signs) and bool(j["too_short_why"]) == (answer != "no")


def test_reason_and_numbers_for_the_room():
    j = judged(buses_pm_per_h=46.0, full_pm_1_berth=0.18, room_m=19.4)
    assert j["too_short_why"] == ("About 46 buses an hour stop here in the evening peak. The straight part of the bay is 19 m long, room for 1 bus. LTA's size table asks for room for 2. "
                                  "We estimate that 18% of the buses in the evening peak find the stop full, about 8 buses an hour.")
    assert (j["fits_buses"], j["asks_for_buses"], j["finds_full_share"]) == (1, 2, 0.18) and j["finds_full_per_h"] == pytest.approx(8.28)
    j = judged(buses_am_per_h=30.0, full_am_1_berth=0.2, buses_pm_per_h=10.0, full_pm_1_berth=0.3)        # most buses, not the largest share
    assert j["finds_full_per_h"] == pytest.approx(6.0) and j["finds_full_share"] == 0.3 and "20% of the buses in the morning peak" in j["too_short_why"]
    assert math.isnan(judged(**INLANE)["asks_for_buses"])


# ---------------------------------------------------------------- slow traffic and no bus lane
@pytest.mark.parametrize("changes, answer", [
    ({"speed_am_kmh": 38.0, "speed_am_q3_kmh": 47.9}, "yes"), ({"speed_am_kmh": 38.1}, "no"), ({"speed_am_kmh": 38.0, "speed_am_q3_kmh": 48.0}, "no"),
    ({"speed_am_kmh": 20.0, "lanes": 1.0}, "no"), ({"speed_am_kmh": 20.0, "bus_lane": "normal"}, "no"), ({"speed_am_kmh": 20.0, "bus_lane": "nearby: normal"}, "yes"),
    ({"speed_am_kmh": NAN}, "cannot tell"), ({"speed_night_kmh": NAN}, "cannot tell"), ({"speed_am_kmh": NAN, "lanes": 1.0}, "no"),
    ({"speed_am_kmh": 20.0, "lanes": NAN}, "cannot tell"), ({"lanes": NAN}, "no")])
def test_slow_traffic_and_no_bus_lane(changes, answer):
    j = judged(**changes); assert j["slow_no_bus_lane"] == answer and bool(j["slow_no_bus_lane_why"]) == (answer != "no")


def test_minutes_lost_per_km():
    j = judged(speed_am_kmh=20.0, speed_am_q3_kmh=22.0, speed_night_kmh=40.0)
    assert j["bus_min_lost_per_km_h"] == pytest.approx(20 * (3 - 1.5)) and "moves at 20 km/h, against 40 km/h at night. About 20 buses an hour" in j["slow_no_bus_lane_why"]
    assert "at night speed a bus would need 1.5 minutes less per km" in j["measures_why"].lower()


@pytest.mark.parametrize("changes, text", [
    ({"bus_lane": "nearby: normal", "bus_lane_ends_m": -35.0}, "A bus lane ends 35 m before the stop."),
    ({"bus_lane": "nearby: normal", "bus_lane_starts_m": 40.0}, "A bus lane starts 40 m after the stop."),
    ({"bus_lane": "nearby: full-day", "bus_lane_ends_m": -100.0, "bus_lane_starts_m": 100.0}, "A bus lane ends 100 m before the stop and another starts 100 m after it."),
    ({"bus_lane": "nearby: normal", "bus_lane_ends_m": -46.0, "bus_lane_starts_m": -60.0}, "A bus lane ends 46 m before the stop."),
    ({"bus_lane": "nearby: normal", "bus_lane_ends_m": 100.0, "bus_lane_starts_m": -3.0}, ""),
    ({"bus_lane": "normal", "bus_lane_ends_m": 20.0}, ""), ({}, "")])
def test_gap_in_a_bus_lane(changes, text):
    assert ss.bus_lane_gap(stop(**changes), R) == text
    names = judged(speed_am_kmh=20.0, speed_am_q3_kmh=22.0, **changes)["measures"]
    assert names == ("" if changes.get("bus_lane") == "normal" else "Close the gap in the bus lane" if text else "Bus lane past the stop")


# ---------------------------------------------------------------- how sure
FLAG = {"no_help_out": {"give_way_box": "no"}, "near_signals": {**RIGHT, "junction_gap_m": 30.0}, "too_short": {"full_pm_1_berth": 0.3},
        "slow_no_bus_lane": {"speed_am_kmh": 20.0, "speed_am_q3_kmh": 22.0}}


@pytest.mark.parametrize("changes, expected", [
    ({}, "good good good good"),
    ({"osm_gap_m": 30.1}, "look look look look"), ({"osm_gap_m": 30.0}, "good good good good"), ({"osm_same_carriageway": "no"}, "look look look look"),
    ({"paint_check": "conflicts"}, "look look look good"), ({"paint_check": "mixed"}, "fair fair fair good"), ({"paint_check": "no paint"}, "good good good good"),
    ({"set_back_m": 2.5}, "look good look good"), ({"exit_taper_m": 46.0}, "look look good good"), ({"osm_bus_lane": "yes"}, "fair good good fair"),
    ({"box_past_exit_m": 9.0}, "fair good good good"), ({"box_past_exit_m": 10.0}, "good good good good"),
    ({"junction_seen": "LTA"}, "good look good good"), ({"front_from": "stop position"}, "good fair good good"), ({"osm_lanes": 3.0}, "good fair good good"),
    ({"turn_unknown_am_per_h": 3.0}, "good fair good good"), ({"junction_gap_m": 70.1}, "good fair good good"), ({"junction_gap_m": 70.0}, "good good good good"),
    ({"volume_flag": "surge"}, "good good look good"), ({"volume_flag": "not tested"}, "good good good good"), ({"boardings_pm_per_bus": 40.1}, "good good look good"),
    ({"volume_flag": "drop", "buses_pm_per_h": 41.0}, "good good fair good"),                        # the size table says so without passengers
    ({"room_m": 28.0}, "good good fair good"), ({"room_m": 27.9}, "good good good good"), ({"road_matched_share": 0.74}, "good good good fair")])
def test_how_sure(changes, expected):
    got = [judged(**{**FLAG[p], **changes})[f"{p}_sure"].split()[0] for p in ss.PROBLEMS]
    assert " ".join(got) == expected


@pytest.mark.parametrize("deep, share_with_room_for_2, sure", [(43.0, 0.1, "look first"), (42.9, 0.1, "good"), (43.0, 0.15, "good"), (NAN, 0.1, "good"), (5.0, 0.1, "good")])
def test_a_bay_that_may_hold_more_buses_on_its_tapers(deep, share_with_room_for_2, sure):
    """43 m deep enough for a bus, less 13 m: room for 2. The flag stays when 2 places would still be full too often."""
    j = judged(full_pm_1_berth=0.3, full_pm_2_berths=share_with_room_for_2, deep_length_m=deep)
    assert (j["too_short"], j["too_short_sure"]) == ("yes", sure) and ("read that way 2 buses fit." in j["why_not_sure"]) == (sure == "look first")
    assert judged(buses_pm_per_h=61.0, deep_length_m=50.0)["too_short_sure"] == "good" and judged(buses_pm_per_h=61.0, deep_length_m=57.0)["too_short_sure"] == "look first"    # the size table asks for 3
    assert judged(**INLANE, full_pm_1_berth=0.3, deep_length_m=90.0)["too_short_sure"] == "good"


def test_how_sure_where_the_kind_of_stop_or_the_turn_is_not_known():
    assert judged(stop_form="unclear", **FLAG["near_signals"])["near_signals_sure"] == "look first"
    j = judged(junction_gap_m=5.0, turn_unknown_pm_per_h=4.0); assert j["near_signals_sure"] == "look first" and "No bus is known to turn right" in j["near_signals_why"]
    j = judged(junction_gap_m=5.0, osm_lanes=3.0); assert j["near_signals_sure"] == "good"                        # lanes do not matter without a right turn
    j = judged(give_way_box="no", osm_gap_m=80.0, **FLAG["too_short"]); assert j["why_not_sure"].count("80 m apart") == 1 == j["check_on_site"].count("80 m apart")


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


@pytest.mark.parametrize("changes, room", [({}, 290), ({"stop_line_ahead_m": 29.0}, 19), ({"stop_line_ahead_m": 30.0}, 20), ({"crossing_m": 35.0}, 25), ({"signal_gap_m": 4.0}, 24), ({"junction_gap_m": 3.0}, 23),
                                           ({"exit_taper_m": NAN, "stop_line_ahead_m": 40.0}, 30), ({"crossing_m": 5.0}, -5)])
def test_room_for_a_give_way_box(changes, room):
    assert ss.room_for_box(stop(**changes), R) == room
    assert ("Give-way box" in judged(give_way_box="no", **changes)["measures"]) == (room >= 20)


@pytest.mark.parametrize("changes, width", [
    ({"junction_gap_m": 79.0}, "one lane"), ({"junction_gap_m": 80.0}, None), ({"junction_gap_m": -1.0}, None), ({"junction_gap_m": 79.0, **RIGHT}, "the whole carriageway"),
    ({"junction_gap_m": 119.0, "lanes": 3.0, **RIGHT}, "at least one lane"), ({"junction_gap_m": 159.0, "lanes": 4.0, **RIGHT}, "at least two lanes"), ({"junction_gap_m": 159.0, "lanes": 4.0}, "one lane")])
def test_yellow_box_at_the_bay_exit(changes, width):
    j = judged(give_way_box="no", **changes); assert ("Yellow box at the bay exit" in j["measures"]) == (width is not None) and (width is None or f"across {width} at a bay" in j["measures_why"])


@pytest.mark.parametrize("changes, fits", [({}, True), ({"speed_limit_kmh": 60.0}, True), ({"speed_limit_kmh": 70.0}, False), ({"speed_limit_kmh": NAN}, False), ({"lanes": 1.0}, False), ({"joins_before": "yes"}, False)])
def test_stop_in_the_lane_instead_of_the_bay(changes, fits):
    assert ("Stop in the lane" in judged(give_way_box="no", **changes)["measures"]) == fits and "Stop in the lane" not in judged(full_pm_1_berth=0.3, **changes)["measures"]


def test_measures_near_the_signals():
    j = judged(**RIGHT, lanes=3.0, junction_gap_m=45.0)
    assert j["measures"].split("; ") == ["Stop in the lane instead of the bay", "Bus goes first at the signals", "Move the stop"]
    assert "from about 65 m before the stop line. For a stop in the lane LTA asks for 80 m, so that is still too close." in j["measures_why"] and "about 75 m further back" in j["measures_why"]
    assert "LTA asks for 80 m, so that is enough." in judged(**RIGHT, lanes=3.0, junction_gap_m=60.0)["measures_why"]
    j = judged(**INLANE, junction_gap_m=5.0); assert j["measures"] == "Move the stop"                       # nobody turns right, and there is no bay


def test_measures_for_the_room():
    j = judged(buses_pm_per_h=46.0); assert j["measures"].split("; ") == ["Longer stop", "Share the services between two stops"] and "room for 2 buses would do; that takes about 32 m of straight kerb. Today it is 18 m." in j["measures_why"]
    assert "room for 3 buses" in judged(full_pm_1_berth=0.5, full_pm_2_berths=0.2)["measures_why"]             # two places would still be full too often
    assert "room for 4 buses would do; that takes two bays, 10 m apart" in judged(buses_pm_per_h=85.0)["measures_why"] and "Share" not in judged(buses_pm_per_h=46.0, services=1.0)["measures"]


def test_the_site_check_covers_flags_measures_and_doubts():
    text = judged(give_way_box="no", buses_pm_per_h=30.0, set_back_m=2.0)["check_on_site"]
    assert "In the evening peak, how long do buses wait to pull out?" in text and ADVICE["Give-way box"][1] in text and "First make sure of what the drawings leave open: The bay is shallow" in text


# ---------------------------------------------------------------- order, checks, counts
def few(*changes):
    return pd.DataFrame([stop(stop=f"1000{i}", **c) for i, c in enumerate(changes, 1)])


def test_ranks_and_ties():
    t = ss.screen(few({"give_way_box": "no"}, {"give_way_box": "no", "buses_am_per_h": 50.0, "room_m": 30.0}, {}, {"give_way_box": "no"}), R, ADVICE)
    assert t.no_help_out_rank.tolist()[:2] == [2, 1] and math.isnan(t.no_help_out_rank[2]) and t.no_help_out_rank[3] == 3
    t = ss.screen(few({**RIGHT, "junction_gap_m": 5.0, "turn_right_am_per_h": 9.5}, {"junction_gap_m": 5.0, "buses_am_per_h": 39.0}, {**RIGHT, "junction_gap_m": 60.0}), R, ADVICE)
    assert t.near_signals_rank.tolist() == [2, 3, 1]                                                     # right-turning buses first, then all buses


def test_auc_counts_ties_half_and_the_interval_repeats():
    assert ss.auc([3, 4], [1, 2]) == 1 and ss.auc([1], [1]) == 0.5 and ss.auc([2, 0], [1, 1]) == 0.5 and ss.auc([1, 2], [1, 3]) == pytest.approx((0.5 + 1) / 4)
    a = ss.auc_with_interval([5, 6, 7, NAN], [1, 2, 6, 3, 4], draws=200); assert a == ss.auc_with_interval([5, 6, 7], [1, 2, 6, 3, 4], draws=200)
    assert (a["treated"], a["others"], a["auc"], a["median_treated"]) == (3, 5, 0.9, 6.0) and a["ci95"][0] < 0.9 < a["ci95"][1] == 1.0


def test_wilson_interval():
    s = ss.share_with_interval(10, 20); assert s["share"] == 0.5 and s["ci95"] == [0.299, 0.701] and ss.share_with_interval(0, 0)["share"] is None


def test_checks_on_a_handful_of_stops():
    rows = few({"give_way_box": "no"}, {"give_way_box": "no", "exit_box": "yes"}, {**RIGHT, "junction_gap_m": 30.0}, {"junction_gap_m": 90.0}, {"junction_gap_m": NAN}, {"place": "interchange or terminal"},
               {"give_way_box": "no", "give_way_line": "yes", "room_m": 46.0}, {**INLANE, "room_m": NAN, "buses_am_per_h": 90.0}, {**INLANE, "buses_am_per_h": 90.0})
    t = ss.tidy(ss.screen(rows, R, ADVICE)); c = ss.checks(t, rows, ["10003", "10004", "10005", "10006", "99999"], ["10007", "10001", "10008"], R); v1, v2, v3, v4 = c.values()
    assert (v1["yellow_box_counts_as_help"], v1["yellow_box_ignored"], v1["cannot_tell"], v1["bays_judged"]) == (1, 2, 0, 6)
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
    assert s["stops_by_number_of_flags"] == {"0": 6, "1": 2, "2": 0, "3": 0, "4": 0} and s["problems"]["near_signals"]["with_right_turning_buses"] == 1 and s["measures"]["Give-way box"] == 1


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
        assert r["kind"] in ("LTA document", "our choice", "outside figure") and (r["kind"] != "LTA document" or r["page"] or "drawing" in r["source"]), f"{r['id']}: no page"
        for name in filter(None, r["lta_rule"].split("; ")):
            linked += 1; size = re.fullmatch(r"asks_(\d)_from", r["id"])                  # LTA's size table: buses in the name of the row, places in its value
            assert (name, lta[name]) == (f"bay_size_from_{r['value']}", size[1]) if size else float(lta[name]) == float(r["value"]), r["id"]
    assert linked == 27


def test_measures_file_matches_the_code():
    code = (ROOT / "src" / "stop_screen.py").read_text(encoding="utf-8"); assert all(f'"{m}"' in code for m in ADVICE) and len(ADVICE) == 9
    assert all(against and check for against, check in ADVICE.values())


def test_copies_of_the_tables_hold_only_known_columns():
    import stop_demand
    assert set(ss.LAYOUT) - {"lat", "lon", "deep_length_m"} <= set(sl.COLUMNS) and set(ss.FACTS) <= set(sf.COLUMNS) and set(ss.DEMAND) - {"stop"} <= set(stop_demand.COLUMNS)


def test_from_the_full_tables_to_the_results(tmp_path):
    """Reads the three full tables, writes the copies and the screen."""
    rows = few({"give_way_box": "no"}, {**RIGHT, "junction_gap_m": 30.0}); full = tmp_path / "full"; out = tmp_path / "out"; full.mkdir(); out.mkdir()
    rows.assign(x=29000.0, y=31000.0, lta_x=0.0, lta_y=0.0).assign(x=[29000.0, NAN], lta_x=[0.0, 30000.0], y=[31000.0, NAN], lta_y=[0.0, 32000.0]).drop(columns=["lat", "lon"]).to_csv(full / "stops_geo.csv", index=False)
    rows.to_csv(full / "stops_extra.csv", index=False); rows.rename(columns={"stop": "stop_code"}).to_csv(full / "stops_traffic.csv", index=False)
    s = ss.main(["--tables", str(full), "--out", str(out)]); t = ss.read(out / "stop_screen.csv")
    assert t.no_help_out.tolist() == ["yes", "no"] and t.near_signals.tolist() == ["no", "yes"] and s["stops"] == 2
    assert ss.read(out / "stop_layout.csv").deep_length_m.tolist() == [18.0, 18.0]                    # the layout table calls it room_m
    assert t.lat.round(3).tolist() == [1.297, 1.306] and t.lon.round(3).tolist() == [103.842, 103.851]             # LTA's own position where the other is empty
    assert s["inputs"]["stop_layout.csv"]["sha256"] == ss.sha(out / "stop_layout.csv") and s["result_sha256"] == ss.sha(out / "stop_screen.csv")
    before = (out / "stop_screen.csv").read_bytes(); ss.main(["--out", str(out)]); assert (out / "stop_screen.csv").read_bytes() == before        # the copies are enough


def test_tables_must_fit_together(tmp_path):
    rows = few({}, {}); [rows[c].to_csv(tmp_path / n, index=False) for n, (_, c) in ss.TABLES.items()]; assert len(ss.join_tables(tmp_path)) == 2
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


def label(**changes):
    return {"number": 1, **{**dict(form="bay", give_way_box="yes", yellow_box="no", bus_lane="no", lanes="2", room_m="18", line_gap_m="none", note=""), **changes}}


@pytest.mark.parametrize("fact, changes, ok", [
    ("bay or in the lane", {"form": "in-lane"}, False), ("give-way box", {"give_way_box": "no"}, False), ("yellow box at the bay exit", {"yellow_box": "yes"}, False), ("bus lane at the stop", {"bus_lane": "yes"}, False),
    ("lanes", {"lanes": "3"}, False), ("buses that fit", {"room_m": "30"}, False), ("buses that fit", {"room_m": "29"}, True), ("length within 5 m", {"room_m": "23.1"}, False), ("length within 5 m", {"room_m": "13"}, True)])
def test_one_wrong_fact_is_counted_once(fact, changes, ok):
    got = sc.agree(stop(), label(**changes)); assert got[fact] == ok and (ok or fact in ("buses that fit", "length within 5 m") or [k for k, v in got.items() if not v] == [fact])
    assert sc.agree(stop(give_way_box="no", give_way_line="yes"), label())["give-way box"] is True                        # its line alone counts, too
    assert set(sc.agree(stop(), label()).values()) == {True} and fact not in sc.agree(stop(), label(**dict.fromkeys(changes, "cannot tell")))


@pytest.mark.parametrize("table, seen, ok", [(100.0, "110", True), (100.0, "111", False), (30.0, "20", True), (30.0, "19", False), (100.0, "none", False), (NAN, "60", False), (NAN, "none", None), (140.0, "154", True), (141.0, "none", None)])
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
    assert sc.with_labels(stop(bus_lane="full-day"), label(bus_lane="yes")).bus_lane == "full-day" and sc.with_labels(stop(bus_lane="nearby: normal"), label()).bus_lane == "nearby: normal"


def test_score_counts_facts_and_answers():
    rows = few({"give_way_box": "no"}, {"give_way_box": "no"}, {})
    s = sc.score(rows, pd.DataFrame([{**label(give_way_box="no"), "stop": "10001", "flagged": "yes"}, {**label(note="box seen"), "number": 2, "stop": "10002", "flagged": "yes"},
                                     {**label(), "number": 3, "stop": "10003", "flagged": "no"}]), ADVICE)
    assert s["facts"]["give-way box"]["yes"] == 2 and s["facts"]["give-way box"]["of"] == 3 and s["answers_that_stay"]["no help to pull out"] == {"flagged": ss.share_with_interval(1, 2), "not_flagged": ss.share_with_interval(1, 1)}
    assert s["stops_with_all_answers_unchanged"]["yes"] == 2 and s["with_a_flag"] == 2
    assert s["differences"] == [{"number": 2, "stop": "10002", "facts": ["give-way box"], "answers": ["no help to pull out: yes -> no"], "note": "box seen"}]


def test_the_key_is_joined_to_the_labels_only_when_asked(tmp_path):
    (tmp_path / sc.KEY).write_text("number,stop,flagged\n1,01012,True\n2,10002,False\n"); (tmp_path / "labels.csv").write_text("number,form,room_m,note\n2,bay,18,\n1,in-lane,none,a note\n")
    sc.main(["open", "--folder", str(tmp_path), "--labelled", str(tmp_path / "out.csv")]); assert (tmp_path / "out.csv").read_text() == "number,stop,flagged,form,room_m,note\n1,01012,yes,in-lane,none,a note\n2,10002,no,bay,18,\n"


def test_pictures_carry_a_number_and_nothing_else(tmp_path):
    line = lambda *p: shapely.LineString(p); layers = {"kerb": sl.Layer(np.array([line((900, 1005), (1200, 1005)), line((900, 990), (1200, 990))])), "mark": sl.Layer(np.array([line((1050, 990), (1050, 1005))]), pd.Series(["J"]))}
    files = sc.sheets(layers, [(1, 1000.0, 1000.0, 90.0), (2, 1010.0, 1000.0, 90.0)], tmp_path, per=1); assert [f.name for f in files] == ["sheet_01.png", "sheet_02.png"] and all(f.stat().st_size > 5000 for f in files)
