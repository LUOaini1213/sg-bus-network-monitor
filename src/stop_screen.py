"""Stop by stop: which bus stops have a problem that public data can show, what to consider, and what to check on site.

    python src/stop_screen.py                       # outputs/stop_screen.csv and stop_screen_summary.json from the
                                                    # committed tables: needs no raw files
    python src/stop_screen.py --tables <folder>     # first copy the three tables again from the folder that holds
                                                    # stops_geo.csv, stops_traffic.csv and stops_extra.csv

The three tables come from stop_layout.py, stop_demand.py and stop_facts.py. A fourth one, stop_paint.csv, is a second look at the drawings by
stop_paint.py: run that after the drawings have changed. Every limit is read from
data/reference/stop_screen_rules.csv, with its source and page; what speaks against each measure is in
data/reference/stop_screen_measures.csv. docs/STOP_SCREEN.md explains the screen and gives the results.

Four problems, each answered yes, no, cannot tell or left out:
  no_help_out       a bus bay without a bus priority box, yellow box or bus lane in LTA's road markings
  near_signals      closer to the stop line of the next junction with signals than LTA's distance for new stops
  too_short         LTA's size table asks for room for more buses than the bay has
  slow_no_bus_lane  morning traffic beside the stop is much slower than at night, and there is no bus lane

"Yes" is given only when the kinder reading of the data says so too. Where two readings or two sources differ and that decides the
answer, it is "cannot tell". Stops that only our own estimate calls too short have an answer of their own, "our estimate only".

The rules were fixed on 25 December 2026, before any flagged stop was counted, and changed twice on the same day, each time after two reviews:
docs/STOP_SCREEN.md lists every change with the counts before and after. A flag asks for a look; it is not a finding.
"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, REF = ROOT / "outputs", ROOT / "data" / "reference"
YES, NO, UNKNOWN, OUTSIDE, ESTIMATE = "yes", "no", "cannot tell", "left out", "our estimate only"
PROBLEMS = {"no_help_out": "no help to pull out", "near_signals": "too close to signals", "too_short": "too short for its buses",
            "slow_no_bus_lane": "slow traffic, no bus lane"}
CLEAR, WEAK, CHECK = "clear", "some doubt", "check the data first"      # rates the data, not whether the problem is real
DRAWS, SEED = 2000, 20261226

# The committed copies: only the columns that someone would use. Meanings: docs/DATA_DICTIONARY.md.
LAYOUT = ("stop stop_name road_name lat lon heading two_way place status osm_gap_m osm_same_carriageway stop_form paint_check set_back_m "
          "deep_length_m lanes osm_lanes strip_m bus_lane bus_lane_starts_m bus_lane_ends_m osm_bus_lane give_way_box give_way_line signal_ahead_m "
          "signal_ahead_at stop_line_ahead_m crossing_m signal_behind_m signal_behind_at shelter development").split()
DEMAND = ("stop services buses_am_per_h buses_midday_per_h buses_pm_per_h terminal_share boardings_am_per_h alightings_am_per_h "
          "boardings_pm_per_h alightings_pm_per_h boardings_am_per_bus alightings_am_per_bus boardings_pm_per_bus alightings_pm_per_bus "
          "volume_flag road_matched_share speed_am_kmh speed_am_q1_kmh speed_am_q3_kmh speed_night_kmh full_am_1_berth full_am_2_berths "
          "full_am_3_berths full_pm_1_berth full_pm_2_berths full_pm_3_berths").split()
FACTS = ("stop front_m front_from back_m exit_taper_m signal_gap_m junction_gap_m junction_from junction_seen junction_ways exit_box "
         "exit_box_width_m box_past_exit_m room_m room_from spaces turn_left_am_per_h turn_left_pm_per_h turn_straight_am_per_h "
         "turn_straight_pm_per_h turn_right_am_per_h turn_right_pm_per_h turn_none_am_per_h turn_none_pm_per_h turn_unknown_am_per_h "
         "turn_unknown_pm_per_h right_services approach_tag approach_lanes right_lanes speed_limit_kmh joins_before").split()
PAINT = "stop_paint.csv"                                                   # made by stop_paint.py from docs/plans/
TABLES = {"stop_layout.csv": ("stops_geo.csv", LAYOUT), "stop_demand.csv": ("stops_traffic.csv", DEMAND), "stop_facts.csv": ("stops_extra.csv", FACTS)}
DATES = {"stop_layout.csv": "LTA kerb lines, lane markings and bus stops of September 2026; OpenStreetMap extract of 20 September 2026",
         "stop_demand.csv": "LTA DataMall network of 26 September 2026; passengers of August 2026; traffic speeds of 22 weekday mornings, "
                            "16 October to 24 December 2026",
         "stop_facts.csv": "the same drawings, map and network as the two other tables", PAINT: "the same drawings"}

COLUMNS = {
    "stop": ("LTA bus stop code, 5 characters", "text"),
    "stop_name": ("Name of the stop", "text"),
    "road_name": ("Road", "text"),
    "lat": ("Latitude, WGS84", "degrees"),
    "lon": ("Longitude, WGS84", "degrees"),
    "heading": ("Direction in which the bus travels at the stop", "compass"),
    "stop_kind": ("bay, in-lane (the bus stops in the traffic lane) or unclear", "text"),
    "set_back_m": ("How far the kerb is set back at the stop", "m"),
    "room_m": ("Straight part of the bay, or length of the yellow outline", "m"),
    "fits_buses": ("Buses that fit; empty where the length is not known", "buses"),
    "lanes": ("Lanes in the bus's direction, bay not counted", "lanes"),
    "bus_lane": ("Bus lane beside the stop: none, normal, full-day, or nearby (within 100 m)", "text"),
    "speed_limit_kmh": ("Speed limit in OpenStreetMap", "km/h"),
    "lanes_osm": ("The same in OpenStreetMap", "lanes"),
    "services": ("Services that call here", "count"),
    "buses_am_per_h": ("Scheduled buses, weekday 06:30-08:30", "buses per hour"),
    "buses_pm_per_h": ("Scheduled buses, weekday 17:00-19:00", "buses per hour"),
    "buses_per_h": ("The busier of the two", "buses per hour"),
    "left_out": ("Why the stop is not judged; empty where it is", "text"),
    "no_help_out": ("Bay with no bus priority box, yellow box or bus lane in LTA's road markings", "answer"),
    "no_help_out_ignoring_yellow_box": ("The same if an ordinary yellow box beside the way out does not count as help", "answer"),
    "no_help_out_why": ("Reason, for yes and cannot tell", "text"),
    "no_help_out_sure": ("How sure a yes is: clear, some doubt, or check the data first. This rates the data, not whether the problem is real", "text"),
    "no_help_out_rank": ("Rank among the flagged stops, by buses per hour", "rank"),
    "near_signals": ("Closer to the next junction with signals than LTA's distance for new stops", "answer"),
    "near_signals_why": ("Reason, for yes and cannot tell", "text"),
    "near_signals_sure": ("How sure a yes is", "text"),
    "near_signals_rank": ("Rank, by buses per hour that turn right, then by buses per hour", "rank"),
    "gap_to_signals_m": ("From the front of the stop to the stop line of that junction; negative: the line lies beside the way out", "m"),
    "design_distance_m": ("LTA's shortest distance for a new stop of this kind; empty where two readings differ and that decides the answer", "m"),
    "short_by_m": ("How much is missing, for flagged stops", "m"),
    "lane_changes": ("Lanes that buses turning right have to change, by the reading that asks for the shorter distance; 0 where every lane at the junction turns right; empty where no bus turns right", "lanes"),
    "junction_lanes": ("Lanes at that junction where the right-turning buses drive up to it, from OpenStreetMap", "lanes"),
    "junction_right_lanes": ("How many of them turn right", "lanes"),
    "crossing_after_m": ("From the front of the stop to the stop line of a pedestrian crossing with signals, where one comes before the next junction with signals; negative: beside the way out", "m"),
    "right_turning_buses_per_h": ("Buses that turn right there, busier peak", "buses per hour"),
    "too_short": ("LTA's size table asks for more room than the bay has: yes. our estimate only: the table does not, but we estimate that many buses find the stop full; this is no flag", "answer"),
    "too_short_why": ("Reason, for yes, our estimate only and cannot tell", "text"),
    "too_short_sure": ("How sure a yes or an estimate is; never better than some doubt", "text"),
    "too_short_rank": ("Rank of the yes stops, by the buses an hour above what the table allows, then by buses per hour", "rank"),
    "too_short_signs": ("strong: LTA's size table and the estimate both say so; size table; estimate", "text"),
    "asks_for_buses": ("Room that LTA's size table asks for, bays only", "buses"),
    "above_table_per_h": ("Buses an hour in the busier peak above what the table allows for the room there is", "buses per hour"),
    "finds_full_share": ("Estimated share of buses that find the stop full, worse peak; from room for 4 buses on it is an upper limit. From 0.5 on, more buses probably fit than the drawing suggests", "0 to 1"),
    "finds_full_per_h": ("The same in buses per hour", "buses per hour"),
    "slow_no_bus_lane": ("Slow morning traffic beside the stop and no bus lane", "answer"),
    "slow_no_bus_lane_why": ("Reason, for yes and cannot tell", "text"),
    "slow_no_bus_lane_sure": ("How sure a yes is", "text"),
    "slow_no_bus_lane_rank": ("Rank, by the bus time lost per km", "rank"),
    "speed_am_kmh": ("Traffic beside the stop, weekday 07:30-09:30, typical morning", "km/h"),
    "speed_night_kmh": ("The same at night, 22:00-05:00", "km/h"),
    "bus_min_lost_per_km_h": ("Buses per hour times the extra minutes per km against the night speed", "minutes"),
    "paint_in_drawing": ("Boxes and bus lanes that the scale drawing shows and the tables do not count: beside the way out, or beside the stop (stop_paint.csv)", "text"),
    "also_seen": ("Facts worth knowing that raise no flag", "text"),
    "measures": ("Measures to consider, separated by semicolons", "text"),
    "measures_why": ("Why each one", "text"),
    "measures_against": ("What speaks against each one", "text"),
    "not_suggested": ("Usual measures that are not suggested here, and why", "text"),
    "why_not_sure": ("Facts that make a flag less sure", "text"),
    "check_on_site": ("At most five numbered checks from the pavement, the most telling first", "text"),
    "visit": ("How long these checks take, by our own guess, and when to go; all counts of one stop belong to one peak", "text"),
}
ROUND = {"m": 1, "buses per hour": 1, "0 to 1": 3, "minutes": 1, "degrees": 6, "km/h": 1}


# ------------------------------------------------------------------------------------------- inputs
def read(path):
    """A table with stop codes and service numbers as text and nothing but empty cells as missing."""
    return pd.read_csv(path, dtype={"stop": str, "stop_code": str, "right_services": str}, keep_default_na=False, na_values=[""])


def load_rules(path=REF / "stop_screen_rules.csv"):
    t = pd.read_csv(path)
    return dict(zip(t.id, t.value.astype(float)))


def load_measures(path=REF / "stop_screen_measures.csv"):
    return {m: (against, check) for m, against, check in pd.read_csv(path)[["measure", "against", "check_on_site"]].itertuples(index=False)}


def copy_tables(folder, out=OUT):
    """The three committed tables from the full ones. The layout table's SVY21 position becomes latitude and longitude; its room_m (the
    length that is at least 2.6 m deep) is renamed, because the facts table uses that name for the straight part."""
    from pyproj import Transformer
    for name, (source, columns) in TABLES.items():
        t = read(Path(folder) / source).rename(columns={"stop_code": "stop"})
        if source == "stops_geo.csv":
            lon, lat = Transformer.from_crs(3414, 4326, always_xy=True).transform(t.x.fillna(t.lta_x).values, t.y.fillna(t.lta_y).values)
            t["lat"], t["lon"] = lat.round(6), lon.round(6); t["deep_length_m"] = t.room_m
        t[columns].to_csv(Path(out) / name, index=False, lineterminator="\n")


def by_stop(name, folder=REF):
    """A reference list as {stop: row}."""
    return read(Path(folder) / name).fillna("").set_index("stop").to_dict("index")


def signals_passed_over(r, R):
    """Does the layout table see signals at a junction, nearer than LTA's distance, that the facts table does not take for a junction? Such stops
    were looked at one by one: data/reference/stop_junctions_by_eye.csv. The same signals: the two tables agree within 12 m; passed over: the
    facts table's junction is more than 25 m further on or missing."""
    near = R["before_bay_t_right_side" if r.stop_form == "bay" else "before_inlane_t_right_side"]
    return bool(r.signal_ahead_at == "junction" and known(r.signal_gap_m) and r.signal_gap_m < near and abs(r.signal_ahead_m - r.front_m - r.signal_gap_m) < 12
                and not (known(r.junction_gap_m) and r.junction_gap_m - r.signal_gap_m <= 25))


def with_looks(t, R, junctions, notes, b_signals, long_stops):
    """The joined rows with what is known about single stops: signals looked at by eye, notes from LTA, the second-hand lists of B-signals and long stops.
    A junction found by eye takes the place of the one in the facts table; no bus turns right at any of them."""
    t = t.copy(); seen = {s: v["decision"] for s, v in junctions.items()}; t["signals_by_eye"] = [seen.get(r.stop, "not looked at") if signals_passed_over(r, R) else "" for r in t.itertuples()]
    found = t.signals_by_eye == "junction"; t.loc[found, "junction_gap_m"] = t.signal_gap_m[found]; t.loc[found, "junction_ways"] = [junctions[s]["ways_out"] for s in t.stop[found]]
    t.loc[found, ["right_services", "approach_lanes", "right_lanes"]] = np.nan; t.loc[found, [c for c in t.columns if c.startswith(("turn_right_", "turn_unknown_"))]] = 0.0
    t["note"], t["note_on"] = ([notes.get(s, {}).get(k, "") for s in t.stop] for k in ("note", "bears_on")); t["b_signal_listed"], t["long_stop_listed"] = (np.where(t.stop.isin(list(v)), YES, NO) for v in (b_signals, long_stops))
    return t


def join_tables(folder=OUT, R=None):
    """One row per stop of the layout table, with its buses, its facts and what is known about single stops."""
    layout, demand, facts, paint = (read(Path(folder) / name) for name in (*TABLES, PAINT))
    for t in (layout, demand, facts, paint):
        if not t.stop.is_unique:
            raise ValueError("a stop appears twice")
    if set(layout.stop) != set(facts.stop):
        raise ValueError("the layout and the facts table hold different stops")
    t = layout.merge(facts, on="stop", validate="1:1").merge(demand, on="stop", how="left", validate="1:1").merge(paint, on="stop", how="left", validate="1:1")
    return with_looks(t, R or load_rules(), by_stop("stop_junctions_by_eye.csv"), by_stop("stop_notes.csv"), by_stop("stops_with_b_signal_second_hand.csv"), by_stop("bus_hub_stops_second_hand.csv"))


# ------------------------------------------------------------------------------------------- small helpers
def known(x):
    return x is not None and x == x and x != ""


def at(r, gap):
    """"4 m after the way out", "3 m before the end of the way out", "about at the front of the stop"."""
    end, out = ("the end of the way out", "the way out") if r.stop_form == "bay" else ("the front of the stop",) * 2
    return f"about at {end}" if abs(gap) < 1.5 else f"{metres(gap)} m after {out}" if gap > 0 else f"{metres(gap)} m before {end}"


def metres(x):
    """A distance along the road, without its sign: whole metres, because it is read from a drawing and can be off by 10."""
    return f"{math.floor(abs(x) + 0.5):.0f}"


def length(x):
    """Room for buses in whole metres, rounded down: 29.6 m is not enough where 30 m are."""
    return f"{math.floor(x):.0f}"


def number(x):
    return f"{x:.0f}" if abs(x) >= 10 or float(x).is_integer() else f"{x:.1f}"


def buses(n):
    """"about 46 buses an hour"."""
    return "less than 1 bus an hour" if n < 0.75 else "about 1 bus an hour" if n < 1.5 else f"about {n:.0f} buses an hour"


def some(n, word):
    return f"{n:.0f} {word}{'' if n == 1 else 'es' if word == 'bus' else 's'}"


def capital(text):
    return text[:1].upper() + text[1:]


def busier(r):
    """(buses per hour, name) of the busier peak."""
    return max((r.buses_am_per_h, "morning"), (r.buses_pm_per_h, "evening"), key=lambda v: v[0])


def stops_here(r):
    n, peak = busier(r)
    return capital(f"{buses(n)} {'stops' if n < 1.5 else 'stop'} here in the {peak} peak.")


def has_bus_lane(r):
    return r.bus_lane in ("normal", "full-day")


def turns_right(r):
    """A service turns right at the next junction with signals, on any day: LTA's rule speaks of buses "now or later"."""
    return known(r.right_services)


def right_buses(r):
    return max(r.turn_right_am_per_h, r.turn_right_pm_per_h)


def lost_way(r):
    """Buses per hour whose way at the junction could not be worked out."""
    return max(r.turn_unknown_am_per_h, r.turn_unknown_pm_per_h)


def go(n):
    return "goes" if n < 1.5 else "go"


def changes(lanes, right, R):
    """Lanes to change to reach the first of ``right`` right-turn lanes on a road of ``lanes`` lanes; at least 1, where LTA's table begins."""
    return int(min(max(lanes - right, 1), R["most_lane_changes"]))


def turn_lanes_known(r):
    return known(r.right_lanes) and r.right_lanes > 0


def all_turn_right(r):
    return turn_lanes_known(r) and r.right_lanes >= r.approach_lanes


def lane_changes(r, R):
    """The lane changes of a bus that turns right, by every reading there is, each number once, the smallest first. With turn lanes in
    OpenStreetMap: from the lanes at the stop and from the lanes at the junction; 0 where all of these turn right, because then a bus is in the right
    lane wherever it drives. Without: the lanes at the stop, one of them turning right."""
    if not turn_lanes_known(r):
        return [changes(r.lanes, 1, R) if known(r.lanes) else 1]
    at_junction = 0 if all_turn_right(r) else changes(r.approach_lanes, r.right_lanes, R)
    return sorted({at_junction, changes(r.lanes, r.right_lanes, R) if known(r.lanes) else max(at_junction, 1)})


def lanes_differ(r):
    return known(r.lanes) and known(r.osm_lanes) and r.lanes != r.osm_lanes


def two_counts(r):
    """"LTA's paint shows 1 lane beside the stop, OpenStreetMap 2"."""
    return f"LTA's paint shows {some(r.lanes, 'lane')} beside the stop, OpenStreetMap {r.osm_lanes:.0f}"


def fits(room, R):
    """Buses that fit on ``room`` metres; missing when the length is not known."""
    return next((n for n in (5, 4, 3, 2) if room >= R[f"fits_{n}_from"]), 1) if known(room) else math.nan


def second_reading(r, R):
    """Buses that fit in a bay when its tapers count where they are deep enough for a bus, less what LTA's standard tapers add."""
    return fits(max(r.deep_length_m - R["standard_tapers"], 0.0), R) if r.stop_form == "bay" and known(r.deep_length_m) else math.nan


def asked(n, R):
    """Room for how many buses LTA's size table asks for at ``n`` buses in the busiest hour."""
    return next((k for k in (5, 4, 3, 2) if n >= R[f"asks_{k}_from"]), 1)


def left_out(r, R):
    """Why a stop is not judged, or an empty text."""
    if r.place != "street":
        return "bus interchange or terminal"
    if r.status == "no road within 45 m":
        return "no public road within 45 m"
    if r.status != "ok":
        return "LTA's drawings show no kerb at this stop"
    if not known(r.buses_am_per_h):
        return "not in the bus network of September 2026"
    if r.terminal_share >= R["terminal_share"]:
        return "at least half of the morning buses start or end their trip here"
    return ""


# ------------------------------------------------------------------------------------------- the four problems
NOT_COUNTED = "that our reading did not count"


def paint_not_counted(r):
    """What the scale drawing shows beside the way out (stop_paint.py) at a bay for which the tables have no box and no bus lane: its names, or nothing."""
    counted = r.give_way_box == YES or r.give_way_line == YES or has_bus_lane(r)
    if r.stop_form != "bay" or counted:
        return []
    out = str(r.exit_paint).split("; ") if known(r.exit_paint) else []
    return [v for v in out if not (v == "a yellow box" and r.exit_box == YES)] + ["bus lane paint"] * (r.lane_paint == YES and "bus lane paint" not in out)


def lane_not_counted(r):
    """Does the drawing show bus lane paint beside the stop where the tables have no bus lane?"""
    return r.lane_paint == YES and not has_bus_lane(r)


def no_help_out(r, R):
    """-> answer, answer when a yellow box does not count as help, reason."""
    if r.stop_form == "in-lane" or r.give_way_box == YES or r.give_way_line == YES or has_bus_lane(r):
        return NO, NO, ""
    if r.stop_form != "bay":
        return UNKNOWN, UNKNOWN, "The drawings do not show clearly whether the stop is a bay."
    depth = f" set back {number(r.set_back_m)} m" if known(r.set_back_m) and r.set_back_m > 0 else ""; bay = f"The stop is a bay{depth}, so a bus has to pull out into the traffic lane."
    plain = f"{bay} LTA's road markings show no bus priority box and no bus lane"; paint = paint_not_counted(r); lane = r.osm_bus_lane == YES
    without_box = UNKNOWN if lane or [v for v in paint if v != "a yellow box"] else YES                  # the answer if a yellow box is no help
    if r.exit_box == YES:
        return NO, without_box, ""
    if lane:
        return UNKNOWN, UNKNOWN, f"{plain}. OpenStreetMap maps a bus lane on this road."
    if r.exit_box != NO:
        return UNKNOWN, without_box, f"{plain}. A yellow box lies near the way out, but it may belong to a side road."
    if known(r.box_past_exit_m) and r.box_past_exit_m < R["box_just_past"]:
        return UNKNOWN, without_box, f"{plain}. A yellow box starts {metres(r.box_past_exit_m)} m past the way out and may help as well."
    if paint:
        where = "just past the way out" if known(r.exit_paint_from_m) and r.exit_paint_from_m > 0 else "beside the way out"
        return UNKNOWN, without_box, f"{bay} The drawing shows {' and '.join(paint)} {where} {NOT_COUNTED}. Look at this first."
    return YES, YES, f"{plain}, and no yellow box beside the way out. {stops_here(r)}"


def design_distances(r, R):
    """LTA's shortest distances to the junction with signals: (those that hold if a bus turns right there, those if none does), one for every
    reading of the lanes and, where the kind of stop is not clear, for a bay and for a stop in the lane. With 0 lane changes a right turn asks for
    no more than any other way."""
    kinds = {"bay": ["bay"], "in-lane": ["inlane"]}.get(r.stop_form, ["bay", "inlane"]); n = lane_changes(r, R); right = {R[f"before_{k}_right_{v}"] for k in kinds for v in n if v}
    other = {R[f"before_{k}_t_right_side"] for k in kinds} if r.junction_ways == "straight right" else {R["before_other_junction"]}
    return sorted(right | (other if 0 in n else set())), sorted(other)


def lanes_in_words(r, R, unsure):
    """How many lanes the buses change, and which lanes that count rests on. ``unsure``: the counts lead to different answers."""
    n = lane_changes(r, R)
    if not turn_lanes_known(r):
        return f", after changing about {some(n[0], 'lane')}."
    if all_turn_right(r):
        return f". {f'All {r.approach_lanes:.0f} lanes at the junction turn' if r.approach_lanes > 1 else 'The one lane at the junction turns'} right, so these buses may not need to change lanes."
    at_stop = f"{some(r.lanes, 'lane')} at the stop and " if known(r.lanes) else ""
    many = f"{n[0]} or {some(n[-1], 'lane')}" if unsure else f"at least {some(n[0], 'lane')}"
    return f", after changing {many} ({at_stop}{some(r.approach_lanes, 'lane')} at the junction, where {r.right_lanes:.0f} {'turns' if r.right_lanes == 1 else 'turn'} right)."


def second_line(r, R):
    """The stop line of the same junction as the layout table reads it, metres from the front of the stop, where that is further than in the facts
    table by more than the reading error; missing where the two agree."""
    more = r.signal_gap_m - r.junction_gap_m if known(r.signal_gap_m) and known(r.junction_gap_m) else 0.0
    return r.signal_gap_m if r.signal_ahead_at == "junction" and R["near_design_distance"] < more <= R["same_junction"] else math.nan


def read_past(r, R):
    """Was the way out read as ending inside the junction? Then the bay or the stop line was misread."""
    return known(r.junction_gap_m) and r.junction_gap_m < -R["past_line"]


def before(gap, need):
    """"14 m", or "just under 20 m" where rounding would hide that LTA's distance is not met."""
    return f"just under {need:.0f} m" if gap < need <= float(metres(gap)) else f"{metres(gap)} m"


def near_signals(r, R):
    """-> answer, LTA's distance, reason. Yes only when the stop is too close by every reading; then the shortest distance is given."""
    unsure = {"cannot tell": "the drawings do not show whether they belong to a junction or only to a pedestrian crossing", "not looked at": "nobody has looked yet whether they belong to a junction"}.get(r.signals_by_eye)
    doubt = "" if unsure is None else f"Traffic signals stand {at(r, r.signal_gap_m)}, and {unsure}."
    if not known(r.junction_gap_m):
        return (UNKNOWN, math.nan, doubt) if doubt else (NO, math.nan, "")
    front, ends, ended = {"end of the exit taper": ("The way out of the bay", "ends", "ending"), "end of the line across the bay": ("The way out of the bay", "ends", "ending"),
                          "front of the yellow outline": ("The yellow outline of the stop", "ends", "ending")}.get(r.front_from, ("The stop pole", "stands", "standing"))
    if_right, if_not = design_distances(r, R); need = if_right if turns_right(r) else if_not; gap = r.junction_gap_m; line = "the stop line of the next junction with signals"
    if read_past(r, R):
        return UNKNOWN, math.nan, f"{front} was read as {ended} {metres(gap)} m past {line}. That cannot be right, so the distance is not known."
    if gap >= need[0]:
        if doubt:
            return UNKNOWN, math.nan, doubt
        if lost_way(r) > 0 and not turns_right(r) and gap < if_right[-1]:                   # so no bus is known to turn right, but one may
            return UNKNOWN, math.nan, (f"The next junction with signals is {metres(gap)} m ahead. LTA asks for {if_right[-1]:.0f} m if a bus turns right there. "
                                       f"It could not be worked out which way {buses(lost_way(r))} {go(lost_way(r))} at the junction.")
        if gap >= need[-1]:
            return NO, need[-1], ""
    where = f"{front} {ends} about at {line}." if abs(gap) < 1.5 else f"{front} {ends} {before(gap, need[0])} before {line}." if gap >= 0 else f"{front} {ends} {metres(gap)} m past {line}."
    if turns_right(r):
        names = r.right_services.split(); who = f"Service{'s' * (len(names) > 1)} {', '.join(names[:6])}{' and others' * (len(names) > 6)}"
        flow = f", {buses(right_buses(r))}" if right_buses(r) > 0 else ", but not in the peak hours"
        turn = f"{who} turn{'s' * (len(names) == 1)} right there{flow}{lanes_in_words(r, R, gap >= need[0] and len(lane_changes(r, R)) > 1)}"
    else:
        turn = f"{'No bus is known to turn' if lost_way(r) > 0 else 'No scheduled bus turns'} right there."
    if gap >= need[0] and turns_right(r) and all_turn_right(r):
        return UNKNOWN, math.nan, f"{where} {turn} LTA asks for {need[-1]:.0f} m where buses change {some(lane_changes(r, R)[-1], 'lane')} to turn right, and for {need[0]:.0f} m where no bus turns right."
    if gap >= need[0]:
        what = " and ".join(w for w, on in (("how many lanes the buses change", turns_right(r) and len(lane_changes(r, R)) > 1), ("whether the stop is a bay", r.stop_form not in ("bay", "in-lane"))) if on)
        return UNKNOWN, math.nan, f"{where} {turn} LTA asks for {need[0]:.0f} m or for {need[-1]:.0f} m; which one holds depends on {what}, and the data give two answers."
    if second_line(r, R) >= need[0]:
        return UNKNOWN, math.nan, f"{where} {turn} LTA asks for {need[0]:.0f} m. Read in another way, the stop line lies {metres(second_line(r, R))} m ahead, which would be enough."
    kind = {"bay": "a new bay", "in-lane": "a new stop in the traffic lane"}.get(r.stop_form, "a new stop"); short = need[0] - math.floor(gap + 0.5)
    return YES, need[0], f"{where} {turn} For {kind} LTA asks for at least {need[0]:.0f} m, so this one is {f'{short:.0f} m' if short >= 1 else 'less than 1 m'} short."


def full_shares(r, places):
    """{peak: (buses per hour, estimated share that finds the stop full)} with room for ``places`` buses. The estimate stops at room
    for 3, so from room for 4 on it is an upper limit. A share is missing where passengers are not known."""
    k = {1: "1_berth", 2: "2_berths"}.get(places, "3_berths")
    return {peak: (n, 0.0 if n == 0 else share) for peak, n, share in (("morning", r.buses_am_per_h, r[f"full_am_{k}"]), ("evening", r.buses_pm_per_h, r[f"full_pm_{k}"]))}


def signs(r, places, R):
    """-> does the size table ask for more room (bays only), does the estimate say full. The second is missing when it cannot be told:
    no passenger numbers, or an upper limit (room for 4 or more) that is not below the limit."""
    shares = [s for _, s in full_shares(r, places).values()]; high = any(known(s) and s >= R["full_share"] for s in shares)
    estimate = (True if places <= 3 else None) if high else None if any(not known(s) for s in shares) else False
    return r.stop_form != "in-lane" and asked(busier(r)[0], R) > places, estimate


def filled_up(share, R):
    """Is the estimate so high that most buses would find the stop full? Buses use these stops every day, so then more of them fit."""
    return known(share) and share >= R["fills_up"]


def too_short(r, R):
    """-> dict with the answer, the reason and the numbers behind it. peak: the peak of the estimate, where the estimate gives a sign."""
    n, busy = busier(r); places = fits(r.room_m, R); out = {"asks": asked(n, R) if r.stop_form == "bay" else math.nan, "share": math.nan, "full": math.nan, "above": math.nan, "signs": "", "peak": ""}
    if not known(places):
        table, estimate = signs(r, 1, R)
        if not table and estimate is False:                      # room for one bus is enough, and every stop has that
            return {**out, "answer": NO, "why": ""}
        what = "no yellow outline is drawn at this stop" if r.stop_form == "in-lane" else "the drawings do not show how long the straight part is"
        return {**out, "answer": UNKNOWN, "why": f"The room for buses is not known: {what}. {stops_here(r)}"}
    shares = {peak: v for peak, v in full_shares(r, places).items() if known(v[1])}; table, estimate = signs(r, places, R)
    if shares:
        out["share"] = max(s for _, s in shares.values()); most = filled_up(out["share"], R)
        peak, (many, share) = max(shares.items(), key=lambda v: v[1][1] if most else v[1][0] * v[1][1]); out["full"] = max(a * b for a, b in shares.values())
    if not table and estimate is None:
        what = "Passenger numbers are missing" if places <= 3 else f"The estimate stops at room for 3 buses and this stop has room for {places}"
        return {**out, "answer": UNKNOWN, "why": f"{what}, so it cannot be said how often the stop is full. {stops_here(r)}"}
    if not table and not estimate:
        return {**out, "answer": NO, "why": ""}
    place = "The straight part of the bay" if r.stop_form == "bay" else "The yellow outline"
    why = f"{stops_here(r)} {place} is {length(r.room_m)} m long, room for {some(places, 'bus')}."
    if table:
        why += f" LTA's size table asks for room for {out['asks']}."; more = second_reading(r, R)
        if known(more) and more >= out["asks"]:
            return {**out, "answer": UNKNOWN, "why": f"{why} But the kerb is deep enough for a bus over {length(r.deep_length_m)} m; if buses also stand on the tapers, {some(more, 'bus')} fit."}
        out["above"] = n - R[f"asks_{places + 1}_from"]
    elif r.stop_form == "bay":
        why += " LTA's size table is satisfied."
    else:
        why += " LTA's size table is for bays only."
    out["signs"] = "strong" if table and estimate else "size table" if table else "estimate"
    if estimate:
        out["peak"] = peak; other = f", when {buses(many)} stop here," if peak != busy else ""
        why += (f" If only {some(places, 'bus')} fit{'s' * (places == 1)}, as the drawing suggests, we estimate that most buses in the {peak} peak{other} would find the stop full. Buses use it every day, so probably more fit: count them on site." if most else
                f" We estimate that about {5 * math.floor(20 * share + 0.5)}% of the buses in the {peak} peak{other} find the stop full, {buses(many * share)}.")
    return {**out, "answer": YES if table else ESTIMATE, "why": why}


def bus_lane_gap(r, R):
    """Sentence about a bus lane that ends just before the stop or starts just after it; empty where there is none."""
    if has_bus_lane(r) or not str(r.bus_lane).startswith("nearby"):
        return ""
    ends = known(r.bus_lane_ends_m) and -R["lane_reach"] <= r.bus_lane_ends_m <= 0; starts = known(r.bus_lane_starts_m) and 0 <= r.bus_lane_starts_m <= R["lane_reach"]
    before_, after = f"ends {metres(r.bus_lane_ends_m)} m before the stop" if ends else "", f"starts {metres(r.bus_lane_starts_m)} m after it" if starts else ""
    return f"A bus lane {before_} and another {after}." if ends and starts else f"A bus lane {before_}." if ends else f"A bus lane {after.replace('it', 'the stop')}." if starts else ""


def slow_no_bus_lane(r, R):
    """-> answer, reason."""
    wide = {n >= R["slow_lanes"] for n in (r.lanes, r.osm_lanes) if known(n)} if known(r.lanes) else set()       # by LTA's paint and by OpenStreetMap
    if has_bus_lane(r) or wide == {False}:
        return NO, ""
    if not (known(r.speed_am_kmh) and known(r.speed_night_kmh)):
        return UNKNOWN, "There are no traffic speeds for the road beside the stop."
    if r.speed_night_kmh - r.speed_am_kmh < R["slow_by"] or not r.speed_am_q3_kmh < r.speed_night_kmh:
        return NO, ""
    slow = f"On a typical weekday morning traffic beside the stop moves at {number(r.speed_am_kmh)} km/h, against {number(r.speed_night_kmh)} km/h at night."
    if not wide:
        return UNKNOWN, f"{slow} The number of lanes is not known."
    if len(wide) > 1:
        return UNKNOWN, f"{slow} {two_counts(r)}, and a bus lane needs at least {R['slow_lanes']:.0f}."
    if r.osm_bus_lane == YES:
        return UNKNOWN, f"{slow} LTA's markings show no bus lane at the stop, but OpenStreetMap maps one on this road."
    if lane_not_counted(r):
        return UNKNOWN, f"{slow} The drawing shows bus lane paint beside the stop {NOT_COUNTED}. Look at this first."
    return YES, f"The road has {some(r.lanes, 'lane')} in this direction and no bus lane at the stop. {slow} {stops_here(r)} {bus_lane_gap(r, R)}".strip()


# ------------------------------------------------------------------------------------------- how sure
LONG_STOP = "A second-hand list, on a bus fan website, names this as a long stop for several buses. That speaks against a short one."


def too_fast(r, R):
    """Sentence where the morning traffic is faster than the speed limit by more than a speed band; empty elsewhere."""
    if not (known(r.speed_am_kmh) and known(r.speed_limit_kmh) and r.speed_am_kmh > r.speed_limit_kmh + R["speed_over_limit"]):
        return ""
    return f"Morning traffic of {number(r.speed_am_kmh)} km/h is above the speed limit of {r.speed_limit_kmh:.0f} km/h, so the speeds may belong to the road next to it."


def doubts(r, problem, R, short_by=math.nan, found=None):
    """-> (facts the flag rests on that are weak, other weak facts), each as sentences. One of the first kind or more means "check the data first",
    one of the second kind or more "some doubt", none "clear". ``found``: the result of too_short."""
    hard, soft = [], []; form = problem != "slow_no_bus_lane"
    if problem in str(r.note_on).split():
        hard.append(r.note)
    if known(r.osm_gap_m) and r.osm_gap_m > R["pole_gap"]:
        hard.append(f"LTA's pole and OpenStreetMap's stop are {r.osm_gap_m:.0f} m apart, so distances may be wrong.")
    if r.osm_same_carriageway == NO:
        hard.append("LTA's pole and OpenStreetMap's stop lie on different roads or road sides.")
    if form and r.paint_check == "conflicts":
        hard.append("LTA's kerb line and road paint disagree about whether this is a bay.")
    if form and r.paint_check == "mixed":
        soft.append("The road paint shows signs of both a bay and a stop in the lane.")
    if problem in ("no_help_out", "too_short") and r.stop_form == "bay" and known(r.set_back_m) and r.set_back_m < R["shallow_bay"]:
        hard.append(f"The bay is shallow ({number(r.set_back_m)} m). Shallow bays are the least certain reading of the drawings.")
    if problem in ("no_help_out", "too_short") and r.stop_form == "bay" and read_past(r, R):
        hard.append(f"The way out was read as ending {metres(r.junction_gap_m)} m past the stop line of a junction, so the end of the bay was misread.")
    if problem in ("no_help_out", "near_signals") and known(r.exit_taper_m) and r.exit_taper_m > R["long_taper"]:
        hard.append(f"The way out was read as {r.exit_taper_m:.0f} m long, which is unusual, so its end is uncertain.")
    if problem == "near_signals":
        if r.stop_form not in ("bay", "in-lane"):
            hard.append("It is not clear whether the stop is a bay; the shorter of LTA's two distances was used.")
        if r.signals_by_eye == "junction":
            soft.append("The road map does not show this junction; it was found by eye in LTA's drawings.")
        elif r.junction_seen != "LTA+OSM":
            hard.append(f"The traffic signals were seen in one source only ({'the road markings' if r.junction_seen == 'LTA' else 'OpenStreetMap'}).")
        if lost_way(r) > 0:
            (soft if turns_right(r) else hard).append(f"It could not be worked out which way {buses(lost_way(r))} {go(lost_way(r))} at the junction.")
        if r.front_from == "stop position":
            soft.append("The front of the stop is not drawn; the distance was measured from the pole.")
        if turns_right(r) and not turn_lanes_known(r):
            soft.append("OpenStreetMap does not show which lanes turn right there; one was assumed.")
        if turns_right(r) and lanes_differ(r):
            decides = near_signals(pd.Series({**r, "lanes": r.osm_lanes}, dtype=object), R)[0] != YES
            (hard if decides else soft).append(f"{two_counts(r)}{'; with that number the stop would not surely be too close' * decides}.")
        elif turns_right(r) and not known(r.lanes):
            soft.append("The number of lanes at the stop is not known.")
        if known(second_line(r, R)):
            soft.append(f"Read in another way, the stop line lies {metres(second_line(r, R))} m ahead.")
        if short_by < R["near_design_distance"]:
            soft.append("The shortfall is within the reading error of about 10 m.")
    if problem == "too_short":
        soft.append("In a check against long stops our reading of the room came out too low at most of them.")
        if filled_up(found["share"], R):
            hard.append("By our estimate most buses would find the stop full, so the room or the estimate is probably wrong here.")
        if r.long_stop_listed == YES:
            hard.append(LONG_STOP)
        people = max([v for v in (r.boardings_am_per_bus, r.alightings_am_per_bus, r.boardings_pm_per_bus, r.alightings_pm_per_bus) if known(v)], default=0.0)
        odd = [f"Passenger numbers here {'jumped' if r.volume_flag == 'surge' else 'fell'} in August 2026 against earlier months."] if r.volume_flag in ("surge", "drop") else []
        odd += [f"The data give {people:.0f} passengers per bus, which is hard to believe."] if people > R["people_per_bus"] else []
        (soft if found["answer"] == YES else hard).extend(odd)
        places, more = fits(r.room_m, R), second_reading(r, R)
        if found["answer"] == ESTIMATE and known(more) and more > places and signs(r, more, R)[1] is not True:
            hard.append(f"The kerb is deep enough for a bus over {length(r.deep_length_m)} m, so buses may also stand on the tapers; read that way {some(more, 'bus')} fit.")
        if places < 5 and fits(r.room_m + R["near_next_size"], R) > places:
            soft.append("With a little more length it would count for one more bus.")
    if problem == "slow_no_bus_lane" and too_fast(r, R):
        hard.append(too_fast(r, R))
    if problem == "slow_no_bus_lane" and r.road_matched_share < R["speed_cover"]:
        soft.append(f"The traffic speeds cover {100 * r.road_matched_share:.0f}% of the road beside the stop.")
    return hard, soft


def sureness(hard, soft):
    return CHECK if hard else WEAK if soft else CLEAR


# ------------------------------------------------------------------------------------------- facts, measures, site check
def crossing_gap(r):
    """Metres from the front of the stop to the stop line of a pedestrian crossing with signals that comes before the next junction with
    signals; missing where there is none, or where the signals ahead may belong to a junction (signals_by_eye). Within 10 m of the junction's
    own line it is the crossing of that junction."""
    alone = known(r.signal_gap_m) and r.signals_by_eye in ("", "crossing only") and not (known(r.junction_gap_m) and r.junction_gap_m - r.signal_gap_m <= 10)
    return r.signal_gap_m if alone else math.nan


def also_seen(r, R):
    """Facts that raise no flag."""
    out = [r.note] if known(r.note) else []
    if known(crossing_gap(r)) and crossing_gap(r) < R["crossing_near"]:
        out.append(f"A pedestrian crossing with signals is {at(r, crossing_gap(r))}.")
    if r.b_signal_listed == YES:
        out.append("A second-hand list names a signal for buses (B-signal) at or near this stop.")
    if r.long_stop_listed == YES:
        out.append(LONG_STOP)
    if too_fast(r, R):
        out.append(too_fast(r, R))
    if r.stop_form == "in-lane" and r.lanes == 1 and known(r.strip_m) and 0 < r.strip_m < R["pass_width"]:
        out.append(f"The road has one lane this way, {number(r.strip_m)} m wide, so cars cannot pass a standing bus"
                   f"{' without crossing the centre line' * (r.two_way == YES)}. LTA asks for {number(R['pass_width'])} m.")
    if r.stop_form == "bay" and known(r.set_back_m) and r.set_back_m < R["shallow_bay"]:
        out.append(f"The bay is only {number(r.set_back_m)} m deep at the stop, so a standing bus is partly in the lane.")
    if has_bus_lane(r) and known(r.bus_lane_ends_m) and 0 <= r.bus_lane_ends_m <= R["lane_reach"]:
        out.append(f"The bus lane at the stop ends {metres(r.bus_lane_ends_m)} m after it, so the bus may have to merge.")
    if r.signal_behind_at == "junction" and known(r.signal_behind_m) and r.stop_form in ("bay", "in-lane"):
        gap = max(r.signal_behind_m + (r.back_m if known(r.back_m) else 0.0), 0.0); need = R["after_bay" if r.stop_form == "bay" else "after_inlane"]
        if gap < need:
            out.append(f"The stop starts {metres(gap)} m after a junction with signals, where LTA asks for {need:.0f} m: a queue of buses could reach back into the junction.")
    return out


AT_STATION = re.compile(r"\bStn\b")


def room_for_box(r, R):
    """Metres from the start of the exit taper to the next painted stop line or crossing ahead; infinite where none is known."""
    start = r.front_m - (r.exit_taper_m if known(r.exit_taper_m) else R["exit_taper"])
    ahead = [v for v in (r.stop_line_ahead_m, r.crossing_m, r.front_m + r.signal_gap_m, r.front_m + r.junction_gap_m) if known(v) and v > 0]
    return min(ahead, default=math.inf) - start


def box_fits(r, R):
    """Does a bus priority box or a yellow box end before the next painted line, whether it stands at the start of the way out, as LTA's own boxes do,
    or reaches to its end?"""
    taper = r.exit_taper_m if known(r.exit_taper_m) else R["exit_taper"]
    return room_for_box(r, R) >= max(R["box_room"], taper + R["box_end"])


def measures(r, answers, R, short_by=math.nan):
    """-> [(measure to consider, why, what speaks against it here)] and [usual measure that is not suggested: why], for the yes answers of one stop."""
    out, left = [], []; n = busier(r)[0]; bay, gap, limit = r.stop_form == "bay", r.junction_gap_m, r.speed_limit_kmh; taper = r.exit_taper_m if known(r.exit_taper_m) else R["exit_taper"]
    if YES not in answers.values():
        return out, left
    if n < R["measure_buses"]:
        return out, [f"All measures: fewer than {R['measure_buses']:.0f} buses an hour stop here in the busier peak."]
    if answers["no_help_out"] == YES:
        free = room_for_box(r, R); reach = f"it would reach the line painted across the road {at(r, free - taper)}." if free < math.inf else ""
        if not known(limit):
            left.append("Bus priority box: the speed limit is not known.")
        elif limit > R["box_speed"]:
            left.append(f"Bus priority box: the speed limit is {limit:.0f} km/h. LTA's road markings show a box at {R['fast_bays_with_box']:.0f} of {R['fast_bays']:.0f} bays with a limit above {R['box_speed']:.0f} km/h.")
        elif not box_fits(r, R):
            left.append(f"Bus priority box: {reach}")
        else:
            out.append(("Bus priority box", (f"{free:.0f} m of road lie between the start of the way out and the next painted line across the road" if free <= 200 else
                                        "no stop line or crossing is near the way out") + f"; the box needs about {R['box_room']:.0f} m.", ""))
        k = max(lane_changes(r, R)[0], 1)
        if known(gap) and gap < R[f"yellow_box_within_{k}"]:
            width = "one lane" if not turns_right(r) else {1: "the whole carriageway", 2: "at least one lane", 3: "at least two lanes"}[k]
            if box_fits(r, R):
                out.append(("Yellow box at the bay exit", f"the next junction with signals is {metres(gap)} m ahead, and LTA's design table asks for a box across {width} at a bay next to such a junction.", ""))
            else:
                left.append(f"Yellow box at the bay exit: {reach}")
    if bay and YES in (answers["no_help_out"], answers["near_signals"]):
        name = "Stop in the lane instead of the bay"; ahead = gap + taper; need = design_distances(pd.Series({**r, "stop_form": "in-lane"}, dtype=object), R)[0 if turns_right(r) else 1][-1]
        if not known(limit) or limit > R["inlane_speed"]:
            left.append(f"{name}: the speed limit is " + (f"{limit:.0f} km/h, and LTA has such stops on roads for up to {R['inlane_speed']:.0f} km/h." if known(limit) else "not known."))
        elif r.joins_before == YES:
            left.append(f"{name}: another road joins within {R['inlane_join']:.0f} m before the stop.")
        elif not known(r.lanes) or r.lanes < R["inlane_lanes"]:
            left.append(f"{name}: it needs {R['inlane_lanes']:.0f} lanes. " + (two_counts(r) if lanes_differ(r) else "Their number is not known" if not known(r.lanes) else f"The road has {r.lanes:.0f} this way") + ".")
        elif known(gap) and ahead < need:
            left.append(f"{name}: the bus would leave about {metres(ahead)} m before the stop line, and LTA asks for {need:.0f} m there.")
        elif n >= R["inlane_many_buses"] and r.lanes <= R["inlane_many_lanes"]:
            left.append(f"{name}: {buses(n)} would stand in one of only {some(r.lanes, 'lane')}.")
        else:
            why = f"the speed limit is {limit:.0f} km/h, the road has {some(r.lanes, 'lane')} this way, and no other road joins just before the stop."
            if answers["near_signals"] == YES:
                why += f" The bus would leave about {metres(ahead)} m before the stop line, and for a stop in the lane LTA asks for {need:.0f} m."
            but = "LTA wants no stop in the lane where the shelter has a high roof, as next to a station, so settle that first." if AT_STATION.search(str(r.stop_name)) else ""
            if known(r.osm_lanes) and r.osm_lanes < R["inlane_lanes"]:
                but = f"{but} {two_counts(r)}: count them first.".strip()
            out.append((name, why, but))
    if answers["near_signals"] == YES:
        if turns_right(r):
            why = f"{buses(right_buses(r)) if right_buses(r) > 0 else 'some buses outside the peak hours'} turn right at the junction soon after they leave the stop."
            but = "A second-hand list already names a B-signal at or near this stop: find out which buses it serves." if r.b_signal_listed == YES else ""
            if all_turn_right(r):
                but = f"{but} OpenStreetMap shows that every lane at the junction turns right, so these buses may not need to cross any lane.".strip()
            out.append(("Bus goes first at the signals", why, but))
        if short_by >= R["move_from"]:
            out.append(("Move the stop", f"about {metres(short_by)} m further back would meet LTA's distance; a place past the junction would avoid it.", ""))
        else:
            left.append(f"Move the stop: less than {R['move_from']:.0f} m are missing, which is within the reading error.")
    if answers["too_short"] == YES:
        want = asked(n, R); kerb = f"about {R[f'length_for_{want}']:.0f} m of straight kerb" if want <= 3 else f"two bays {R['bay_gap']:.0f} m apart, for 2 and {want - 2} buses"
        out.append(("Longer stop", f"LTA's size table asks for room for {want} buses, which takes {kerb}. Today the straight part is {length(r.room_m)} m.", ""))
        if r.services >= 2:
            out.append(("Share the services between two stops", f"{r.services:.0f} services share room for {some(fits(r.room_m, R), 'bus')}.", ""))
    if answers["slow_no_bus_lane"] == YES:
        note = bus_lane_gap(r, R); name = "Close the gap in the bus lane" if note else "Bus lane past the stop"
        if n < R["bus_lane_buses"]:
            left.append(f"{name}: {buses(n)}. LTA gives no minimum, but nine in ten stops with a bus lane have {R['bus_lane_usual']:.0f} or more.")
        else:
            save = 60 / r.speed_am_kmh - 60 / r.speed_night_kmh; why = f"at night speed a bus would need {save:.1f} minutes less per km than in the morning, and {buses(n)} stop here."
            out.append((name, f"{note[:1].lower()}{note[1:]} {capital(why)}" if note else why, ""))
    return out, left


def watch_in(r, answers, found):
    """The peak in which all buses of a stop are counted, so that one watch is enough: the morning where traffic speeds matter, because they are of
    the morning only; the peak of the estimate where it gives a sign; the peak of the right-turning buses; else the busier one."""
    if answers["slow_no_bus_lane"] == YES:
        return "morning"
    if answers["too_short"] in (YES, ESTIMATE) and found and found["peak"]:
        return found["peak"]
    if answers["near_signals"] == YES and answers["no_help_out"] != YES and answers["too_short"] != YES and turns_right(r) and right_buses(r) > 0:
        return "morning" if r.turn_right_am_per_h >= r.turn_right_pm_per_h else "evening"
    return busier(r)[1]


def checks_on_site(r, answers, chosen, R, need=math.nan, found=None):
    """[(1 for the most telling to 5, what to do, is it counted during the watch)]: each can be done from the footpath, with the figure of the
    drawing to compare."""
    out = []; add = lambda rank, text, watch=False: out.append((rank, text, watch)); peak = watch_in(r, answers, found); short = "am" if peak == "morning" else "pm"; many = r[f"buses_{short}_per_h"]
    a, b, c, d = (answers[p] == YES for p in PROBLEMS); names = [m for m, _, _ in chosen]; now = f"In {R['watch_minutes']:.0f} minutes"
    box, lane = NOT_COUNTED in no_help_out(r, R)[2], NOT_COUNTED in slow_no_bus_lane(r, R)[1]                       # the card says "Look at this first"
    if not ({YES, ESTIMATE} & set(answers.values()) or box or lane):
        return out
    end = {"stop position": "the stop pole", "front of the yellow outline": "the front of the yellow outline"}.get(r.front_from, "the end of the way out")
    if known(r.osm_gap_m) and r.osm_gap_m > R["pole_gap"] or r.osm_same_carriageway == NO:
        add(1, "Make sure this is the place: LTA's pole and OpenStreetMap's stop are " + (f"{r.osm_gap_m:.0f} m apart." if known(r.osm_gap_m) else "on different roads."))
    if box:
        add(1, f"Look for {' and '.join(paint_not_counted(r))} that the drawing shows beside the way out.")
    if lane:
        add(1, "Look for bus lane paint and signs that the drawing shows beside the stop.")
    if b:
        gap = r.junction_gap_m; add(1, f"Pace the distance from {end} to the stop line: " + (f"{before(gap, need)} in the drawing, LTA asks for {need:.0f} m." if gap >= 0 else f"in the drawing the line lies {metres(gap)} m before that end, LTA asks for {need:.0f} m."))
        if turns_right(r):
            add(2, f"{now}, watch the buses that turn right ({quarter(r[f'turn_right_{short}_per_h'])} should come): do they reach the right-turn lane before the stop line?", True)
            add(3, f"Count the lanes that turn right at the stop line: {r.right_lanes:.0f} of {r.approach_lanes:.0f} in OpenStreetMap." if turn_lanes_known(r) else "Count the lanes that turn right at the stop line; the map does not say.")
        if r.signals_by_eye == "junction" or r.junction_seen != "LTA+OSM":
            add(1, "See whether the signals ahead control a junction; the map and the drawings do not agree.")
    if a:
        add(1, "Look for a bus priority box, a yellow box or a bus lane beside the way out: the drawings of September 2026 show none.")
        add(2, f"{now}, time how long each bus waits before it can pull out; {quarter(many)} should come.", True)
    if c:
        places = fits(r.room_m, R); add(1, f"Pace the straight part of the kerb: {length(r.room_m)} m in the drawing, room for {some(places, 'bus')}. From {R[f'fits_{places + 1}_from']:.0f} m on, {places + 1} buses fit.")
        add(2, f"{now}, watch how many buses stand in the bay at once: does one wait behind it?", True)
    if d:
        add(1, f"Look for bus lane lines and signs: the drawings show none. Count the lanes: {r.lanes:.0f} in the drawing."); add(2, f"{now}, see whether the queue reaches the stop.", True)
    if (a or c) and known(r.set_back_m) and r.set_back_m < R["shallow_bay"]:
        add(2, f"From the footpath, see whether a standing bus is clear of the traffic lane: the bay is {number(r.set_back_m)} m deep in the drawing, and a bus is up to {number(R['shallow_bay'])} m wide.")
    if (a or b) and known(crossing_gap(r)) and crossing_gap(r) < R["crossing_near"]:
        add(2, f"Look at the pedestrian crossing {at(r, crossing_gap(r))}: do its signals hang on an arm over the road? LTA asks for that where a stop lies right before a crossing.")
    if (a or b) and known(r.exit_taper_m) and r.exit_taper_m > R["long_taper"]:
        add(3, f"See where the bay really ends: its way out was read as {r.exit_taper_m:.0f} m long.")
    if (a or b) and lanes_differ(r):
        add(3, f"Count the lanes beside the stop: {r.lanes:.0f} by LTA's paint, {r.osm_lanes:.0f} in OpenStreetMap.")
    if "Bus priority box" in names:
        add(4, f"Look for side roads and driveways along the first {R['box_room']:.0f} m of the way out, where a bus priority box would lie.")
    if "Stop in the lane instead of the bay" in names:
        add(4, "Look at the shelter and along the road: is it a high roof, and can drivers see a standing bus in time?")
    if "Longer stop" in names:
        add(4, "Pace the free kerb before and after the stop, and note trees, drains and boxes.")
    if "Move the stop" in names:
        add(5, "Look for a place for a stop and a shelter further back or past the junction.")
    if answers["too_short"] == ESTIMATE:
        add(5, f"{now}, count the buses that wait behind the stop because it is full: our estimate " + ("says most of them, so probably more fit." if filled_up(found["share"], R) else f"is {quarter(found['full'])}."), True)
    return out


def quarter(n):
    """How many of ``n`` buses an hour come in 15 minutes."""
    return "fewer than 1 bus" if n / 4 < 0.75 else f"about {some(round(n / 4), 'bus')}"


def most_telling(todo, most=5):
    """The checks to do, the most telling first; equal ones keep their order."""
    return sorted(todo, key=lambda v: v[0])[:most]


def numbered(todo):
    """"1. ... 2. ..." """
    return " ".join(f"{i}. {v[1]}" for i, v in enumerate(todo, 1))


HOURS = {"morning": "between 07:30 and 08:30", "evening": "between 17:00 and 19:00"}        # the hours that the bus, passenger and speed tables have in common


def visit(todo, peak, R):
    """"About 25 minutes, on a weekday between 07:30 and 08:30. One watch of 15 minutes answers all counts." The minutes are our own guess: one watch for all counts, a few minutes for each other check."""
    if not todo:
        return ""
    watch = any(v[2] for v in todo); minutes = R["watch_minutes"] * watch + R["check_minutes"] * sum(not v[2] for v in todo)
    return f"About {5 * math.ceil(minutes / 5):.0f} minutes, " + (f"on a weekday {HOURS[peak]}. One watch of {R['watch_minutes']:.0f} minutes answers all counts." if watch else "at any time of day.")


# ------------------------------------------------------------------------------------------- the screen
def judge(r, R, advice):
    """One row of the screen from one row of the joined tables."""
    n = busier(r)[0] if known(r.buses_am_per_h) else math.nan; out = left_out(r, R)
    row = {**{c: r[c] for c in COLUMNS if c in r.index}, "stop_kind": r.stop_form, "fits_buses": fits(r.room_m, R), "buses_per_h": n, "left_out": out}
    if out:
        return {**row, **dict.fromkeys(PROBLEMS, OUTSIDE), "no_help_out_ignoring_yellow_box": OUTSIDE}
    a, plain, a_why = no_help_out(r, R); b, need, b_why = near_signals(r, R); c = too_short(r, R); d, d_why = slow_no_bus_lane(r, R)
    answers = {"no_help_out": a, "near_signals": b, "too_short": c["answer"], "slow_no_bus_lane": d}; short = need - r.junction_gap_m if b == YES else math.nan
    row.update(answers, no_help_out_ignoring_yellow_box=plain, no_help_out_why=a_why, near_signals_why=b_why, too_short_why=c["why"], slow_no_bus_lane_why=d_why,
               lanes_osm=r.osm_lanes, gap_to_signals_m=r.junction_gap_m, design_distance_m=need, short_by_m=short, right_turning_buses_per_h=right_buses(r), crossing_after_m=crossing_gap(r),
               lane_changes=lane_changes(r, R)[0] if turns_right(r) else math.nan, junction_lanes=r.approach_lanes, junction_right_lanes=r.right_lanes, too_short_signs=c["signs"],
               asks_for_buses=c["asks"], above_table_per_h=c["above"], finds_full_share=c["share"], finds_full_per_h=c["full"], 
               paint_in_drawing="; ".join([f"{v} beside the way out" for v in (str(r.exit_paint).split("; ") if known(r.exit_paint) else []) if v in paint_not_counted(r)] + ["bus lane paint beside the stop"] * lane_not_counted(r)))
    if known(r.speed_am_kmh) and known(r.speed_night_kmh):
        row["bus_min_lost_per_km_h"] = n * (60 / r.speed_am_kmh - 60 / r.speed_night_kmh)
    doubt = []
    for p in [p for p in PROBLEMS if answers[p] in (YES, ESTIMATE)]:
        hard, soft = doubts(r, p, R, short, c); row[f"{p}_sure"] = sureness(hard, soft); doubt += [s for s in hard + soft if s not in doubt]
    chosen, left = measures(r, answers, R, short); todo = most_telling(checks_on_site(r, answers, chosen, R, need, c))
    return {**row, "also_seen": " ".join(v for v in also_seen(r, R) if v not in doubt), "visit": visit(todo, watch_in(r, answers, c), R), "measures": "; ".join(m for m, _, _ in chosen), "measures_why": " ".join(f"{m}: {why}" for m, why, _ in chosen),
            "measures_against": " ".join(f"{m}: {advice[m][0]}.{' ' * bool(but)}{but}" for m, _, but in chosen), "not_suggested": " ".join(left), "why_not_sure": " ".join(doubt), "check_on_site": numbered(todo)}


RANK_BY = {"no_help_out": ["buses_per_h"], "near_signals": ["right_turning_buses_per_h", "buses_per_h"], "too_short": ["above_table_per_h", "buses_per_h"],
           "slow_no_bus_lane": ["bus_min_lost_per_km_h"]}


def ranks(t):
    """Rank 1 is the first stop to look at. Equal stops keep the order of their codes."""
    for p, by in RANK_BY.items():
        order = t[t[p] == YES].sort_values([*by, "stop"], ascending=[False] * len(by) + [True], na_position="last").index
        t[f"{p}_rank"] = pd.Series(np.arange(1, len(order) + 1), index=order).reindex(t.index)
    return t


def screen(joined, R, advice):
    t = pd.DataFrame([judge(r, R, advice) for _, r in joined.sort_values("stop").iterrows()]).reset_index(drop=True)
    return ranks(t).reindex(columns=list(COLUMNS))


def tidy(t):
    t = t.copy()
    for c, (_, unit) in COLUMNS.items():
        if unit in ROUND:
            t[c] = t[c].astype(float).round(ROUND[unit]) + 0.0
        elif unit in ("rank", "buses", "lanes", "count"):
            t[c] = t[c].astype(float).astype("Int64")
        else:
            t[c] = t[c].astype(object).where(t[c].notna(), "")
    return t


# ------------------------------------------------------------------------------------------- counts and checks
def auc(treated, others):
    """Chance that a treated stop has the larger value than one that is not treated; ties count half."""
    x, y = np.asarray(treated, float), np.sort(np.asarray(others, float))
    return float((np.searchsorted(y, x, "left") + np.searchsorted(y, x, "right")).mean() / 2 / len(y))


def auc_with_interval(treated, others, draws=DRAWS, seed=SEED):
    x, y = (np.asarray(v, float)[np.isfinite(np.asarray(v, float))] for v in (treated, others)); rng = np.random.default_rng(seed)
    many = [auc(rng.choice(x, len(x)), rng.choice(y, len(y))) for _ in range(draws)]
    return {"treated": len(x), "others": len(y), "median_treated": round(float(np.median(x)), 1), "median_others": round(float(np.median(y)), 1),
            "auc": round(auc(x, y), 3), "ci95": [round(float(v), 3) for v in np.percentile(many, [2.5, 97.5])]}


def share_with_interval(k, n, z=1.96):
    """Share with Wilson's 95% interval."""
    if n == 0:
        return {"of": 0, "yes": 0, "share": None, "ci95": None}
    p = k / n; m = 1 + z * z / n; c = p + z * z / 2 / n; h = z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n)
    return {"of": int(n), "yes": int(k), "share": round(p, 3), "ci95": [round((c - h) / m, 3), round((c + h) / m, 3)]}


def why_missed(s):
    """Why a stop on the B-signal list has no flag for the signals. -> kind of reason, reason with the numbers."""
    if s.near_signals == OUTSIDE:
        return "left out", f"left out: {s.left_out}"
    if s.near_signals == UNKNOWN:
        return "cannot tell", s.near_signals_why
    if not known(s.gap_to_signals_m):
        return "no junction with signals found", "no junction with signals found within 600 m"
    turning = "buses turn right" if s.right_turning_buses_per_h > 0 else "no bus turns right in the peaks"
    return f"far enough by LTA's distance, {turning}", f"{number(s.gap_to_signals_m)} m to the signals, LTA asks for {s.design_distance_m:.0f} m; {turning}"


def checks(t, joined, b_signals, hubs, R):
    """V1 to V4 of docs/STOP_SCREEN.md. ``t``: the screen; ``joined``: its input rows; the two lists are second-hand. V5 and V6: stop_screen_check.py."""
    j = joined.set_index("stop"); s = t.set_index("stop"); inside = s[s.left_out == ""]; k = j.loc[inside.index]
    v1 = {"taskforce_stops": int(R["taskforce_stops"]), "yellow_box_counts_as_help": int((s.no_help_out == YES).sum()), "yellow_box_ignored": int((s.no_help_out_ignoring_yellow_box == YES).sum()),
          "cannot_tell": int((s.no_help_out == UNKNOWN).sum()), "bays_judged": int((inside.stop_kind == "bay").sum()), "boxes_lta_counted": int(R["taskforce_boxes"]), "boxes_in_the_layer": int(R["layer_boxes"])}
    bays = k[k.stop_form == "bay"]; treated = (bays.give_way_box == YES) | (bays.give_way_line == YES); busiest = bays[["buses_am_per_h", "buses_pm_per_h"]].max(axis=1)
    v2 = {name: auc_with_interval(v[treated], v[~treated]) for name, v in (("buses_per_h", busiest), ("lanes", bays.lanes), ("distance_to_signals_m", bays.signal_gap_m), ("speed_am_kmh", bays.speed_am_kmh),
                                                                                       ("speed_limit_kmh", bays.speed_limit_kmh))}
    fast, slow = bays.speed_limit_kmh > R["box_speed"], bays.speed_limit_kmh <= R["box_speed"]
    v2["boxes_by_speed_limit"] = {"up_to_60": {"bays": int(slow.sum()), "with_a_box": int((slow & treated).sum())}, "above_60": {"bays": int(fast.sum()), "with_a_box": int((fast & treated).sum())}, "not_known": int(bays.speed_limit_kmh.isna().sum())}
    listed = [c for c in b_signals if c in s.index]; rows = s.loc[listed]; ahead = inside[inside.gap_to_signals_m.notna()]; among = rows[rows.index.isin(ahead.index)]
    v3 = {"listed": len(b_signals), "in_the_screen": len(listed), "flagged_of_listed": share_with_interval((rows.near_signals == YES).sum(), len(rows)),
          "flagged_of_listed_with_signals_ahead": share_with_interval((among.near_signals == YES).sum(), len(among)),
          "flagged_of_all_with_signals_ahead": share_with_interval((ahead.near_signals == YES).sum(), len(ahead)),
          "of_the_flagged_with_right_turning_buses": int(((rows.near_signals == YES) & (rows.right_turning_buses_per_h > 0)).sum()),
          "listed_where_the_screen_names_a_b_signal": int(rows.measures.fillna("").str.contains("Bus goes first").sum()), "missed_by_reason": {}, "missed": {}}
    for c, r in rows[rows.near_signals != YES].iterrows():
        kind, why = why_missed(r); v3["missed"][c] = f"{r.stop_name}: {why}"; v3["missed_by_reason"][kind] = v3["missed_by_reason"].get(kind, 0) + 1
    h = s.reindex(hubs); size = h.fits_buses.astype(float); long = size >= R["hub_spaces"]; again = [second_reading(j.loc[c], R) if c in j.index else math.nan for c in hubs]
    v4 = {"listed": len(hubs), "room_for_3_or_more": int(long.sum()), "room_for_3_or_more_counting_deep_tapers": int((np.fmax(size, again) >= R["hub_spaces"]).sum()), "room_not_known": int(size.isna().sum()), "left_out": int((h.left_out.fillna("") != "").sum()),
          "fewer": {c: f"{r.stop_name}: {r.stop_kind}, " + (f"{number(r.room_m)} m, room for {r.fits_buses:.0f}" if known(r.room_m) else "length not known") + (f" ({r.left_out})" if r.left_out else "") for c, r in h[~long].iterrows()}}
    return {"V1 against the taskforce": v1, "V2 bays with a bus priority box against bays without": v2, "V3 stops with a B-signal (second-hand list)": v3, "V4 long stops (second-hand list)": v4}


TIMES = ("door_s", "clearance_s", "board_s", "alight_s")


def estimate_at(joined, R, end):
    """How many judged stops the estimate calls full too often when all the times per bus stand at one ``end`` of data/reference/stop_capacity_assumptions.csv:
    value, low or high. -> stops with "our estimate only", and all stops with the sign, those that LTA's size table flags included."""
    from types import SimpleNamespace

    import stop_demand as sd
    a, other = sd.read_assumptions(), sd.read_assumptions(column=end); a = SimpleNamespace(**{**vars(a), **{n: getattr(other, n) for n in TIMES}}); lookup = pd.read_csv(sd.LOOKUP)
    t = joined[[left_out(r, R) == "" for r in joined.itertuples()]].set_index("stop", drop=False); full = pd.concat([sd.berth_columns(t, a, lookup, p) for p in ("am", "pm")], axis=1)
    found = [too_short(r, R) for _, r in t.assign(**{c: full[c] for c in full.columns if c.startswith("full_")}).iterrows()]
    return {"our_estimate_only": sum(f["answer"] == ESTIMATE for f in found), "with_the_sign": sum(f["signs"] in ("estimate", "strong") for f in found)}


def bus_lane_usual(joined, R):
    """The number of buses an hour that nine in ten judged stops with a bus lane have at least."""
    n = [busier(r)[0] for r in joined.itertuples() if left_out(r, R) == "" and has_bus_lane(r)]
    return float(np.percentile(n, 10)) if n else math.nan


def table_for_inlane_too(joined, t, R):
    """Stops in the lane that would be flagged as well if LTA's size table for bays were used for them."""
    s = t.set_index("stop"); n = 0
    for _, r in joined[joined.stop_form == "in-lane"].iterrows():
        places = fits(r.room_m, R)
        n += s.left_out[r.stop] == "" and s.too_short[r.stop] != YES and known(places) and asked(busier(r)[0], R) > places
    return int(n)


# Why an answer is "cannot tell", by a phrase of its reason.
UNSURE = {"no_help_out": {"a yellow box may belong to a side road": "it may belong to a side road", "a yellow box starts just past the way out": "yellow box starts", "the drawing shows a box or a bus lane that the tables do not count": NOT_COUNTED, "OpenStreetMap maps a bus lane": "maps a bus lane",
                          "it is not clear whether the stop is a bay": "not show clearly whether"},
          "near_signals": {"two counts of the lane changes, or two kinds of stop, give two answers": "the data give two answers", "every lane at the junction turns right": "may not need to change lanes",
                           "the way out was read as ending inside the junction": "That cannot be right", "two readings of the stop line give two answers": "which would be enough", "signals that may belong to a junction": "Traffic signals stand",
                           "the way of some buses is not known": "could not be worked out which way"},
          "too_short": {"buses may also stand on the tapers": "also stand on the tapers", "the room is not known": "The room for buses is not known", "how often the stop is full is not known": "cannot be said how often"},
          "slow_no_bus_lane": {"no traffic speeds": "There are no traffic speeds", "two sources give two numbers of lanes": "a bus lane needs at least", "OpenStreetMap maps a bus lane": "OpenStreetMap maps one",
                               "the drawing shows a bus lane that the tables do not count": NOT_COUNTED, "the number of lanes is not known": "The number of lanes is not known"}}


def second_look(joined, R):
    """Turned round: at how many judged stops where the tables count a box beside the way out, or a bus lane beside the stop, does the drawing show it by the
    rules of stop_paint.py as well?"""
    j = joined[[left_out(r, R) == "" for r in joined.itertuples()]]; bay, paint = j.stop_form == "bay", j.exit_paint.fillna("").astype(str); lane = j.bus_lane.isin(["normal", "full-day"])
    has = lambda counted, seen: {"in_the_tables": int(counted.sum()), "seen_again": int((counted & seen).sum())}
    return {"bus priority box": has(bay & (j.give_way_box == YES), paint.str.contains("bus priority box")), "yellow box beside the way out": has(bay & (j.exit_box == YES), paint.str.contains("yellow box")), "bus lane at the stop": has(lane, j.lane_paint == YES)}


def summary(t, joined, R, b_signals, hubs, inputs):
    inside = t[t.left_out == ""]; flags = (inside[list(PROBLEMS)] == YES).sum(axis=1); count = lambda v: {str(k): int(n) for k, n in v.value_counts().items()}
    chosen = pd.Series([m for v in inside.measures.fillna("") for m in v.split("; ") if m]); said = " ".join(inside.also_seen.fillna(""))
    lane_gap = [bool(bus_lane_gap(r, R)) for _, r in joined[joined.stop.isin(inside.stop)].iterrows()]
    facts = {"one lane too narrow to pass a standing bus": said.count("so cars cannot pass"), "of these with a centre line to cross": said.count("a standing bus without crossing the centre line"),
             "pedestrian crossing with signals near the way out": said.count("A pedestrian crossing with signals is"), "shallow bay": said.count("The bay is only"), "bus lane ends just after the stop": said.count("so the bus may have to merge"),
             "stop just after a junction with signals": said.count("reach back into the junction"), "gap in a bus lane": int(sum(lane_gap))}
    per, usual = {}, bus_lane_usual(joined, R)
    for p, title in PROBLEMS.items():
        flagged = inside[inside[p] == YES]; first = flagged.sort_values(f"{p}_rank").head(10)
        per[p] = {"problem": title, "yes": len(flagged), "no": int((inside[p] == NO).sum()), "cannot tell": int((inside[p] == UNKNOWN).sum()),
                  "cannot_tell_because": {k: int(inside.loc[inside[p] == UNKNOWN, f"{p}_why"].str.contains(w, regex=False).sum()) for k, w in UNSURE[p].items()},
                  "more_than_40_buses": int((flagged.buses_per_h > R["start_with"]).sum()), "sure": {k: int((flagged[f"{p}_sure"] == k).sum()) for k in (CLEAR, WEAK, CHECK)}, "first_ten": [f"{r.stop} {r.stop_name} ({r.road_name})" for r in first.itertuples()]}
    near, short, only = inside[inside.near_signals == YES], inside[inside.too_short == YES], inside[inside.too_short == ESTIMATE]; looks = joined[joined.stop.isin(inside.stop)].signals_by_eye
    per["near_signals"].update(with_right_turning_buses=int((near.right_turning_buses_per_h > 0).sum()), of_these_bays=int(((near.right_turning_buses_per_h > 0) & (near.stop_kind == "bay")).sum()))
    per["near_signals"].update(turn_lanes_known=int(((near.right_turning_buses_per_h > 0) & (near.junction_right_lanes > 0)).sum()), signals_looked_at_by_eye=count(looks[looks != ""]))
    per["too_short"].update(signs=count(short.too_short_signs), our_estimate_only={"stops": len(only), "bays": int((only.stop_kind == "bay").sum()), "sure": {k: int((only.too_short_sure == k).sum()) for k in (CLEAR, WEAK, CHECK)},
                            "most_buses_would_find_it_full": int((only.finds_full_share >= R["fills_up"]).sum()), "at_the_low_end": estimate_at(joined, R, "low"), "at_the_high_end": estimate_at(joined, R, "high")}, more_if_the_table_is_used_for_stops_in_the_lane=table_for_inlane_too(joined, t, R))
    return {"made_by": "python src/stop_screen.py", "rules_fixed_on": "2026-12-25", "inputs": inputs, "stops": len(t), "judged": len(inside), "left_out": count(t.left_out[t.left_out != ""]),
            "stops_with_a_flag": int((flags > 0).sum()), "stops_by_number_of_flags": {str(k): int((flags == k).sum()) for k in range(5)}, "problems": per, "measures": count(chosen),
            "bus_lane_stops_have_at_least": None if usual != usual else round(usual, 1), "facts_shown_without_a_flag": facts, "second_look_at_the_drawings": second_look(joined, R), "checks": checks(t, joined, b_signals, hubs, R), "site_visits": stops_visited()}


def stops_visited(path=REF / "stop_visits.csv"):
    """Different stops in the list of site visits, which src/stop_visits.py reads."""
    return int(read(path).stop.nunique())


def sha(path):
    """SHA-256 of a text file with LF line ends."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--tables", help="folder with stops_geo.csv, stops_traffic.csv and stops_extra.csv")
    p.add_argument("--out", default=OUT, help="folder of the committed tables and of the results"); a = p.parse_args(argv); out = Path(a.out)
    if a.tables:
        copy_tables(a.tables, out)
    R = load_rules(); joined = join_tables(out, R); t = screen(joined, R, load_measures()); t = tidy(t)
    t.to_csv(out / "stop_screen.csv", index=False, lineterminator="\n")
    files = [*(out / n for n in (*TABLES, PAINT)), *(REF / f"{n}.csv" for n in ("stop_screen_rules", "stop_screen_measures", "stops_with_b_signal_second_hand", "bus_hub_stops_second_hand", "stop_junctions_by_eye", "stop_notes", "stop_capacity_assumptions", "stop_full_lookup"))]
    inputs = {f.name: {"sha256": sha(f), **({"data": DATES[f.name]} if f.name in DATES else {})} for f in files}
    lists = [read(REF / f"{n}_second_hand.csv").stop.tolist() for n in ("stops_with_b_signal", "bus_hub_stops")]
    s = summary(t, joined, R, *lists, inputs); s["result_sha256"] = sha(out / "stop_screen.csv")
    (out / "stop_screen_summary.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(t):,} stops -> {out / 'stop_screen.csv'}"); return s


if __name__ == "__main__":
    main()
