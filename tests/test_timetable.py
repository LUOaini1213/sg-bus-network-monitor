"""Scheduled buses: a service counts only while it runs, in the rule, in the link table and against the live buses."""
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import build_db  # noqa: E402
import busarrival as ba  # noqa: E402
import corridors  # noqa: E402
import schedule_check as check  # noqa: E402
import timetable as tt  # noqa: E402

BPH = ["AM_Peak_bph", "AM_Offpeak_bph", "PM_Peak_bph", "PM_Offpeak_bph"]


def routes(first="0500", last="2359", **calls):
    """routes(s10="A B C") -> one row per call of service 10, direction 1, running from first to last at every stop."""
    return pd.DataFrame([{"ServiceNo": s[1:], "Direction": 1, "StopSequence": i, "BusStopCode": c, "Distance": 0.5 * i,
                          "WD_FirstBus": first, "WD_LastBus": last} for s, stops in calls.items()
                         for i, c in enumerate(stops.split(), 1)])


def services(**bands):
    """services(s10=("10", "12", "15", "20")) -> the four headway bands of service 10, direction 1."""
    return pd.DataFrame([{"ServiceNo": s[1:], "Direction": 1, **dict(zip(tt.BANDS, b))} for s, b in bands.items()])


def per_hour(first, last, bands=("10", "10", "10", "10"), **kw):
    """Buses an hour at stop B in the four periods, for one service A B C."""
    c = tt.calls_at_stops(routes(first, last, s10="A B C"), services(s10=bands), **kw)
    c = c[c.BusStopCode == "B"]
    return [float(tt.buses_between(c, a, b)[0]) / ((b - a) / 60) for a, b in tt.BANDS.values()]


# ---------------------------------------------------------------- the rule

@pytest.mark.parametrize("first, last, am, midday, pm, evening", [
    ("0500", "2359", 6, 6, 6, (29.9 + 0.5) / 5),    # the last bus is a minute before midnight
    ("0530", "0015", 6, 6, 6, 6),                   # the last bus is after midnight
    ("0800", "0820", 3 / 2, 0, 0, 0),               # 08:00, 08:10 and 08:20: three trips in the two hours
    ("0800", "0800", 1 / 2, 0, 0, 0),               # a single trip
    ("0730", "2400", 6.5 / 2, 6, 6, 6.1),           # six headways to 08:30, and half a bus for the first one
    ("0500", "0700", 3.5 / 2, 0, 0, 0),
    ("0500", "1720", 6, 6, 2.5 / 2, 0),
    ("0830", "1700", 0, (51 + 1) / 8.5, 0, 0),      # starts as the morning peak ends, stops as the evening peak begins
    ("2330", "0130", 0, 0, 0, 3.5 / 5),
    ("0015", "0045", 0, 0, 0, 0),                   # only after midnight: in none of the four periods
    ("-", "-", 0, 0, 0, 0),                         # no weekday bus, although a headway is published
])
def test_a_service_counts_only_while_it_runs(first, last, am, midday, pm, evening):
    assert per_hour(first, last) == pytest.approx([am, midday, pm, evening])
    assert per_hour(first, last, always=True) == pytest.approx([6, 6, 6, 6])     # what every service used to count for


def test_no_headway_means_no_bus_even_where_a_service_starts():
    assert per_hour("0700", "2359", ("-", "20", "", None))[:3] == pytest.approx([0, 3, 0])
    assert per_hour("0700", "2100", ("-", "20", "", None))[3] == 0


def test_buses_of_a_window_that_spans_two_periods():
    c = tt.calls_at_stops(routes("0500", "2359", s10="A B C"), services(s10=("10", "20", "-", "-")))
    # 07:00-09:00: 90 minutes at 6 an hour and 30 minutes at 3 an hour.
    assert tt.buses_between(c, 420, 540).tolist() == pytest.approx([10.5] * 3)
    late = tt.calls_at_stops(routes("0845", "2359", s10="A B C"), services(s10=("10", "20", "-", "-")))
    assert tt.buses_between(late, 420, 540).tolist() == pytest.approx([0.25 * 3 + 0.5] * 3)


def test_a_loop_back_to_its_terminal_is_one_call_there():
    c = tt.calls_at_stops(routes(s20="A B D B A", s30="E A E F"), services(s20=("10",) * 4, s30=("10",) * 4))
    calls = c.groupby(["ServiceNo", "BusStopCode"]).size().to_dict()
    assert calls == {("20", "A"): 1, ("20", "B"): 2, ("20", "D"): 1, ("30", "E"): 2, ("30", "A"): 1, ("30", "F"): 1}


def test_a_service_without_a_row_in_bus_services_counts_no_buses():
    c = tt.calls_at_stops(routes(s10="A B", s99="A B"), services(s10=("10",) * 4))
    assert tt.buses_between(c, 390, 510).tolist() == [12, 12, 0, 0]


# ---------------------------------------------------------------- the link table

def link_table(r, s):
    """corridors.build on a database made of these routes and services, with the links that build_db derives."""
    con = duckdb.connect()
    lk = build_db.links(r)
    codes = sorted(set(r.BusStopCode))
    stops = pd.DataFrame({"BusStopCode": codes, "RoadName": "Test Rd", "Description": codes, "Latitude": 1.3,
                          "Longitude": 103.8})
    for name, df in {"bus_routes": r, "bus_links": lk, "bus_services": s, "stops": stops}.items():
        con.register("df", df)
        con.execute(f"create table {name} as select * from df")
    return corridors.build(con).set_index(["from_stop", "to_stop"])


def test_link_counts_each_service_only_while_it_runs():
    r = pd.concat([routes("0500", "2359", s10="A B C"),
                   routes("0730", "0750", s646="A B"),          # two trips from the housing estate to the city
                   routes("0820", "2359", s14="X A B C"),       # starts ten minutes before the morning peak ends
                   routes("-", "-", s853="A B C"),              # weekends only, with a published headway
                   routes("0500", "2359", s70="A B")])          # weekday buses, no published headway
    s = services(s10=("10", "15", "12", "20"), s646=("20", "-", "-", "-"), s14=("10", "15", "12", "20"),
                 s853=("12-14", "12-15", "15", "15"), s70=("-", "-", "-", "-"))
    t = link_table(r, s)
    ab = t.loc[("A", "B")]
    assert ab.services == 5 and ab.service_list == "10 14 70 646 853"
    # Morning peak: 12 buses, 2 trips, and one headway plus half a bus of service 14; the old rule gave 19.6 an hour.
    assert ab.AM_Peak_bph == pytest.approx((12 + 2 + 1.5) / 2)
    assert ab.AM_Offpeak_bph == pytest.approx(4 + 4)
    assert ab.PM_Peak_bph == pytest.approx(5 + 5)
    assert ab.PM_Offpeak_bph == pytest.approx(2 * (299 / 20 + 0.5) / 5)
    assert ab.bus_km_am_peak == pytest.approx(7.75 * 0.5)
    assert t.loc[("B", "C")].services == 3 and t.loc[("X", "A")].AM_Peak_bph == pytest.approx(0.75)


def test_link_uses_the_times_at_its_first_stop():
    r = routes(s10="A B C")
    r["WD_FirstBus"] = ["0820", "0835", "0850"]     # the first bus reaches B after the morning peak
    t = link_table(r, services(s10=("10", "15", "12", "20")))
    assert t.loc[("A", "B")].AM_Peak_bph == pytest.approx(0.75) and t.loc[("B", "C")].AM_Peak_bph == 0


def test_a_pair_of_stops_that_a_trip_passes_twice_counts_once():
    t = link_table(routes(s11="A B D A B E"), services(s11=("10",) * 4))
    assert t.loc[("A", "B")].AM_Peak_bph == pytest.approx(6) and t.loc[("A", "B")].services == 1


def test_the_committed_link_table_keeps_its_shape_and_its_order():
    c = pd.read_csv(ROOT / "outputs" / "corridor_links.csv", dtype={"from_stop": str, "to_stop": str})
    assert c.columns.tolist() == [
        "from_stop", "to_stop", "services", "service_list", "link_km", *BPH, "from_RoadName", "from_Description",
        "from_Latitude", "from_Longitude", "to_RoadName", "to_Description", "to_Latitude", "to_Longitude",
        "bus_km_am_peak"]
    assert len(c) == 7845 and not c.duplicated(["from_stop", "to_stop"]).any()
    assert c.AM_Peak_bph.is_monotonic_decreasing and c[BPH].notna().all().all()
    roads = pd.read_csv(ROOT / "outputs" / "corridor_roads.csv").set_index("road").sort_index()
    pd.testing.assert_frame_equal(roads, corridors.road_corridors(c).set_index("road").sort_index())


# ---------------------------------------------------------------- the check against live buses

DAY = dt.datetime(2026, 10, 16, tzinfo=check.live.SGT)


def answer(at, etas, service="10", stop="92041"):
    """The stop's answer at a minute of the day, listing buses of one service that are due at the minutes in etas."""
    slots = {slot: {"EstimatedArrival": (DAY + dt.timedelta(minutes=e)).isoformat(), "Monitored": 1}
             for slot, e in zip(check.live.SLOTS, etas)}
    return {"stop": stop, "t": (DAY + dt.timedelta(minutes=at)).isoformat(), "status": "ok", "http": 200,
            "services": [{"ServiceNo": service, **slots}]}


def morning(first, last, every=10, step=2, **kw):
    """Answers every `step` minutes from first to last, with a bus due at every minute that `every` divides."""
    return [answer(t, [e for e in range(first, last + 60) if e % every == 0 and e >= t][:3], **kw)
            for t in range(first, last + 1, step)]


def live_services():
    """Four services at one live stop, with a bus every ten minutes in the morning peak while they run."""
    rows = [("10", "0530", "2330", False), ("646", "0800", "0820", False),      # all day; three trips from 08:00
            ("853", "-", "-", False), ("43e", "0530", "2330", True)]            # weekends only; its trip ends here
    return pd.DataFrame([{"BusStopCode": "92041", "ServiceNo": s, "Direction": 1, "StopSequence": 5, "WD_FirstBus": first,
                          "WD_LastBus": last, "trip_ends_here": ends, **dict(zip(tt.BANDS, ("10", "-", "-", "-")))}
                         for s, first, last, ends in rows])


def test_the_watched_time_is_the_unbroken_answers_inside_the_morning_peak():
    t = [DAY + dt.timedelta(minutes=m) for m in [*range(380, 401, 2), *range(420, 441, 5), *range(500, 541, 4)]]
    # 06:20-06:40, 07:00-07:20 and 08:20-09:00 were answered; the peak opens at 06:30 and closes at 08:30.
    assert check.watched(t) == [(390, 398), (420, 438), (500, 510)]
    assert check.watched([DAY + dt.timedelta(minutes=m) for m in (540, 542, 544)]) == []      # after the peak
    assert check.watched([DAY + dt.timedelta(minutes=420)]) == []                               # a single answer


def test_buses_are_scheduled_for_the_minutes_watched_not_for_the_average_of_the_peak():
    calls = check.calls_going_on(live_services())
    assert calls.ServiceNo.tolist() == ["10", "646", "853"]
    assert check.scheduled(calls, {"92041": [(480, 510)]}).tolist() == pytest.approx([3, 3, 0])     # 08:00-08:30
    assert check.scheduled(calls, {"92041": [(390, 450), (460, 485)]}).tolist() == pytest.approx([8.5, 1, 0])
    assert check.scheduled(calls, {}).tolist() == [0, 0, 0]
    always = check.calls_going_on(live_services(), always=True)
    assert check.scheduled(always, {"92041": [(390, 510)]}).tolist() == pytest.approx([12, 12, 12])


def test_only_buses_that_come_in_the_watched_time_are_seen():
    lines = morning(421, 541)                                   # 07:01 to 09:01, a bus at 07:10, 07:20, ...
    spans = check.watched_at_stops(lines)
    assert spans == {"92041": [(421, 510)]}
    # The 08:30 bus is seen between 08:29 and 08:31, so its middle is on the edge: not counted.
    assert check.seen(lines, spans) == {("92041", "10"): 8}     # 07:10, 07:20, ... 08:20


def test_compare_keeps_services_that_do_not_run_through_the_peak_apart():
    calls = pd.DataFrame([("A", 6, 330, 1410, 10.0, 10.0, 9), ("A", 6, 480, 1410, 4.0, 10.0, 4), ("A", 2, 330, 480, 2.0, 4.0, 1),
                          ("B", 9, 330, 1410, 20.0, 20.0, 21), ("B", 0, 330, 1410, 0.0, 0.0, 1),
                          ("B", 4, np.nan, np.nan, 0.0, 8.0, 0)],
                         columns=["BusStopCode", "AM_Peak_Freq", "first", "last", "scheduled", "earlier_rule", "seen"])
    got = check.compare(calls)
    assert (got["buses_seen"], got["buses_scheduled"]) == (36, 36) and got["seen_over_scheduled"] == 1
    assert (got["services_through_the_whole_peak"]["buses_seen"], got["services_through_the_whole_peak"]["buses_scheduled"]) == (30, 30)
    assert got["services_for_part_of_the_peak"]["seen_over_scheduled"] == pytest.approx(5 / 6)
    assert got["lowest_stop"] == {"stop": "A", "seen_over_scheduled": 14 / 16}
    assert got["highest_stop"] == {"stop": "B", "seen_over_scheduled": 22 / 20}
    assert got["earlier_rule"]["seen_over_scheduled"] == pytest.approx(36 / 52)
    assert got["earlier_rule"]["services_for_part_of_the_peak"]["seen_over_scheduled"] == pytest.approx(5 / 22)


def test_check_adds_up_the_mornings_asked_for(tmp_path):
    live_services().to_csv(tmp_path / "services.csv", index=False)
    for day in ("2026-10-16", "2026-10-19", "2026-10-20"):
        lines = [json.loads(json.dumps(x).replace("2026-10-16", day)) for x in morning(421, 541)]
        ba.write_sweep(lines, dt.datetime.fromisoformat(f"{day}T07:01"), tmp_path / "data" / day)
    ba.write_sweep([], dt.datetime(2026, 10, 18, 7, 1), tmp_path / "data" / "2026-10-18")        # no answers that day
    got = check.run(tmp_path / "data", tmp_path / "out", "2026-10-16", "2026-10-19", tmp_path / "services.csv")
    assert got["days"] == ["2026-10-16", "2026-10-19"] and got["stops"] == 1 and got["buses_seen"] == 16
    assert got["stop_hours"] == pytest.approx(2 * 89 / 60)
    assert got["buses_scheduled"] == pytest.approx(2 * (8.9 + 3))       # service 10, and the three trips of 646
    assert got["earlier_rule"]["buses_scheduled"] == pytest.approx(2 * 3 * 8.9)
    assert got["services_sha256"] == hashlib.sha256((tmp_path / "services.csv").read_bytes()).hexdigest()
    assert json.loads((tmp_path / "out" / "schedule_check.json").read_text(encoding="utf-8")) == got


def test_the_committed_link_table_follows_the_rule_at_the_live_stops():
    """The rule on the committed timetable of the 41 stops gives the counts of the committed link table, all periods."""
    services = check.read_services()
    assert not services.duplicated(["BusStopCode", "ServiceNo", "Direction"]).any()
    calls = check.calls_going_on(services)
    links = pd.read_csv(ROOT / "outputs" / "corridor_links.csv", dtype={"from_stop": str, "to_stop": str})
    for (opens, closes), column in zip(tt.BANDS.values(), BPH):
        per_hour = pd.Series(tt.buses_between(calls, opens, closes) / ((closes - opens) / 60), index=calls.index)
        want = per_hour.groupby(calls.BusStopCode).sum()
        assert len(want) == 41
        assert links.groupby("from_stop")[column].sum()[want.index].tolist() == pytest.approx(want.tolist())


def test_the_committed_check_was_made_with_the_committed_timetable():
    got = json.loads((ROOT / "outputs" / "schedule_check.json").read_text(encoding="utf-8"))
    services = check.live.SERVICES_CSV.read_bytes().replace(b"\r\n", b"\n")
    assert got["services_sha256"] == hashlib.sha256(services).hexdigest() and got["stops"] == 41
