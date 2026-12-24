"""Traffic and demand at every bus stop: buses, passengers, road speed beside the stop, and how often it is full.

    git fetch origin data-collect && git worktree add ../dc origin/data-collect
    python src/stop_demand.py --data ../dc --out outputs/stops_traffic.csv      # one row per stop code

Needs the network database (data/processed/sgbus.duckdb, see build_db.py). Next to <name>.csv it writes
<name>_assumptions.csv (every assumption with its source), <name>_observed.csv (the stops with live data) and
<name>_meta.json (dates of the inputs, column meanings, the check against observed buses).

What each figure is:

1. Buses. Scheduled buses per hour in the weekday morning peak, midday and evening peak: 60 / midpoint of the
   published headway band, as in corridors.py, but only between the service's first and last weekday bus at the stop.
   Half a bus is added for each end of that time inside the period (n trips span n - 1 headways). The *_repo_rule_*
   columns keep corridors.py's rule, in which every service runs through the whole period.
2. Passengers. Weekday tap-ins and tap-outs per hour, latest month in the database, divided by its weekdays
   (demand.day_counts). Per bus: the passengers of 07:00-08:59 over the buses scheduled in the same two hours.
3. Road speed beside the stop. General traffic, not buses. The speed-band segments that priority.match gave to the
   bus links into and out of the stop, cut to 100 m from the stop; each segment weighs its metres times the
   services that use it. Snapshots, mornings, medians and the coverage rule are those of priority_days.py: valid
   speeds on at least half of the road beside the stop, four such snapshots in a morning, and a speed on at least
   half of the mornings. Otherwise the speed is left empty.
4. How often a bus finds the stop full. A bus holds a berth while its doors open and close, passengers get on and off
   and it clears the berth. Two estimates, each for 1, 2 and 3 berths:
   - full_*: buses come at random (several services, not coordinated) and use the berths in line, so a bus cannot
     pass a stopped bus to reach an empty berth. With one berth the share is exactly the berth load (Gu et al. 2010,
     equation 1); with two and three it is simulated once and kept in data/reference/stop_full_lookup.csv.
   - handbook_full_*: the capacity formula of the US Transit Capacity and Quality of Service Manual, solved for the
     failure rate at the scheduled flow. The formula has no term for how buses arrive, so it is close to zero until
     the stop is nearly at capacity.
   All inputs are in data/reference/stop_capacity_assumptions.csv; the code reads its numbers from there.
5. Observed buses. At the stops polled by busarrival.py, the share of minutes in which two or more, and three or
   more, buses reach the stop, from the arrivals inferred by busarrival_analysis.track. This shows whether buses
   come together, not whether a berth was still taken: it checks the arrival side of the estimate only.

Rules fixed on 24 December 2026, before any stop speed or same-minute share had been computed:

- The 100 m window was chosen from segment lengths and matched coverage alone.
- Arrival time of a bus inside its interval between two answers: DataMall's own estimate, that is the ETA at the
  answer that shows it has arrived (monitored buses), or its last ETA before it left the list, held inside the
  interval. A minute counts only if it lies whole inside an unbroken run of answers, without the last two minutes.
- Main check: the morning peak of the schedule (06:30-08:30), estimated berth load against the observed shares of
  minutes with 2+ and 3+ buses, Kendall's tau-b over the stops, 95% interval from 2,000 resamples of stops and
  mornings together. The estimate "agrees" when the interval is above zero and tau is at least 0.5, agrees "partly"
  when only the interval is above zero, and otherwise "fails". The same is reported for scheduled buses per hour
  alone, to see whether dwell time adds anything.

Changed after the first run (commit 11ca108), because the observed buses exposed it: that run used corridors.py's rule
for the schedule, and only 84% of its buses were seen in the morning peak. Services without any weekday bus and
services with two or three trips had been counted as running through the whole peak. Buses now count only while the
service runs. The check exactly as fixed beforehand is still made in every run, under the names ending in _repo_rule;
quote it beside the new one.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy import stats

import busarrival_analysis as arrivals_rule
import priority
import priority_days
import speed_cache
from corridors import buses_per_hour
from demand import HOLIDAYS_2026, day_counts

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "sgbus.duckdb"
CACHE = ROOT / "data" / "processed" / "speed_cache" / "stops"
ASSUMPTIONS = ROOT / "data" / "reference" / "stop_capacity_assumptions.csv"
LOOKUP = ROOT / "data" / "reference" / "stop_full_lookup.csv"
FLAGS = ROOT / "outputs" / "surveillance_2026-08_vs_baseline_median.csv"
KEY = priority_days.KEY
# The schedule's periods in minutes after midnight (DataMall API User Guide 6.11): 06:30-08:30, to 16:59, 17:00-19:00.
BANDS = {"AM_Peak_Freq": (390, 510), "AM_Offpeak_Freq": (510, 1020), "PM_Peak_Freq": (1020, 1140)}
AM_HOURS, PM_HOURS, AFTER_PEAK_HOURS = (7, 8), (17, 18), (9,)
BERTHS = (1, 2, 3)
FULL_COLUMNS = {1: "one_berth", 2: "two_berths", 3: "three_berths"}
LTA_BAY_STEPS = ((40, 1), (60, 2), (80, 3), (100, 4))   # below 40 buses in the peak hour: one bus; 100 and above: 5
MORNING_END_HOUR = 10       # the live sample is polled to 10:00
END_CUT_S = 120             # a run's last sweep: a bus without GPS may have come and still be listed
SAME_MINUTE_S = 60
SCHOOL_YEAR_END = dt.date(2026, 11, 20)     # MOE press release of 30 July 2025, school terms and holidays for 2026
BOOTSTRAP, SEED = 2000, 20261224

COLUMNS = {
    "stop_code": ("LTA bus stop code, 5 characters", "text"),
    "services": ("Services that call at the stop on any day, at any time", "count"),
    "buses_am_per_h": ("Scheduled buses, weekday morning peak (06:30-08:30), each service only while it runs", "buses per hour"),
    "buses_midday_per_h": ("Scheduled buses, weekday 08:31-16:59, each service only while it runs", "buses per hour"),
    "buses_pm_per_h": ("Scheduled buses, weekday evening peak (17:00-19:00), each service only while it runs", "buses per hour"),
    "buses_am_repo_rule_per_h": ("Morning peak by the rule of corridors.py: every service runs through the whole period",
                                 "buses per hour"),
    "buses_midday_repo_rule_per_h": ("The same, 08:31-16:59", "buses per hour"),
    "buses_pm_repo_rule_per_h": ("The same, evening peak", "buses per hour"),
    "terminal_share": ("Share of the morning-peak buses that start or end their trip here", "0 to 1"),
    "services_passing_twice": ("Service directions that call here twice on one trip (loops); both calls are counted above",
                               "count"),
    "boardings_am_per_h": ("Weekday tap-ins per hour, 07:00-08:59", "passengers per hour"),
    "alightings_am_per_h": ("Weekday tap-outs per hour, 07:00-08:59", "passengers per hour"),
    "boardings_pm_per_h": ("Weekday tap-ins per hour, 17:00-18:59", "passengers per hour"),
    "alightings_pm_per_h": ("Weekday tap-outs per hour, 17:00-18:59", "passengers per hour"),
    "boardings_am_per_bus": ("Passengers boarding per scheduled bus, 07:00-08:59", "passengers per bus"),
    "alightings_am_per_bus": ("Passengers alighting per scheduled bus, 07:00-08:59", "passengers per bus"),
    "boardings_pm_per_bus": ("Passengers boarding per scheduled bus, 17:00-18:59", "passengers per bus"),
    "alightings_pm_per_bus": ("Passengers alighting per scheduled bus, 17:00-18:59", "passengers per bus"),
    "volume_flag": ("August 2026 against the median of February, June and July in the repo's monthly check: surge, drop, "
                    "none, or not tested (under 300 boardings a day)", "text"),
    "road_matched_share": ("Share of the road within 100 m of the stop that has speed-band segments", "0 to 1"),
    "speed_am_kmh": ("General-traffic speed beside the stop, 07:30-09:30: median of the daily medians", "km/h"),
    "speed_am_q1_kmh": ("A quarter of the mornings were slower than this", "km/h"),
    "speed_am_q3_kmh": ("A quarter of the mornings were faster than this", "km/h"),
    "speed_am_mornings": ("Weekday mornings with a valid speed beside the stop", "count"),
    "speed_night_kmh": ("General-traffic speed beside the stop at night, 22:00-05:00: median of all snapshots", "km/h"),
    "berth_time_am_s": ("Estimated time one bus holds a berth, morning: doors, passengers, clearing the berth", "seconds"),
    "berth_time_pm_s": ("The same, evening", "seconds"),
    "berth_load_am": ("Berths in use on average, morning peak: buses per second times berth time", "berths"),
    "berth_load_pm": ("The same, evening peak", "berths"),
    "full_am_1_berth": ("Estimated share of buses that find the stop full, morning peak, room for 1 bus", "0 to 1"),
    "full_am_2_berths": ("The same, room for 2 buses", "0 to 1"),
    "full_am_3_berths": ("The same, room for 3 buses", "0 to 1"),
    "full_pm_1_berth": ("Estimated share of buses that find the stop full, evening peak, room for 1 bus", "0 to 1"),
    "full_pm_2_berths": ("The same, room for 2 buses", "0 to 1"),
    "full_pm_3_berths": ("The same, room for 3 buses", "0 to 1"),
    "handbook_full_am_1_berth": ("Failure rate by the US handbook formula, morning peak, room for 1 bus", "0 to 1"),
    "handbook_full_am_2_berths": ("The same, room for 2 buses", "0 to 1"),
    "handbook_full_am_3_berths": ("The same, room for 3 buses", "0 to 1"),
    "handbook_full_pm_1_berth": ("Failure rate by the US handbook formula, evening peak, room for 1 bus", "0 to 1"),
    "handbook_full_pm_2_berths": ("The same, room for 2 buses", "0 to 1"),
    "handbook_full_pm_3_berths": ("The same, room for 3 buses", "0 to 1"),
    "lta_bay_size_buses": ("Buses the bay should hold by LTA's 2015 design table, for the busier peak", "buses"),
    "observed_minutes": ("Minutes watched on all mornings, 06:30-10:00, live stops only", "minutes"),
    "observed_2plus": ("Share of those minutes in which 2 or more buses reach the stop", "0 to 1"),
    "observed_3plus": ("Share of those minutes in which 3 or more buses reach the stop", "0 to 1"),
    "observed_minutes_am": ("Minutes watched in the morning peak (06:30-08:30), live stops only", "minutes"),
    "observed_buses_am_per_h": ("Buses inferred to reach the stop per hour in those minutes", "buses per hour"),
    "observed_2plus_am": ("Share of those minutes in which 2 or more buses reach the stop", "0 to 1"),
    "observed_3plus_am": ("Share of those minutes in which 3 or more buses reach the stop", "0 to 1"),
}
OBSERVED_KEY = {
    "period": "am_peak: 06:30-08:30, against the morning estimate; am_offpeak: 08:31-10:00, against the schedule and the "
              "passengers of those hours",
    "observed_2plus, observed_3plus": "share of the watched minutes in which 2 or more, 3 or more buses reach the stop",
    "spread_2plus, spread_3plus": "the same if every bus came at any time of its two-minute interval alike",
    "random_2plus, random_3plus": "the same if buses came at random at the stop's own rate in each half-hour",
    "behind_1plus, behind_2plus": "share of the buses that came within 60 seconds after at least 1, at least 2 others",
    "berth_time_s to handbook_full_3_berths": "as the columns of the same name in the main table, for this period",
    "handbook_z_2_berths": "operating margin of the handbook formula in standard deviations, 2 berths; it orders the stops where "
                           "the failure rate rounds to zero",
    "*_repo_rule": "by the schedule rule of corridors.py, as in the first run",
}
DECIMALS = {"buses per hour": 2, "passengers per hour": 1, "passengers per bus": 2, "km/h": 1, "seconds": 1,
            "berths": 4, "0 to 1": 4}


# ---------------------------------------------------------------- scheduled buses and passengers

def minutes_of_day(hhmm):
    """Minutes after midnight of DataMall's "HHMM"; missing for "-", which means no such bus on weekdays."""
    t = pd.to_numeric(hhmm, errors="coerce")
    return t // 100 * 60 + t % 100


def calls_at_stops(routes, services, always=False):
    """One row for every call a trip makes, with the buses per hour of each period and the service's first and last
    weekday bus there. always=True is the rule of corridors.py: every service runs all day. A trip that starts and ends
    at the same terminal is one call there; a loop that passes a stop twice on the way is two."""
    trip = ["ServiceNo", "Direction"]
    rate = services[trip].assign(**{p: services[p].map(buses_per_hour) for p in BANDS})
    c = routes.sort_values([*trip, "StopSequence"]).reset_index(drop=True)
    c["begins"], c["ends"] = ~c.duplicated(trip), ~c.duplicated(trip, keep="last")
    c = c[~(c.ends & (c.BusStopCode == c.groupby(trip).BusStopCode.transform("first")) & ~c.begins)]
    c = c.merge(rate, on=trip, how="left").fillna({p: 0.0 for p in BANDS})
    if always:
        return c.assign(first=-np.inf, last=np.inf)
    first, last = minutes_of_day(c.WD_FirstBus), minutes_of_day(c.WD_LastBus)
    return c.assign(first=first, last=last.where(last >= first, last + 1440))      # a last bus after midnight


def buses_between(c, start, end):
    """Buses of every call between two times (minutes after midnight): in each period of the schedule, the headways that
    fit into the time the service runs, plus half a bus for each end of that time inside the window."""
    total = np.zeros(len(c))
    for band, (opens, closes) in BANDS.items():
        lo, hi = max(start, opens), min(end, closes)
        if hi > lo:
            running = np.clip(np.minimum(c["last"], hi) - np.maximum(c["first"], lo), 0, None)
            ends = ((c["first"] >= lo) & (c["first"] < hi)).astype(int) + ((c["last"] > lo) & (c["last"] <= hi)).astype(int)
            total += np.where(c[band] > 0, c[band] * running / 60 + ends / 2, 0.0)
    return np.nan_to_num(total)                     # no weekday bus: 0


def scheduled_buses(calls):
    """Services and scheduled buses per hour at every stop. As in corridors.build, a service without a published headway
    is still a service, with 0 buses. The *_hours and after columns are the divisors of the passenger counts."""
    c = calls.assign(buses_am_per_h=buses_between(calls, 390, 510) / 2, buses_midday_per_h=buses_between(calls, 510, 1020) / 8.5,
                     buses_pm_per_h=buses_between(calls, 1020, 1140) / 2, am_hours=buses_between(calls, 420, 540) / 2,
                     buses_after_per_h=buses_between(calls, 510, 600) / 1.5, after_hours=buses_between(calls, 540, 600),
                     terminal=calls.begins | calls.ends)
    c["terminal_buses"] = c.buses_am_per_h * c.terminal
    g = c.groupby("BusStopCode")
    out = g[["buses_am_per_h", "buses_midday_per_h", "buses_pm_per_h", "am_hours", "buses_after_per_h", "after_hours"]].sum()
    out.insert(0, "services", g.ServiceNo.nunique())
    out["terminal_share"] = (g.terminal_buses.sum() / out.buses_am_per_h.where(out.buses_am_per_h > 0)).fillna(g.terminal.mean())
    twice = c[~c.terminal].groupby(["BusStopCode", "ServiceNo", "Direction"]).size() >= 2
    out["services_passing_twice"] = twice.groupby(level=0).sum().reindex(out.index).fillna(0).astype(int)
    return out.rename_axis("stop")


def passengers(volume, month, hours):
    """Weekday boardings and alightings per hour, averaged over the clock hours given. volume: the month's weekday rows
    (stop, hour, tap_in, tap_out). A stop with taps only at other hours has 0; a stop with no row at all is absent."""
    rows = volume[volume.hour.isin(hours)].groupby("stop")[["tap_in", "tap_out"]].sum()
    per_hour = rows / day_counts(month)["WEEKDAY"] / len(hours)
    return per_hour.reindex(sorted(volume.stop.unique()), fill_value=0.0).rename(
        columns={"tap_in": "boardings", "tap_out": "alightings"})


def per_bus(people, buses):
    """People per scheduled bus; empty where no bus is scheduled."""
    return people / buses.where(buses > 0)


def lta_bay_size(buses):
    """Buses the bay should hold by LTA's design table (1-39, 40-59, 60-79, 80-99, 100 and above in the peak hour)."""
    size = np.full(len(buses), 5)
    for limit, held in reversed(LTA_BAY_STEPS):
        size = np.where(buses < limit, held, size)
    return pd.Series(size, index=buses.index).where(buses > 0)


# ---------------------------------------------------------------- road speed beside the stop

def clipped_length(x, y, radius, x0, y0, x1, y1):
    """Metres of each straight segment (x0, y0)-(x1, y1) that lie within radius of the point (x, y)."""
    dx, dy, fx, fy = x1 - x0, y1 - y0, x0 - x, y0 - y
    a = dx * dx + dy * dy
    b = 2 * (fx * dx + fy * dy)
    disc = b * b - 4 * a * (fx * fx + fy * fy - radius * radius)
    root = np.sqrt(np.maximum(disc, 0))
    with np.errstate(invalid="ignore", divide="ignore"):
        lo, hi = np.clip((-b - root) / (2 * a), 0, 1), np.clip((-b + root) / (2 * a), 0, 1)
    return np.where((a > 0) & (disc > 0), (hi - lo) * np.sqrt(a), 0.0)


def road_beside(match, links, segments, stops, radius):
    """The road beside every stop, as a table priority_days.link_matrix reads: one row per stop and segment.

    match: priority.match's (from_stop, to_stop, LinkID). links: from_stop, to_stop, link_km, services. segments:
    LinkID with x0, y0, x1, y1 and stops: stop with x, y, both in SVY21 metres. seg_m is the segment's metres inside
    the radius times the services on the link; link_km is what full coverage of the links into and out of the stop
    would give, in the same unit, so their ratio is the share of the road covered.
    """
    def at_both_ends(d):
        return pd.concat([d.assign(stop=d.from_stop), d.assign(stop=d.to_stop)], ignore_index=True)

    links = links[links.link_km > 0]
    want = at_both_ends(links)
    want["m"] = np.minimum(radius, want.link_km * 1000) * want.services
    road = want.groupby("stop").m.sum()
    d = at_both_ends(match[[*KEY, "LinkID"]].merge(links[[*KEY, "services"]], on=KEY))
    d = d.merge(segments, on="LinkID").merge(stops, on="stop")
    d["m"] = clipped_length(d.x, d.y, radius, d.x0, d.y0, d.x1, d.y1) * d.services
    d = d.groupby(["stop", "LinkID"], as_index=False).m.sum()
    d = d[d.m > 0].reset_index(drop=True)
    return pd.DataFrame({"from_stop": d.stop, "to_stop": "beside", "LinkID": d.LinkID, "seg_m": d.m,
                         "link_km": d.stop.map(road) / 1000})


def stop_speeds(road, times, kmh, links, holidays=HOLIDAYS_2026):
    """Morning and night speed beside each stop, and the list of mornings used. The rules are priority_days.screen's:
    coverage in each snapshot, MIN_SNAPSHOTS in a morning and at night, a speed on half of the mornings."""
    w, index, km = priority_days.link_matrix(road, links)
    speeds = priority_days.snapshot_link_speeds(kmh, w, km)
    days = priority_days.mornings(times, holidays)
    daily = priority_days.daily_peak(times, speeds, days)
    stack = np.vstack([daily[d] for d in days]) if days else np.empty((0, len(index)))
    seen = np.isfinite(stack).sum(axis=0)
    enough = (seen >= math.ceil(len(days) / 2)) & (seen > 0)
    out = pd.DataFrame(np.nan, index=index.get_level_values(0), columns=["speed_am_kmh", "speed_am_q1_kmh", "speed_am_q3_kmh"])
    out.index.name = "stop"
    if enough.any():
        out.loc[enough] = np.nanpercentile(stack[:, enough], [50, 25, 75], axis=0).T
    out["speed_am_mornings"] = seen
    night = priority_days.in_window(times, priority.NIGHT)
    out["speed_night_kmh"] = priority_days.period_median(speeds[night])
    return out, days, pd.DataFrame(stack, index=days, columns=out.index)


# ---------------------------------------------------------------- how often a bus finds the stop full

def read_assumptions(path=ASSUMPTIONS, column="value"):
    """The numbers of the assumptions table by name; rows whose value is a rule in words are left out."""
    t = pd.read_csv(path, dtype=str).set_index("name")[column]
    number = pd.to_numeric(t, errors="coerce").dropna()
    return SimpleNamespace(**number.to_dict())


def berth_time(boardings, alightings, a):
    """(dwell, berth time) of the average bus in seconds. Boarding at the front door and alighting at the rear door run
    side by side, so the slower one counts."""
    dwell = a.door_s + np.maximum(boardings * a.board_s, alightings * a.alight_s)
    return dwell, dwell + a.clearance_s


def blocked_shares(loads, berths, arrive, hold):
    """Share of buses that find the stop full, for each berth load, by following every bus through a stop in line.

    arrive: arrival times of a stream of one bus per unit of time; hold: time each bus holds its berth, mean 1. A bus
    takes the place behind the last bus still at the stop (the front place if the stop is empty), waits if that bus
    holds the last berth, and cannot leave before the bus ahead of it.
    """
    loads = np.asarray(loads, dtype=float)
    entered, left = np.zeros(len(loads)), np.full(len(loads), -np.inf)
    place, blocked = np.ones(len(loads), dtype=int), np.zeros(len(loads))
    for u, s in zip(arrive, hold):
        x = u / loads
        t = np.maximum(x, entered)
        behind = left > t                       # the bus ahead is still at the stop
        full = behind & (place == berths)
        t = np.where(full, left, t)
        place = np.where(behind & ~full, place + 1, 1)
        blocked += t > x
        entered, left = t, np.maximum(t + s, left)
    return blocked / len(arrive)


def full_lookup(cv, buses=1_000_000, seed=SEED, step=0.05, top=2.5):
    """Berth load -> share of random arrivals that find a stop of 1, 2 or 3 berths in line full."""
    rng = np.random.default_rng(seed)
    arrive, hold = np.cumsum(rng.exponential(1.0, buses)), rng.gamma(1 / cv ** 2, cv ** 2, buses)
    loads = np.round(np.arange(0, top + step / 2, step), 4)
    out = pd.DataFrame({"berth_load": loads, FULL_COLUMNS[1]: np.minimum(loads, 1.0)})
    for berths in BERTHS[1:]:
        # Most a queue in line can push through: `berths` buses per slowest bus of the group (Gu et al. 2010, eq. 4).
        most = berths / hold[:buses // berths * berths].reshape(-1, berths).max(axis=1).mean()
        share = np.r_[0.0, blocked_shares(loads[1:], berths, arrive, hold)]
        out[FULL_COLUMNS[berths]] = np.maximum.accumulate(np.where(loads >= most, 1.0, share))
    return out.round(5)


def full_share(load, berths, lookup):
    """Estimated share of buses that find the stop full; loads beyond the table are full."""
    return np.interp(load, lookup.berth_load, lookup[FULL_COLUMNS[berths]], right=1.0)


def handbook_margin(buses, dwell, berths, a):
    """Z of the handbook's operating margin at this flow: (berth headway - clearance - dwell in green) / (cv x dwell),
    from capacity = effective berths x 3600 g / (clearance + g x dwell + Z x cv x dwell)."""
    effective = {1: 1.0, 2: a.effective_berths_2, 3: a.effective_berths_3}[berths]
    headway = effective * 3600 * a.green_share / buses.where(buses > 0)
    return (headway - a.clearance_s - a.green_share * dwell) / (a.cv_dwell * dwell)


def handbook_failure(buses, dwell, berths, a):
    """The failure rate for which the handbook capacity equals the scheduled flow."""
    return pd.Series(stats.norm.sf(handbook_margin(buses, dwell, berths, a)), index=buses.index)


def berth_columns(t, a, lookup, period):
    """Berth time, load and both estimates for one period ("am" or "pm"), empty at terminals."""
    use = t.terminal_share < a.terminal_share_limit
    dwell, held = berth_time(t[f"boardings_{period}_per_bus"], t[f"alightings_{period}_per_bus"], a)
    dwell, held = dwell.where(use), held.where(use)
    buses = t[f"buses_{period}_per_h"]
    out = {f"berth_time_{period}_s": held, f"berth_load_{period}": buses * held / 3600}
    for b in BERTHS:
        name = f"{b}_berth" + ("s" if b > 1 else "")
        out[f"full_{period}_{name}"] = full_share(out[f"berth_load_{period}"], b, lookup)
        out[f"handbook_full_{period}_{name}"] = handbook_failure(buses, dwell, b, a)
    return pd.DataFrame(out, index=t.index)


# ---------------------------------------------------------------- buses seen at the stops with live data

def arrival_times(answers):
    """Arrivals of one stop-service as (time, earliest, latest), from busarrival_analysis.track; see the module notes
    for the time inside the interval."""
    tracks, _ = arrivals_rule.track(answers)
    listed, crossed, out = dict(answers), {}, []
    for k in tracks:
        if k["how"] == "zero":
            crossed.setdefault(k["hi"], []).append(k)
        elif k["how"] == "gone":
            out.append((min(max(k["preds"][-1][1], k["lo"]), k["hi"]), k["lo"], k["hi"]))
    for t, ks in crossed.items():
        # Buses that had arrived before and are still listed come first, so the new arrivals are the last ones due.
        due = [e["eta"] for e in listed[t] if e["monitored"] == 1 and e["eta"] <= t]
        out += [(max(eta, k["lo"]), k["lo"], t) for k, eta in zip(ks, due[-len(ks):])]
    return sorted(out)


def naive(t):
    """Singapore clock time without a zone, as in the snapshot file names."""
    return t.astimezone(arrivals_rule.SGT).replace(tzinfo=None)


def watched_minutes(times, max_gap_s=arrivals_rule.MAX_GAP_S, cut_s=END_CUT_S):
    """The whole clock minutes inside each unbroken run of answers, less the last cut_s seconds of the run."""
    out, start = [], None
    for a, b in zip(times, [*times[1:], None]):
        start = a if start is None else start
        if b is None or (b - a).total_seconds() > max_gap_s:
            m = start.replace(second=0, microsecond=0)
            m += dt.timedelta(minutes=int(m < start))
            while m + dt.timedelta(minutes=1) <= a - dt.timedelta(seconds=cut_s):
                out.append(m)
                m += dt.timedelta(minutes=1)
            start = None
    return out


def spread_over_minutes(intervals, minutes):
    """Chance of 2+ and of 3+ arrivals in each minute if every bus came at any time of its interval alike."""
    none, one, two = np.ones(len(minutes)), np.zeros(len(minutes)), np.zeros(len(minutes))
    place = {m: i for i, m in enumerate(minutes)}
    for lo, hi in intervals:
        m = lo.replace(second=0, microsecond=0)
        while m < hi:
            i, nxt = place.get(m), m + dt.timedelta(minutes=1)
            if i is not None:
                p = (min(hi, nxt) - max(lo, m)) / (hi - lo)
                two[i] = two[i] * (1 - p) + one[i] * p
                one[i] = one[i] * (1 - p) + none[i] * p
                none[i] *= 1 - p
            m = nxt
    return 1 - none - one, np.maximum(1 - none - one - two, 0.0)


def minutes_at_stops(lines):
    """One row per stop and watched minute: buses that reached the stop, the two spread-out chances, and how many of
    these buses came within 60 s after at least one, and at least two, others."""
    times = {}
    for x in lines:
        if x.get("status") == "ok" and x.get("t") and not arrivals_rule.blank(x):
            times.setdefault(x["stop"], []).append(naive(arrivals_rule._ts(x["t"])))
    came = {}
    for (stop, _), answers in arrivals_rule.answers_by_group(lines).items():
        came.setdefault(stop, []).extend(tuple(naive(t) for t in a) for a in arrival_times(answers))
    frames = []
    for stop, ts in times.items():
        minutes = watched_minutes(sorted(ts))
        arrived = sorted(came.get(stop, []))
        at = np.array([a[0] for a in arrived], dtype="datetime64[us]")
        behind = np.arange(len(at)) - np.searchsorted(at, at - np.timedelta64(SAME_MINUTE_S, "s"), side="right")
        two, three = spread_over_minutes([a[1:] for a in arrived], minutes)
        place, count = {m: i for i, m in enumerate(minutes)}, np.zeros((len(minutes), 3), dtype=int)
        for a, n in zip(arrived, behind):
            i = place.get(a[0].replace(second=0, microsecond=0))
            if i is not None:
                count[i] += (1, n >= 1, n >= 2)
        frames.append(pd.DataFrame({"stop": stop, "minute": pd.to_datetime(minutes), "buses": count[:, 0],
                                    "behind_one": count[:, 1], "behind_two": count[:, 2], "two_spread": two,
                                    "three_spread": three}))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _watch_day(job):
    root, day = job
    return minutes_at_stops(arrivals_rule.read_sweeps(root, days=[day]))


def watch(root, last=None, workers=1):
    """minutes_at_stops over every day folder, morning minutes only, with the schedule period of each minute."""
    days = [p.name for p in sorted(Path(root).iterdir()) if p.is_dir() and (last is None or p.name <= last)]
    jobs = [(str(root), d) for d in days]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            frames = list(pool.map(_watch_day, jobs))
    else:
        frames = [_watch_day(j) for j in jobs]
    frames = [f for f in frames if len(f)]
    if not frames:
        raise SystemExit(f"no Bus Arrival answers under {root}; check out the data-collect branch there")
    m = pd.concat(frames, ignore_index=True)
    m = m[m.minute.dt.hour < MORNING_END_HOUR].reset_index(drop=True)
    return m.assign(day=m.minute.dt.date.astype(str), period=[arrivals_rule.period_of(t) for t in m.minute])


COUNTS = {"minutes": ("buses", "size"), "buses": ("buses", "sum"), "two": ("two", "sum"), "three": ("three", "sum"),
          "two_spread": ("two_spread", "sum"), "three_spread": ("three_spread", "sum"),
          "behind_one": ("behind_one", "sum"), "behind_two": ("behind_two", "sum")}


def count_minutes(m, by):
    """Minutes watched, buses, and minutes with 2+ and 3+ buses, per group."""
    return m.assign(two=m.buses >= 2, three=m.buses >= 3).groupby(by).agg(**COUNTS)


def random_expectation(m):
    """Minutes with 2+ and 3+ buses, per stop, if buses came at random at the stop's own rate in each half-hour."""
    half = m.minute.dt.hour * 2 + (m.minute.dt.minute >= 30)
    g = m.groupby([m.stop, half.rename("half")]).buses.agg(["size", "mean"])
    none, one = np.exp(-g["mean"]), g["mean"] * np.exp(-g["mean"])
    return pd.DataFrame({"two_random": g["size"] * (1 - none - one),
                         "three_random": g["size"] * (1 - none - one - g["mean"] ** 2 / 2 * none)}).groupby(level=0).sum()


# ---------------------------------------------------------------- does the estimate rank the stops as observed?

def tau_b(x, y):
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3 or len(np.unique(x[ok])) < 2 or len(np.unique(y[ok])) < 2:
        return float("nan")
    return float(stats.kendalltau(x[ok], y[ok]).statistic)


def verdict(tau, low):
    """The rule fixed beforehand: agrees, partly or fails."""
    if not np.isfinite(tau) or not np.isfinite(low) or low <= 0:
        return "fails"
    return "agrees" if tau >= 0.5 else "partly"


def rank_check(estimates, per_day, hits, base, samples="minutes", draws=BOOTSTRAP, seed=SEED):
    """Kendall's tau-b between each estimate (columns, indexed by stop) and the observed share hits / samples.

    per_day: counts indexed by (stop, day). Each resample draws stops and mornings with replacement, the same draw for
    every estimate, so the difference from the base column has its own interval.
    """
    estimates = estimates.dropna()
    top = per_day[hits].unstack("day").reindex(estimates.index).fillna(0).to_numpy(float)
    bottom = per_day[samples].unstack("day").reindex(estimates.index).fillna(0).to_numpy(float)
    x = {c: estimates[c].to_numpy(float) for c in estimates}

    def share(days):
        n = bottom[:, days].sum(axis=1)
        return np.divide(top[:, days].sum(axis=1), n, out=np.full(len(n), np.nan), where=n > 0)

    def middle_95(values):
        values = values[np.isfinite(values)]
        return [float(v) for v in np.percentile(values, [2.5, 97.5])] if len(values) else [float("nan")] * 2

    rng = np.random.default_rng(seed)
    everyone, stops, days = share(slice(None)), len(top), top.shape[1]
    drawn = {c: np.empty(draws) for c in x}
    for i in range(draws):
        s = rng.integers(0, stops, stops)
        y = share(rng.integers(0, days, days))[s]
        for c in x:
            drawn[c][i] = tau_b(x[c][s], y)
    out = {}
    for c in x:
        lo, hi = middle_95(drawn[c])
        tau = tau_b(x[c], everyone)
        out[c] = {"stops": stops, "mornings": int((bottom.sum(axis=0) > 0).sum()), "kendall_tau": tau,
                  "tau_low": lo, "tau_high": hi,
                  "spearman_rho": float(stats.spearmanr(x[c], everyone, nan_policy="omit").statistic) if np.isfinite(tau) else tau,
                  "verdict": verdict(tau, lo)}
        if c != base:
            low, high = middle_95(drawn[c] - drawn[base])
            out[c].update({f"minus_{base}": tau - tau_b(x[base], everyone), "difference_low": low, "difference_high": high})
    return out


def halves_agree(per_day, hits, samples="minutes"):
    """Tau-b between the shares of alternate mornings: how well the observations rank the stops against themselves."""
    days = sorted(per_day.index.get_level_values("day").unique())
    part = [per_day[per_day.index.get_level_values("day").isin(days[i::2])].groupby("stop").sum() for i in (0, 1)]
    a, b = (p[hits] / p[samples] for p in part)
    a, b = a.align(b, join="inner")
    return tau_b(a.to_numpy(float), b.to_numpy(float))


# ---------------------------------------------------------------- putting it together

def read_network(db):
    """The tables of the network database this analysis reads."""
    import duckdb
    con = duckdb.connect(str(db), read_only=True)
    try:
        month = con.execute("select max(YEAR_MONTH) from stop_volume").fetchone()[0]
        return SimpleNamespace(
            month=month, months=[r[0] for r in con.execute("select distinct YEAR_MONTH from stop_volume order by 1").fetchall()],
            routes=con.execute("select ServiceNo, Direction, StopSequence, BusStopCode, WD_FirstBus, WD_LastBus from bus_routes").df(),
            services=con.execute(f"select ServiceNo, Direction, {', '.join(BANDS)} from bus_services").df(),
            stops=con.execute("select BusStopCode as stop, Longitude as lon, Latitude as lat from stops order by 1").df(),
            links=con.execute("select from_stop, to_stop, services, link_km from corridor_links").df(),
            match=con.execute("select from_stop, to_stop, LinkID from speedband_match").df(),
            volume=con.execute("""select PT_CODE as stop, cast(TIME_PER_HOUR as int) as "hour", TOTAL_TAP_IN_VOLUME as tap_in,
                                         TOTAL_TAP_OUT_VOLUME as tap_out from stop_volume
                                  where YEAR_MONTH = ? and DAY_TYPE = 'WEEKDAY' and TIME_PER_HOUR is not null""",
                               [month]).df())
    finally:
        con.close()


def to_svy21(lon, lat):
    import pyproj
    return pyproj.Transformer.from_crs(4326, 3414, always_xy=True).transform(np.asarray(lon), np.asarray(lat))


def read_segments(path):
    s = pd.read_csv(path)
    (x0, y0), (x1, y1) = to_svy21(s.StartLon, s.StartLat), to_svy21(s.EndLon, s.EndLat)
    return pd.DataFrame({"LinkID": s.LinkID, "x0": x0, "y0": y0, "x1": x1, "y1": y1})


def demand_table(net, always=False):
    """Buses and passengers, one row per stop of the network. always: every service runs all day (corridors.py)."""
    t = scheduled_buses(calls_at_stops(net.routes, net.services, always)).reindex(net.stops.stop.to_numpy()).rename_axis("stop")
    t[["services", "services_passing_twice"]] = t[["services", "services_passing_twice"]].fillna(0).astype(int)
    for period, hours, buses in (("am", AM_HOURS, t.am_hours), ("pm", PM_HOURS, t.buses_pm_per_h),
                                 ("after", AFTER_PEAK_HOURS, t.after_hours)):
        p = passengers(net.volume, net.month, hours).reindex(t.index)
        for what in ("boardings", "alightings"):
            t[f"{what}_{period}_per_h"] = p[what]
            t[f"{what}_{period}_per_bus"] = per_bus(p[what], buses)
    t["lta_bay_size_buses"] = lta_bay_size(t[["buses_am_per_h", "buses_pm_per_h"]].max(axis=1))
    return t


def schedule_note(t):
    """How far the plain rule of corridors.py is above the buses that run, over all stops."""
    note = {}
    for period in ("am", "pm"):
        rule, runs = t[f"buses_{period}_repo_rule_per_h"], t[f"buses_{period}_per_h"]
        less = 1 - (runs / rule.where(rule > 0))
        note[period] = {"sum_over_stops_repo_rule": float(rule.sum()), "sum_over_stops": float(runs.sum()),
                        **{f"stops_lower_by_more_than_{x}_percent": int((less > x / 100).sum()) for x in (10, 25, 50)}}
    return note


def speed_table(net, data, a, last=None, cache=CACHE):
    """Speeds beside the stops from the snapshots of a data-collect checkout, and a note of what was used."""
    bands = Path(data) / "data" / "raw" / "speedbands"
    x, y = to_svy21(net.stops.lon, net.stops.lat)
    road = road_beside(net.match, net.links, read_segments(bands / "links" / "speedband_links.csv.gz"),
                       pd.DataFrame({"stop": net.stops.stop, "x": x, "y": y}), a.road_window_m)
    speed_cache.build(bands, cache, np.array(sorted(net.match.LinkID.unique()), dtype=np.int64))
    days = [d for d in (dt.datetime.strptime(f.stem, "%Y%m%d").date() for f in sorted(Path(cache).glob("????????.npz")))
            if last is None or d.isoformat() <= last]
    links = np.array(sorted(road.LinkID.unique()), dtype=np.int64)
    times, links, kmh = speed_cache.load(days=days, cache=cache, links=links)
    out, mornings, daily = stop_speeds(road, times, kmh, links)
    out["road_matched_share"] = (road.groupby("from_stop").seg_m.sum()
                                 / road.groupby("from_stop").link_km.first() / 1000).clip(upper=1)
    late = np.array([d > SCHOOL_YEAR_END for d in mornings], dtype=bool)
    change = pd.Series(dtype=float)
    if late.any() and (~late).any():
        v = daily.to_numpy()
        change = pd.Series(priority_days.nanmedian(v[late]) - priority_days.nanmedian(v[~late])).dropna()
    in_am = priority_days.in_window(times, priority.AM) & np.isin(pd.DatetimeIndex(times).date, mornings)
    in_night = priority_days.in_window(times, priority.NIGHT)
    hours = pd.Series(pd.DatetimeIndex(times[in_night]).hour).value_counts().sort_index()
    note = {"mornings": [d.isoformat() for d in mornings], "snapshots_in_mornings": int(in_am.sum()),
            "snapshots_per_morning": {d.isoformat(): int((in_am & (pd.DatetimeIndex(times).date == d)).sum()) for d in mornings},
            "night_snapshots": int(in_night.sum()), "night_snapshots_by_hour": {f"{h:02d}": int(n) for h, n in hours.items()},
            "first_snapshot": str(times.min()) if len(times) else None, "last_snapshot": str(times.max()) if len(times) else None,
            "snapshots_in_archive": int(len(times)), "needed_mornings_per_stop": math.ceil(len(mornings) / 2),
            "mornings_in_school_holidays": int(late.sum()), "school_year_ended": SCHOOL_YEAR_END.isoformat(),
            "mean_change_in_school_holidays_kmh": float(change.mean()) if len(change) else None}
    return out, note


def observed_table(minutes, t, a, lookup, plain):
    """Per live stop and period: what was watched, the shares, what random arrivals would give, and the estimates.
    plain: demand_table by the rule of corridors.py, for the columns ending in _repo_rule."""
    frames = []
    names = {"am_peak": "am", "am_offpeak": "after"}
    for period, m in minutes[minutes.period.isin(names)].groupby("period"):
        c = count_minutes(m, "stop").join(random_expectation(m))
        o = pd.DataFrame({"period": period, "mornings": m.groupby("stop").day.nunique(), "minutes": c.minutes, "buses": c.buses,
                          "observed_buses_per_h": 60 * c.buses / c.minutes})
        for k, col in (("2plus", "two"), ("3plus", "three")):
            o[f"observed_{k}"] = c[col] / c.minutes
            o[f"spread_{k}"] = c[f"{col}_spread"] / c.minutes
            o[f"random_{k}"] = c[f"{col}_random"] / c.minutes
        o["behind_1plus"], o["behind_2plus"] = c.behind_one / c.buses, c.behind_two / c.buses
        s = names[period]
        e = berth_columns(t.reindex(o.index), a, lookup, s)
        e.columns = [x.replace(f"_{s}", "") for x in e.columns]
        o["scheduled_buses_per_h"] = t[f"buses_{s}_per_h"]
        o["scheduled_buses_per_h_repo_rule"] = plain[f"buses_{s}_per_h"]
        o["berth_load_repo_rule"] = berth_columns(plain.reindex(o.index), a, lookup, s)[f"berth_load_{s}"]
        dwell = e.berth_time_s - a.clearance_s
        o["handbook_z_2_berths"] = handbook_margin(o.scheduled_buses_per_h, dwell, 2, a)
        frames.append(o.join(e))
    return pd.concat(frames).rename_axis("stop_code").reset_index() if frames else pd.DataFrame()


def check_against_buses(minutes, observed, corridors, draws=BOOTSTRAP):
    """The check fixed beforehand (morning peak), the same for the hours after it, and how far timing choices matter.
    berth_load_repo_rule and scheduled_buses_repo_rule are the check exactly as it was first run."""
    out = {}
    for period in ("am_peak", "am_offpeak"):
        o, m = observed[observed.period == period].set_index("stop_code"), minutes[minutes.period == period]
        if len(o) < 3:
            continue
        per_day = count_minutes(m, ["stop", "day"])
        est = pd.DataFrame({"berth_load": o.berth_load, "handbook": -o.handbook_z_2_berths, "scheduled_buses": o.scheduled_buses_per_h,
                            "berth_load_repo_rule": o.berth_load_repo_rule,
                            "scheduled_buses_repo_rule": o.scheduled_buses_per_h_repo_rule})
        block = {"minutes": int(o.minutes.sum()), "buses": int(o.buses.sum()), "mornings": int(m.day.nunique()),
                 **{f"observed_over_scheduled_buses{r}": float(60 * o.buses.sum() / (o[f"scheduled_buses_per_h{r}"] * o.minutes).sum())
                    for r in ("", "_repo_rule")}}
        for k, hits in (("2plus", "two"), ("3plus", "three")):
            seen, rand = (float((o[f"{w}_{k}"] * o.minutes).sum() / o.minutes.sum()) for w in ("observed", "random"))
            block[k] = {
                "share_of_minutes": seen, "lowest_stop": float(o[f"observed_{k}"].min()), "highest_stop": float(o[f"observed_{k}"].max()),
                "share_if_random": rand, "observed_over_random": seen / rand if rand > 0 else None,
                "rank": rank_check(est, per_day, hits, "scheduled_buses", draws=draws),
                "tau_between_alternate_mornings": halves_agree(per_day, hits),
                "tau_spread_over_interval": tau_b(o.berth_load.to_numpy(float), o[f"spread_{k}"].to_numpy(float)),
                "tau_buses_within_60_s": tau_b(o.berth_load.to_numpy(float),
                                               o["behind_1plus" if k == "2plus" else "behind_2plus"].to_numpy(float)),
                "tau_by_corridor": {c: {"stops": int(len(g)), "kendall_tau": tau_b(g.berth_load.to_numpy(float), g[f"observed_{k}"].to_numpy(float))}
                                    for c, g in o.groupby(o.index.map(corridors))}}
        out[period] = block
    return out


def sensitivity(t, a, lookup, path=ASSUMPTIONS, busy=30):
    """The morning estimate for 2 berths when one input moves to the low or high end of its range."""
    base, rows = None, []
    ends = {w: vars(read_assumptions(path, w)) for w in ("low", "high")}
    for what, names in (("base", ()), ("board_s and alight_s", ("board_s", "alight_s")), ("door_s", ("door_s",)),
                        ("clearance_s", ("clearance_s",))):
        for side in ("low", "high") if names else ("",):
            b = SimpleNamespace(**{**vars(a), **{n: ends[side][n] for n in names}})
            e = berth_columns(t, b, lookup, "am")
            v = e.full_am_2_berths[t.buses_am_per_h >= busy].dropna()
            base = e.berth_load_am if base is None else base
            both = pd.concat([base, e.berth_load_am], axis=1).dropna().to_numpy(float)
            rows.append({"input": what, "end": side or "value", "stops": int(len(v)), "median_full_am_2_berths": float(v.median()),
                         "stops_at_10_percent_or_more": int((v >= 0.1).sum()), "tau_with_base_ranking": tau_b(both[:, 0], both[:, 1])})
    return {"busy_stops": f"at least {busy} scheduled buses per hour in the morning peak", "rows": rows}


def no_nan(x):
    """The same nested structure with None for NaN, which JSON does not have."""
    if isinstance(x, dict):
        return {k: no_nan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [no_nan(v) for v in x]
    return None if isinstance(x, float) and not math.isfinite(x) else x


def finish(t):
    """The published table: the documented columns, rounded by unit."""
    t = t.reset_index().rename(columns={"stop": "stop_code"})[list(COLUMNS)]
    for c, (_, unit) in COLUMNS.items():
        if unit in DECIMALS:
            t[c] = t[c].astype(float).round(DECIMALS[unit])
    for c in ("speed_am_mornings", "lta_bay_size_buses", "observed_minutes", "observed_minutes_am"):
        t[c] = t[c].astype("Int64")
    return t


def run(data, out, db=DB, last=None, workers=3, cache=CACHE, flags=FLAGS, draws=BOOTSTRAP):
    a, lookup, net = read_assumptions(), pd.read_csv(LOOKUP), read_network(db)
    t, plain = demand_table(net), demand_table(net, always=True)
    for period in ("am", "midday", "pm"):
        t[f"buses_{period}_repo_rule_per_h"] = plain[f"buses_{period}_per_h"]
    flag = pd.read_csv(flags, dtype={"stop": str}).set_index("stop").flag.fillna("none")
    t["volume_flag"] = flag.reindex(t.index).fillna("not tested")
    speeds, speed_note = speed_table(net, data, a, last, cache)
    t = t.join(speeds)
    t["speed_am_mornings"] = t.speed_am_mornings.fillna(0)
    t["road_matched_share"] = t.road_matched_share.fillna(0)
    t = pd.concat([t, berth_columns(t, a, lookup, "am"), berth_columns(t, a, lookup, "pm")], axis=1)
    minutes = watch(Path(data) / "data" / "raw" / "busarrival", last, workers)
    seen = observed_table(minutes, t, a, lookup, plain)
    whole = count_minutes(minutes, "stop")
    t["observed_minutes"], t["observed_2plus"], t["observed_3plus"] = (
        whole.minutes, whole.two / whole.minutes, whole.three / whole.minutes)
    am = seen[seen.period == "am_peak"].set_index("stop_code")
    t["observed_minutes_am"], t["observed_buses_am_per_h"] = am.minutes, am.observed_buses_per_h
    t["observed_2plus_am"], t["observed_3plus_am"] = am.observed_2plus, am.observed_3plus
    corridors = pd.read_csv(arrivals_rule.STOPS_CSV, dtype={"BusStopCode": str}).set_index("BusStopCode").corridor
    seen.insert(1, "corridor", seen.stop_code.map(corridors))
    table, out = finish(t), Path(out)
    meta = {
        "made_by": "python src/stop_demand.py", "rows": int(len(table)),
        "inputs": {"network": "DataMall BusRoutes, BusServices and BusStops, pull of 26 September 2026 (as in the README; the "
                              "database does not store the date)",
                   "passengers": {"month_used": net.month, "weekdays": day_counts(net.month)["WEEKDAY"], "months_in_database": net.months},
                   "speeds": speed_note,
                   "live_buses": {"days": sorted(minutes.day.unique()), "stops": int(minutes.stop.nunique()),
                                  "first_minute": str(minutes.minute.min()), "last_minute": str(minutes.minute.max())},
                   "last_day_asked": last},
        "columns": {c: {"meaning": m, "unit": u, "missing": int(table[c].isna().sum())} for c, (m, u) in COLUMNS.items()},
        "observed_file": OBSERVED_KEY, "schedule": schedule_note(t), "check": check_against_buses(minutes, seen, corridors, draws),
        "sensitivity": sensitivity(t, a, lookup)}
    out.parent.mkdir(parents=True, exist_ok=True)
    body = table.to_csv(index=False, lineterminator="\n").encode("utf-8")
    meta["csv_sha256"] = hashlib.sha256(body).hexdigest()
    out.write_bytes(body)
    out.with_name(f"{out.stem}_assumptions.csv").write_bytes(ASSUMPTIONS.read_bytes())
    seen.round(4).to_csv(out.with_name(f"{out.stem}_observed.csv"), index=False, lineterminator="\n")
    out.with_name(f"{out.stem}_meta.json").write_text(json.dumps(no_nan(meta), indent=2, ensure_ascii=False), encoding="utf-8")
    return table, seen, meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT.parent / "dc"), help="a checkout of the data-collect branch")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", default=str(ROOT / "outputs" / "stops_traffic.csv"))
    ap.add_argument("--to", dest="last", help="last day to use, YYYY-MM-DD (default: every day in the checkout)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--rebuild-lookup", action="store_true", help="simulate data/reference/stop_full_lookup.csv again and stop")
    p = ap.parse_args()
    if p.rebuild_lookup:
        full_lookup(read_assumptions().cv_berth_time).to_csv(LOOKUP, index=False, lineterminator="\n")
        print(f"wrote {LOOKUP}")
    else:
        done, live, info = run(p.data, p.out, p.db, p.last, p.workers)
        print(f"{len(done):,} stops -> {p.out}; {live.stop_code.nunique()} with live data")
        for when, block in info["check"].items():
            for many in ("2plus", "3plus"):
                for name, r in block[many]["rank"].items():
                    print(f"{when}, minutes with {many[0]}+ buses, ranked by {name}: tau {r['kendall_tau']:.2f} "
                          f"({r['tau_low']:.2f} to {r['tau_high']:.2f}), {r['verdict']}")
