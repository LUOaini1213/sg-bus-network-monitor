"""Scheduled buses at a stop: the published headway bands, counted only while a service runs.

DataMall's BusServices gives one headway band per service, direction and period (AM_Peak_Freq "09-12" = one bus every
9 to 12 minutes). It does not say whether the service runs through the whole period. BusRoutes does: WD_FirstBus and
WD_LastBus are the first and last weekday bus at every stop. Buses in a window are therefore

    the headways that fit into the time the service runs inside the window
    + half a bus for each end of that time that lies inside the window.

The halves are needed because n buses span only n - 1 headways: 08:00, 08:10 and 08:20 are 20 minutes at 6 an hour
(2 buses) and two ends (1 bus). A service without a weekday bus at the stop, or without a band for the period, has 0
buses.

Why: until 25 December 2026 the link table (corridors.py) let every service run through every period. At the 41 live
stops, the services that run for only part of the morning peak were then seen at 64% of their count and the others at
94%. With this rule it is 94% for both (schedule_check.py).
"""
import re

import numpy as np
import pandas as pd

# The four periods in minutes after midnight. DataMall defines them as 06:30-08:30, 08:31-16:59, 17:00-19:00 and
# "after 19:00". The last one has no end; it stops at midnight here, so that its hourly average has a fixed divisor.
BANDS = {"AM_Peak_Freq": (390, 510), "AM_Offpeak_Freq": (510, 1020), "PM_Peak_Freq": (1020, 1140),
         "PM_Offpeak_Freq": (1140, 1440)}


def buses_per_hour(band):
    """'09-12' -> 60 / 10.5; '10' -> 6.0; '-', '' or None -> 0."""
    nums = [int(n) for n in re.findall(r"\d+", str(band or ""))]
    nums = [n for n in nums if n > 0]
    if not nums:
        return 0.0
    return 60.0 / (sum(nums[:2]) / len(nums[:2]))


def minutes_of_day(hhmm):
    """Minutes after midnight of DataMall's "HHMM"; missing for "-", which means no such bus on weekdays."""
    t = pd.to_numeric(hhmm, errors="coerce").astype(float)
    return t // 100 * 60 + t % 100


def calls_at_stops(routes, services, always=False):
    """One row for every call a trip makes, with the buses per hour of each period and the service's first and last
    weekday bus there. A trip that starts and ends at the same terminal is one call there; a loop that passes a stop
    twice on the way is two. always=True lets every service run all day, as the link table did until 25 December 2026:
    for comparison only."""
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
