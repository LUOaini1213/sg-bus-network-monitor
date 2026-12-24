"""Stop by stop: which bus stops have a problem that public data can show, what would fit, and what to check on site.

    python src/stop_screen.py                       # outputs/stop_screen.csv and stop_screen_summary.json from the three
                                                    # committed tables: needs no raw files
    python src/stop_screen.py --tables <folder>     # first copy the three tables again from the folder that holds
                                                    # stops_geo.csv, stops_traffic.csv and stops_extra.csv

The three tables come from stop_layout.py, stop_demand.py and stop_facts.py. Every limit is read from
data/reference/stop_screen_rules.csv, with its source and page; what speaks against each measure is in
data/reference/stop_screen_measures.csv. docs/STOP_SCREEN.md explains the screen and gives the results.

Four problems, each answered yes, no, cannot tell or left out:
  no_help_out       a bus bay with nothing that helps the bus back into traffic: no give-way box, bus lane or yellow box
  near_signals      closer to the stop line of the next junction with signals than LTA's distance for new stops
  too_short         fewer buses fit than LTA's size table asks for (bays), or many buses are estimated to find the stop full
  slow_no_bus_lane  morning traffic beside the stop is much slower than at night, and there is no bus lane

The rules were fixed on 25 December 2026, before any flagged stop was counted. A flag asks for a look; it is not a finding.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, REF = ROOT / "outputs", ROOT / "data" / "reference"
YES, NO, UNKNOWN, OUTSIDE = "yes", "no", "cannot tell", "left out"
PROBLEMS = {"no_help_out": "no help to pull out", "near_signals": "too close to signals", "too_short": "too short for its buses",
            "slow_no_bus_lane": "slow traffic, no bus lane"}
GOOD, FAIR, LOOK = "good", "fair", "look first"
DRAWS, SEED = 2000, 20261226

# The committed copies: only the columns that someone would use. Meanings: docs/DATA_DICTIONARY.md.
LAYOUT = ("stop stop_name road_name lat lon heading two_way place status osm_gap_m osm_same_carriageway stop_form paint_check set_back_m "
          "deep_length_m lanes osm_lanes strip_m bus_lane bus_lane_starts_m bus_lane_ends_m osm_bus_lane give_way_box give_way_line stop_line_ahead_m "
          "crossing_m signal_behind_m signal_behind_at shelter development").split()
DEMAND = ("stop services buses_am_per_h buses_midday_per_h buses_pm_per_h terminal_share boardings_am_per_h alightings_am_per_h "
          "boardings_pm_per_h alightings_pm_per_h boardings_am_per_bus alightings_am_per_bus boardings_pm_per_bus alightings_pm_per_bus "
          "volume_flag road_matched_share speed_am_kmh speed_am_q1_kmh speed_am_q3_kmh speed_night_kmh full_am_1_berth full_am_2_berths "
          "full_am_3_berths full_pm_1_berth full_pm_2_berths full_pm_3_berths").split()
FACTS = ("stop front_m front_from back_m exit_taper_m signal_gap_m junction_gap_m junction_from junction_seen junction_ways exit_box "
         "exit_box_width_m box_past_exit_m room_m room_from spaces turn_left_am_per_h turn_left_pm_per_h turn_straight_am_per_h "
         "turn_straight_pm_per_h turn_right_am_per_h turn_right_pm_per_h turn_none_am_per_h turn_none_pm_per_h turn_unknown_am_per_h "
         "turn_unknown_pm_per_h right_services speed_limit_kmh joins_before").split()
TABLES = {"stop_layout.csv": ("stops_geo.csv", LAYOUT), "stop_demand.csv": ("stops_traffic.csv", DEMAND), "stop_facts.csv": ("stops_extra.csv", FACTS)}
DATES = {"stop_layout.csv": "LTA kerb lines, lane markings and bus stops of September 2026; OpenStreetMap extract of 20 September 2026",
         "stop_demand.csv": "LTA DataMall network of 26 September 2026; passengers of August 2026; traffic speeds of 22 weekday mornings, "
                            "16 October to 24 December 2026",
         "stop_facts.csv": "the same drawings, map and network as the two other tables"}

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
    "services": ("Services that call here", "count"),
    "buses_am_per_h": ("Scheduled buses, weekday 06:30-08:30", "buses per hour"),
    "buses_pm_per_h": ("Scheduled buses, weekday 17:00-19:00", "buses per hour"),
    "buses_per_h": ("The busier of the two", "buses per hour"),
    "left_out": ("Why the stop is not judged; empty where it is", "text"),
    "no_help_out": ("Bay with nothing that helps the bus back into traffic", "answer"),
    "no_help_out_ignoring_yellow_box": ("The same if an ordinary yellow box beside the way out does not count as help", "answer"),
    "no_help_out_why": ("Reason, for yes and cannot tell", "text"),
    "no_help_out_sure": ("How sure a yes is: good, fair or look first", "text"),
    "no_help_out_rank": ("Rank among the flagged stops, by buses per hour", "rank"),
    "near_signals": ("Closer to the next junction with signals than LTA's distance for new stops", "answer"),
    "near_signals_why": ("Reason, for yes and cannot tell", "text"),
    "near_signals_sure": ("How sure a yes is", "text"),
    "near_signals_rank": ("Rank, by buses per hour that turn right, then by buses per hour", "rank"),
    "gap_to_signals_m": ("From the front of the stop to the stop line of that junction; negative: the line lies beside the way out", "m"),
    "design_distance_m": ("LTA's shortest distance for a new stop of this kind", "m"),
    "short_by_m": ("How much is missing, for flagged stops", "m"),
    "right_turning_buses_per_h": ("Buses that turn right there, busier peak", "buses per hour"),
    "too_short": ("Too short for its buses", "answer"),
    "too_short_why": ("Reason, for yes and cannot tell", "text"),
    "too_short_sure": ("How sure a yes is", "text"),
    "too_short_rank": ("Rank, by the buses an hour that find the stop full", "rank"),
    "too_short_signs": ("strong: LTA's size table and the estimate both say so; size table; estimate", "text"),
    "asks_for_buses": ("Room that LTA's size table asks for, bays only", "buses"),
    "finds_full_share": ("Estimated share of buses that find the stop full, worse peak; from room for 4 buses on it is an upper limit", "0 to 1"),
    "finds_full_per_h": ("The same in buses per hour", "buses per hour"),
    "slow_no_bus_lane": ("Slow morning traffic beside the stop and no bus lane", "answer"),
    "slow_no_bus_lane_why": ("Reason, for yes and cannot tell", "text"),
    "slow_no_bus_lane_sure": ("How sure a yes is", "text"),
    "slow_no_bus_lane_rank": ("Rank, by the bus time lost per km", "rank"),
    "speed_am_kmh": ("Traffic beside the stop, weekday 07:30-09:30, typical morning", "km/h"),
    "speed_night_kmh": ("The same at night, 22:00-05:00", "km/h"),
    "bus_min_lost_per_km_h": ("Buses per hour times the extra minutes per km against the night speed", "minutes"),
    "also_seen": ("Facts worth knowing that raise no flag", "text"),
    "measures": ("Measures that fit by rule, separated by semicolons", "text"),
    "measures_why": ("Why each one fits", "text"),
    "why_not_sure": ("Facts that make a flag less sure", "text"),
    "check_on_site": ("What to look at on site", "text"),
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


def join_tables(folder=OUT):
    """One row per stop of the layout table, with its buses and its facts."""
    layout, demand, facts = (read(Path(folder) / name) for name in TABLES)
    for t in (layout, demand, facts):
        if not t.stop.is_unique:
            raise ValueError("a stop appears twice")
    if set(layout.stop) != set(facts.stop):
        raise ValueError("the layout and the facts table hold different stops")
    return layout.merge(facts, on="stop", validate="1:1").merge(demand, on="stop", how="left", validate="1:1")


# ------------------------------------------------------------------------------------------- small helpers
def known(x):
    return x is not None and x == x and x != ""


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


def lane_changes(lanes, R):
    return int(min(max(lanes - 1, 1), R["most_lane_changes"])) if known(lanes) else 1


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
def no_help_out(r, R):
    """-> answer, answer when a yellow box does not count as help, reason."""
    if r.stop_form == "in-lane" or r.give_way_box == YES or r.give_way_line == YES or has_bus_lane(r):
        return NO, NO, ""
    if r.stop_form != "bay":
        return UNKNOWN, UNKNOWN, "The drawings do not show clearly whether the stop is a bay."
    depth = f" set back {number(r.set_back_m)} m" if known(r.set_back_m) and r.set_back_m > 0 else ""
    plain = f"The stop is a bay{depth}, so a bus has to pull out into the traffic lane. LTA's road markings show no give-way box and no bus lane"
    if r.exit_box == YES:
        return NO, YES, ""
    if r.exit_box != NO:
        return UNKNOWN, YES, f"{plain}. A yellow box lies near the way out, but it may belong to a side road."
    return YES, YES, f"{plain}, and no yellow box beside the way out. {stops_here(r)}"


def design_distances(r, R):
    """LTA's shortest distance to the junction with signals: (if a bus turns right there, if none does). Where the kind of stop is
    not clear, the shorter of the two figures: it can only miss a flag."""
    n = lane_changes(r.lanes, R); kinds = {"bay": ["bay"], "in-lane": ["inlane"]}.get(r.stop_form, ["bay", "inlane"])
    right = min(R[f"before_{k}_right_{n}"] for k in kinds)
    if r.junction_ways == "straight right":
        return right, min(R[f"before_{k}_t_right_side"] for k in kinds)
    return right, R["before_other_junction"]


def near_signals(r, R):
    """-> answer, LTA's distance, reason."""
    if not known(r.junction_gap_m):
        return NO, math.nan, ""
    if_right, if_not = design_distances(r, R); need = if_right if turns_right(r) else if_not; gap = r.junction_gap_m
    if gap >= need:
        if lost_way(r) > 0 and gap < if_right:                   # so no bus is known to turn right, but one may
            return UNKNOWN, math.nan, (f"The next junction with signals is {number(gap)} m ahead. LTA asks for {if_right:.0f} m if a bus turns right there. "
                                       f"It could not be worked out which way {buses(lost_way(r))} {go(lost_way(r))} at the junction.")
        return NO, need, ""
    front = {"end of the exit taper": "The way out of the bay ends", "end of the line across the bay": "The way out of the bay ends",
             "front of the yellow outline": "The yellow outline of the stop ends"}.get(r.front_from, "The stop pole stands")
    where = (f"{front} {number(gap)} m before the stop line of the next junction with signals." if gap >= 0 else
             f"{front} {number(-gap)} m past the stop line of the next junction with signals.")
    kind = {"bay": "a new bay", "in-lane": "a new stop in the traffic lane"}.get(r.stop_form, "a new stop"); short = f"so this one is {number(need - gap)} m short."
    if turns_right(r):
        names = r.right_services.split(); who = f"Service{'s' * (len(names) > 1)} {', '.join(names[:6])}{' and others' * (len(names) > 6)}"
        flow = f", {buses(right_buses(r))}" if right_buses(r) > 0 else ", but not in the peak hours"; n = lane_changes(r.lanes, R)
        return YES, need, (f"{where} {who} turn{'s' * (len(names) == 1)} right there{flow}, after changing about {some(n, 'lane')}. "
                           f"For {kind} LTA asks for at least {need:.0f} m, {short}")
    return YES, need, f"{where} {'No bus is known to turn' if lost_way(r) > 0 else 'No scheduled bus turns'} right there. For {kind} LTA asks for at least {need:.0f} m, {short}"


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


def too_short(r, R):
    """-> dict with the answer, the reason and the numbers behind it."""
    places = fits(r.room_m, R); out = {"asks": asked(busier(r)[0], R) if r.stop_form == "bay" else math.nan, "share": math.nan, "full": math.nan, "signs": ""}
    if not known(places):
        table, estimate = signs(r, 1, R)
        if not table and estimate is False:                      # room for one bus is enough, and every stop has that
            return {**out, "answer": NO, "why": ""}
        what = "no yellow outline is drawn at this stop" if r.stop_form == "in-lane" else "the drawings do not show how long the straight part is"
        return {**out, "answer": UNKNOWN, "why": f"The room for buses is not known: {what}. {stops_here(r)}"}
    shares = {peak: v for peak, v in full_shares(r, places).items() if known(v[1])}; table, estimate = signs(r, places, R)
    if shares:
        out["share"] = max(s for _, s in shares.values()); peak, (n, share) = max(shares.items(), key=lambda v: v[1][0] * v[1][1]); out["full"] = n * share
    if not table and estimate is None:
        what = "Passenger numbers are missing" if places <= 3 else f"The estimate stops at room for 3 buses and this stop has room for {places}"
        return {**out, "answer": UNKNOWN, "why": f"{what}, so it cannot be said how often the stop is full. {stops_here(r)}"}
    if not table and not estimate:
        return {**out, "answer": NO, "why": ""}
    out["signs"] = "strong" if table and estimate else "size table" if table else "estimate"
    place = "The straight part of the bay" if r.stop_form == "bay" else "The yellow outline"
    why = f"{stops_here(r)} {place} is {number(r.room_m)} m long, room for {some(places, 'bus')}."
    if table:
        why += f" LTA's size table asks for room for {out['asks']}."
    if estimate:
        why += f" We estimate that {100 * share:.0f}% of the buses in the {peak} peak find the stop full, {buses(out['full'])}."
    return {**out, "answer": YES, "why": why}


def bus_lane_gap(r, R):
    """Sentence about a bus lane that ends just before the stop or starts just after it; empty where there is none."""
    if has_bus_lane(r) or not str(r.bus_lane).startswith("nearby"):
        return ""
    ends = known(r.bus_lane_ends_m) and -R["lane_reach"] <= r.bus_lane_ends_m <= 0; starts = known(r.bus_lane_starts_m) and 0 <= r.bus_lane_starts_m <= R["lane_reach"]
    before, after = f"ends {number(-r.bus_lane_ends_m)} m before the stop" if ends else "", f"starts {number(r.bus_lane_starts_m)} m after it" if starts else ""
    return f"A bus lane {before} and another {after}." if ends and starts else f"A bus lane {before}." if ends else f"A bus lane {after.replace('it', 'the stop')}." if starts else ""


def slow_no_bus_lane(r, R):
    """-> answer, reason."""
    if has_bus_lane(r) or known(r.lanes) and r.lanes < R["slow_lanes"]:
        return NO, ""
    if not (known(r.speed_am_kmh) and known(r.speed_night_kmh)):
        return UNKNOWN, "There are no traffic speeds for the road beside the stop."
    if r.speed_night_kmh - r.speed_am_kmh < R["slow_by"] or not r.speed_am_q3_kmh < r.speed_night_kmh:
        return NO, ""
    if not known(r.lanes):
        return UNKNOWN, "The number of lanes is not known."
    return YES, (f"The road has {some(r.lanes, 'lane')} in this direction and no bus lane at the stop. On a typical weekday morning traffic beside the stop "
                 f"moves at {number(r.speed_am_kmh)} km/h, against {number(r.speed_night_kmh)} km/h at night. {stops_here(r)} {bus_lane_gap(r, R)}").strip()


# ------------------------------------------------------------------------------------------- how sure
def doubts(r, problem, R, short_by=math.nan, signs_seen=""):
    """-> (facts the flag rests on that are weak, other weak facts), each as sentences. One of the first kind means "look first", one of
    the second kind "fair", none "good"."""
    hard, soft = [], []; form = problem != "slow_no_bus_lane"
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
    if problem in ("no_help_out", "near_signals") and known(r.exit_taper_m) and r.exit_taper_m > R["long_taper"]:
        hard.append(f"The way out was read as {r.exit_taper_m:.0f} m long, which is unusual, so its end is uncertain.")
    if problem in ("no_help_out", "slow_no_bus_lane") and r.osm_bus_lane == YES:
        soft.append("OpenStreetMap has a bus lane on this road, LTA's markings show none at the stop.")
    if problem == "no_help_out" and known(r.box_past_exit_m) and r.box_past_exit_m < R["box_just_past"]:
        soft.append(f"A yellow box starts {number(r.box_past_exit_m)} m past the way out and may help as well.")
    if problem == "near_signals":
        if r.stop_form not in ("bay", "in-lane"):
            hard.append("It is not clear whether the stop is a bay; the shorter of LTA's two distances was used.")
        if r.junction_seen != "LTA+OSM":
            hard.append(f"The traffic signals were seen in one source only ({'the road markings' if r.junction_seen == 'LTA' else 'OpenStreetMap'}).")
        if lost_way(r) > 0:
            (soft if turns_right(r) else hard).append(f"It could not be worked out which way {buses(lost_way(r))} {go(lost_way(r))} at the junction.")
        if r.front_from == "stop position":
            soft.append("The front of the stop is not drawn; the distance was measured from the pole.")
        if turns_right(r) and not (known(r.lanes) and known(r.osm_lanes) and r.lanes == r.osm_lanes):
            soft.append("The number of lanes is not known or differs between LTA's markings and OpenStreetMap.")
        if short_by < R["near_design_distance"]:
            soft.append("The shortfall is within the reading error of about 10 m.")
    if problem == "too_short":
        people = max([v for v in (r.boardings_am_per_bus, r.alightings_am_per_bus, r.boardings_pm_per_bus, r.alightings_pm_per_bus) if known(v)], default=0.0)
        odd = [f"Passenger numbers here {'jumped' if r.volume_flag == 'surge' else 'fell'} in August 2026 against earlier months."] if r.volume_flag in ("surge", "drop") else []
        odd += [f"The data give {people:.0f} passengers per bus, which is hard to believe."] if people > R["people_per_bus"] else []
        (soft if signs_seen in ("strong", "size table") else hard).extend(odd)
        places, more = fits(r.room_m, R), second_reading(r, R)
        if known(more) and more > places:
            table, estimate = signs(r, more, R)
            if not table and estimate is not True:
                hard.append(f"The kerb is deep enough for a bus over {number(r.deep_length_m)} m, so buses may also stand on the tapers; read that way {more} buses fit.")
        if known(places) and places < 5 and fits(r.room_m + R["near_next_size"], R) > places:
            soft.append("With a little more length it would count for one more bus.")
    if problem == "slow_no_bus_lane" and r.road_matched_share < R["speed_cover"]:
        soft.append(f"The traffic speeds cover {100 * r.road_matched_share:.0f}% of the road beside the stop.")
    return hard, soft


def sureness(hard, soft):
    return LOOK if hard else FAIR if soft else GOOD


# ------------------------------------------------------------------------------------------- facts, measures, site check
def also_seen(r, R):
    """Facts that raise no flag."""
    out = []
    if r.stop_form == "in-lane" and r.lanes == 1 and known(r.strip_m) and 0 < r.strip_m < R["pass_width"]:
        out.append(f"The road has one lane this way, {number(r.strip_m)} m wide, so cars cannot pass a standing bus"
                   f"{' without crossing the centre line' * (r.two_way == YES)}. LTA asks for {number(R['pass_width'])} m.")
    if r.stop_form == "bay" and known(r.set_back_m) and r.set_back_m < R["shallow_bay"]:
        out.append(f"The bay is only {number(r.set_back_m)} m deep at the stop, so a standing bus is partly in the lane.")
    if has_bus_lane(r) and known(r.bus_lane_ends_m) and 0 <= r.bus_lane_ends_m <= R["lane_reach"]:
        out.append(f"The bus lane at the stop ends {number(r.bus_lane_ends_m)} m after it, so the bus may have to merge.")
    if r.signal_behind_at == "junction" and known(r.signal_behind_m) and r.stop_form in ("bay", "in-lane"):
        gap = max(r.signal_behind_m + (r.back_m if known(r.back_m) else 0.0), 0.0); need = R["after_bay" if r.stop_form == "bay" else "after_inlane"]
        if gap < need:
            out.append(f"The stop starts {number(gap)} m after a junction with signals, where LTA asks for {need:.0f} m: a queue of buses could reach back into the junction.")
    return out


def room_for_box(r, R):
    """Metres from the start of the exit taper to the next painted stop line or crossing ahead; infinite where none is known."""
    start = r.front_m - (r.exit_taper_m if known(r.exit_taper_m) else R["exit_taper"])
    ahead = [v for v in (r.stop_line_ahead_m, r.crossing_m, r.front_m + r.signal_gap_m, r.front_m + r.junction_gap_m) if known(v) and v > 0]
    return min(ahead, default=math.inf) - start


def measures(r, answers, R, short_by=math.nan):
    """[(measure, why it fits)] for the flagged problems of one stop."""
    out = []; bay, gap = r.stop_form == "bay", r.junction_gap_m; n = lane_changes(r.lanes, R)
    if answers["no_help_out"] == YES:
        free = room_for_box(r, R)
        if free >= R["box_room"]:
            out.append(("Give-way box", (f"{free:.0f} m of road lie between the start of the way out and the next painted line across the road" if free <= 200 else
                                        "no stop line or crossing is near the way out") + f"; the box needs about {R['box_room']:.0f} m."))
        if known(gap) and 0 <= gap < R[f"yellow_box_within_{n}"]:
            width = "one lane" if not turns_right(r) else {1: "the whole carriageway", 2: "at least one lane", 3: "at least two lanes"}[n]
            out.append(("Yellow box at the bay exit", f"the next junction with signals is {number(gap)} m ahead, and LTA's design table asks for a box across {width} at a bay next to such a junction."))
    if bay and YES in (answers["no_help_out"], answers["near_signals"]) and known(r.speed_limit_kmh) and r.speed_limit_kmh <= R["inlane_speed"] and known(r.lanes) \
            and r.lanes >= R["inlane_lanes"] and r.joins_before != YES:
        why = f"the speed limit is {r.speed_limit_kmh:.0f} km/h, the road has {some(r.lanes, 'lane')} this way, and no other road joins just before the stop."
        if answers["near_signals"] == YES:
            need = design_distances(pd.Series({**r, "stop_form": "in-lane"}), R)[0 if turns_right(r) else 1]
            left = gap + (r.exit_taper_m if known(r.exit_taper_m) else R["exit_taper"])
            why += f" The bus would leave from about {number(left)} m before the stop line. For a stop in the lane LTA asks for {need:.0f} m, so that is {'enough' if left >= need else 'still too close'}."
        out.append(("Stop in the lane instead of the bay", why))
    if answers["near_signals"] == YES:
        if turns_right(r):
            out.append(("Bus goes first at the signals", f"{buses(right_buses(r)) if right_buses(r) > 0 else 'some buses outside the peak hours'} must cross to the right-turn lane before the junction."))
        out.append(("Move the stop", f"about {number(short_by)} m further back would meet LTA's distance; a place past the junction would avoid it."))
    if answers["too_short"] == YES:
        places = fits(r.room_m, R); table = signs(r, places, R)[0]
        want = max([asked(busier(r)[0], R)] * table + [next((k for k in (1, 2, 3) if signs(r, k, R)[1] is False), 4)] + [places + 1])
        length = f"about {R[f'length_for_{want}']:.0f} m of straight kerb" if want <= 3 else "two bays, 10 m apart"
        out.append(("Longer stop", f"room for {want} buses would do; that takes {length}. Today it is {number(r.room_m)} m."))
        if r.services >= 2:
            out.append(("Share the services between two stops", f"{r.services:.0f} services stop here."))
    if answers["slow_no_bus_lane"] == YES:
        save = 60 / r.speed_am_kmh - 60 / r.speed_night_kmh; note = bus_lane_gap(r, R)
        why = f"at night speed a bus would need {save:.1f} minutes less per km than in the morning."
        out.append(("Close the gap in the bus lane", f"{note[:1].lower()}{note[1:]} {capital(why)}") if note else ("Bus lane past the stop", why))
    return out


LOOK_FOR = {
    "no_help_out": "Is there a give-way box, yellow box or bus lane that the drawings of September 2026 do not show? In the {peak} peak, how long do buses wait to pull out?",
    "near_signals": "Measure from the end of the stop to the stop line. Does the queue at the signals reach back to the stop?",
    "too_short": "In the {peak} peak, how often does a bus wait behind the stop because it is full? How many buses fit?",
    "slow_no_bus_lane": "In the morning peak, does the queue reach the stop, and how long does it hold the buses?",
}


def check_on_site(r, answers, chosen, doubt, advice):
    """Sentences: what to look at for each flag, for each measure, and because of each weak fact."""
    flagged = [p for p in PROBLEMS if answers[p] == YES]; peak = busier(r)[1]
    out = [LOOK_FOR[p].format(peak=peak) for p in flagged] + [f"{advice[m][1]}." for m, _ in chosen]
    return out + (["First make sure of what the drawings leave open: " + " ".join(doubt)] if doubt else [])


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
               gap_to_signals_m=r.junction_gap_m, design_distance_m=need, short_by_m=short, right_turning_buses_per_h=right_buses(r), too_short_signs=c["signs"],
               asks_for_buses=c["asks"], finds_full_share=c["share"], finds_full_per_h=c["full"], also_seen=" ".join(also_seen(r, R)))
    if known(r.speed_am_kmh) and known(r.speed_night_kmh):
        row["bus_min_lost_per_km_h"] = n * (60 / r.speed_am_kmh - 60 / r.speed_night_kmh)
    doubt = []
    for p in [p for p in PROBLEMS if answers[p] == YES]:
        hard, soft = doubts(r, p, R, short, c["signs"]); row[f"{p}_sure"] = sureness(hard, soft); doubt += [s for s in hard + soft if s not in doubt]
    chosen = measures(r, answers, R, short)
    return {**row, "measures": "; ".join(m for m, _ in chosen), "measures_why": " ".join(f"{m}: {why}" for m, why in chosen), "why_not_sure": " ".join(doubt),
            "check_on_site": " ".join(check_on_site(r, answers, chosen, doubt, advice))}


RANK_BY = {"no_help_out": ["buses_per_h"], "near_signals": ["right_turning_buses_per_h", "buses_per_h"], "too_short": ["finds_full_per_h"],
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
    """V1 to V4 of docs/STOP_SCREEN.md. ``t``: the screen; ``joined``: its input rows; the two lists are second-hand."""
    j = joined.set_index("stop"); s = t.set_index("stop"); inside = s[s.left_out == ""]; k = j.loc[inside.index]
    v1 = {"taskforce_stops": int(R["taskforce_stops"]), "yellow_box_counts_as_help": int((s.no_help_out == YES).sum()), "yellow_box_ignored": int((s.no_help_out_ignoring_yellow_box == YES).sum()),
          "cannot_tell": int((s.no_help_out == UNKNOWN).sum()), "bays_judged": int((inside.stop_kind == "bay").sum()), "boxes_lta_counted": int(R["taskforce_boxes"]), "boxes_in_the_layer": int(R["layer_boxes"])}
    bays = k[k.stop_form == "bay"]; treated = (bays.give_way_box == YES) | (bays.give_way_line == YES); busiest = bays[["buses_am_per_h", "buses_pm_per_h"]].max(axis=1)
    v2 = {name: auc_with_interval(v[treated], v[~treated]) for name, v in (("buses_per_h", busiest), ("lanes", bays.lanes), ("distance_to_signals_m", bays.signal_gap_m), ("speed_am_kmh", bays.speed_am_kmh))}
    listed = [c for c in b_signals if c in s.index]; rows = s.loc[listed]; ahead = inside[inside.gap_to_signals_m.notna()]; among = rows[rows.index.isin(ahead.index)]
    v3 = {"listed": len(b_signals), "in_the_screen": len(listed), "flagged_of_listed": share_with_interval((rows.near_signals == YES).sum(), len(rows)),
          "flagged_of_listed_with_signals_ahead": share_with_interval((among.near_signals == YES).sum(), len(among)),
          "flagged_of_all_with_signals_ahead": share_with_interval((ahead.near_signals == YES).sum(), len(ahead)),
          "missed_by_reason": {}, "missed": {}}
    for c, r in rows[rows.near_signals != YES].iterrows():
        kind, why = why_missed(r); v3["missed"][c] = f"{r.stop_name}: {why}"; v3["missed_by_reason"][kind] = v3["missed_by_reason"].get(kind, 0) + 1
    h = s.reindex(hubs); size = h.fits_buses.astype(float); long = size >= R["hub_spaces"]; again = [second_reading(j.loc[c], R) if c in j.index else math.nan for c in hubs]
    v4 = {"listed": len(hubs), "room_for_3_or_more": int(long.sum()), "room_for_3_or_more_counting_deep_tapers": int((np.fmax(size, again) >= R["hub_spaces"]).sum()), "room_not_known": int(size.isna().sum()), "left_out": int((h.left_out.fillna("") != "").sum()),
          "fewer": {c: f"{r.stop_name}: {r.stop_kind}, " + (f"{number(r.room_m)} m, room for {r.fits_buses:.0f}" if known(r.room_m) else "length not known") + (f" ({r.left_out})" if r.left_out else "") for c, r in h[~long].iterrows()}}
    return {"V1 against the taskforce": v1, "V2 bays with a give-way box against bays without": v2, "V3 stops with a B-signal (second-hand list)": v3, "V4 long stops (second-hand list)": v4}


def table_for_inlane_too(joined, t, R):
    """Stops in the lane that would be flagged as well if LTA's size table for bays were used for them."""
    s = t.set_index("stop"); n = 0
    for _, r in joined[joined.stop_form == "in-lane"].iterrows():
        places = fits(r.room_m, R)
        n += s.left_out[r.stop] == "" and s.too_short[r.stop] != YES and known(places) and asked(busier(r)[0], R) > places
    return int(n)


def summary(t, joined, R, b_signals, hubs, inputs):
    inside = t[t.left_out == ""]; flags = (inside[list(PROBLEMS)] == YES).sum(axis=1); count = lambda v: {str(k): int(n) for k, n in v.value_counts().items()}
    chosen = pd.Series([m for v in inside.measures.fillna("") for m in v.split("; ") if m]); said = " ".join(inside.also_seen.fillna(""))
    lane_gap = [bool(bus_lane_gap(r, R)) for _, r in joined[joined.stop.isin(inside.stop)].iterrows()]
    facts = {"one lane too narrow to pass a standing bus": said.count("so cars cannot pass"), "shallow bay": said.count("The bay is only"), "bus lane ends just after the stop": said.count("so the bus may have to merge"),
             "stop just after a junction with signals": said.count("reach back into the junction"), "gap in a bus lane": int(sum(lane_gap))}
    per = {}
    for p, title in PROBLEMS.items():
        flagged = inside[inside[p] == YES]; first = flagged.sort_values(f"{p}_rank").head(10)
        per[p] = {"problem": title, "yes": len(flagged), "no": int((inside[p] == NO).sum()), "cannot tell": int((inside[p] == UNKNOWN).sum()),
                  "sure": {k: int((flagged[f"{p}_sure"] == k).sum()) for k in (GOOD, FAIR, LOOK)}, "first_ten": [f"{r.stop} {r.stop_name} ({r.road_name})" for r in first.itertuples()]}
    near, short = inside[inside.near_signals == YES], inside[inside.too_short == YES]
    per["near_signals"].update(with_right_turning_buses=int((near.right_turning_buses_per_h > 0).sum()), of_these_bays=int(((near.right_turning_buses_per_h > 0) & (near.stop_kind == "bay")).sum()))
    per["too_short"].update(signs=count(short.too_short_signs), more_if_the_table_is_used_for_stops_in_the_lane=table_for_inlane_too(joined, t, R))
    return {"made_by": "python src/stop_screen.py", "rules_fixed_on": "2026-12-25", "inputs": inputs, "stops": len(t), "judged": len(inside), "left_out": count(t.left_out[t.left_out != ""]),
            "stops_with_a_flag": int((flags > 0).sum()), "stops_by_number_of_flags": {str(k): int((flags == k).sum()) for k in range(5)}, "problems": per, "measures": count(chosen),
            "facts_shown_without_a_flag": facts, "checks": checks(t, joined, b_signals, hubs, R), "site_visits": 0}


def sha(path):
    """SHA-256 of a text file with LF line ends."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--tables", help="folder with stops_geo.csv, stops_traffic.csv and stops_extra.csv")
    p.add_argument("--out", default=OUT, help="folder of the committed tables and of the results"); a = p.parse_args(argv); out = Path(a.out)
    if a.tables:
        copy_tables(a.tables, out)
    R, joined = load_rules(), join_tables(out); t = screen(joined, R, load_measures()); t = tidy(t)
    t.to_csv(out / "stop_screen.csv", index=False, lineterminator="\n")
    files = [*(out / n for n in TABLES), *(REF / f"{n}.csv" for n in ("stop_screen_rules", "stop_screen_measures", "stops_with_b_signal_second_hand", "bus_hub_stops_second_hand"))]
    inputs = {f.name: {"sha256": sha(f), **({"data": DATES[f.name]} if f.name in DATES else {})} for f in files}
    lists = [read(REF / f"{n}_second_hand.csv").stop.tolist() for n in ("stops_with_b_signal", "bus_hub_stops")]
    s = summary(t, joined, R, *lists, inputs); s["result_sha256"] = sha(out / "stop_screen.csv")
    (out / "stop_screen_summary.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(t):,} stops -> {out / 'stop_screen.csv'}"); return s


if __name__ == "__main__":
    main()
