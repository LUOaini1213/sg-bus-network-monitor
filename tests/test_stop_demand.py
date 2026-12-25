"""Buses, passengers, road speed, berth use and the check against observed buses, on tables small enough to work by hand."""
import datetime as dt
import gzip
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import busarrival as ba  # noqa: E402
import busarrival_analysis as an  # noqa: E402
import stop_demand as sd  # noqa: E402

A = SimpleNamespace(board_s=1.78, alight_s=1.48, door_s=4.0, clearance_s=10.0, cv_dwell=0.6, green_share=1.0,
                    effective_berths_2=1.75, effective_berths_3=2.45, terminal_share_limit=0.5, road_window_m=100.0)
LOOKUP = pd.read_csv(sd.LOOKUP)


# ---------------------------------------------------------------- scheduled buses

def routes(first="0500", last="2359", **calls):
    """routes(s10="A B C") -> one row per call of service 10, direction 1, running from first to last at every stop."""
    return pd.DataFrame([{"ServiceNo": s[1:], "Direction": 1, "StopSequence": i, "BusStopCode": c, "WD_FirstBus": first,
                          "WD_LastBus": last} for s, stops in calls.items() for i, c in enumerate(stops.split(), 1)])


def services(**bands):
    """services(s10=("10", "12", "15")) -> morning, midday and evening headway bands of service 10, direction 1."""
    return pd.DataFrame([{"ServiceNo": s[1:], "Direction": 1, "AM_Peak_Freq": am, "AM_Offpeak_Freq": mid,
                          "PM_Peak_Freq": pm, "PM_Offpeak_Freq": "-"} for s, (am, mid, pm) in bands.items()])


def network():
    r = routes(s10="A B C", s20="A B D B A", s30="B E C")
    return r, services(s10=("10", "12", "15"), s20=("09-11", "-", "20"), s30=("-", "30", ""))


def by_stop(r, s, always=False):
    return sd.scheduled_buses(sd.calls_at_stops(r, s, always))


@pytest.mark.parametrize("always", [False, True])
def test_scheduled_buses_count_every_call_of_a_trip(always):
    b = by_stop(*network(), always)             # all services run all day here, so both rules give the same
    # At B: service 10 (6 an hour), 20 (6 an hour, and each trip calls twice) and 30 (no morning headway, still a service).
    got = b.loc["B", ["services", "buses_am_per_h", "buses_midday_per_h", "buses_pm_per_h", "services_passing_twice"]]
    assert got.tolist() == pytest.approx([3, 18, 7, 10, 1])
    assert b.buses_am_per_h["A"] == pytest.approx(12)       # service 20 starts and ends at A: one call there
    assert b.services.to_dict() == {"A": 2, "B": 3, "C": 2, "D": 1, "E": 1}


@pytest.mark.parametrize("first, last, am, pm", [
    ("0500", "2359", 6, 6),
    ("0530", "0015", 6, 6),             # the last bus is after midnight
    ("0800", "0820", 3 / 2, 0),         # 08:00, 08:10 and 08:20: three trips in the two hours
    ("0800", "0800", 1 / 2, 0),         # a single trip
    ("0730", "2300", 6.5 / 2, 6),       # six headways to 08:30, and half a bus for the first one
    ("0500", "0700", 3.5 / 2, 0),
    ("0500", "1720", 6, 2.5 / 2),
    ("0830", "1700", 0, 0),             # starts as the morning peak ends, stops as the evening peak begins
    ("2330", "0130", 0, 0),
    ("-", "-", 0, 0),                   # no weekday bus, although a headway is published
])
def test_a_service_counts_only_while_it_runs(first, last, am, pm):
    r, s = routes(first, last, s10="A B C"), services(s10=("10", "10", "10"))
    b = by_stop(r, s).loc["B"]
    assert (b.buses_am_per_h, b.buses_pm_per_h) == pytest.approx((am, pm)) and b.services == 1
    rule = by_stop(r, s, always=True).loc["B"]
    assert (rule.buses_am_per_h, rule.buses_midday_per_h, rule.buses_pm_per_h) == pytest.approx((6, 6, 6))


def test_buses_of_a_window_that_spans_two_periods():
    c = sd.calls_at_stops(routes("0500", "2359", s10="A B C"), services(s10=("10", "20", "-")))
    # 07:00-09:00: 90 minutes at 6 an hour and 30 minutes at 3 an hour.
    assert sd.buses_between(c, 420, 540).tolist() == pytest.approx([10.5] * 3)
    late = sd.calls_at_stops(routes("0845", "2359", s10="A B C"), services(s10=("10", "20", "-")))
    assert sd.buses_between(late, 420, 540).tolist() == pytest.approx([0.25 * 3 + 0.5] * 3)


def test_terminal_share_is_the_share_of_morning_buses_that_start_or_end_here():
    r = pd.concat([network()[0], routes(s40="F A G")])
    s = pd.concat([network()[1], services(s40=("20", "20", "20"))])
    share = by_stop(r, s).terminal_share
    assert share["A"] == pytest.approx(12 / 15)     # 10 and 20 (6 an hour each) start or end at A; 40 (3) passes
    assert share["B"] == 0 and share["C"] == 1      # 30 starts at B but has no morning buses
    assert share["E"] == 0                          # no morning buses at all: by calls, and 30 only passes E
    assert by_stop(r, s).services_passing_twice["A"] == 0       # a loop back to its own terminal is no second call


# ---------------------------------------------------------------- passengers

def volume(rows):
    return pd.DataFrame(rows, columns=["stop", "hour", "tap_in", "tap_out"])


def test_passengers_are_per_weekday_and_per_hour():
    v = volume([("A", 7, 400, 200), ("A", 8, 800, 0), ("A", 9, 9999, 9999), ("B", 12, 500, 500)])
    p = sd.passengers(v, "2026-08", (7, 8))
    assert p.loc["A"].to_dict() == {"boardings": 1200 / 20 / 2, "alightings": 200 / 20 / 2}   # 20 weekdays in August
    assert p.loc["B"].to_dict() == {"boardings": 0, "alightings": 0}     # taps at other hours only: a true zero
    assert "C" not in p.index                                            # no record: unknown, not zero


def test_people_per_bus_is_empty_without_a_scheduled_bus():
    got = sd.per_bus(pd.Series([30.0, 5.0]), pd.Series([10.0, 0.0]))
    assert got[0] == 3 and np.isnan(got[1])


def small_net():
    r, s = network()
    return SimpleNamespace(month="2026-08", routes=r, services=s, stops=pd.DataFrame({"stop": list("ABCDEZ")}),
                           volume=volume([("B", 7, 2150, 860), ("B", 8, 2150, 860), ("B", 9, 1400, 700),
                                          ("B", 17, 700, 1400), ("B", 18, 700, 1400)]))


def test_morning_passengers_are_divided_by_the_buses_of_the_same_two_hours():
    t = sd.demand_table(small_net())
    # 07:00-08:59 at B: 18 buses an hour to 08:30 and 7 after it, 30.5 in the two hours; 4,300 / 20 = 215 boardings.
    assert t.boardings_am_per_h["B"] == pytest.approx(107.5) and t.boardings_am_per_bus["B"] == pytest.approx(215 / 30.5)
    assert t.alightings_am_per_bus["B"] == pytest.approx(86 / 30.5)
    assert t.boardings_pm_per_bus["B"] == pytest.approx(35 / 10) and t.alightings_pm_per_bus["B"] == pytest.approx(70 / 10)
    assert t.boardings_after_per_bus["B"] == pytest.approx(70 / 7)       # 09:00-09:59, midday frequency
    assert t.buses_after_per_h["B"] == pytest.approx(7)
    assert np.isnan(t.boardings_am_per_h["A"]) and np.isnan(t.boardings_am_per_bus["A"])   # no volume record
    assert t.services["Z"] == 0 and np.isnan(t.buses_am_per_h["Z"])      # in the stop list, on no route
    assert t.lta_bay_size_buses["B"] == 1


def test_the_plain_rule_and_the_running_times_are_compared_over_all_stops():
    t = pd.DataFrame({"buses_am_repo_rule_per_h": [10.0, 10, 10, 10, 0], "buses_am_per_h": [10.0, 9, 7, 4, 0],
                      "buses_pm_repo_rule_per_h": 1.0, "buses_pm_per_h": 1.0})
    note = sd.schedule_note(t)
    assert note["am"] == {"sum_over_stops_repo_rule": 40, "sum_over_stops": 30, "stops_lower_by_more_than_10_percent": 2,
                          "stops_lower_by_more_than_25_percent": 2, "stops_lower_by_more_than_50_percent": 1}
    assert note["pm"]["stops_lower_by_more_than_10_percent"] == 0


def test_lta_bay_sizes_change_at_40_60_80_and_100_buses():
    buses = pd.Series([0, 1, 39.9, 40, 59.9, 60, 79.9, 80, 99.9, 100, 345.0])
    assert sd.lta_bay_size(buses).tolist()[1:] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5]
    assert np.isnan(sd.lta_bay_size(buses)[0])


# ---------------------------------------------------------------- road speed beside the stop

@pytest.mark.parametrize("seg, metres", [
    ((-200, 0, 200, 0), 200),       # through the centre
    ((-200, 60, 200, 60), 160),     # 60 m to the side: 2 x 80 m
    ((10, 0, 40, 0), 30),           # wholly inside
    ((0, 0, 300, 0), 100),          # starts inside
    ((150, 0, 300, 0), 0),          # on the same line, beyond the radius
    ((-300, 0, -150, 0), 0),
    ((-200, 120, 200, 120), 0),     # passes at 120 m
    ((5, 5, 5, 5), 0),              # no length
])
def test_clipped_length(seg, metres):
    got = sd.clipped_length(0.0, 0.0, 100, *(np.array([float(v)]) for v in seg))
    assert got[0] == pytest.approx(metres)


def test_the_road_beside_a_stop_weighs_metres_by_services():
    links = pd.DataFrame({"from_stop": ["P", "S", "S"], "to_stop": ["S", "Q", "R"], "link_km": [0.5, 0.05, 0.0],
                          "services": [2, 1, 9]})
    match = pd.DataFrame({"from_stop": ["P", "S", "P"], "to_stop": ["S", "Q", "S"], "LinkID": [1, 2, 3]})
    seg = pd.DataFrame({"LinkID": [1, 2, 3], "x0": [-300.0, 0, -500], "y0": 0.0, "x1": [0.0, 50, -300], "y1": 0.0})
    stops = pd.DataFrame({"stop": ["P", "S", "Q"], "x": [-500.0, 0, 50], "y": 0.0})
    r = sd.road_beside(match, links, seg, stops, 100).set_index(["from_stop", "LinkID"])
    # S: 100 m of segment 1 x 2 services and 50 m of segment 2 x 1; the road is 100 m x 2 + 50 m x 1 (the 50 m link is
    # shorter than the radius; the link of 0 km does not count).
    assert r.seg_m["S"].to_dict() == pytest.approx({1: 200, 2: 50})
    assert r.link_km["S"].tolist() == pytest.approx([0.25, 0.25])
    assert r.seg_m["P"].to_dict() == pytest.approx({3: 200}) and r.link_km["P"].tolist() == pytest.approx([0.2])
    assert set(r.to_stop) == {"beside"}


def snapshot_times(day, n, hour=8):
    return [dt.datetime.combine(day, dt.time(hour)) + dt.timedelta(minutes=15 * i) for i in range(n)]


D = [dt.date(2026, 10, 14), dt.date(2026, 10, 15), dt.date(2026, 10, 16)]


def speeds_case():
    """Stop S has segments 1 (120 m) and 2 (80 m) of a 200 m road; stop T has segment 3 alone."""
    road = pd.DataFrame({"from_stop": ["S", "S", "T"], "to_stop": "beside", "LinkID": [1, 2, 3], "seg_m": [120.0, 80, 200],
                         "link_km": 0.2})
    nan = np.nan
    mornings = [[10, 10, nan]] * 4 + [[30, nan, nan]] * 4 + [[nan, 50, 25]] * 4   # on day 3 only 80 of S's 200 m
    night = [[40, 40, 45]] * 4
    times = sum((snapshot_times(d, 4) for d in D), []) + snapshot_times(D[0], 4, hour=2)
    return road, np.array(times, dtype="datetime64[m]"), np.array(mornings + night, dtype=float), np.array([1, 2, 3])


def test_stop_speed_is_the_median_of_the_daily_medians_with_the_repo_coverage_rule():
    out, days, daily = sd.stop_speeds(*speeds_case())
    assert days == D
    s = out.loc["S"]
    assert (s.speed_am_kmh, s.speed_am_q1_kmh, s.speed_am_q3_kmh) == (20, 15, 25)   # daily medians 10 and 30
    assert s.speed_am_mornings == 2 and s.speed_night_kmh == 40
    assert daily.loc[D[0], "S"] == 10 and np.isnan(daily.loc[D[2], "S"])
    # T has a speed on 1 of 3 mornings: too few, so empty, but the count and the night speed remain.
    t = out.loc["T"]
    assert np.isnan(t.speed_am_kmh) and np.isnan(t.speed_am_q1_kmh) and t.speed_am_mornings == 1 and t.speed_night_kmh == 45


def test_no_valid_morning_leaves_the_morning_speed_empty():
    road, times, kmh, links = speeds_case()
    out, days, _ = sd.stop_speeds(road, times[-4:], kmh[-4:], links)
    assert days == [] and out.speed_am_kmh.isna().all() and (out.speed_am_mornings == 0).all()
    assert out.speed_night_kmh.to_dict() == {"S": 40, "T": 45}


# ---------------------------------------------------------------- how often a bus finds the stop full

def test_berth_time_uses_the_slower_door():
    dwell, held = sd.berth_time(pd.Series([5.0, 1.0]), pd.Series([2.0, 10.0]), A)
    assert dwell.tolist() == pytest.approx([4 + 5 * 1.78, 4 + 10 * 1.48])
    assert (held - dwell).tolist() == pytest.approx([10, 10])


@pytest.mark.parametrize("berths, blocked", [(1, 3 / 4), (2, 2 / 4), (3, 1 / 4)])
def test_buses_in_line_wait_behind_a_long_stop(berths, blocked):
    # Bus 1 holds its berth from 0 to 10. Bus 2 (arrives at 1) takes the second berth and is done at 2 but cannot leave,
    # so with two berths bus 3 (at 2) finds the stop full, and bus 4 queues behind it.
    assert sd.blocked_shares([1.0], berths, [0, 1, 2, 3], [10, 1, 1, 1])[0] == blocked


def test_an_empty_stop_is_used_from_the_front_again():
    # Bus 2 comes after the stop has emptied and takes the front berth, so bus 3 still finds the second one free.
    assert sd.blocked_shares([1.0], 2, [0, 1, 20, 21], [5, 5, 5, 5])[0] == 0
    # A full stop empties from the front: bus 3 waits for bus 2, then bus 4 has room behind it but came while it waited.
    assert sd.blocked_shares([1.0], 2, [0, 1, 2, 12], [5, 5, 5, 5])[0] == 1 / 4


def test_load_scales_the_arrivals():
    # At load 2 buses come twice as fast: 0, 5, 10 against 0, 10, 20, each holding the only berth for 6.
    assert sd.blocked_shares([1.0, 2.0], 1, [0, 10, 20], [6, 6, 6]).tolist() == [0, 2 / 3]


def test_committed_lookup():
    t = LOOKUP
    assert t.berth_load.tolist() == pytest.approx(np.arange(0, 2.51, 0.05).tolist())
    np.testing.assert_allclose(t.one_berth, np.minimum(t.berth_load, 1))       # Gu et al. 2010, equation 1
    assert (t.two_berths <= t.one_berth).all() and (t.three_berths <= t.two_berths).all()
    assert t.two_berths.is_monotonic_increasing and t.three_berths.is_monotonic_increasing
    row = t.set_index("berth_load").loc[0.4]
    # Worse than Erlang's formula, in which a bus can reach any free berth: 0.0667 for two berths at load 0.4.
    erlang = 0.4 ** 2 / 2 / (1 - 0.2) / (1 + 0.4 + 0.4 ** 2 / 2 / (1 - 0.2))
    assert erlang == pytest.approx(0.0667, abs=1e-4) and row.two_berths > 1.4 * erlang


def test_the_lookup_can_be_simulated_again():
    cv = sd.read_assumptions().cv_berth_time
    fresh = sd.full_lookup(cv, buses=40_000, seed=7, step=0.25, top=2.5).set_index("berth_load")
    kept = LOOKUP.set_index("berth_load").loc[[0.25, 0.5, 0.75, 1.0, 1.25]]
    for c in ("one_berth", "two_berths", "three_berths"):
        np.testing.assert_allclose(fresh.loc[kept.index, c], kept[c], atol=0.02)
    assert fresh.two_berths[1.75] == 1 and fresh.three_berths[1.75] < 1 and fresh.three_berths[2.5] == 1


def test_full_share_reads_between_the_rows_and_keeps_gaps():
    got = sd.full_share(pd.Series([0.225, 9.0, np.nan]), 2, LOOKUP)
    assert got[0] == pytest.approx((0.0335 + 0.04985) / 2) and got[1] == 1 and np.isnan(got[2])
    assert sd.full_share(pd.Series([0.3]), 1, LOOKUP)[0] == pytest.approx(0.3)


# The manual's own table of on-line stop capacity at a 25% failure rate (10 s clearance, 60% spread of dwell times), as
# reproduced in BC Transit's On-Street Infrastructure Design Guide (August 2026), Table 5.1. Buses per hour, rounded down.
HANDBOOK = [(1.0, 30, (69, 120, 169)), (1.0, 60, (38, 66, 93)), (1.0, 90, (26, 46, 64)), (1.0, 120, (20, 35, 49)),
            (0.5, 30, (48, 84, 118)), (0.5, 90, (19, 34, 48)), (0.5, 120, (15, 26, 37))]


@pytest.mark.parametrize("green, dwell, capacity", HANDBOOK)
def test_handbook_formula_reproduces_the_published_capacities(green, dwell, capacity):
    a = SimpleNamespace(**{**vars(A), "green_share": green})
    for berths, buses in zip((1, 2, 3), capacity):
        at, above = sd.handbook_failure(pd.Series([buses, buses + 1.0]), pd.Series([float(dwell)] * 2), berths, a)
        assert at <= 0.25 < above


def test_handbook_failure_is_empty_without_buses():
    assert np.isnan(sd.handbook_failure(pd.Series([0.0]), pd.Series([20.0]), 1, A)[0])


def berth_input(**kw):
    base = dict(terminal_share=0.0, buses_am_per_h=60.0, boardings_am_per_bus=5.0, alightings_am_per_bus=2.0)
    return pd.DataFrame([{**base, **kw}, {**base, **kw, "terminal_share": 0.5}, {**base, **kw, "terminal_share": 0.49}])


def test_berth_columns_and_the_terminal_rule():
    e = sd.berth_columns(berth_input(), A, LOOKUP, "am")
    assert e.berth_time_am_s[0] == pytest.approx(22.9) and e.berth_load_am[0] == pytest.approx(60 * 22.9 / 3600)
    assert e.full_am_1_berth[0] == pytest.approx(60 * 22.9 / 3600)
    assert e.full_am_1_berth[0] > e.full_am_2_berths[0] > e.full_am_3_berths[0] > 0
    # Z = (3600 / 60 - 10 - 12.9) / (0.6 x 12.9) = 4.79
    assert e.handbook_full_am_1_berth[0] == pytest.approx(0.5 * math.erfc((60 - 22.9) / (0.6 * 12.9) / math.sqrt(2)))
    assert e.iloc[1].isna().all() and e.iloc[2].notna().all()       # half of the buses end here: empty


def test_every_assumption_has_a_range_a_meaning_and_a_source():
    t = pd.read_csv(sd.ASSUMPTIONS, dtype=str)
    assert t.name.is_unique and t.meaning.notna().all() and t.source.notna().all()
    assert t.url[~t.source.str.startswith("This project")].str.startswith("https://").all()
    lo, v, hi = (pd.to_numeric(t[c], errors="coerce") for c in ("low", "value", "high"))
    ranged = lo.notna() & hi.notna() & v.notna()
    assert ranged.sum() >= 8 and (lo <= v)[ranged].all() and (v <= hi)[ranged].all()
    a = sd.read_assumptions()
    assert set(vars(A)) <= set(vars(a)) and a.cv_berth_time == 0.4
    assert not hasattr(a, "arrivals")                               # a rule in words is not a number


def test_the_numbers_come_from_the_table(tmp_path):
    t = pd.read_csv(sd.ASSUMPTIONS, dtype=str)
    t.loc[t.name == "door_s", ["value", "high"]] = ["7", "8"]
    t.to_csv(tmp_path / "a.csv", index=False)
    assert sd.read_assumptions(tmp_path / "a.csv").door_s == 7
    assert sd.read_assumptions(tmp_path / "a.csv", "high").door_s == 8


# ---------------------------------------------------------------- buses seen at the stops

SGT = an.SGT
BASE = dt.datetime(2026, 10, 16, 8, 0, tzinfo=SGT)


def at(minutes):
    return BASE + dt.timedelta(minutes=minutes)


def bus(eta_min, monitored):
    return {"EstimatedArrival": at(eta_min).isoformat(), "Monitored": monitored, "Load": "SEA", "Type": "DD",
            "Latitude": "1.30", "Longitude": "103.9", "VisitNumber": "1"}


def listed(service, etas, monitored=1):
    return {"ServiceNo": service, **{slot: bus(e, monitored) for slot, e in zip(an.SLOTS, etas)}}


def answer(t_min, *services, stop="92041", status="ok"):
    return {"stop": stop, "t": at(t_min).isoformat(timespec="milliseconds"), "status": status, "http": 200,
            "services": list(services)}


def came(*lists, monitored=1):
    """Arrival times (minutes after 08:00) of one service whose lists of ETAs are given at 0, 2, 4 ... minutes."""
    lines = [answer(2 * i, listed("10", e, monitored), listed("99", [200])) for i, e in enumerate(lists)]
    got = sd.arrival_times(an.answers_by_group(lines)[("92041", "10")])
    return [tuple(round((x - BASE).total_seconds() / 60, 6) for x in a) for a in got]


def test_arrival_time_of_a_monitored_bus_is_its_eta_when_it_has_arrived():
    assert came([3], [3.2], [3.5], [15]) == [(3.5, 2, 4)]
    assert came([3], [3.2], [1.0], [15]) == [(2.0, 2, 4)]           # an ETA before the interval is held at its start


def test_arrival_time_of_a_bus_that_left_the_list_is_its_last_eta():
    assert came([2.4], [2.5], [12]) == [(2.5, 2, 4)]
    assert came([2], [1.0], [12], monitored=0) == [(2.0, 2, 4)]     # overdue at 08:02 and gone by 08:04
    assert came([5], [4.8], [14]) == [(4.0, 2, 4)]                  # due after the answer that shows it gone


def test_a_bus_still_listed_after_arriving_is_not_mistaken_for_the_next_one():
    assert came([3, 5], [3, 5], [3.5, 5.2], [3.6, 5.6], [15]) == [(3.5, 2, 4), (5.6, 4, 6)]


def test_watched_minutes_are_whole_unbroken_and_leave_out_the_last_sweep():
    t = [sd.naive(at(m) + dt.timedelta(seconds=s)) for m, s in ((0, 10), (2, 10), (4, 10), (12, 0), (14, 0), (16, 0))]
    assert [f"{m:%H:%M}" for m in sd.watched_minutes(t)] == ["08:01", "08:12", "08:13"]
    five = [sd.naive(at(m)) for m in (0, 5, 10)]                    # gaps of exactly the limit do not break a run
    assert len(sd.watched_minutes(five)) == 8
    assert sd.watched_minutes([sd.naive(at(0))]) == []


def test_arrivals_spread_evenly_over_their_interval():
    minutes = [sd.naive(at(m)) for m in range(4)]
    one = (sd.naive(at(0.5)), sd.naive(at(2.5)))                    # a quarter, a half and a quarter of the interval
    two, three = sd.spread_over_minutes([one, one, one], minutes)
    p = np.array([0.25, 0.5, 0.25, 0])
    np.testing.assert_allclose(three, p ** 3)
    np.testing.assert_allclose(two, 3 * p ** 2 * (1 - p) + p ** 3)


def two_services():
    """08:00-08:16 at one stop. Service 10 arrives at 08:03:30 and 08:07:30, service 20 at 08:03:12 and 08:09."""
    ten = {0: [3, 7], 2: [3.4, 7], 4: [3.5, 7], 6: [7.2, 25], 8: [7.5, 25]}
    twenty = {0: [3, 9], 2: [3.1, 9], 4: [3.2, 9], 6: [9, 25], 8: [9, 25], 10: [9, 25]}
    return [answer(m, listed("10", ten.get(m, [25])), listed("20", twenty.get(m, [25]))) for m in range(0, 17, 2)]


def test_minutes_at_stops_counts_buses_per_minute():
    m = sd.minutes_at_stops([*two_services(), answer(5, status="failed"), answer(7)])   # a failed and a blank answer
    assert (m.stop == "92041").all() and len(m) == 14               # 08:00-08:13; the last two minutes are left out
    buses = m.set_index(m.minute.dt.strftime("%H:%M")).buses
    assert buses[buses > 0].to_dict() == {"08:03": 2, "08:07": 1, "08:09": 1}
    assert (m.behind_one.sum(), m.behind_two.sum()) == (1, 0)       # 08:03:30 comes 18 s after 08:03:12
    assert m.two_spread.sum() == pytest.approx(2 * 0.5 ** 2)        # both between 08:02 and 08:04


def test_sixty_seconds_behind_does_not_count_as_together():
    def lines(gap):
        first, second = 3.0, 3.0 + gap
        return [answer(m, listed("10", [first] if m <= 4 else [25]), listed("20", [second] if m <= 4 else [25]))
                for m in range(0, 11, 2)]
    assert sd.minutes_at_stops(lines(59 / 60)).behind_one.sum() == 1
    assert sd.minutes_at_stops(lines(1.0)).behind_one.sum() == 0


def test_watch_keeps_mornings_and_the_days_asked_for(tmp_path):
    for day, hour in ((14, 8), (15, 16), (16, 8), (19, 8)):         # the 16:00 run is not a morning
        shift = dt.datetime(2026, 10, day, hour, tzinfo=SGT) - BASE
        lines = [{**x, "t": (dt.datetime.fromisoformat(x["t"]) + shift).isoformat()} for x in two_services()]
        for x in lines:
            for s in x["services"]:
                for slot in an.SLOTS:
                    if slot in s:
                        s[slot] = {**s[slot], "EstimatedArrival":
                                   (dt.datetime.fromisoformat(s[slot]["EstimatedArrival"]) + shift).isoformat()}
        ba.write_sweep(lines, dt.datetime(2026, 10, day, hour), tmp_path / f"2026-10-{day}")
    m = sd.watch(tmp_path, last="2026-10-16")
    assert sorted(m.day.unique()) == ["2026-10-14", "2026-10-16"] and set(m.period) == {"am_peak"}
    assert m.groupby("day").buses.sum().tolist() == [4, 4]
    with pytest.raises(SystemExit, match="no Bus Arrival answers"):
        sd.watch(tmp_path, last="2026-10-13")


def minute_rows(stop, buses, start="2026-10-16T08:00", day="d1"):
    t = pd.date_range(start, periods=len(buses), freq="min")
    return pd.DataFrame({"stop": stop, "minute": t, "buses": buses, "day": day, "two_spread": 0.0, "three_spread": 0.0,
                         "behind_one": 0, "behind_two": 0})


def test_random_expectation_uses_each_half_hours_own_rate():
    m = pd.concat([minute_rows("s", [1] * 30), minute_rows("s", [0] * 30, "2026-10-16T08:30"),
                   minute_rows("s", [3] * 30, "2026-10-17T08:00", "d2")])
    r = sd.random_expectation(m).loc["s"]
    # 08:00-08:29 over both days: 2 buses a minute on average in 60 minutes; 08:30-08:59: none.
    assert r.two_random == pytest.approx(60 * (1 - math.exp(-2) * 3))
    assert r.three_random == pytest.approx(60 * (1 - math.exp(-2) * 5))


def test_count_minutes():
    c = sd.count_minutes(minute_rows("s", [0, 1, 2, 3, 2]), "stop").loc["s"]
    assert (c.minutes, c.buses, c.two, c.three) == (5, 8, 3, 1)


# ---------------------------------------------------------------- the rank check

@pytest.mark.parametrize("tau, low, word", [(0.5, 0.01, "agrees"), (0.49, 0.01, "partly"), (0.9, 0.0, "fails"),
                                            (-0.7, -0.9, "fails"), (float("nan"), float("nan"), "fails")])
def test_verdict(tau, low, word):
    assert sd.verdict(tau, low) == word


def test_tau_b_needs_three_stops_and_some_variety():
    x = np.array([1.0, 2, 3, 4])
    assert sd.tau_b(x, x ** 2) == 1 and sd.tau_b(x, -x) == -1
    assert np.isnan(sd.tau_b(x[:2], x[:2])) and np.isnan(sd.tau_b(x, np.ones(4)))
    assert sd.tau_b(np.array([1.0, 2, 3, np.nan]), x) == 1          # a stop without an estimate is left out


def day_counts_table(days):
    """{day: {stop: (minutes, hits)}} -> the table rank_check reads."""
    rows = [{"stop": s, "day": d, "minutes": n, "two": h} for d, stops in days.items() for s, (n, h) in stops.items()]
    return pd.DataFrame(rows).set_index(["stop", "day"])


STOPS = [f"s{i}" for i in range(8)]


def test_rank_check_pools_minutes_over_mornings_and_compares_with_the_base():
    # Stop s0: 1 of 10 minutes on day 1, 50 of 100 on day 2: 51/110, not the mean of 0.1 and 0.5.
    days = {"d1": {s: (10, 1 if i == 0 else i) for i, s in enumerate(STOPS)},
            "d2": {s: (100, 50 if i == 0 else 10 * i) for i, s in enumerate(STOPS)}}
    share = {s: (days["d1"][s][1] + days["d2"][s][1]) / 110 for s in STOPS}
    est = pd.DataFrame({"good": pd.Series(share), "bad": -pd.Series(share)})
    r = sd.rank_check(est, day_counts_table(days), "two", "bad", draws=50)
    assert r["good"]["kendall_tau"] == pytest.approx(1) and r["good"]["spearman_rho"] == pytest.approx(1)
    assert r["bad"]["kendall_tau"] == pytest.approx(-1) and r["bad"]["verdict"] == "fails"
    assert r["good"]["minus_bad"] == pytest.approx(2) and r["good"]["difference_high"] == pytest.approx(2)
    assert (r["good"]["stops"], r["good"]["mornings"]) == (8, 2)
    assert "minus_bad" not in r["bad"]


def test_the_interval_covers_both_which_stops_and_which_mornings():
    up = {s: (100, 10 + 5 * i) for i, s in enumerate(STOPS)}
    down = {s: (60, 40 - 4 * i) for i, s in enumerate(STOPS)}      # both mornings together still rise
    est = pd.DataFrame({"e": pd.Series({s: float(i) for i, s in enumerate(STOPS)})})
    agree = sd.rank_check(est, day_counts_table({"d1": up, "d2": up}), "two", "e", draws=200)["e"]
    assert agree["tau_low"] == pytest.approx(1)                     # same order whatever is drawn
    mixed = sd.rank_check(est, day_counts_table({"d1": up, "d2": down}), "two", "e", draws=200)["e"]
    assert mixed["kendall_tau"] == pytest.approx(1) and mixed["tau_low"] == pytest.approx(-1)   # only d2 drawn
    swapped = {**up, "s3": up["s4"], "s4": up["s3"]}
    one = sd.rank_check(est, day_counts_table({"d1": swapped}), "two", "e", draws=200)["e"]
    assert one["kendall_tau"] == pytest.approx(1 - 2 / 28) and one["tau_low"] < 0.9 < one["tau_high"]


def test_rank_check_leaves_out_stops_without_an_estimate_and_stops_never_watched():
    est = pd.DataFrame({"e": pd.Series({s: float(i) for i, s in enumerate(STOPS)})})
    est.loc["s7", "e"] = np.nan
    days = {"d1": {s: (100, 10 * i) for i, s in enumerate(STOPS)}, "d2": {s: (0, 0) for s in STOPS}}
    r = sd.rank_check(est, day_counts_table(days), "two", "e", draws=20)["e"]
    assert r["stops"] == 7 and r["mornings"] == 1 and r["kendall_tau"] == pytest.approx(1)


def test_alternate_mornings():
    up = {s: (10, i) for i, s in enumerate(STOPS)}
    down = {s: (10, 8 - i) for i, s in enumerate(STOPS)}
    assert sd.halves_agree(day_counts_table({"d1": up, "d2": down, "d3": up, "d4": down}), "two") == pytest.approx(-1)
    assert sd.halves_agree(day_counts_table({"d1": up, "d2": up, "d3": down, "d4": down}), "two") != -1


# ---------------------------------------------------------------- the whole command on a small world

MARINE = ["92041", "92049", "92051", "92059"]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """Four live stops 300 m apart on one road, and a terminal; two mornings of speeds, a night, two of live answers."""
    import duckdb
    import pyproj
    root = tmp_path_factory.mktemp("world")
    back = pyproj.Transformer.from_crs(3414, 4326, always_xy=True)
    codes = [*MARINE, "75009"]
    x = np.array([30000.0 + 300 * i for i in range(5)])
    lon, lat = back.transform(x, np.full(5, 30000.0))
    stops = pd.DataFrame({"BusStopCode": codes, "Longitude": lon, "Latitude": lat})
    # Service 30 has a headway of 5 minutes but only three trips, 08:00 to 08:10, at the second and third stop.
    r = pd.concat([routes(s10=" ".join(codes), s20=" ".join(codes)), routes("0800", "0810", s30="92049 92051")])
    s = services(s10=("5", "10", "6"), s20=("10", "10", "12"), s30=("5", "-", "-"))
    links = pd.DataFrame({"from_stop": codes[:4], "to_stop": codes[1:], "services": 2, "link_km": 0.3})
    vol = pd.DataFrame([{"YEAR_MONTH": ym, "DAY_TYPE": kind, "TIME_PER_HOUR": float(h), "PT_TYPE": "BUS", "PT_CODE": c,
                         "TOTAL_TAP_IN_VOLUME": 200 * (i + 1) * k, "TOTAL_TAP_OUT_VOLUME": 100 * k}
                        for ym, k in (("2026-07", 7), ("2026-08", 2)) for kind in ("WEEKDAY", "WEEKENDS/HOLIDAY")
                        for h in (7, 8, 9, 17, 18) for i, c in enumerate(MARINE)])
    match = links[["from_stop", "to_stop"]].assign(LinkID=[1, 2, 3, 4])
    con = duckdb.connect(str(root / "net.duckdb"))
    for name, d in {"bus_routes": r, "bus_services": s, "stops": stops, "stop_volume": vol, "corridor_links": links,
                    "speedband_match": match}.items():
        con.register("d", d)
        con.execute(f"create table {name} as select * from d")
        con.unregister("d")
    con.close()

    bands = root / "dc" / "data" / "raw" / "speedbands"
    (bands / "links").mkdir(parents=True)
    pd.DataFrame({"LinkID": [1, 2, 3, 4], "RoadName": "MARINE PARADE ROAD", "RoadCategory": 2, "StartLon": lon[:4],
                  "StartLat": lat[:4], "EndLon": lon[1:], "EndLat": lat[1:]}).to_csv(
        bands / "links" / "speedband_links.csv.gz", index=False)
    for when, band in [*((t, 2) for t in snapshot_times(dt.date(2026, 11, 20), 4)),
                       *((t, 4) for t in snapshot_times(dt.date(2026, 11, 23), 4)),        # school holidays
                       *((t, 6) for t in snapshot_times(dt.date(2026, 11, 24), 4)),        # after the last day asked for
                       *((t, 5) for t in snapshot_times(dt.date(2026, 11, 20), 4, hour=1))]:
        d = bands / f"{when:%Y-%m-%d}"
        d.mkdir(exist_ok=True)
        with gzip.open(d / f"sb_{when:%Y%m%d_%H%M}.csv.gz", "wt") as z:
            z.write("LinkID,SpeedBand,MinimumSpeed,MaximumSpeed\n")
            z.writelines(f"{i},{band},{10 * (band - 1)},{10 * band - 1}\n" for i in (1, 2, 3))      # none for link 4

    live = root / "dc" / "data" / "raw" / "busarrival"
    for day in (20, 23):
        shift = dt.datetime(2026, 11, day, 7, tzinfo=SGT) - BASE
        for m in range(0, 121, 2):                                          # 07:00-09:00
            lines = []
            for i, stop in enumerate(MARINE):
                every = 10 - 2 * i                                          # 6, 7.5, 10 and 15 arrivals an hour
                ten = [m // every * every + every - 0.5 + every * k for k in range(3)]
                both = [ten, ten] if i >= 2 else [ten, [m // 30 * 30 + 29.5 + 30 * k for k in range(3)]]
                x = answer(m, listed("10", both[0]), listed("20", both[1]), stop=stop)
                x["t"] = (at(m) + shift).isoformat()
                for sv in x["services"]:
                    for slot in an.SLOTS:
                        sv[slot]["EstimatedArrival"] = (dt.datetime.fromisoformat(sv[slot]["EstimatedArrival"]) + shift).isoformat()
                lines.append(x)
            ba.write_sweep(lines, (at(m) + shift).replace(tzinfo=None), live / f"2026-11-{day}")
    flags = root / "flags.csv"
    flags.write_text("stop,flag\n92041,surge\n92049,\n", encoding="utf-8")
    out = root / "result" / "stops_traffic.csv"
    table, seen, meta = sd.run(root / "dc", out, root / "net.duckdb", last="2026-11-23", workers=1, cache=root / "cache",
                               flags=flags, draws=30)
    return SimpleNamespace(root=root, out=out, table=table.set_index("stop_code"), seen=seen, meta=meta)


def test_the_command_writes_one_documented_row_per_stop(world):
    csv = pd.read_csv(world.out, dtype={"stop_code": str})
    assert csv.columns.tolist() == list(sd.COLUMNS) and csv.stop_code.tolist() == sorted([*MARINE, "75009"])
    meta = json.loads(world.out.with_name("stops_traffic_meta.json").read_text(encoding="utf-8"))
    assert meta["rows"] == 5 and set(meta["columns"]) == set(sd.COLUMNS)
    assert meta["columns"]["boardings_am_per_h"]["missing"] == 1        # the terminal has no volume record
    import hashlib
    assert meta["csv_sha256"] == hashlib.sha256(world.out.read_bytes()).hexdigest()
    assert world.out.with_name("stops_traffic_assumptions.csv").read_bytes() == sd.ASSUMPTIONS.read_bytes()
    live = pd.read_csv(world.out.with_name("stops_traffic_observed.csv"))
    assert len(live) == 8                                                               # 4 stops, 2 periods
    explained = " ".join(meta["observed_file"])
    for c in ("spread_2plus", "random_3plus", "behind_1plus", "handbook_z_2_berths", "berth_time_s", "handbook_full_3_berths"):
        assert c in live.columns and c in explained


def test_the_command_uses_the_latest_month_and_weekdays_only(world):
    t = world.table
    # August: 200 x 1 x 2 = 400 tap-ins an hour in the month over 20 weekdays.
    assert t.boardings_am_per_h["92041"] == 20 and t.alightings_am_per_h["92041"] == 10
    assert t.buses_am_per_h["92041"] == 18 and t.boardings_am_per_bus["92041"] == pytest.approx(20 / 16.5, abs=0.01)
    assert (t.buses_am_per_h["92049"], t.buses_am_repo_rule_per_h["92049"]) == (19.5, 30)
    assert t.boardings_am_per_bus["92049"] == pytest.approx(40 / 18, abs=0.01)     # 3 of the 36 buses in two hours are service 30
    assert world.meta["inputs"]["passengers"] == {"month_used": "2026-08", "weekdays": 20, "months_in_database": ["2026-07", "2026-08"]}
    assert t.volume_flag.to_dict() == {"92041": "surge", "92049": "none", "92051": "not tested", "92059": "not tested",
                                       "75009": "not tested"}


def test_the_command_stops_at_the_last_day_and_reports_the_speeds(world):
    t, note = world.table, world.meta["inputs"]["speeds"]
    assert note["mornings"] == ["2026-11-20", "2026-11-23"] and note["night_snapshots"] == 4
    assert note["snapshots_per_morning"] == {"2026-11-20": 4, "2026-11-23": 4} and note["snapshots_in_mornings"] == 8
    assert note["mornings_in_school_holidays"] == 1 and note["mean_change_in_school_holidays_kmh"] == pytest.approx(20)
    s = t.loc["92049"]
    assert (s.speed_am_kmh, s.speed_am_q1_kmh, s.speed_am_q3_kmh, s.speed_night_kmh) == (25, 20, 30, 45)   # 15 and 35
    assert s.road_matched_share == pytest.approx(1, abs=1e-3) and s.speed_am_mornings == 2
    assert np.isnan(t.speed_am_kmh["75009"]) and t.speed_am_mornings["75009"] == 0      # link 4 has no speeds


def test_the_command_checks_the_estimate_against_the_observed_buses(world):
    seen = world.seen[world.seen.period == "am_peak"].set_index("stop_code")
    assert (seen.minutes == 2 * 90).all() or (seen.minutes == 2 * 91).all()     # 07:00-08:30 on two mornings
    assert (seen.mornings == 2).all() and (seen.corridor == "Marine Parade Rd").all()
    assert seen.observed_2plus["92051"] == pytest.approx(seen.buses["92051"] / 2 / seen.minutes["92051"])   # always pairs
    assert seen.observed_3plus.max() == 0
    assert world.table.observed_2plus_am["92051"] == pytest.approx(seen.observed_2plus["92051"], abs=1e-4)
    assert np.isnan(world.table.observed_2plus_am["75009"]) and np.isnan(world.table.observed_2plus["75009"])
    both = world.seen[world.seen.stop_code == "92051"]                          # all minutes: the two periods together
    assert set(both.period) == {"am_peak", "am_offpeak"} and world.table.observed_minutes["92051"] == both.minutes.sum()
    assert world.table.observed_2plus["92051"] == pytest.approx((both.observed_2plus * both.minutes).sum() / both.minutes.sum(), abs=1e-4)
    check = world.meta["check"]["am_peak"]
    assert check["mornings"] == 2 and set(check["2plus"]["rank"]) == {
        "berth_load", "handbook", "scheduled_buses", "berth_load_repo_rule", "scheduled_buses_repo_rule"}
    assert seen.scheduled_buses_per_h.tolist() == [18, 19.5, 19.5, 18]
    assert seen.scheduled_buses_per_h_repo_rule.tolist() == [18, 30, 30, 18]
    # By the rule of corridors.py 25.5 buses an hour share the 40 boardings of 07:00-08:59: 30 to 08:30 and 12 after it.
    a = sd.read_assumptions()
    assert seen.berth_load_repo_rule["92049"] == pytest.approx(30 * (a.door_s + a.clearance_s + 40 / 25.5 * a.board_s) / 3600)
    assert check["observed_over_scheduled_buses"] > check["observed_over_scheduled_buses_repo_rule"]
    # Berth load grows along the road with boardings, and so do the paired buses: the ranking agrees but for one tie.
    assert check["2plus"]["rank"]["berth_load"]["kendall_tau"] > 0.6
    assert check["2plus"]["rank"]["handbook"]["kendall_tau"] == check["2plus"]["rank"]["berth_load"]["kendall_tau"]
    assert check["3plus"]["rank"]["berth_load"]["verdict"] == "fails"          # no minute with three buses to rank
    text = world.out.with_name("stops_traffic_meta.json").read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text


def test_sensitivity_moves_with_the_inputs(world):
    rows = {(r["input"], r["end"]): r for r in world.meta["sensitivity"]["rows"]}
    assert len(rows) == 7 and rows[("base", "value")]["stops"] == 0            # 18 buses an hour: below the busy limit
    t = berth_input(buses_am_per_h=80.0)
    s = {(r["input"], r["end"]): r["median_full_am_2_berths"] for r in sd.sensitivity(t, sd.read_assumptions(), LOOKUP)["rows"]}
    for name in ("board_s and alight_s", "door_s", "clearance_s"):
        assert s[(name, "low")] < s[("base", "value")] < s[(name, "high")]
