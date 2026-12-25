"""Corridor sharing: how many services and scheduled buses use each directed stop-to-stop link.

A link is a pair of consecutive stops on a service route (bus_links). Scheduled buses per hour come from the
BusServices headway bands (e.g. AM_Peak_Freq "09-12" = one bus every 9 to 12 minutes, so 60 / 10.5 buses per hour),
but only while the service runs: between its first and last weekday bus at the link's first stop (the rule is in
timetable.py). Every column is the average over its whole period on a weekday:

    AM_Peak_bph     06:30-08:30
    AM_Offpeak_bph  08:30-17:00
    PM_Peak_bph     17:00-19:00
    PM_Offpeak_bph  19:00-24:00   (DataMall says "after 19:00"; buses after midnight are not counted)

Services that do not run in a period (weekend-only and night services, or services without a published headway)
contribute 0 buses for that period but still count as a service on the link.
"""
from pathlib import Path

import duckdb
import pandas as pd

from timetable import BANDS, buses_between, calls_at_stops

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "sgbus.duckdb"
OUT = ROOT / "outputs"


def build(con):
    links = con.execute("select * from bus_links").df()
    calls = calls_at_stops(con.execute("select * from bus_routes").df(), con.execute("select * from bus_services").df())
    bph_cols = [b.replace("_Freq", "_bph") for b in BANDS]
    for (opens, closes), col in zip(BANDS.values(), bph_cols):
        calls[col] = buses_between(calls, opens, closes) / ((closes - opens) / 60)
    # A link's StopSequence is that of its first stop.
    call = ["ServiceNo", "Direction", "StopSequence"]
    links = links.merge(calls[call + bph_cols], on=call, how="left", validate="one_to_one")
    # A service can pass the same stop pair twice on one direction (loops); count it once per link.
    links = links.drop_duplicates(["ServiceNo", "Direction", "from_stop", "to_stop"])
    agg = links.groupby(["from_stop", "to_stop"]).agg(
        services=("ServiceNo", "nunique"),
        service_list=("ServiceNo", lambda s: " ".join(sorted(set(s), key=lambda x: (len(x), x)))),
        link_km=("link_km", "median"),
        **{c: (c, "sum") for c in bph_cols},
    ).reset_index()
    stops = con.execute("select BusStopCode, RoadName, Description, Latitude, Longitude from stops").df()
    s = stops.set_index("BusStopCode")
    for end, col in (("from", "from_stop"), ("to", "to_stop")):
        agg = agg.join(s.add_prefix(f"{end}_"), on=col)
    agg["bus_km_am_peak"] = agg.AM_Peak_bph * agg.link_km
    return agg.sort_values(["AM_Peak_bph", "services"], ascending=False)


def road_corridors(agg, min_services=10):
    """Roll links up to roads: links whose two stops lie on the same road name."""
    same = agg[agg.from_RoadName == agg.to_RoadName]
    heavy = same[same.services >= min_services]
    return heavy.groupby("from_RoadName").agg(
        links=("from_stop", "size"),
        km=("link_km", "sum"),
        max_services=("services", "max"),
        mean_am_peak_bph=("AM_Peak_bph", "mean"),
        max_am_peak_bph=("AM_Peak_bph", "max"),
    ).sort_values("km", ascending=False).reset_index().rename(columns={"from_RoadName": "road"})


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB))
    agg = build(con)
    con.execute("create or replace table corridor_links as select * from agg")
    agg.to_csv(OUT / "corridor_links.csv", index=False, lineterminator="\n")
    roads = road_corridors(agg)
    roads.to_csv(OUT / "corridor_roads.csv", index=False, lineterminator="\n")
    print(f"{len(agg):,} directed links; {(agg.services >= 10).sum():,} carry 10+ services; "
          f"{(agg.AM_Peak_bph >= 60).sum():,} have 60+ scheduled buses/hour in the AM peak")
    print(agg.head(15)[["from_Description", "to_Description", "from_RoadName", "services", "AM_Peak_bph", "link_km"]]
          .round(1).to_string(index=False))
    print(roads.head(15).round(2).to_string(index=False))
