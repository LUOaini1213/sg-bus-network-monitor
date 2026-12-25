"""The headline numbers in README.md, recomputed from the committed outputs.

Each check formats a value from outputs/ the way the README prints it and requires that exact text in the README,
so a rerun that changes an output, or a hand edit of a README number, fails here until the two agree again.
Nothing here needs raw data or a DataMall key.
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
sys.path.insert(0, str(ROOT / "src"))


def readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def plain():
    """The README without bold markers, for table rows and sentences that bolden one figure."""
    return readme().replace("**", "")


def has(text, source=None):
    source = plain() if source is None else source
    assert text in source, f"README.md does not say: {text!r}"


def j(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def n(x):
    return f"{x:,}"


def pct(x, nd=1):
    return f"{100 * x:.{nd}f}%"


def sec(x):
    return f"{x:.0f} s"


def signed_sec(x):
    return f"{'+' if round(x) >= 0 else '−'}{abs(x):.0f} s"


# ---------------------------------------------------------------- Bus Arrival

def test_bus_arrival_sample_and_arrivals():
    s, q = j("busarrival_summary.json"), j("busarrival_quality.json")
    days = s["days"]
    has(f"over {len(days)} weekday mornings, ETA error")
    has(f"({len(days)} weekday mornings, 16 October to 6 November 2026)")
    assert days[0] == "2026-10-16" and days[-1] == "2026-11-06"
    has(f"{n(q['answers'])} stop answers")
    a = s["arrivals"]
    has(f"{n(a['zero'] + a['gone'])} inferred: {n(a['zero'])} from a monitored ETA crossing zero and "
        f"{n(a['gone'])} from a bus leaving the list. {n(a['lost'])} buses were dropped far from the stop, and "
        f"{n(a['gap'])} were still listed")
    has(f"{n(sum(r['n'] for r in s['eta']))} predictions.")
    first = {m["date"]: m["first_answer"][11:16] for m in s["mornings"]}
    earliest, latest = min(first, key=first.get), max(first, key=first.get)
    assert (earliest, latest) == ("2026-10-26", "2026-11-06")
    has(f"ranges from {first[earliest]} (26 October) to {first[latest]} (6 November)")


def test_bus_arrival_eta_table_and_headline():
    s = j("busarrival_summary.json")
    rows = {r["horizon"]: r for r in s["eta"]}
    for h, label in [("0-2", "0–2"), ("2-5", "2–5"), ("5-10", "5–10"), ("10-20", "10–20")]:
        r = rows[h]
        has(f"| {label} min | {n(r['n'])} | {sec(r['mae_s'])} | {signed_sec(r['bias_s'])} | {pct(r['within_60'])} | "
            f"{pct(r['within_120'])} | {sec(r['p90_abs_s'])} |")
    has(f"ETA error grows from {sec(rows['0-2']['mae_s'])} (MAE, 0–2 min ahead) to {sec(rows['10-20']['mae_s'])} "
        f"(10–20 min)")
    has(f"and {pct(s['bunched_share'])} of headways are bunched")


def test_bus_arrival_monitored_corridors_and_rules():
    s = j("busarrival_summary.json")
    mon = {(r["monitored"], r["horizon"]): r["mae_s"] for r in s["eta_by_monitored"]}
    has(f"an MAE of {sec(mon[(0, '10-20')])} at 10–20 minutes against {sec(mon[(1, '10-20')])} for monitored buses, "
        f"and {sec(mon[(0, '0-2')])} against {sec(mon[(1, '0-2')])} at 0–2 minutes")
    q = j("busarrival_quality.json")
    has(f"{pct(1 - q['monitored_share'])} of listed buses were not monitored")
    cor = {(r["corridor"], r["horizon"]): r["mae_s"] for r in s["eta_by_corridor"]}
    long = sorted(((cor[(c, "10-20")], c) for c in ("Marine Parade Rd", "Orchard Rd", "Telok Blangah Rd")), reverse=True)
    has(f"At 10–20 minutes {long[0][1]} is the worst (MAE {sec(long[0][0])}), ahead of {long[1][1]} "
        f"({sec(long[1][0])}) and {long[2][1]} ({sec(long[2][0])})")
    spread = max(max(cor[(c, h)] for c in ("Marine Parade Rd", "Orchard Rd", "Telok Blangah Rd"))
                 - min(cor[(c, h)] for c in ("Marine Parade Rd", "Orchard Rd", "Telok Blangah Rd"))
                 for h in ("0-2", "2-5", "5-10"))
    assert spread < 4
    has("within 4 s of each other up to 10 minutes")
    rule = {(r["rule"], r["horizon"]): r["bias_s"] for r in s["eta_by_rule"]}
    zero = [rule[("zero", h)] for h in ("0-2", "2-5", "5-10")]
    has(f"up to 10 minutes out ({signed_sec(min(zero)).replace(' s', '')} to {signed_sec(max(zero))})")
    has(f"grows to {signed_sec(rule[('zero', '10-20')])} at 10–20 minutes")
    gone = [rule[("gone", h)] for h in ("0-2", "2-5", "5-10", "10-20")]
    has(f"carry {signed_sec(min(gone)).replace(' s', '')} to {signed_sec(max(gone))} of bias")


def test_bus_arrival_headways_bunching_and_quality():
    s, q = j("busarrival_summary.json"), j("busarrival_quality.json")
    cv = s["median_cv_by_corridor"]
    has(f"{n(s['headways'])} observed headways. {n(s['stop_services_with_cv'])} service-stop pairs have 4 or more. "
        f"Their median coefficient of variation is {s['median_cv']:.2f}: {cv['Marine Parade Rd']:.2f} on Marine Parade Rd, "
        f"{cv['Orchard Rd']:.2f} on Orchard Rd and {cv['Telok Blangah Rd']:.2f} on Telok Blangah Rd.")
    per = s["bunched_by_period"]
    has(f"{pct(s['bunched_share'])} of headways were shorter than a quarter of the scheduled headway for the period: "
        f"{pct(per['am_peak']['bunched_share'])} of the {n(per['am_peak']['headways'])} AM-peak headways and "
        f"{pct(per['am_offpeak']['bunched_share'])} of the {n(per['am_offpeak']['headways'])} off-peak ones.")
    has(f"{n(per['am_peak']['headways'])} of the {n(s['headways'])} headways are in the AM peak")
    b = pd.read_csv(OUT / "busarrival_bunching.csv").set_index("corridor")
    has(f"By corridor: {pct(b.bunched_share['Marine Parade Rd'])} on Marine Parade Rd, {pct(b.bunched_share['Orchard Rd'])} "
        f"on Orchard Rd and {pct(b.bunched_share['Telok Blangah Rd'])} on Telok Blangah Rd.")
    has(f"Against the median observed headway instead, the share is {pct(s['bunched_share_median_ref'])}.")
    has(f"{n(q['blank_answers'])} of the {n(q['answers'])} answers ({pct(q['blank_answers'] / q['answers'])})")
    has(f"its first ETA was empty in {pct(q['nextbus_missing_eta_share'], 2)} of cases")
    load, kind = q["load_share"], q["type_share"]
    has(f"{pct(load['SEA'])} \"seats available\" (SEA), {pct(load['SDA'])} \"standing available\" (SDA) and "
        f"{pct(load['LSD'], 2)} \"limited standing\" (LSD)")
    has(f"{pct(kind['SD'])} single-deck, {pct(kind['DD'])} double-deck, {pct(kind['BD'], 2)} bendy")


def test_no_headway_spans_more_than_the_gap_limit_of_missing_answers():
    import busarrival_analysis as an
    s = j("busarrival_summary.json")
    assert 0 < s["max_answer_gap_in_headway_s"] <= an.MAX_GAP_S
    has(f"The longest stretch without an answer inside any headway is {sec(s['max_answer_gap_in_headway_s'])}")


# ---------------------------------------------------------------- shared corridors

def table(name):
    return pd.read_csv(OUT / name, dtype={"from_stop": str, "to_stop": str})


def test_shared_corridors():
    c, r = table("corridor_links.csv"), table("corridor_roads.csv")
    has(f"{n(len(c))} directed stop-to-stop links make up")
    has(f"{n(int((c.services >= 10).sum()))} links are shared by 10 or more services, and "
        f"{n(int((c.AM_Peak_bph >= 60).sum()))} are scheduled for 60 or more buses an hour in the weekday AM peak")
    top = c.loc[c.AM_Peak_bph.idxmax()]
    has(f"The busiest link is {top.from_RoadName} from {top.from_Description} to {top.to_Description}: {top.services} "
        f"services and about {top.AM_Peak_bph:.0f} scheduled buses an hour.")
    a, b, d = (f"{x.road} ({x.km:.1f} km)" for x in r.head(3).itertuples())
    has(f"the most kilometres of links carrying 10+ services are on {a}, {b} and {d}")


def test_scheduled_buses_were_checked_against_live_arrivals():
    k = j("schedule_check.json")
    has(f"Checked minute by minute against live arrivals at {k['stops']} stops on {k['mornings']} mornings, the buses seen "
        f"in the AM peak were {pct(k['seen_over_scheduled'])} of the scheduled count: "
        f"{pct(k['services_through_the_whole_peak']['seen_over_scheduled'])} for services that run through the whole peak and "
        f"{pct(k['services_for_part_of_the_peak']['seen_over_scheduled'])} for those that run for only part of it "
        f"({pct(k['lowest_stop']['seen_over_scheduled'], 0)} to {pct(k['highest_stop']['seen_over_scheduled'], 0)} at single stops")


# ---------------------------------------------------------------- bus priority

def test_priority_screen_counts_and_agreement():
    meta, stab = j("priority_screen_metadata.json"), j("priority_stability.json")
    scr = pd.read_csv(OUT / "priority_screen.csv", dtype={"from_stop": str, "to_stop": str})
    k = len(meta["mornings"])
    assert stab["summary"]["mornings"] == k == 14
    assert meta["eligible_links"] == len(scr)
    has(f"over {k} weekday mornings the ranking of {n(len(scr))} links is broadly stable "
        f"(median Kendall's tau {stab['summary']['median_pairwise_kendall_tau']:.2f})")
    has(f"(median overlap {stab['summary']['median_pairwise_top20_overlap']:.2f})")
    has(f"{n(len(scr))}; {n(int((scr.bus_h_lost_per_h > 0).sum()))} have a positive estimated loss on the combined "
        f"screen, which totals {scr.bus_h_lost_per_h.sum():.1f} bus-hours lost per hour")
    pairs = pd.DataFrame(stab["pairs"])
    has(f"Over the {len(pairs)} pairs of mornings, Kendall's tau is {pairs.kendall_tau.min():.2f}–"
        f"{pairs.kendall_tau.max():.2f} (median {pairs.kendall_tau.median():.2f}) and the top-20 overlap is "
        f"{pairs.top20_overlap.min():.2f}–{pairs.top20_overlap.max():.2f} (median {pairs.top20_overlap.median():.2f})")
    counts = {m["date"]: m["n_snapshots"] for m in meta["mornings"]}
    assert (counts["2026-10-16"], counts["2026-11-05"], counts["2026-11-04"], counts["2026-10-19"]) == (4, 4, 5, 6)
    others = [v for d, v in counts.items() if d not in ("2026-10-16", "2026-11-05", "2026-11-04", "2026-10-19")]
    has(f"the other {len(others)} mornings {min(others)} to {max(others)}")
    both = pd.concat([pairs, pairs.rename(columns={"a": "b", "b": "a"})]).groupby("a").kendall_tau
    lo, mid, hi = both.min(), both.median(), both.max()
    thin = ["2026-10-16", "2026-11-04", "2026-11-05"]
    assert f"{mid[thin[1]]:.2f}" == f"{mid[thin[2]]:.2f}"
    has(f"16 October (tau {lo[thin[0]]:.2f}–{hi[thin[0]]:.2f} with each other morning), and 4 and 5 November (median "
        f"{mid[thin[1]]:.2f} each, against {mid.drop(thin).min():.2f}–{mid.drop(thin).max():.2f} for the other mornings)")


def test_priority_night_reference_and_top20():
    meta = j("priority_screen_metadata.json")
    night = meta["night"]
    hours = night["by_hour"]
    assert not {"22", "23"} & set(hours) and hours.get("00") == 1 and max(hours) == "05"
    has(f"{night['n_snapshots']} snapshots, all between 00:")
    has("only one is before 01:00")
    scr = pd.read_csv(OUT / "priority_screen.csv", dtype={"from_stop": str, "to_stop": str})
    top = scr.head(20).mornings_in_daily_top20
    k = len(meta["mornings"])
    has(f"{int((top >= 7).sum())} of the 20 are in the daily top 20 on at least 7 of the {k} mornings, and "
        f"{int((top >= 10).sum())} on at least 10. Three are on all {k}")
    link = ["from_stop", "to_stop"]
    names = table("corridor_links.csv").set_index(link)
    always = [names.loc[tuple(x)] for x in scr.head(20)[top == k][link].to_numpy()]
    assert [x.from_RoadName for x in always] == ["Bendemeer Rd", "Jln Eunos", "Loyang Ave"]
    has("Bendemeer Road ({}), Jalan Eunos ({}) and Loyang Avenue ({})".format(
        *(f"{x.from_Description} to {x.to_Description}" for x in always)))
    by = table("priority_by_morning.csv")
    # The first six mornings alone, with the night reference and the bus counts of the full run.
    first = by[by.morning <= "2026-10-23"]
    assert first.morning.nunique() == 6
    six = first.groupby(link).v_peak.median().rename("v_peak").reset_index().merge(scr[[*link, "AM_Peak_bph", "link_km", "v_ref"]])
    six["loss"] = six.AM_Peak_bph * six.link_km * (1 / six.v_peak - 1 / six.v_ref)
    six = six.sort_values("loss", ascending=False).head(20)
    same = len(set(map(tuple, six[link].to_numpy())) & set(map(tuple, scr.head(20)[link].to_numpy())))
    has(f"The first six mornings alone, 16 to 23 October, give {same} of the same 20")
    tot = by.merge(scr[["from_stop", "to_stop"]]).groupby("morning").bus_h_lost_per_h.sum()
    assert (tot.idxmin(), tot.idxmax()) == ("2026-10-23", "2026-11-04")
    has(f"runs from {tot.min():.1f} (23 October) to {tot.max():.1f} (4 November) across the {k} mornings")


def test_dashboard_priority_note_matches_the_committed_screen():
    meta = j("priority_screen_metadata.json")
    page = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    scr = pd.read_csv(OUT / "priority_screen.csv")
    assert f"{len(meta['mornings'])} weekday mornings ({', '.join(m['date'] for m in meta['mornings'])})" in page
    assert f"night — {meta['night']['n_snapshots']} snapshots" in page
    assert f"Positive estimated AM loss: {n(int((scr.bus_h_lost_per_h > 0).sum()))}." in page


def page_figure(page, chart):
    """The traces of a chart in docs/index.html, as Plotly receives them."""
    start = re.search(rf'Plotly\.newPlot\(\s*"{chart}",\s*', page).end()
    return json.JSONDecoder().raw_decode(page[start:])[0]


def test_the_dashboard_shows_the_committed_link_road_and_priority_tables():
    """Every label with a bus count, so that no figure of an earlier build stays on the page."""
    import dashboard
    page = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    for chart, fig in (("corridor-map", dashboard.corridor_map()), ("road-bar", dashboard.road_bar())):
        shown = page_figure(page, chart)
        assert [t.get("name") for t in shown] == [t.name for t in fig.data]
        for old, new in zip(shown, fig.data):
            assert list(old["text"]) == list(new.text), f"{chart} is out of date; run python src/dashboard.py"
    now = dashboard.priority_section()
    assert page_figure(page, "priority-map")[0]["text"] == page_figure(now, "priority-map")[0]["text"]
    ranks = r"<table class=priority-table>.*?</table>"
    assert re.search(ranks, page, re.S).group() == re.search(ranks, now, re.S).group()


# ---------------------------------------------------------------- forecasts

def forecast_rows(csv):
    m = pd.read_csv(OUT / csv).set_index(["model", "horizon_min"])
    names = {"persistence": "Persistence", "historical_average": "Historical average", "lightgbm": "LightGBM",
             "gnn_mean_of_seeds": "Graph neural net, mean of 5 seeds"}
    out = []
    for key, label in names.items():
        cells = [f"{m.mae[(key, h)]:.2f} ({m.mae_lo[(key, h)]:.2f}–{m.mae_hi[(key, h)]:.2f})" for h in (20, 40, 60)]
        out.append(f"| {label} | {' | '.join(cells)} | {m.rmse[(key, 20)]:.2f} |")
    return out


@pytest.mark.parametrize("csv", ["forecast_metrics.csv", "forecast_cv_metrics.csv"])
def test_forecast_tables(csv):
    for row in forecast_rows(csv):
        has(row)


# ---------------------------------------------------------------- the other sections

def test_demand_coverage_od_anomalies_and_safety():
    p = pd.read_csv(OUT / "network_hourly_profile.csv")
    wd = p[p.DAY_TYPE == "WEEKDAY"].groupby("YEAR_MONTH").tap_in_per_day.sum()
    per_day = wd["2026-08"] / wd["2026-07"] - 1
    raw = 20 * wd["2026-08"] / (23 * wd["2026-07"]) - 1   # 23 weekdays in July 2026, 20 in August (National Day)
    has(f"raw totals show weekday boardings falling {-100 * raw:.1f}% from July to August 2026; per weekday they "
        f"rose {100 * per_day:.1f}%")
    has(f"rose {100 * per_day:.1f}%, from {wd['2026-07'] / 1e6:.2f} M to {wd['2026-08'] / 1e6:.2f} M")
    c = pd.read_csv(OUT / "coverage_measures.csv").set_index("measure").share
    walk, line, detour = c["OSM walking network 400 m"], c["straight line 400 m"], c["straight line 308 m (detour factor 1.3)"]
    has(f"{100 * walk:.1f}–{100 * line:.1f}% of residents live within 400 m of a stop")
    has(f"| Straight line, 400 m (upper bound) | {pct(line)} |")
    has(f"| Straight line, 308 m (400 m with a 1.3 detour factor) | {pct(detour)} |")
    has(f"| Along the OpenStreetMap walking network, 400 m (lower bound) | {pct(walk)} |")
    od = pd.read_csv(OUT / "od_quality.csv")
    assert od.difference_pct.abs().max() < 0.0145
    has("to within 0.014% in both months")
    a = pd.read_csv(OUT / "anomaly_evidence.csv", dtype={"stop": str})
    flags = a.flag.value_counts()
    has(f"{len(a)} stops are flagged: {flags['surge']} surges and {flags['drop']} drops")
    academic = int(a.category.str.startswith("academic term").sum())
    has(f"{academic} surges match the university and ITE terms")
    has(f"{int((a.category == 'unexplained').sum())} stops have no verified cause")
    s = j("safety_summary.json")["comparisons"]
    b = s["buses_involved_per_bus_2025_vs_2017_2019"]
    has(f"rate ratio of {b['ratio']:.2f} ({b['lo']:.2f}–{b['hi']:.2f})")
    f = s["fatal_involvements_per_bus_2025_vs_2022_2024"]
    has(f"rate ratio {f['ratio']:.2f} ({f['lo']:.2f}–{f['hi']:.2f})")
    has(f"{j('safety_summary.json')['distinct_incidents']} distinct incidents were reported")


def test_mutant_count():
    sys.path.insert(0, str(ROOT / "tests"))
    import mutate
    has(f"which makes {len(mutate.MUTANTS)} deliberate bugs")


def test_the_readme_makes_no_one_command_rebuild_claim():
    """The demand, OD, anomaly and coverage steps need archived raw files; the README must not say otherwise."""
    assert not re.search(r"rebuilt from raw files by one command", readme(), re.I)
    has("## What can be rebuilt", readme())
