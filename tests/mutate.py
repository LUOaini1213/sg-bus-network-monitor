"""Each valid mutant must fail a test in the complete, initially passing suite.

Run from any directory: python tests/mutate.py. Importing this module does not
run tests or alter sources. Collection/setup errors are harness errors, not kills.
A target is a module in src/, or a path from the repository root (a workflow file:
not compiled or imported, only tested).
"""
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
TESTS = ROOT / "tests"
# New mutants run only the test files that cover their module (a kill there is a kill in the full suite;
# an escape is reported even if another file might have caught it).
PD = ["test_priority_days.py"]
SD = ["test_stop_demand.py"]
CO = ["test_collect.py"]
FC = ["test_forecast.py"]
SF = ["test_safety.py"]
TT = ["test_timetable.py"]
FI = ["test_finance.py"]
CI = ["test_cloud_inputs.py"]
BA = ["test_busarrival.py", "test_busarrival_analysis.py"]
SL = ["test_stop_layout.py"]
SX = ["test_stop_facts.py"]
SG = ["test_stop_screen.py"]
PT = ["test_stop_paint.py"]
COLLECT_YML = ".github/workflows/collect.yml"
BUSARRIVAL_YML = ".github/workflows/busarrival.yml"
MUTANTS = [
    ("timetable.py", "sum(nums[:2]) / len(nums[:2])", "max(nums[:2])"),
    ("timetable.py", "nums = [n for n in nums if n > 0]", "nums = nums"),
    # Scheduled buses count only while a service runs (timetable.py), on every link (corridors.py), and are compared with
    # the live buses (schedule_check.py). The first one is the rule used until 25 December 2026.
    ("corridors.py", 'con.execute("select * from bus_services").df())', 'con.execute("select * from bus_services").df(), always=True)',
     TT),
    ("corridors.py", "/ ((closes - opens) / 60)", "/ 2", TT),
    ("corridors.py", "links = links.merge(calls", "links = links.assign(StopSequence=links.StopSequence + 1).merge(calls", TT),
    ("corridors.py", '    links = links.drop_duplicates(["ServiceNo", "Direction", "from_stop", "to_stop"])\n', "", TT),
    ("corridors.py", 'services=("ServiceNo", "nunique")', 'services=("AM_Peak_bph", lambda b: (b > 0).sum())', TT),
    ("timetable.py", "last=last.where(last >= first, last + 1440))", "last=last)", TT),
    ("timetable.py", 'np.minimum(c["last"], hi) - np.maximum(c["first"], lo)', 'hi - np.maximum(c["first"], lo)', TT),
    ("timetable.py", 'np.minimum(c["last"], hi) - np.maximum(c["first"], lo)', 'np.minimum(c["last"], hi) - lo', TT),
    ("timetable.py", "c[band] * running / 60 + ends / 2", "c[band] * running / 60", TT),
    ("timetable.py", "np.where(c[band] > 0, c[band] * running / 60 + ends / 2, 0.0)", "c[band] * running / 60 + ends / 2", TT),
    ("timetable.py", '(c["first"] >= lo) & (c["first"] < hi)', '(c["first"] > lo) & (c["first"] < hi)', TT),
    ("timetable.py", '(c["last"] > lo) & (c["last"] <= hi)', '(c["last"] > lo) & (c["last"] < hi)', TT),
    ("timetable.py", '(c["last"] > lo) & (c["last"] <= hi)', '(c["last"] >= lo) & (c["last"] <= hi)', TT),
    ("timetable.py", "return np.nan_to_num(total)", "return total", TT),
    ("timetable.py", "return c.assign(first=-np.inf, last=np.inf)", "return c.assign(first=0.0, last=600.0)", TT),
    ("timetable.py", '    c = c[~(c.ends & (c.BusStopCode == c.groupby(trip).BusStopCode.transform("first")) & ~c.begins)]\n', "", TT),
    ("timetable.py", '"AM_Peak_Freq": (390, 510)', '"AM_Peak_Freq": (420, 540)', TT),
    ("timetable.py", '"PM_Offpeak_Freq": (1140, 1440)', '"PM_Offpeak_Freq": (1140, 1620)', TT),
    ("schedule_check.py", "minute(b - END_CUT)", "minute(b)", TT),
    ("schedule_check.py", "min(minute(b - END_CUT), CLOSES)", "minute(b - END_CUT)", TT),
    ("schedule_check.py", "max(minute(a), OPENS)", "minute(a)", TT),
    # The average of the whole peak hides that the live mornings start late, when more buses run.
    ("schedule_check.py", "+= buses_between(c, lo, hi)", "+= buses_between(c, OPENS, CLOSES) * (hi - lo) / (CLOSES - OPENS)", TT),
    ("schedule_check.py", "services.loc[~services.trip_ends_here, ", "services.loc[:, ", TT),
    ("schedule_check.py", "any(lo <= middle < hi for lo, hi in spans.get(stop, []))", "True", TT),
    ("schedule_check.py", '(calls["first"] <= OPENS) & (calls["last"] >= CLOSES)', '(calls["first"] <= OPENS)', TT),
    ("schedule_check.py", " or (last and folder > last)", "", TT),
    ("demand.py", "d.weekday() < 5 and d not in HOLIDAYS_2026", "d.weekday() < 5"),
    ("demand.py", "dt.date(2026, 8, 10), ", ""),
    ("demand.py", "big & (s.robust_z >= z_cut)", "(s.robust_z >= z_cut)"),
    ("demand.py", "(s[base] >= min_daily) | (s[month] >= min_daily)", "(s[base] >= 0)"),
    ("demand.py", "mad = (lr - med).abs().median() * 1.4826", "mad = lr.std()"),
    ("demand.py", "robust_z=(lr - med) / mad", "robust_z=lr / mad"),
    ("priority.py", "np.arctan2(x1 - x0, y1 - y0)", "np.arctan2(y1 - y0, x1 - x0)"),
    ("priority.py", '"S\'GOON": "SERANGOON", ', ""),
    ("priority.py", "else (t.time() >= lo or t.time() <= hi)", "else (lo <= t.time() <= hi)"),
    ("priority.py", "d.MinimumSpeed + 5, (d.MinimumSpeed + d.MaximumSpeed + 1) / 2",
     "(d.MinimumSpeed + d.MaximumSpeed + 1) / 2, (d.MinimumSpeed + d.MaximumSpeed + 1) / 2"),
    ("priority.py", "(weekday_only and t.weekday() >= 5)", "(weekday_only and t.weekday() > 5)"),
    ("demand.py", "w[list(base)].median(axis=1, skipna=False)", "w[list(base)].max(axis=1, skipna=False)"),
    ("anomalies.py", 'if r.flag == "drop" and len(removed) > len(added):', 'if r.flag == "drop" and removed:'),
    ("anomalies.py", "if jun < 0.8 * feb and abs(aug / feb - 1) <= 0.2:", "if jun < 0.8 * feb:"),
    ("anomalies.py", "if min(jul, aug) >= 1.4 * max(feb, jun):", "if aug >= 1.4 * max(feb, jun):"),
    ("anomalies.py", "if r.near_campus and jun < 0.8 * aug and jul < 0.8 * aug:", "if r.near_campus:"),
    ("anomalies.py", "before = {RENUMBERED.get(s, s) for s in before}", "before = set(before)"),
    ("walk_network.py", "return tags.get(\"foot\") != \"no\"", "return True"),
    ("walk_network.py", "if tags.get(\"area\") == \"yes\" or ", "if "),
    # Review regressions: missing speeds must not act as zero-valued samples,
    # and every link needs its own valid sample floor before it is ranked.
    ("priority.py", "np.isfinite(x.kmh) & (x.kmh > 0) & ", ""),
    ("priority.py", "by_link.median().where(by_link.count() >= min_snapshots)", "by_link.median()"),
    ("priority.py", "ok = cl[valid].copy()", "ok = cl[cl.match_ratio >= 0.5].copy()"),
    ("priority.py", ".where(g.observed_m >= MIN_VALID_COVERAGE * g.link_km * 1000)", ""),
    # An empty current run must replace yesterday's ranking and its metadata.
    ("priority.py", "    out = Path(output_dir) if output_dir is not None else OUT",
     "    if ranked.empty:\n        return ranked, metadata\n    out = Path(output_dir) if output_dir is not None else OUT"),
    # Recreate dedup-before-filter: a normal July row hides a median-only flag.
    ("od.py", '''        source = source.loc[source.flag.isin(["surge", "drop"])].copy()
        source["flag_baseline"] = baseline
        candidates.append(source)
    # Filter before deduplication: a normal July row must not hide a flag from
    # the median baseline. If both flag, retain July's metadata as before.
    s = pd.concat(candidates, ignore_index=True).drop_duplicates("stop")''',
     '''        source = source.copy()
        source["flag_baseline"] = baseline
        candidates.append(source)
    s = pd.concat(candidates, ignore_index=True).drop_duplicates("stop")
    s = s.loc[s.flag.isin(["surge", "drop"])].copy()'''),
    ("od.py", 'source["flag_baseline"] = baseline', 'source["flag_baseline"] = "2026-07"'),
    # Duplicate sparse coordinates must represent alternative paths, not sums.
    ("coverage_walk.py", 'paths.groupby(["u", "v"], as_index=False)["length_m"].min()',
     'paths.groupby(["u", "v"], as_index=False)["length_m"].sum()'),
    ("coverage_walk.py", '"u": np.minimum(u, v), "v": np.maximum(u, v)', '"u": u, "v": v'),
    ("coverage_walk.py", '.groupby(level=0).min()', '.groupby(level=0).sum()'),
    # A larger parallel path listed first is not necessarily the shortest one.
    ("coverage_walk.py", 'paths.groupby(["u", "v"], as_index=False)["length_m"].min()',
     'paths.groupby(["u", "v"], as_index=False)["length_m"].first()'),
    # Sparse zero-weight access arcs are valid: an epsilon loses the 400 m edge.
    ("coverage_walk.py", 'snap_min.to_numpy()])', 'np.maximum(snap_min.to_numpy(), 1e-3)])'),
    # Multi-morning bus priority (priority_days.py).
    ("priority_days.py", "need = math.ceil(len(daily) / 2)", "need = 1", PD),
    ("priority_days.py", "med = nanmedian(stack)", "med = np.nanmean(stack, axis=0)", PD),
    ("priority_days.py", "(mins >= a) | (mins <= b)", "(mins >= a) & (mins <= b)", PD),
    ("priority_days.py", "if x.weekday() < 5 and x.date() not in holidays", "if x.date() not in holidays", PD),
    ("priority_days.py", "x.weekday() < 5 and x.date() not in holidays and ", "x.weekday() < 5 and ", PD),
    ("priority_days.py", "and n >= min_snapshots]", "and n >= 1]", PD),
    ("priority_days.py", "covered = (den > 0) & (den >= priority.MIN_VALID_COVERAGE * link_km * 1000)",
     "covered = den > 0", PD),
    ("priority_days.py", "return len(ta & tb) / k", "return len(ta & tb) / len(ta | tb)", PD),
    ("priority_days.py", "ta = set(a[common].sort_values(ascending=False).index[:k])",
     "ta = set(a[common].sort_values(ascending=True).index[:k])", PD),
    ("priority_days.py", "period_median(speeds[am & (dates == d)], min_snapshots)",
     "period_median(speeds[dates == d], min_snapshots)", PD),
    ("priority_days.py", "s.sort_values(ascending=False).index[:k])] += 1",
     "s.sort_values(ascending=False).index[:k + 1])] += 1", PD),
    # Demand and traffic at every stop (stop_demand.py): schedule while services run, passengers, road speed beside the
    # stop, berth use, observed arrivals and the rank check.
    ("stop_demand.py", "am_hours=buses_between(calls, 420, 540) / 2", "am_hours=buses_between(calls, 390, 510) / 2", SD),
    ("stop_demand.py", "terminal=calls.begins | calls.ends", "terminal=calls.begins", SD),
    ("stop_demand.py", ".fillna(g.terminal.mean())", ".fillna(1.0)", SD),
    ("stop_demand.py", "[\"BusStopCode\", \"ServiceNo\", \"Direction\"]).size() >= 2", "[\"BusStopCode\", \"ServiceNo\", \"Direction\"]).size() >= 1", SD),
    ("stop_demand.py", "rows / day_counts(month)[\"WEEKDAY\"] / len(hours)", "rows / 30 / len(hours)", SD),
    ("stop_demand.py", "fill_value=0.0).rename(", "fill_value=np.nan).rename(", SD),
    ("stop_demand.py", "return people / buses.where(buses > 0)", "return people / buses", SD),
    ("stop_demand.py", "size = np.where(buses < limit, held, size)", "size = np.where(buses <= limit, held, size)", SD),
    ("stop_demand.py", "np.clip((-b - root) / (2 * a), 0, 1)", "(-b - root) / (2 * a)", SD),
    ("stop_demand.py", "np.minimum(radius, want.link_km * 1000) * want.services", "radius * want.services", SD),
    ("stop_demand.py", "d.x0, d.y0, d.x1, d.y1) * d.services", "d.x0, d.y0, d.x1, d.y1)", SD),
    ("stop_demand.py", "enough = (seen >= math.ceil(len(days) / 2)) & (seen > 0)", "enough = seen > 0", SD),
    ("stop_demand.py", "[50, 25, 75], axis=0", "[50, 10, 90], axis=0", SD),
    ("stop_demand.py", "priority_days.period_median(speeds[night])", "priority_days.period_median(speeds[~night])", SD),
    ("stop_demand.py", "np.maximum(boardings * a.board_s, alightings * a.alight_s)", "(boardings * a.board_s + alightings * a.alight_s)", SD),
    ("stop_demand.py", "return dwell, dwell + a.clearance_s", "return dwell, dwell", SD),
    ("stop_demand.py", "entered, left = t, np.maximum(t + s, left)", "entered, left = t, t + s", SD),
    ("stop_demand.py", "full = behind & (place == berths)", "full = behind & (place > berths)", SD),
    ("stop_demand.py", "place = np.where(behind & ~full, place + 1, 1)", "place = np.where(~full, place + 1, 1)", SD),
    ("stop_demand.py", "t = np.maximum(x, entered)", "t = x", SD),
    ("stop_demand.py", "np.where(loads >= most, 1.0, share)", "share", SD),
    ("stop_demand.py", "lookup[FULL_COLUMNS[berths]], right=1.0", "lookup[FULL_COLUMNS[1]], right=1.0", SD),
    ("stop_demand.py", "headway = effective * 3600 * a.green_share / ", "headway = effective * 3600 / ", SD),
    ("stop_demand.py", "{1: 1.0, 2: a.effective_berths_2, 3: a.effective_berths_3}", "{1: 1.0, 2: 2.0, 3: 3.0}", SD),
    ("stop_demand.py", "a.green_share * dwell) / (a.cv_dwell * dwell)", "a.green_share * dwell) / dwell", SD),
    ("stop_demand.py", "use = t.terminal_share < a.terminal_share_limit", "use = t.terminal_share <= a.terminal_share_limit", SD),
    ("stop_demand.py", "out.append((min(max(k[\"preds\"][-1][1], k[\"lo\"]), k[\"hi\"]), ", "out.append((k[\"lo\"] + (k[\"hi\"] - k[\"lo\"]) / 2, ", SD),
    ("stop_demand.py", "zip(ks, due[-len(ks):])", "zip(ks, due[:len(ks)])", SD),
    ("stop_demand.py", "out += [(max(eta, k[\"lo\"]), ", "out += [(eta, ", SD),
    ("stop_demand.py", "(b - a).total_seconds() > max_gap_s", "(b - a).total_seconds() >= max_gap_s", SD),
    ("stop_demand.py", "<= a - dt.timedelta(seconds=cut_s)", "<= a", SD),
    ("stop_demand.py", "            m += dt.timedelta(minutes=int(m < start))\n", "", SD),
    ("stop_demand.py", "p = (min(hi, nxt) - max(lo, m)) / (hi - lo)", "p = 0.5", SD),
    ("stop_demand.py", "np.timedelta64(SAME_MINUTE_S, \"s\"), side=\"right\")", "np.timedelta64(SAME_MINUTE_S, \"s\"), side=\"left\")", SD),
    ("stop_demand.py", "m = m[m.minute.dt.hour < MORNING_END_HOUR].reset_index(drop=True)", "m = m.reset_index(drop=True)", SD),
    ("stop_demand.py", "if p.is_dir() and (last is None or p.name <= last)]", "if p.is_dir()]", SD),
    ("stop_demand.py", "half = m.minute.dt.hour * 2 + (m.minute.dt.minute >= 30)", "half = m.minute.dt.hour", SD),
    ("stop_demand.py", "two=m.buses >= 2, three=m.buses >= 3", "two=m.buses >= 1, three=m.buses >= 3", SD),
    ("stop_demand.py", "or not np.isfinite(low) or low <= 0:", "or not np.isfinite(low) or low < 0:", SD),
    ("stop_demand.py", "return \"agrees\" if tau >= 0.5 else \"partly\"", "return \"agrees\" if tau > 0.5 else \"partly\"", SD),
    ("stop_demand.py", "y = share(rng.integers(0, days, days))[s]", "y = everyone[s]", SD),
    ("stop_demand.py", "s = rng.integers(0, stops, stops)", "s = np.arange(stops)", SD),
    ("stop_demand.py", "isin(days[i::2])", "isin(days[i * (len(days) // 2):][:len(days) // 2])", SD),
    ("stop_demand.py", "            if last is None or d.isoformat() <= last]", "            if True]", SD),
    ("stop_demand.py", "select max(YEAR_MONTH) from stop_volume", "select min(YEAR_MONTH) from stop_volume", SD),
    ("stop_demand.py", "DAY_TYPE = 'WEEKDAY' and ", "", SD),
    ("stop_demand.py", "return None if isinstance(x, float) and not math.isfinite(x) else x", "return x", SD),
    ("stop_demand.py", "t, plain = demand_table(net), demand_table(net, always=True)", "t, plain = demand_table(net), demand_table(net)", SD),
    ("stop_demand.py", "t[\"volume_flag\"] = flag.reindex(t.index).fillna(\"not tested\")", "t[\"volume_flag\"] = flag.reindex(t.index).fillna(\"none\")", SD),
    # Collector and speed cache.
    ("collect.py", "if len(p) < PAGE:", "if not p:", CO),
    ("collect.py", 'if r.status_code >= 400 and "quota" in r.text.lower():', "if False:", CO),
    ("collect.py", "    os.replace(tmp, path)\n", "", CO),
    ("collect.py", "(int(epoch // every) + 1) * every", "round(epoch / every) * every", CO),
    # GitHub Actions collector: Singapore weekday mornings only, no public holidays, quota backoff.
    ("collect.py", "if t.date() in holidays:", "if False:", CO),
    ("collect.py", "return now.astimezone(SGT).replace(tzinfo=None) if now.tzinfo else now", "return now.replace(tzinfo=None)",
     CO),
    ("collect.py", "if t.weekday() >= 5:", "if t.weekday() > 5:", CO),
    ("collect.py", "if not lo <= t.time() <= end:", "if not lo <= t.time():", CO),
    ("collect.py", "return t.time() >= nlo or t.time() <= nhi", "return nlo <= t.time() <= nhi", CO),
    ("collect.py", "            time.sleep(wait)\n", "", CO),
    # Quota exhausted after the backoff is a warning and exit 0; three tries, not four.
    ("collect.py", "if isinstance(e, QuotaExceeded):", "if False:", CO),
    ("collect.py", "QUOTA_BACKOFF = (60, 120)", "QUOTA_BACKOFF = (60, 120, 240)", CO),
    # One looping job per morning: slots on the 15-minute grid, early and late starts, backups, stop at 10:00.
    ("collect.py", "k = math.ceil(max((now - start).total_seconds(), 0) / every)",
     "k = math.floor(max((now - start).total_seconds(), 0) / every)", CO),
    ("collect.py", "    while x <= until:", "    while x < until:", CO),
    ("collect.py", "(force or not near(x, step))", "(force or not near(x, step / 2))", CO),
    ("collect.py", "(force or not near(x, step))", "(not near(x, step))", CO),
    ("collect.py", "        if not near(x, step / 2):", "        if True:", CO),
    ("collect.py", "if x <= until + dt.timedelta(minutes=grace_min) and", "if x <= until and", CO),
    ("collect.py", "x = max(now.replace(second=0, microsecond=0), start)", "x = now.replace(second=0, microsecond=0)", CO),
    ("collect.py", "start - dt.timedelta(minutes=early_min) <= t < start", "False", CO),
    # Early triggers (from 04:10 SGT, because GitHub starts runs up to two hours late), the timeout bound, and night
    # runs told from morning ones by the cron that fired.
    ("collect.py", "EARLY_MIN = 150  #", "EARLY_MIN = 45  #", CO),
    ("collect.py", "EARLY_MIN = 150  #", "EARLY_MIN = 160  #", CO),
    ("collect.py", "JOB_TIMEOUT_MIN = 355  #", "JOB_TIMEOUT_MIN = 360  #", CO),
    ("collect.py", "LAST_PULL_MIN = 5  #", "LAST_PULL_MIN = 0  #", CO),
    ("collect.py", "LAST_PULL_MIN = 5  #", "LAST_PULL_MIN = 10  #", CO),
    ("collect.py", "MAX_RUN_MIN = JOB_TIMEOUT_MIN - LAST_PULL_MIN", "MAX_RUN_MIN = JOB_TIMEOUT_MIN", CO),
    ("collect.py", 'NIGHT_CRONS = ("7 13 * * *", "37 14 * * *", "13 16 * * *")',
     'NIGHT_CRONS = ("7 13 * * *", "37 14 * * *")', CO),
    ("collect.py", 'return "night" if schedule.strip() in NIGHT_CRONS else "morning"', 'return "morning"', CO),
    ("collect.py", "    if not schedule:\n        return None\n", "", CO),
    ("collect.py", 'trigger = "night" if in_night(t) else "morning"', 'trigger = "morning"', CO),
    ("collect.py", '    if trigger == "night":\n        start, until = night_of(t)', '    if False:\n        start, until = night_of(t)',
     CO),
    # The night loop: hourly 22:00-05:00, from 21:00, across midnight, capped by the job timeout like the morning.
    ("collect.py", "NIGHT_EVERY = 3600  #", "NIGHT_EVERY = 900  #", CO),
    ("collect.py", "NIGHT_EARLY_MIN = 60  #", "NIGHT_EARLY_MIN = 45  #", CO),
    ("collect.py", "d = t.date() if t.time() >= dt.time(12) else t.date() - dt.timedelta(days=1)", "d = t.date()", CO),
    ("collect.py", "if start - dt.timedelta(minutes=night_early_min) <= t <= until:", "if start <= t <= until:", CO),
    ("collect.py", "if start - dt.timedelta(minutes=night_early_min) <= t <= until:",
     "if start - dt.timedelta(minutes=night_early_min) <= t:", CO),
    ("collect.py", "            until, note = capped(until, began, max_run_min)\n            return True, start, until, f\"{t:%a",
     "            note = \"\"\n            return True, start, until, f\"{t:%a", CO),
    ("collect.py", "every=every if force else (NIGHT_EVERY if night else LOOP_EVERY)", "every=every if force else LOOP_EVERY",
     CO),
    ("collect.py", "grace=0 if night else LATE_GRACE_MIN)", "grace=LATE_GRACE_MIN)", CO),
    ("collect.py", 'day2=f"{last:%Y-%m-%d}"', 'day2=f"{first:%Y-%m-%d}"', CO),
    ("collect.py", "    return sorted(out)\n", "    return out[:1] if len(manifests) > 1 else sorted(out)\n", CO),
    ("collect.py", "for path in dict.fromkeys(pathlib.Path(m) for m in manifests):", "for path in manifests[:1]:", CO),
    ("collect.py", "if night is not None and in_night(t, night):", "if in_night(t, night or NIGHT_WINDOW):", CO),
    ("collect.py", "ok, reason = collection_window(t, holidays, night=None)", "ok, reason = collection_window(t, holidays)", CO),
    ("collect.py", "    if cap < until:\n        return cap", "    if False:\n        return cap", CO),
    ("collect.py", "began = sgt_naive(job_start) if job_start is not None else t", "began = t", CO),
    ("collect.py", "if job_start else None\n    ok, start, until, reason = loop_plan(",
     "if False else None\n    ok, start, until, reason = loop_plan(", CO),
    ("collect.py", "trigger=trigger_of(schedule), job_start=began)", "trigger=None, job_start=began)", CO),
    (COLLECT_YML, '"10 20 * * 0-4"', '"20 22 * * 0-4"', CO),
    (COLLECT_YML, '    - cron: "51 21 * * 0-4"      # 05:51 SGT: backup\n', "", CO),
    (COLLECT_YML, "timeout-minutes: 355", "timeout-minutes: 240", CO),
    (COLLECT_YML, '    - cron: "13 16 * * *"        # 00:13 SGT: night backup\n', "", CO),
    (COLLECT_YML, '--manifest "$manifest" "$manifest2"', '--manifest "$manifest"', CO),
    (COLLECT_YML, "            data/raw/speedbands/${{ steps.gate.outputs.day2 }}\n", "", CO),
    (COLLECT_YML, ' --grace "$GRACE"', "", CO),
    (COLLECT_YML, ' --schedule "$SCHEDULE"', "", CO),
    (COLLECT_YML, "          JOB_START: ${{ steps.t0.outputs.epoch }}\n", "", CO),
    ("collect.py", 'if r.get("status", "").startswith("ok")]', 'if r.get("status", "")]', CO),
    ("collect.py", "while (left := (t - clock()).total_seconds()) > 0:",
     "while (left := (t - clock()).total_seconds()) > 600:", CO),
    ("collect.py", "t + dt.timedelta(seconds=every * (iterations - 1))", "t + dt.timedelta(seconds=every * iterations)",
     CO),
    ("speed_cache.py", "np.where(band >= 8, lo + 5, (lo + hi + 1) / 2)", "np.where(band >= 8, lo + 4.5, (lo + hi + 1) / 2)",
     CO),
    ("speed_cache.py", "out[pos[pos_ok]] = v[pos_ok]", "out[pos[pos_ok]] = v[:pos_ok.sum()]", CO),
    ("speed_cache.py", 'if str(z["signature"]) == sig:', "if True:", CO),
    # Cloud rerun (23 October 2026): day folders on data-collect, inputs without the raw route files.
    ("speed_cache.py", 'd.rglob("sb_*.csv.gz")', 'd.glob("sb_*.csv.gz")', CO),
    ("cloud_inputs.py", 'pd.read_csv(path, dtype={"from_stop": str, "to_stop": str})', "pd.read_csv(path)", CI),
    ("cloud_inputs.py", "    link_dir(link, dc)\n", "    link.mkdir(parents=True, exist_ok=True)\n", CI),
    # Forecasting.
    ("forecast.py", "return counts[:, inv].astype(float)", "return np.ones((n_boot, len(inv)))", FC),
    ("forecast.py", "draws = rng.integers(0, len(u), size=(n_boot, len(u)))", "draws = rng.integers(0, len(u), size=(n_boot, 1))",
     FC),
    ("forecast.py", "d = maes - (weights @ ba) / (weights @ bc)", "d = maes", FC),
    ("forecast.py", "if off[i] <= max_offset_min and off[i] < best[pos[i]]:", "if off[i] <= max_offset_min:", FC),
    ("forecast.py", "present[t - lags + 1:t + 1].all()", "present[t]", FC),
    ("forecast.py", "    idx = idx[first == last]\n", "", FC),
    ("forecast.py", "before[-val_days:]", "before[:val_days]", FC),
    ("forecast.py", "table = np.where(np.isfinite(by_type), by_type, by_tod[None])", "table = by_tod[None] + 0 * by_type",
     FC),
    ("forecast.py", "ok = np.isfinite(true) & np.isfinite(pred)", "ok = np.isfinite(pred)", FC),
    ("forecast.py", '"mae_lo": float(np.percentile(maes, 2.5))', '"mae_lo": float(np.percentile(maes, 5))', FC),
    ("forecast.py", "(starts[:, :, None] + np.arange(block)[None, None])", "(starts[:, :, None] + 0 * np.arange(block)[None, None])",
     FC),
    ("forecast.py", "for a, b in ((src, dst), (dst, src)):", "for a, b in ((src, dst),):", FC),
    ("forecast.py", "if np.hypot(*(end[j] - start[i])) < tol_m:", "if False:", FC),
    ("forecast.py", 'cols[f"lag{k}"] = X[idx - k].ravel()', 'cols[f"lag{k}"] = X[idx + k].ravel()', FC),
    ("forecast_gnn.py", "out.append(last[i:i + batch, :, None] + d * scale)", "out.append(d * scale)", FC),
    ("forecast_gnn.py", "val = 1.0 / deg[src]", "val = np.ones(len(src), dtype=np.float32)", FC),
    ("forecast_gnn.py", "x = torch.sparse.mm(a, x) if a.is_sparse else a @ x", "x = x", FC),
    # Safety brief.
    ("safety.py", "stats.chi2.ppf(alpha / 2, 2 * k) / 2", "stats.chi2.ppf(alpha / 2, 2 * k + 2) / 2", SF),
    ("safety.py", "scale = e2 / e1", "scale = e1 / e2", SF),
    ("safety.py", 'first_seen=("polled_at", "min")', 'first_seen=("polled_at", "max")', SF),
    ("safety.py", "t = np.clip(((p - a) * ab).sum(1) / np.where(L2 > 0, L2, 1), 0, 1)",
     "t = ((p - a) * ab).sum(1) / np.where(L2 > 0, L2, 1)", SF),
    ("safety.py", "float(seg_len[on_bus].sum() / seg_len.sum())", "float(on_bus.mean())", SF),
    ("safety.py", "ok = np.isfinite(dist) & (dist <= SNAP_M)", "ok = np.isfinite(dist)", SF),
    # Finance model and workbook.
    ("finance.py", "idx = np.ceil(np.round(km - 3.2, 1) - 1e-9)", "idx = np.floor(np.round(km - 3.2, 1))", FI),
    ("finance.py", "_, _, cls, km = min(cand)", "_, _, cls, km = max(cand)", FI),
    ("finance.py", "    if last <= first:\n        last += 1440  # last bus after midnight\n", "", FI),
    ("finance.py", "d.weekday() < 5 and d not in HOLIDAYS_2026", "d.weekday() < 5", FI),
    ("finance_model.py", "comb = np.clip(np.ceil(np.round(km - 3.2, 1) - 1e-9), 0, N_BANDS - 1)",
     "comb = np.clip(np.floor(np.round(km - 3.2, 1)), 0, N_BANDS - 1)", FI),
    ("finance_model.py", 'senior * (c["senior"] + c["pwd"]) / c["senior"]', "senior", FI),
    ("finance_model.py", 'factor = 1 - a["transfer_share"] * rebate / mean_adult', 'factor = 1 - a["transfer_share"]', FI),
    ("finance_model.py", "level = full * (1 + 95 / 365 * step)", "level = full * (1 + step)", FI),
    ("finance_model.py", "more = float((rides * (adult < f)).sum() / rides.sum())",
     "more = float((rides * (adult > f)).sum() / rides.sum())", FI),
    ("finance_workbook.py", '"=1-transfer_share*rebate/mean_adult"', '"=1-transfer_share"', FI),
    ("finance_workbook.py", "{comb}+1))", "{comb}+2))", FI),
    ("finance_workbook.py", 'ws.cell(rr, 2, f"=H{rr - 1}*(1+95/365*{step})")', 'ws.cell(rr, 2, f"=H{rr - 1}*(1+{step})")', FI),
    ("finance_workbook.py", '"=fy25_fare*1000000+old_days/365*fre2025_inc*bus_share"',
     '"=fy25_fare*1000000+old_days/365*fre2025_inc"', FI),
    ("finance_workbook.py", "feeder_now = f\"({blend_feeder('now')})\" if i == 0 else \"0\"", 'feeder_now = "0"', FI),
    # Bus Arrival collector: paced calls, quota backoff, window.
    ("busarrival.py", "lines, gap, t0 = [], period / len(stops), clock()", "lines, gap, t0 = [], 0, clock()", BA),
    ("busarrival.py", "self.period = min(self.period * 2, self.max)", "self.period = self.period", BA),
    ("busarrival.py", "if r.status_code == 429 or (", "if (", BA),
    ("busarrival.py", "for s in stops[i + 1:]]", "for s in []]", BA),
    ("busarrival.py", "if t.date() in holidays:", "if False:", BA),
    ("busarrival.py", "if self.clean >= self.recover and self.period > self.base:", "if False:", BA),
    ("busarrival.py", "            sleep(pause)\n", "", BA),
    # Bus Arrival: early triggers and the timeout bound.
    ("busarrival.py", "EARLY_MIN = 150  #", "EARLY_MIN = 45  #", BA),
    ("busarrival.py", "EARLY_MIN = 150  #", "EARLY_MIN = 160  #", BA),
    ("busarrival.py", "JOB_TIMEOUT_MIN = 355  #", "JOB_TIMEOUT_MIN = 360  #", BA),
    ("busarrival.py", "FINISH_MIN = 5   #", "FINISH_MIN = 0   #", BA),
    ("busarrival.py", "MAX_RUN_MIN = JOB_TIMEOUT_MIN - FINISH_MIN", "MAX_RUN_MIN = JOB_TIMEOUT_MIN", BA),
    ("busarrival.py", "    until = min(until, cap)\n", "", BA),
    ("busarrival.py", "cap = sgt(job_start or now)", "cap = sgt(now)", BA),
    ("busarrival.py", "if job_start else None\n    start, until, reason = window(now, job_start=began)",
     "if False else None\n    start, until, reason = window(now, job_start=began)", BA),
    (BUSARRIVAL_YML, '"15 20 * * 0-4"', '"0 22 * * 0-4"', BA),
    (BUSARRIVAL_YML, "timeout-minutes: 355", "timeout-minutes: 260", BA),
    (BUSARRIVAL_YML, '          if [ "$DRY_RUN" = true ]; then echo "dry run: would poll $START to $UNTIL SGT"; exit 0; fi\n',
     "", BA),
    (BUSARRIVAL_YML, '--job-start "$JOB_START"', "", BA),
    # Bus Arrival inference and metrics.
    ("busarrival_analysis.py", 'if trk["how"] == "active" and e["monitored"] == 1 and e["eta"] <= t:',
     'if trk["how"] == "active" and e["eta"] <= t:', BA),
    ("busarrival_analysis.py", 'if (trk["last"] - t).total_seconds() <= GONE_SLACK_S:', "if True:", BA),
    ("busarrival_analysis.py", "        cost += IMPLAUSIBLE_S * ", "        cost += 0 * ", BA),
    ("busarrival_analysis.py", "if pairs else NO_MATCH_S", "if pairs else 0", BA),
    ("busarrival_analysis.py", "if t_prev is not None and (t - t_prev).total_seconds() > MAX_GAP_S:", "if False:", BA),
    ("busarrival_analysis.py", '"error_s": (mid - eta).total_seconds()', '"error_s": (eta - mid).total_seconds()', BA),
    ("busarrival_analysis.py", 'mid = trk["lo"] + (trk["hi"] - trk["lo"]) / 2', 'mid = trk["hi"]', BA),
    ("busarrival_analysis.py", "pd.cut(p.horizon_min, BINS, right=False, labels=BIN_LABELS)",
     "pd.cut(p.horizon_min, BINS, right=True, labels=BIN_LABELS)", BA),
    ("busarrival_analysis.py", "sd_min=lambda s: s.std(ddof=1)", "sd_min=lambda s: s.std(ddof=0)", BA),
    ("busarrival_analysis.py", 'h["bunched"] = h.headway_min < fraction * h.reference_min',
     'h["bunched"] = h.headway_min <= fraction * h.reference_min', BA),
    ("busarrival_analysis.py", 'h["reference_min"] = sched.fillna(med)', 'h["reference_min"] = sched', BA),
    ("busarrival_analysis.py", "if 6 * 60 + 30 <= m <= 8 * 60 + 30:", "if 6 * 60 + 30 <= m < 8 * 60 + 30:", BA),
    ("busarrival_analysis.py", """            if kind == "break":
                last = None""", """            if kind == "break":
                pass""", BA),
    ("busarrival_analysis.py", "            for svc in seen:", "            for svc in listed:", BA),
    ("busarrival_analysis.py", "if best_cost is None or cost < best_cost:", "if best_cost is None or cost <= best_cost:", BA),
    ("busarrival_analysis.py", "r = r[r.n >= min_n].copy()", "r = r.copy()", BA),
    ("busarrival_analysis.py", 'if x.get("status") == "ok" and x.get("t") and not blank(x):',
     'if x.get("status") == "ok" and x.get("t"):', BA),
    ("busarrival_analysis.py", "                if eta > horizon_end:", "                if False:", BA),
    # Review fixes of November 2026: a gap after an arrived bus breaks the headways (the fix of PR #2), the end margin
    # applies to every unbroken run of answers (every morning), the answer-gap measure behind
    # max_answer_gap_in_headway_s looks back to the answer before the first arrival, and tied priority losses are
    # ordered by stop code.
    ("busarrival_analysis.py", 'if not any(trk["how"] == "active" for trk in active):', "if not active:", BA),
    ("busarrival_analysis.py", "horizon_end = ends[bisect.bisect_left(ends, trk[\"hi\"])] - ", "horizon_end = ends[-1] - ", BA),
    ("busarrival_analysis.py", "if (b - a).total_seconds() > MAX_GAP_S]", "if (b - a).total_seconds() >= MAX_GAP_S]", BA),
    ("busarrival_analysis.py", "i = max(bisect.bisect_left(times, first) - 1, 0)", "i = bisect.bisect_left(times, first)", BA),
    ("priority.py", 'sort_values(["bus_h_lost_per_h", "from_stop", "to_stop"],\n'
     '                                                              ascending=[False, True, True], kind="mergesort")',
     'sort_values("bus_h_lost_per_h", ascending=False)', ["test_priority_review.py"]),
    # Road layout at stops: set-back rule, following the kerb, lanes, paint, position, signals, and the check by eye.
    ("stop_layout.py", "BAY_DEPTH = 2.0\n", "BAY_DEPTH = 1.6\n", SL),
    ("stop_layout.py", "BAY_DEPTH = 2.0\n", "BAY_DEPTH = 2.6\n", SL),
    ("stop_layout.py", "BUS_WIDTH, BAY_LENGTH = 2.6, 12.0", "BUS_WIDTH, BAY_LENGTH = 2.6, 4.0", SL),
    ("stop_layout.py", "LONGEST_BAY = 50.0 ", "LONGEST_BAY = 500.0 ", SL),
    ("stop_layout.py", "MAX_ROOM = 110.0 ", "MAX_ROOM = 1100.0 ", SL),
    ("stop_layout.py", "width = left - right; out = ", "width = left + right; out = ", SL),
    ("stop_layout.py", "if v is not me and sides >= 8 and not best_window", "if False and not best_window", SL),
    ("stop_layout.py", 'if not bay["runs_into_side_road"]:\n', "if True:\n", SL),
    ("stop_layout.py", ">= need / 2:\n        return None", ">= -99:\n        return None", SL),
    ("stop_layout.py", "back = x >= 0.75 * np.nanmax(x)", "back = x >= 0", SL),
    ("stop_layout.py", "ok[i:j] = j - i <= gap", "ok[i:j] = True", SL),
    ("stop_layout.py", 'if w["step_before_m"] >= BAY_DEPTH > w["step_after_m"] and half(w, "step_before_m"):', "if False:", SL),
    ("stop_layout.py", 'if w["step_after_m"] >= BAY_DEPTH > w["step_before_m"] and half(w, "step_after_m"):', "if False:", SL),
    ("stop_layout.py", 'max(need, 0.6 * bay["set_back_m"])', "need", SL),
    ("stop_layout.py", 'if out["set_back_m"] >= BAY_DEPTH:', "if False:", SL),
    ("stop_layout.py", "POLE_REACH = 10.0 ", "POLE_REACH = 100.0 ", SL),
    ("stop_layout.py", "[p for p in stands if p is not None] or [pt]", "[pt]", SL),
    ("stop_layout.py", 'else (kerb, "kerb only") if not paint else ("unclear", "kerb and paint disagree")', 'else (kerb, "kerb only")', SL),
    ("stop_layout.py", 'return (paint, "paint only") if paint else', "return", SL),
    ("stop_layout.py", "cost = abs(x - steady) + 0.06 * gap", "cost = 0.06 * gap", SL),
    ("stop_layout.py", "return c if floor is None else c[c > floor[q - lo]]", "return c", SL),
    ("stop_layout.py", "+ 5 * np.sum((c > min(b, p) + 0.5)", "+ 0 * np.sum((c > min(b, p) + 0.5)", SL),
    ("stop_layout.py", "+ 3 * np.isinf(a)", "- 30 * np.isinf(a)", SL),
    ("stop_layout.py", "(half < length) & (area / np.maximum(half, 1e-6) < width)", "(half < length)", SL),
    ("stop_layout.py", "(half < length) & (area / np.maximum(half, 1e-6) < width)", "(area / np.maximum(half, 1e-6) < width)", SL),
    ("stop_layout.py", "same = np.flatnonzero(piece[1:] == piece[:-1])", "same = np.arange(len(piece) - 1)", SL),
    ("stop_layout.py", "np.sign(h[:, 0] * r[:, 1] - h[:, 1] * r[:, 0]) * np.hypot", "np.sign(h[:, 1] * r[:, 0] - h[:, 0] * r[:, 1]) * np.hypot", SL),
    ("stop_layout.py", '["E", "F", "H", "K"] if two_way else ["E", "F"]', '["E", "F", "H", "K"] if two_way else []', SL),
    ("stop_layout.py", '& long_enough[cross["src"][keep].astype(int)]', "", SL),
    ("stop_layout.py", "c = c[(c < L - 1.8) & (c > lim + 1.8)]", "c = c[(c > lim + 1.8)]", SL),
    ("stop_layout.py", "elif np.isnan(R) or (two_way and L - R > 5.5):", "elif np.isnan(R):", SL),
    ("stop_layout.py", "& (off >= 2.3) & (off <= 5.4)", "& (off >= 0) & (off <= 5.4)", SL),
    ("stop_layout.py", 'keep = np.isin(cross["code"], [*BUS_LANE, GUIDE]) & ~np.isin(cross["src"], list(skip))',
     'keep = np.isin(cross["code"], [*BUS_LANE, GUIDE])', SL),
    ("stop_layout.py", "np.isin(here, list(BROKEN)).mean() > 0.5", "np.isin(here, list(BROKEN)).mean() > 5", SL),
    ("stop_layout.py", '"Q": "full-day", ', '"Q": "normal", ', SL),
    ("stop_layout.py", "    if abs(a) <= window:\n", "    if True:\n", SL),
    ("stop_layout.py", "<= touch:\n", "<= -1:\n", SL),
    ("stop_layout.py", 'one = "S" if "S" in codes else', "one =", SL),
    ("stop_layout.py", 'elif one == "S" and size < 5', "elif False and size < 5", SL),
    ("stop_layout.py", 'c.sort_values(["kind", "line", "gap", "stop"])', 'c.sort_values(["kind", "line", "gap", "stop"], ascending=False)', SL),
    ("stop_layout.py", '"no number" if v in ("NIL", "NA")', '"no" if v in ("NIL", "NA")', SL),
    ("stop_layout.py", 'if v in ("", "0", "UNK", "NONE", "NAN")', 'if v in ("", "UNK", "NONE", "NAN")', SL),
    ("stop_layout.py", "np.where(left, 0, 6 + dist)", "0", SL),
    ("stop_layout.py", "+ 10 * (1 - agree)", "", SL),
    ("stop_layout.py", "if turn <= 60 and c < cost:", "if c < cost:", SL),
    ("stop_layout.py", "if f is not None and not B.taken(ctx, code, f):", "if f is not None:", SL),
    ("stop_layout.py", "if 10 < abs(s[1]) <= 150 and A.at_feature(ctx) is None:", "if False:", SL),
    ("stop_layout.py", "(0.5 if two else -7) <= mid <= 9", "-30 <= mid <= 30", SL),
    ("stop_layout.py", "d1 - d0 >= 2.4 and", "", SL),
    ("stop_layout.py", "return len(set(self.v[i][~self.service[self.w[i]]]) | set(self.u[j][~self.service[self.w[j]]]))", "return len(set(self.v[i]) | set(self.u[j]))", SL),
    ("stop_layout.py", "(line if -5 <= line - d <= 60 else d) <= NEAR_JUNCTION", "d <= NEAR_JUNCTION", SL),
    ("stop_layout.py", "NEAR_JUNCTION = 75.0 ", "NEAR_JUNCTION = 40.0 ", SL),
    ("stop_layout.py", "strip / n > (5.5 if n == 1 else 7.0)", "strip / n > 99", SL),
    ("stop_layout.py", "zip(at[on_road], tagged.tags[on_road])", "zip(at, tagged.tags)", SL),
    ("stop_layout.py", "np.r_[self.d_pole, d[np.abs(s) <= 60]]", "np.r_[self.d_pole]", SL),
    ("stop_layout.py", "if c is not None and c[1] < -1:", "if c is not None:", SL),
    ("stop_layout.py", "np.nan_to_num(2.4 - own, nan=-np.inf), jump=4.0", "None, jump=4.0", SL),
    ("stop_layout.py", "if wraps and not has and any(painted):", "if False:", SL),
    ("stop_layout.py", "if wraps and not has and any(painted):", "if not has and any(painted):", SL),
    ("stop_layout.py", "WIDEST_ROAD = 40.0 ", "WIDEST_ROAD = 30.0 ", SL),
    ("stop_layout.py", "        if span:  ", "        if False:  ", SL),
    ("stop_layout.py", 'if seen and self.sb["kerb_type"] != "bay" else None', "if False else None", SL),
    ("stop_layout.py", 'if seen and self.sb["kerb_type"] != "bay" else None', "if seen else None", SL),
    ("stop_layout.py", "self.offsets, start=old[1])", "self.offsets)", SL),
    ("stop_layout.py", '(1.0, 6.0) if code[i] == "S" else (1.4, 5.2)', "(1.4, 5.2)", SL),
    ("stop_layout.py", '(1.0, 6.0) if code[i] == "S" else (1.4, 5.2)', "(1.0, 6.0)", SL),
    ("stop_layout.py", 'deep >= (1.0 if one == "S" else 1.8)', "deep >= 1.8", SL),
    ("stop_layout.py", "np.nanpercentile(off, 90) <= 1.0:", "np.nanpercentile(off, 90) <= 9.0:", SL),
    ("stop_layout.py", "min(6.5, strip + 0.5) if strip == strip else 5.0", "5.0", SL),
    ("stop_layout.py", "min(6.5, strip + 0.5) if strip == strip else 5.0", "6.5", SL),
    ("stop_layout.py", "min(6.5, strip + 0.5) if strip == strip else 5.0", "strip + 0.5", SL),
    ("stop_layout.py", "edge = np.fmin(edge, mouth) ", "pass ", SL),
    ("stop_layout.py", " or n == 1 and osm_lanes >= 3)", ")", SL),
    ("stop_layout.py", ">= 0.3 * len(np.unique(q[on]))", ">= 1.3 * len(np.unique(q[on]))", SL),
    ("stop_layout.py", 'better = b["agree"] > a["agree"] if with_routes and against else', "better = False if with_routes and against else", SL),
    ("stop_layout.py", "own = own if np.ptp(own) >= 5 else x ", "own = x ", SL),
    ("stop_layout.py", "np.nanmedian(near) >= 2.0", "np.nanmedian(near) >= -2.0", SL),
    ("stop_layout_check.py", "& ~t.stop.map(sl.is_development) & ~t.stop.isin(list(used))].copy()", "& ~t.stop.isin(list(used))].copy()", SL),
    ("stop_layout_check.py", "& ~t.stop.map(sl.is_development) & ~t.stop.isin(list(used))].copy()", "& ~t.stop.map(sl.is_development)].copy()", SL),
    ("stop_layout_check.py", "est = float((W * p).sum())", "est = float(p.mean())", SL),
    ("stop_layout_check.py", "c = p + z * z / 2 / n", "c = p", SL),
    ("stop_layout_check.py", "a, b = e[bay & ~yellow], e[yellow & ~bay]", "a, b = e[bay], e[yellow]", SL),
    ("stop_layout_check.py", 'd = d[d.label != "cannot tell"].copy()', "d = d.copy()", SL),
    ("stop_layout_check.py", 'ok = (e[col] == "bay") == e.bay', "ok = e[col] == e.label", SL),
    # Extra facts per stop (stop_facts.py): bay exit, room, yellow boxes, banned turns, drives between stops, the junction with
    # signals, turns per stop; and the check by eye (stop_facts_check.py).
    ("stop_facts.py", "STRAIGHT = 45.0 ", "STRAIGHT = 60.0 ", SX),
    ("stop_facts.py", "STRAIGHT = 45.0 ", "STRAIGHT = 40.0 ", SX),
    ("stop_facts.py", "READ_AT, READ_OVER = 30.0, 20.0", "READ_AT, READ_OVER = 0.0, 20.0", SX),
    ("stop_facts.py", "SHARE_OFF, METRES_OFF = 0.25, 100.0", "SHARE_OFF, METRES_OFF = 0.25, 0.0", SX),
    ("stop_facts.py", "SHARE_OFF, METRES_OFF = 0.25, 100.0", "SHARE_OFF, METRES_OFF = 0.0, 100.0", SX),
    ("stop_facts.py", "return (gap > METRES_OFF) & (gap", "return (gap > METRES_OFF) | (gap", SX),
    ("stop_facts.py", "(44.0, 3), (30.0, 2)", "(46.0, 3), (32.0, 2)", SX),
    ("stop_facts.py", "JOIN_REACH, JOIN_ANGLE = 50.0, 45.0", "JOIN_REACH, JOIN_ANGLE = 80.0, 45.0", SX),
    ("stop_facts.py", "JOIN_REACH, JOIN_ANGLE = 50.0, 45.0", "JOIN_REACH, JOIN_ANGLE = 50.0, 95.0", SX),
    ("stop_facts.py", "BOX_REACH = 25.0 ", "BOX_REACH = 40.0 ", SX),
    ("stop_facts.py", "BOX_BESIDE = 5.0 ", "BOX_BESIDE = 1.0 ", SX),
    ("stop_facts.py", 'min(BOX_BESIDE, (b["to"] - b["from"]) / 2)', "BOX_BESIDE", SX),
    ("stop_facts.py", "BOX_LANE = 3.0 ", "BOX_LANE = 4.0 ", SX),
    ("stop_facts.py", 'and b["far"] >= 2.0]', "]", SX),
    ("stop_facts.py", "BOX_OPEN = 0.5 ", "BOX_OPEN = 0.95 ", SX),
    ("stop_facts.py", "KERB_BACK, LAST_BIT = 0.5, 3.0", "KERB_BACK, LAST_BIT = 0.1, 3.0", SX),
    ("stop_facts.py", "KERB_BACK, LAST_BIT = 0.5, 3.0", "KERB_BACK, LAST_BIT = 0.5, 0.0", SX),
    ("stop_facts.py", "SAME_JUNCTION, SAME_NAME = 30.0, 70.0", "SAME_JUNCTION, SAME_NAME = 60.0, 70.0", SX),
    ("stop_facts.py", "SAME_JUNCTION, SAME_NAME = 30.0, 70.0", "SAME_JUNCTION, SAME_NAME = 30.0, 40.0", SX),
    ("stop_facts.py", "SLIP_AHEAD, SLIP_LONG = 120.0, 150.0", "SLIP_AHEAD, SLIP_LONG = 20.0, 150.0", SX),
    ("stop_facts.py", "SIDE_ROAD = 45.0 ", "SIDE_ROAD = 2.0 ", SX),
    ("stop_facts.py", "ON_ROUTE, OFF_ROUTE = 0.95, 15.0", "ON_ROUTE, OFF_ROUTE = 0.1, 15.0", SX),
    ("stop_facts.py", "FAR_ROAD = 200.0 ", "FAR_ROAD = 45.0 ", SX),
    # relations and tags
    ("stop_facts.py", ' and "platform" not in role]', "]", SX),
    ("stop_facts.py", 'tags.get("restriction:bus") or tags', "tags", SX),
    ("stop_facts.py", '{"bus", "psv"} & set(', "set() & set(", SX),
    ("stop_facts.py", 'kind.startswith("only_")) for a', "False) for a", SX),
    ("stop_facts.py", 'if len(via) > 1 or not via and len(node) != 1:', "if False:", SX),
    ("stop_facts.py", 'if bus in ("yes", "designated"):', "if False:", SX),
    ("stop_facts.py", 'if bus == "no" or tag', "if tag", SX),
    ("stop_facts.py", 'return 3.0 if tag.get("highway") == "service" else 1.0', "return 1.0", SX),
    ("stop_facts.py", "if v.isdigit() and 10 <= int(v) <= 110 else", "if v.isdigit() else", SX),
    # front, room, boxes
    ("stop_facts.py", "nan=9.0) <= KERB_BACK", "nan=0.0) <= KERB_BACK", SX),
    ("stop_facts.py", "q[back[0]] + step * LAST_BIT", "q[back[0]] + LAST_BIT", SX),
    ("stop_facts.py", 'if form == "bay" and straight == straight:', "if straight == straight:", SX),
    ("stop_facts.py", 'return float(other), "outline G or L"', 'return float(other), "outline S"', SX),
    ("stop_facts.py", 'if code[i] == "N":', 'if code[i] in ("N", "Y"):', SX),
    ("stop_facts.py", "shape[:i]) <= touch)", "shape[:i]) <= -1)", SX),
    ("stop_facts.py", "if len(off) and np.ptp(x) >= 3:", "if len(off):", SX),
    ("stop_facts.py", 'elif 0 <= b["from"] - end <= BOX_REACH and', 'elif b["from"] - end <= BOX_REACH and', SX),
    ("stop_facts.py", ' and "box_past_exit_m" not in out:', ":", SX),
    ("stop_facts.py", 'if out["exit_box"] != "yes":', "if True:", SX),
    ("stop_facts.py", 'b["far"] - max(b["near"], 0.0)', 'b["far"] - b["near"]', SX),
    ("stop_facts.py", 'abs(sb["straight_m"] - row.straight_m) > 0.06', "False", SX),
    ("stop_facts.py", 'if sb["kerb_type"] != row.kerb_type or', "if", SX),
    ("stop_facts.py", 'if z["code"] != "S"])', "])", SX),
    ("stop_facts.py", "ctx.osm[code] if row.position_from", "ctx.lta[code] if row.position_from", SX),
    # the search
    ("stop_facts.py", "if r.v[f] == r.u[e] or (e, f) in self.ban", "if (e, f) in self.ban", SX),
    ("stop_facts.py", "(e, f) in self.ban or (e, f) in closed", "(e, f) in closed", SX),
    ("stop_facts.py", " or (e, f) in closed:", ":", SX),
    ("stop_facts.py", "hit = out[~to] if only else out[to]", "hit = out[to]", SX),
    ("stop_facts.py", "if only and not to.any():", "if False:", SX),
    ("stop_facts.py", "if e0 == e1 and t1 >= t0:", "if e0 == e1:", SX),
    ("stop_facts.py", "c = self.weight[r.w[f]]", "c = 1.0", SX),
    ("stop_facts.py", "if e in done or g > longest:", "if e in done:", SX),
    ("stop_facts.py", "if not only and via in rows:", "if False:", SX),
    ("stop_facts.py", '"left" if -180 < change < 0', '"left" if change < 0', SX),
    ("stop_facts.py", "(after - before + 180) % 360 - 180", "after - before", SX),
    # signals and junctions
    ("stop_facts.py", "F = sl.Frame(pts, origin)", "F = sl.Frame(sl.smooth_line(pts, step=8.0, sigma=40.0), origin)", SX),
    ("stop_facts.py", "if d1 - d0 >= 2.4 and", "if", SX),
    ("stop_facts.py", "both_halves or (0.5 if two_way(at) else -7) <= mid", "-7 <= mid", SX),
    ("stop_facts.py", 'both_halves or (0.5 if two_way(at) else -7) <= mid', "(0.5 if two_way(at) else -7) <= mid", SX),
    ("stop_facts.py", '"A4" if both_halves and code == "J" else code', "code", SX),
    ("stop_facts.py", 'k == "J" and 2 <= abs(t - s) <= 6 or ', "", SX),
    ("stop_facts.py", ' or k == "M" and 1 <= abs(t - s) <= 8', "", SX),
    ("stop_facts.py", "2 <= abs(t - s) <= 6", "0 < abs(t - s) <= 6", SX),
    ("stop_facts.py", "(dots - v < 15)", "(dots - v < 60)", SX),
    ("stop_facts.py", "(np.abs(osm - v) < 30)", "(np.abs(osm - v) < 45)", SX),
    ("stop_facts.py", "here = near + 30", "here = near + 1", SX),
    ("stop_facts.py", "near = float(x) if both or", "near = float(x) if", SX),
    ("stop_facts.py", "- ({e} if e == f else set())", "", SX),
    ("stop_facts.py", 'if n in r.signal and r.crossing.get(n) != "signals":', "if n in r.signal:", SX),
    ("stop_facts.py", 'if n in r.signal and r.crossing.get(n) != "signals":', "if False:", SX),
    ("stop_facts.py", "and not self.divides(p) or", "or", SX),
    ("stop_facts.py", "np.all(r.name[r.w[e]] == r.name[r.w[before]]) and", "True and", SX),
    ("stop_facts.py", " and not r.link[r.w[e]].any() and np.all(", " and np.all(", SX),
    ("stop_facts.py", "np.all(np.abs(r.h[e] @ r.h[before]) > np.cos(np.radians(STRAIGHT))))", "True)", SX),
    ("stop_facts.py", "if e not in used and (depot", "if (depot", SX),
    ("stop_facts.py", "or r.service[r.w[p[2]]] != r.service[r.w[p[3]]])]; found", ")]; found", SX),
    ("stop_facts.py", "<= points[j][0] + SAME_JUNCTION], own)", "<= points[j][0] + 1], own)", SX),
    ("stop_facts.py", "if end in seen or r.service[r.w[k]] and k not in way.edges:", "if end in seen or r.service[r.w[k]]:", SX),
    ("stop_facts.py", "found = any(n in r.signal for _, n, _ in met)", "found = False", SX),
    ("stop_facts.py", 'found = any(c in ("A4", "A8") for _, c in', "found = any(False for _, c in", SX),
    ("stop_facts.py", "if self.controlled([p for p in way.met", "if True or ([p for p in way.met", SX),
    ("stop_facts.py", "line = line if line <= points[i][0] + 5 else early", "line = line", SX),
    ("stop_facts.py", "for k, p in enumerate(points if slips else []):", "for k, p in enumerate([]):", SX),
    ("stop_facts.py", '"line": p[0] + past["line"]', '"line": p[0]', SX),
    ("stop_facts.py", "if abs(change) <= 180 - STRAIGHT:", "if True:", SX),
    ("stop_facts.py", "elif end == r.v[k]:", "else:", SX),
    # drives and sums per stop
    ("stop_facts.py", "and share(other, ways) >= ON_ROUTE and", "and", SX),
    ("stop_facts.py", 'and not off_the_table(found(other)["drive_m"], t):', "and True:", SX),
    ("stop_facts.py", 'row["turn"] = row["turn"] if fits else "unknown"', "pass", SX),
    ("stop_facts.py", "OFF_ROUTE * reach); router.weight = base", "OFF_ROUTE * reach)", SX),
    ("stop_facts.py", 'or r.tags[r.w[k]]["two_way"]:\n                continue\n            came', "or False:\n                continue\n            came", SX),
    ("stop_facts.py", "if k == own or r.u[k]", "if r.u[k]", SX),
    ("stop_facts.py", 'c.loc[turning & (c.signals_m > c.line_m + SAME_JUNCTION), "turn"] = "none"', "pass", SX),
    ("stop_facts.py", 'c.turn.where(c.next_stop.notna(), "none")', "c.turn", SX),
    ("stop_facts.py", "signals_m.min(); c[", "signals_m.max(); c[", SX),
    ("stop_facts.py", "key=by_number)))\n    here", ")))\n    here", SX),
    ("stop_facts.py", 'out["on_route"] = g.on_route.min()', 'out["on_route"] = g.on_route.max()', SX),
    ("stop_facts.py", "* 1000).round())", "* 100).round())", SX),
    ("stop_facts.py", "= line - out.front_m, out.line_m - out.front_m", "= line - out.front_m, out.line_m", SX),
    ("stop_facts.py", "= line - out.front_m, out.line_m - out.front_m", "= line, out.line_m - out.front_m", SX),
    ("stop_facts.py", "if out.line_m.isna()[code] else None", "if False else None", SX),
    ("stop_facts.py", "nearer = near < line.fillna(np.inf) - 10", "nearer = near < 0", SX),
    ("stop_facts.py", "out.line_m.where(~same, line)", "out.line_m.where((out.line_m - line).abs() > 10, line)", SX),
    # the check by eye
    ("stop_facts_check.py", "rest = t.drop(first.index)", "rest = t", SX),
    ("stop_facts_check.py", 'sort_values(["from_stop", "to_stop", "turn", "services"])', "copy()", SX),
    ("stop_facts_check.py", 'told = d[d.label != "cannot tell"]; out = {', "told = d; out = {", SX),
    ("stop_facts_check.py", 'told = d[d.label != "cannot tell"]; same = ', "told = d; same = ", SX),
    ("stop_facts_check.py", "else order(TURNS); more = []", "else rest_ if False else t.drop(first.index); more = []", SX),
    ("stop_facts_check.py", '(told.exit_box == "yes") == (told.label == "yes")', "told.exit_box == told.label", SX),
    ("stop_facts_check.py", 'told[told.part == "random"]', "told", SX),
    ("stop_facts_check.py", "sf.movement(sf.turned(x, y))", "sf.movement(y - x)", SX),
    # The stop screen (stop_screen.py) on made-up stops: every rule, how sure a flag is, measures, checks; and the check by eye.
    # test_stop_screen_results.py is not run here: it compares whole files and would hide a gap in the tests of the rules.
    ("stop_screen.py", "if r.place != \"street\":", "if False:", SG),
    ("stop_screen.py", "if r.status != \"ok\":", "if False:", SG),
    ("stop_screen.py", "if not known(r.buses_am_per_h):\n        return \"not", "if False:\n        return \"not", SG),
    ("stop_screen.py", "r.terminal_share >= R[\"terminal_share\"]", "r.terminal_share > R[\"terminal_share\"]", SG),
    ("stop_screen.py", "return max((r.buses_am_per_h, \"morning\"), (r.buses_pm_per_h, \"evening\")", "return min((r.buses_am_per_h, \"morning\"), (r.buses_pm_per_h, \"evening\")", SG),
    ("stop_screen.py", "return r.bus_lane in (\"normal\", \"full-day\")", "return r.bus_lane != \"none\"", SG),
    ("stop_screen.py", "return known(r.right_services)", "return right_buses(r) > 0", SG),
    ("stop_screen.py", "return max(r.turn_right_am_per_h, r.turn_right_pm_per_h)", "return r.turn_right_pm_per_h", SG),
    ("stop_screen.py", "return max(r.turn_unknown_am_per_h, r.turn_unknown_pm_per_h)", "return r.turn_unknown_am_per_h", SG),
    ("stop_screen.py", "if room >= R[f\"fits_{n}_from\"]", "if room > R[f\"fits_{n}_from\"]", SG),
    ("stop_screen.py", "if n >= R[f\"asks_{k}_from\"]", "if n > R[f\"asks_{k}_from\"]", SG),
    ("stop_screen.py", "max(r.deep_length_m - R[\"standard_tapers\"], 0.0)", "r.deep_length_m", SG),
    ("stop_screen.py", "r.stop_form == \"in-lane\" or r.give_way_box == YES", "r.give_way_box == YES", SG),
    ("stop_screen.py", "r.give_way_box == YES or r.give_way_line == YES or has_bus_lane(r):", "r.give_way_box == YES or has_bus_lane(r):", SG),
    ("stop_screen.py", "r.give_way_line == YES or has_bus_lane(r):", "r.give_way_line == YES:", SG),
    ("stop_screen.py", "if r.stop_form != \"bay\":\n        return UNKNOWN", "if r.stop_form != \"bay\":\n        return NO", SG),
    ("stop_screen.py", "if r.exit_box != NO:", "if False:", SG),
    ("stop_screen.py", ".get(r.stop_form, [\"bay\", \"inlane\"])", ".get(r.stop_form, [\"bay\"])", SG),
    ("stop_screen.py", "gap = r.junction_gap_m; line = ", "gap = r.signal_gap_m; line = ", SG),
    ("stop_screen.py", "before {line}.\" if gap >= 0 else", "before {line}.\" if True else", SG),
    ("stop_screen.py", "'No bus is known to turn' if lost_way(r) > 0 else 'No scheduled bus turns'", "'No scheduled bus turns'", SG),
    ("stop_screen.py", "{1: \"1_berth\", 2: \"2_berths\"}.get(places, \"3_berths\")", "{1: \"1_berth\"}.get(places, \"2_berths\")", SG),
    ("stop_screen.py", "{1: \"1_berth\", 2: \"2_berths\"}.get(places, \"3_berths\")", "{2: \"2_berths\"}.get(places, \"3_berths\")", SG),
    ("stop_screen.py", "(n, 0.0 if n == 0 else share)", "(n, share)", SG),
    ("stop_screen.py", "s >= R[\"full_share\"] for s in shares)", "s > R[\"full_share\"] for s in shares)", SG),
    ("stop_screen.py", "(True if places <= 3 else None)", "True", SG),
    ("stop_screen.py", "None if any(not known(s) for s in shares) else False", "False", SG),
    ("stop_screen.py", "return r.stop_form != \"in-lane\" and asked(", "return asked(", SG),
    ("stop_screen.py", "asked(busier(r)[0], R) > places, estimate", "asked(busier(r)[0], R) >= places + 2, estimate", SG),
    ("stop_screen.py", "        if not table and estimate is False:                      #", "        if not table:                      #", SG),
    ("stop_screen.py", "if r.stop_form == \"bay\" else math.nan, \"share\"", "if True else math.nan, \"share\"", SG),
    ("stop_screen.py", "v[1][1] if most else v[1][0] * v[1][1])", "v[1][1])", SG),
    ("stop_screen.py", "    if not table and estimate is None:\n        what", "    if False:\n        what", SG),
    ("stop_screen.py", "\"strong\" if table and estimate else", "\"strong\" if table or estimate else", SG),
    ("stop_screen.py", "if not (known(r.speed_am_kmh) and known(r.speed_night_kmh)):", "if not known(r.speed_am_kmh):", SG),
    ("stop_screen.py", "return UNKNOWN, \"There are no traffic speeds", "return NO, \"There are no traffic speeds", SG),
    ("stop_screen.py", "r.speed_night_kmh - r.speed_am_kmh < R[\"slow_by\"]", "r.speed_night_kmh - r.speed_am_kmh <= R[\"slow_by\"]", SG),
    ("stop_screen.py", " or not r.speed_am_q3_kmh < r.speed_night_kmh:", ":", SG),
    ("stop_screen.py", "-R[\"lane_reach\"] <= r.bus_lane_ends_m <= 0", "-R[\"lane_reach\"] <= r.bus_lane_ends_m", SG),
    ("stop_screen.py", "0 <= r.bus_lane_starts_m <= R[\"lane_reach\"]", "r.bus_lane_starts_m <= R[\"lane_reach\"]", SG),
    ("stop_screen.py", "n * (60 / r.speed_am_kmh - 60 / r.speed_night_kmh)", "(60 / r.speed_am_kmh - 60 / r.speed_night_kmh)", SG),
    ("stop_screen.py", "r.osm_gap_m > R[\"pole_gap\"]:", "r.osm_gap_m >= R[\"pole_gap\"]:", SG),
    ("stop_screen.py", "if r.osm_same_carriageway == NO:", "if False:", SG),
    ("stop_screen.py", "form = problem != \"slow_no_bus_lane\"", "form = True", SG),
    ("stop_screen.py", "if form and r.paint_check == \"conflicts\":", "if False:", SG),
    ("stop_screen.py", "if form and r.paint_check == \"mixed\":", "if False:", SG),
    ("stop_screen.py", "if problem in (\"no_help_out\", \"too_short\") and r.stop_form == \"bay\" and known(r.set_back_m)", "if r.stop_form == \"bay\" and known(r.set_back_m)", SG),
    ("stop_screen.py", "r.box_past_exit_m < R[\"box_just_past\"]", "r.box_past_exit_m <= R[\"box_just_past\"]", SG),
    ("stop_screen.py", "if r.junction_seen != \"LTA+OSM\":", "if False:", SG),
    ("stop_screen.py", "(soft if turns_right(r) else hard).append(", "soft.append(", SG),
    ("stop_screen.py", "if r.front_from == \"stop position\":", "if False:", SG),
    ("stop_screen.py", "if short_by < R[\"near_design_distance\"]:", "if short_by <= R[\"near_design_distance\"]:", SG),
    ("stop_screen.py", "if people > R[\"people_per_bus\"] else []", "if False else []", SG),
    ("stop_screen.py", "in (\"surge\", \"drop\") else []", "in (\"surge\",) else []", SG),
    ("stop_screen.py", "fits(r.room_m + R[\"near_next_size\"], R) > places:", "fits(r.room_m, R) > places:", SG),
    ("stop_screen.py", "r.road_matched_share < R[\"speed_cover\"]:", "False:", SG),
    ("stop_screen.py", "0 < r.strip_m < R[\"pass_width\"]", "r.strip_m < R[\"pass_width\"]", SG),
    ("stop_screen.py", "if r.stop_form == \"in-lane\" and r.lanes == 1 and known(r.strip_m)", "if r.lanes == 1 and known(r.strip_m)", SG),
    ("stop_screen.py", "0 <= r.bus_lane_ends_m <= R[\"lane_reach\"]:\n        out", "r.bus_lane_ends_m <= R[\"lane_reach\"]:\n        out", SG),
    ("stop_screen.py", "if r.signal_behind_at == \"junction\" and", "if", SG),
    ("stop_screen.py", "r.signal_behind_m + (r.back_m if known(r.back_m) else 0.0)", "r.signal_behind_m", SG),
    ("stop_screen.py", "R[\"after_bay\" if r.stop_form == \"bay\" else \"after_inlane\"]", "R[\"after_bay\"]", SG),
    ("stop_screen.py", "r.front_m - (r.exit_taper_m if known(r.exit_taper_m) else R[\"exit_taper\"])\n    ahead", "r.front_m\n    ahead", SG),
    ("stop_screen.py", "(r.stop_line_ahead_m, r.crossing_m, r.front_m + r.signal_gap_m,", "(r.stop_line_ahead_m, r.front_m + r.signal_gap_m,", SG),
    ("stop_screen.py", "if known(v) and v > 0]", "if known(v)]", SG),
    ("stop_screen.py", "if not turns_right(r) else {1: \"the whole", "if False else {1: \"the whole", SG),
    ("stop_screen.py", "if r.services >= 2:", "if True:", SG),
    ("stop_screen.py", "ascending=[False] * len(by) + [True]", "ascending=[True] * (len(by) + 1)", SG),
    ("stop_screen.py", "\"near_signals\": [\"right_turning_buses_per_h\", \"buses_per_h\"]", "\"near_signals\": [\"buses_per_h\"]", SG),
    ("stop_screen.py", "np.searchsorted(y, x, \"left\") + np.searchsorted(y, x, \"right\")", "2 * np.searchsorted(y, x, \"right\")", SG),
    ("stop_screen.py", "m = 1 + z * z / n; c = p + z * z / 2 / n", "m = 1; c = p", SG),
    ("stop_screen.py", "(bays.give_way_box == YES) | (bays.give_way_line == YES)", "(bays.give_way_box == YES)", SG),
    ("stop_screen.py", "bays = k[k.stop_form == \"bay\"]", "bays = j[j.stop_form == \"bay\"]", SG),
    ("stop_screen.py", "ahead = inside[inside.gap_to_signals_m.notna()]", "ahead = inside", SG),
    ("stop_screen.py", "long = size >= R[\"hub_spaces\"]", "long = size > R[\"hub_spaces\"]", SG),
    ("stop_screen.py", "t[\"deep_length_m\"] = t.room_m\n", "t[\"deep_length_m\"] = t.straight_m if \"straight_m\" in t else 0.0\n", SG),
    ("stop_screen.py", "t.x.fillna(t.lta_x).values, t.y.fillna(t.lta_y).values", "t.lta_x.values, t.lta_y.values", SG),
    ("stop_screen.py", "if set(layout.stop) != set(facts.stop):", "if False:", SG),
    ("stop_screen.py", "if not t.stop.is_unique:", "if False:", SG),
    ("stop_screen_check.py", "~t.stop.isin(list(development)) & ", "", SG),
    ("stop_screen_check.py", " & ~t.stop.isin(list(skip))", "", SG),
    ("stop_screen_check.py", "e = t[(t.left_out == \"\") & ", "e = t[", SG),
    ("stop_screen_check.py", "pick = pick.sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)", "pick = pick.reset_index(drop=True)", SG),
    ("stop_screen_check.py", "str(v) not in (\"\", \"nan\", \"cannot tell\")}; r = pd", "str(v) not in (\"\", \"nan\")}; r = pd", SG),
    ("stop_screen_check.py", "r[\"give_way_box\"], r[\"give_way_line\"] = told[\"give_way_box\"], \"no\"", "r[\"give_way_box\"] = told[\"give_way_box\"]", SG),
    ("stop_screen_check.py", "and r.junction_gap_m == r.signal_gap_m:", "and True:", SG),
    ("stop_screen_check.py", "if \"yes\" in (r.give_way_box, r.give_way_line) else \"no\")", "if r.give_way_box == \"yes\" else \"no\")", SG),
    ("stop_screen_check.py", "- r.room_m) <= 5", "- r.room_m) <= 50", SG),
    ("stop_screen_check.py", "bool(there and seen and abs(", "bool(there and abs(", SG),
    ("stop_screen_check.py", "<= max(NEAR_M, NEAR_SHARE * abs(r.signal_gap_m))", "<= NEAR_M", SG),
    ("stop_screen_check.py", "yes = [b == a for b, a in pairs if b == ss.YES]", "yes = [True for b, a in pairs if b == ss.YES]", SG),
    # Second round of the stop screen, 25 December 2026.
    ("stop_facts.py", "if roads.tags[row][\"two_way\"]:\n            sides", "if False:\n            sides", SX),
    ("stop_facts.py", "(half, b, tag.get(\"turn:lanes:backward\"))", "(half, b, tag.get(\"turn:lanes:forward\"))", SX),
    ("stop_facts.py", "'backward' if tag.get('oneway') == '-1' else 'forward'", "'forward'", SX),
    ("stop_facts.py", "{\"right\", \"slight_right\", \"sharp_right\"} & set(lane.split(\";\"))", "\"right\" in lane", SX),
    ("stop_facts.py", "if end > junction[\"start\"] + 0.5:", "if False:", SX),
    ("stop_facts.py", "if end < min(junction[\"line\"], junction[\"start\"]) - APPROACH:", "if False:", SX),
    ("stop_facts.py", "for e, end in reversed(list(zip(way.edges, ends))):", "for e, end in zip(way.edges, ends):", SX),
    ("stop_facts.py", "text.count(\"|\") + 1, \"right_lanes\"", "text.count(\"|\"), \"right_lanes\"", SX),
    ("stop_facts.py", "c[(c.turn == \"right\") & c.approach_tag.notna()].assign", "c[c.approach_tag.notna()].assign", SX),
    ("stop_facts.py", "c[(c.turn == \"right\") & c.approach_tag.notna()].assign", "c[c.turn == \"right\"].assign", SX),
    ("stop_facts.py", "ascending=[True, False, True]).drop_duplicates", "ascending=[True, True, True]).drop_duplicates", SX),
    ("stop_screen.py", "return NO, without_box, \"\"", "return NO, YES, \"\"", SG),
    ("stop_screen.py", "return NO, without_box, \"\"", "return NO, NO, \"\"", SG),
    ("stop_screen.py", "lane = r.osm_bus_lane == YES\n", "lane = False\n", SG),
    ("stop_screen.py", "return UNKNOWN, without_box, f\"{plain}. A yellow box starts", "return YES, YES, f\"{plain}. A yellow box starts", SG),
    ("stop_screen.py", "min(max(lanes - right, 1), R[\"most_lane_changes\"])", "min(max(lanes - 1, 1), R[\"most_lane_changes\"])", SG),
    ("stop_screen.py", "min(max(lanes - right, 1), R[\"most_lane_changes\"])", "min(lanes - right, R[\"most_lane_changes\"])", SG),
    ("stop_screen.py", "min(max(lanes - right, 1), R[\"most_lane_changes\"])", "max(lanes - right, 1)", SG),
    ("stop_screen.py", "return known(r.right_lanes) and r.right_lanes > 0", "return known(r.right_lanes)", SG),
    ("stop_screen.py", "[changes(r.lanes, 1, R) if known(r.lanes) else 1]", "[changes(r.lanes, 1, R) if known(r.lanes) else 3]", SG),
    ("stop_screen.py", "return sorted({at_junction, changes(", "return sorted({changes(", SG),
    ("stop_screen.py", "return sorted({at_junction, changes(r.lanes, r.right_lanes, R) if known(r.lanes) else max(at_junction, 1)})", "return [at_junction]", SG),
    ("stop_screen.py", "return turn_lanes_known(r) and r.right_lanes >= r.approach_lanes", "return turn_lanes_known(r)", SG),
    ("stop_screen.py", "    if all_turn_right(r):\n        return f\". {f'All", "    if False:\n        return f\". {f'All", SG),
    ("stop_screen.py", "if r.junction_ways == \"straight right\" else {R[\"before_other_junction\"]}", "if \"right\" in str(r.junction_ways) else {R[\"before_other_junction\"]}", SG),
    ("stop_screen.py", "if r.junction_ways == \"straight right\" else {R[\"before_other_junction\"]}", "if False else {R[\"before_other_junction\"]}", SG),
    ("stop_screen.py", "    if gap >= need[0]:\n        if doubt:", "    if gap > need[0]:\n        if doubt:", SG),
    ("stop_screen.py", "    if gap >= need[0]:\n        if doubt:", "    if gap >= need[-1]:\n        if doubt:", SG),
    ("stop_screen.py", "        if doubt:\n            return UNKNOWN, math.nan, doubt\n        if lost", "        if False:\n            return UNKNOWN, math.nan, doubt\n        if lost", SG),
    ("stop_screen.py", "return (UNKNOWN, math.nan, doubt) if doubt else (NO, math.nan, \"\")", "return NO, math.nan, \"\"", SG),
    ("stop_screen.py", "if lost_way(r) > 0 and not turns_right(r) and gap < if_right[-1]:", "if lost_way(r) > 0 and gap < if_right[-1]:", SG),
    ("stop_screen.py", "if lost_way(r) > 0 and not turns_right(r) and gap < if_right[-1]:", "if lost_way(r) > 0 and not turns_right(r):", SG),
    ("stop_screen.py", "if lost_way(r) > 0 and not turns_right(r) and gap < if_right[-1]:", "if lost_way(r) > 0 and not turns_right(r) and gap < if_right[0]:", SG),
    ("stop_screen.py", "if lost_way(r) > 0 and not turns_right(r) and gap < if_right[-1]:", "if False:", SG),
    ("stop_screen.py", "        if gap >= need[-1]:\n            return NO", "        if gap >= need[0]:\n            return NO", SG),
    ("stop_screen.py", "return YES, need[0], f\"{where} {turn}", "return YES, need[-1], f\"{where} {turn}", SG),
    ("stop_screen.py", "turns_right(r) and len(lane_changes(r, R)) > 1), (\"whether", "turns_right(r)), (\"whether", SG),
    ("stop_screen.py", "return bool(r.signal_ahead_at == \"junction\" and", "return bool(", SG),
    ("stop_screen.py", "r.signal_gap_m < near and abs(", "r.signal_gap_m <= near and abs(", SG),
    ("stop_screen.py", "abs(r.signal_ahead_m - r.front_m - r.signal_gap_m) < 12", "True", SG),
    ("stop_screen.py", "r.junction_gap_m - r.signal_gap_m <= 25))", "r.junction_gap_m - r.signal_gap_m <= 10))", SG),
    ("stop_screen.py", "\"before_bay_t_right_side\" if r.stop_form == \"bay\" else \"before_inlane_t_right_side\"]\n    return bool", "\"before_bay_t_right_side\"]\n    return bool", SG),
    ("stop_screen.py", "seen.get(r.stop, \"not looked at\") if", "seen.get(r.stop, \"crossing only\") if", SG),
    ("stop_screen.py", "t.loc[found, \"junction_gap_m\"] = t.signal_gap_m[found]; ", "", SG),
    ("stop_screen.py", "t.loc[found, [\"right_services\", \"approach_lanes\", \"right_lanes\"]] = np.nan; ", "", SG),
    ("stop_screen.py", "t.loc[found, [c for c in t.columns if c.startswith((\"turn_right_\", \"turn_unknown_\"))]] = 0.0", "pass", SG),
    ("stop_screen.py", "(np.where(t.stop.isin(list(v)), YES, NO) for v in (b_signals, long_stops))", "(np.where(t.stop.isin(list(v)), YES, NO) for v in (long_stops, b_signals))", SG),
    ("stop_screen.py", "out[\"full\"] = max(a * b for", "out[\"full\"] = max(b for", SG),
    ("stop_screen.py", "if known(more) and more >= out[\"asks\"]:", "if known(more) and more > out[\"asks\"]:", SG),
    ("stop_screen.py", "if known(more) and more >= out[\"asks\"]:", "if False:", SG),
    ("stop_screen.py", "out[\"above\"] = n - R[f\"asks_{places + 1}_from\"]", "out[\"above\"] = n - R[f\"asks_{out['asks']}_from\"]", SG),
    ("stop_screen.py", "\"answer\": YES if table else ESTIMATE, \"why\": why}", "\"answer\": YES, \"why\": why}", SG),
    ("stop_screen.py", "return known(share) and share >= R[\"fills_up\"]", "return known(share) and share > R[\"fills_up\"]", SG),
    ("stop_screen.py", "count them on site.\" if most else\n", "count them on site.\" if False else\n", SG),
    ("stop_screen.py", "if has_bus_lane(r) or wide == {False}:", "if wide == {False}:", SG),
    ("stop_screen.py", "if has_bus_lane(r) or wide == {False}:", "if has_bus_lane(r) or False in wide:", SG),
    ("stop_screen.py", "{n >= R[\"slow_lanes\"] for n in (r.lanes, r.osm_lanes) if known(n)}", "{n > R[\"slow_lanes\"] for n in (r.lanes, r.osm_lanes) if known(n)}", SG),
    ("stop_screen.py", "{n >= R[\"slow_lanes\"] for n in (r.lanes, r.osm_lanes) if known(n)}", "{r.lanes >= R[\"slow_lanes\"]}", SG),
    ("stop_screen.py", "    if r.osm_bus_lane == YES:\n        return UNKNOWN, f\"{slow}", "    if False:\n        return UNKNOWN, f\"{slow}", SG),
    ("stop_screen.py", "if problem in str(r.note_on).split():", "if known(r.note):", SG),
    ("stop_screen.py", "if problem in (\"no_help_out\", \"near_signals\") and known(r.exit_taper_m) and r.exit_taper_m > R[\"long_taper\"]:", "if problem == \"no_help_out\" and known(r.exit_taper_m) and r.exit_taper_m > R[\"long_taper\"]:", SG),
    ("stop_screen.py", "if problem in (\"no_help_out\", \"near_signals\") and known(r.exit_taper_m) and r.exit_taper_m > R[\"long_taper\"]:", "if known(r.exit_taper_m) and r.exit_taper_m > R[\"long_taper\"]:", SG),
    ("stop_screen.py", "        if r.signals_by_eye == \"junction\":\n            soft", "        if False:\n            soft", SG),
    ("stop_screen.py", "if turns_right(r) and not turn_lanes_known(r):", "if False:", SG),
    ("stop_screen.py", "(hard if decides else soft).append(", "soft.append(", SG),
    ("stop_screen.py", "if turns_right(r) and lanes_differ(r):", "if lanes_differ(r):", SG),
    ("stop_screen.py", "soft.append(\"In a check against long stops", "str(\"In a check against long stops", SG),
    ("stop_screen.py", "if filled_up(found[\"share\"], R):\n            hard", "if False:\n            hard", SG),
    ("stop_screen.py", "r.boardings_pm_per_bus, r.alightings_pm_per_bus) if known(v)]", "r.boardings_pm_per_bus) if known(v)]", SG),
    ("stop_screen.py", "(soft if found[\"answer\"] == YES else hard).extend(odd)", "soft.extend(odd)", SG),
    ("stop_screen.py", "if found[\"answer\"] == ESTIMATE and known(more) and more > places and signs(r, more, R)[1] is not True:", "if False:", SG),
    ("stop_screen.py", "more > places and signs(r, more, R)[1] is not True:", "more > places:", SG),
    ("stop_screen.py", "return CHECK if hard else WEAK if soft else CLEAR", "return WEAK if hard or soft else CLEAR", SG),
    ("stop_screen.py", "r.junction_gap_m - r.signal_gap_m <= 10)", "r.junction_gap_m - r.signal_gap_m < 10)", SG),
    ("stop_screen.py", "and r.signals_by_eye in (\"\", \"crossing only\")", "and True", SG),
    ("stop_screen.py", "crossing_gap(r) < R[\"crossing_near\"]:\n        out.append", "crossing_gap(r) <= R[\"crossing_near\"]:\n        out.append", SG),
    ("stop_screen.py", "max(R[\"box_room\"], taper + R[\"box_end\"])", "R[\"box_room\"]", SG),
    ("stop_screen.py", "max(R[\"box_room\"], taper + R[\"box_end\"])", "taper + R[\"box_end\"]", SG),
    ("stop_screen.py", "elif limit > R[\"box_speed\"]:", "elif limit >= R[\"box_speed\"]:", SG),
    ("stop_screen.py", "        elif not box_fits(r, R):\n            left", "        elif False:\n            left", SG),
    ("stop_screen.py", "            if box_fits(r, R):\n                out", "            if True:\n                out", SG),
    ("stop_screen.py", "if n < R[\"measure_buses\"]:", "if n <= R[\"measure_buses\"]:", SG),
    ("stop_screen.py", "known(gap) and gap < R[f\"yellow_box_within_{k}\"]", "known(gap) and gap <= R[f\"yellow_box_within_{k}\"]", SG),
    ("stop_screen.py", "R[f\"yellow_box_within_{k}\"]:", "R[\"yellow_box_within_3\"]:", SG),
    ("stop_screen.py", "k = max(lane_changes(r, R)[0], 1)\n", "k = max(lane_changes(r, R)[-1], 1)\n", SG),
    ("stop_screen.py", "if not known(limit) or limit > R[\"inlane_speed\"]:", "if not known(limit) or limit >= R[\"inlane_speed\"]:", SG),
    ("stop_screen.py", "elif r.joins_before == YES:", "elif False:", SG),
    ("stop_screen.py", "elif not known(r.lanes) or r.lanes < R[\"inlane_lanes\"]:", "elif False:", SG),
    ("stop_screen.py", "elif known(gap) and ahead < need:", "elif False:", SG),
    ("stop_screen.py", "R)[0 if turns_right(r) else 1][-1]", "R)[0 if turns_right(r) else 1][0]", SG),
    ("stop_screen.py", "ahead = gap + taper;", "ahead = gap;", SG),
    ("stop_screen.py", "elif n >= R[\"inlane_many_buses\"] and", "elif n > R[\"inlane_many_buses\"] and", SG),
    ("stop_screen.py", " and r.lanes <= R[\"inlane_many_lanes\"]:", ":", SG),
    ("stop_screen.py", "if AT_STATION.search(str(r.stop_name)) else \"\"", "if False else \"\"", SG),
    ("stop_screen.py", "re.compile(r\"\\bStn\\b\")", "re.compile(r\"Stn\")", SG),
    ("stop_screen.py", "if known(r.osm_lanes) and r.osm_lanes < R[\"inlane_lanes\"]:", "if False:", SG),
    ("stop_screen.py", "        if turns_right(r):\n            why", "        if True:\n            why", SG),
    ("stop_screen.py", "if r.b_signal_listed == YES else \"\"\n", "if False else \"\"\n", SG),
    ("stop_screen.py", "if short_by >= R[\"move_from\"]:", "if short_by > R[\"move_from\"]:", SG),
    ("stop_screen.py", "if short_by >= R[\"move_from\"]:", "if True:", SG),
    ("stop_screen.py", "if answers[\"too_short\"] == YES:\n        want", "if answers[\"too_short\"] in (YES, ESTIMATE):\n        want", SG),
    ("stop_screen.py", "if n < R[\"bus_lane_buses\"]:", "if n <= R[\"bus_lane_buses\"]:", SG),
    ("stop_screen.py", "name = \"Close the gap in the bus lane\" if note else \"Bus lane past the stop\"", "name = \"Bus lane past the stop\"", SG),
    ("stop_screen.py", "{advice[m][0]}.{' ' * bool(but)}{but}", "{advice[m][0]}.", SG),
    ("stop_screen.py", "if not ({YES, ESTIMATE} & set(answers.values()) or box or lane):", "if False:", SG),
    ("stop_screen.py", "sorted(todo, key=lambda v: v[0])[:most]", "todo[:most]", SG),
    ("stop_screen.py", "sorted(todo, key=lambda v: v[0])[:most]", "sorted(todo, key=lambda v: v[0])", SG),
    ("stop_screen.py", "if (a or b) and lanes_differ(r):", "if False:", SG),
    ("stop_screen.py", "if n / 4 < 0.75 else", "if n / 4 <= 0.75 else", SG),
    ("stop_screen.py", "some(round(n / 4), 'bus')", "some(round(n), 'bus')", SG),
    ("stop_screen.py", "if (a or c) and known(r.set_back_m)", "if a and False and known(r.set_back_m)", SG),
    ("stop_screen.py", "\"too_short\": [\"above_table_per_h\", \"buses_per_h\"]", "\"too_short\": [\"finds_full_share\"]", SG),
    ("stop_screen.py", "\"too_short\": [\"above_table_per_h\", \"buses_per_h\"]", "\"too_short\": [\"above_table_per_h\"]", SG),
    ("stop_screen.py", "(flagged.buses_per_h > R[\"start_with\"]).sum()", "(flagged.buses_per_h >= R[\"start_with\"]).sum()", SG),
    ("stop_screen.py", "**{n: getattr(other, n) for n in TIMES}", "**{n: getattr(other, n) for n in TIMES[:2]}", SG),
    ("stop_screen.py", "t = joined[[left_out(r, R) == \"\" for r in joined.itertuples()]].set_index(\"stop\", drop=False); full", "t = joined.set_index(\"stop\", drop=False); full", SG),
    ("stop_screen.py", "f[\"signs\"] in (\"estimate\", \"strong\") for f in found", "f[\"signs\"] == \"estimate\" for f in found", SG),
    ("stop_screen.py", "np.percentile(n, 10)", "np.percentile(n, 90)", SG),
    ("stop_screen.py", "if left_out(r, R) == \"\" and has_bus_lane(r)]", "if has_bus_lane(r)]", SG),
    ("stop_screen.py", "fast, slow = bays.speed_limit_kmh > R[\"box_speed\"]", "fast, slow = bays.speed_limit_kmh >= R[\"box_speed\"]", SG),
    ("stop_screen.py", "((rows.near_signals == YES) & (rows.right_turning_buses_per_h > 0))", "(rows.right_turning_buses_per_h > 0)", SG),
    ("stop_screen_check.py", "if seen or there and r.signal_gap_m + r.front_m <= SEEN:", "if there and r.signal_gap_m + r.front_m <= SEEN:", SG),
    ("stop_screen_check.py", "if seen or there and r.signal_gap_m + r.front_m <= SEEN:", "if seen or there:", SG),
    ("stop_screen_check.py", "if seen or there and r.signal_gap_m + r.front_m <= SEEN:", "if seen or there and r.signal_gap_m <= SEEN:", SG),
    ("stop_screen_check.py", "abs(r.junction_gap_m - v) <= NEAR_LIMIT", "abs(r.junction_gap_m - v) < NEAR_LIMIT", SG),
    ("stop_screen_check.py", "R)[0 if ss.turns_right(r) else 1]; return", "R)[0]; return", SG),
    ("stop_screen_check.py", "j.room_m >= R[\"fits_2_from\"], \"near", "j.room_m > R[\"fits_2_from\"], \"near", SG),
    ("stop_screen_check.py", "(j.give_way_box == ss.YES) | (j.give_way_line == ss.YES)", "(j.give_way_box == ss.YES)", SG),
    ("stop_screen_check.py", "g = j[inside & ~j.stop.isin(taken)]", "g = j[inside]", SG),
    ("stop_screen_check.py", " & (joined.development != ss.YES)", "", SG),
    ("stop_screen_check.py", " & ~joined.stop.isin(list(skip))", "", SG),
    ("stop_screen_check.py", "j = joined[joined.stop.isin(t.stop[t.left_out == \"\"])", "j = joined[joined.stop.isin(t.stop)", SG),
    ("stop_screen_check.py", "pick = pd.DataFrame(pick, columns=[\"stop\", \"group\"]).sample(frac=1, random_state=int(rng.integers(2 ** 31))).reset_index(drop=True)", "pick = pd.DataFrame(pick, columns=[\"stop\", \"group\"])", SG),
    ("stop_screen_check.py", "(metres >= R[\"fits_2_from\"]).sum()", "(metres > R[\"fits_2_from\"]).sum()", SG),
    ("stop_screen_check.py", " or Path(a.folder).resolve() == Path(a.key_folder).resolve()", "", SG),
    ("stop_screen_check.py", "key.to_csv(keys / KEY, index=False)", "key.to_csv(folder / KEY, index=False)", SG),
    # ---- third round of the stop screen, 25 December 2026: the second look at the drawings (stop_paint.py), bus lanes that touch an outline, stop lines that
    # were misread, one watch per stop
    ("stop_layout.py", "RUNS_ON = 3.0 ", "RUNS_ON = 300.0 ", SL),
    ("stop_layout.py", "q[1].max() <= b + RUNS_ON", "True", SL),
    ("stop_layout.py", "q[1].min() >= a - RUNS_ON and", "", SL),
    ("stop_layout.py", "[one != \"S\" or c == \"S\" or", "[c == \"S\" or", SL),
    ("stop_layout.py", "[*BUS_LANE, GUIDE]) & ~np.isin(cross[\"src\"]", "list(BUS_LANE)) & ~np.isin(cross[\"src\"]", SL),
    ("stop_layout.py", "!= GUIDE).any()]", "!= GUIDE).any() or True]", SL),
    ("stop_layout.py", "BROKEN = {\"A1\", GUIDE, \"A6\", \"Q2\"}", "BROKEN = {\"A1\", \"A6\", \"Q2\"}", SL),
    ("stop_paint.py", "\"q\": \"give-way lines\", ", "", PT),
    ("stop_paint.py", "LANE = (\"b\", \"f\")", "LANE = (\"b\",)", PT),
    ("stop_paint.py", "OPENING = 40 ", "OPENING = 30 ", PT),
    ("stop_paint.py", "OPENING = 40 ", "OPENING = 41 ", PT),
    ("stop_paint.py", "NARROW = 2.5 ", "NARROW = 2.0 ", PT),
    ("stop_paint.py", "NARROW = 2.5 ", "NARROW = 3.0 ", PT),
    ("stop_paint.py", "BAR = 12.0 ", "BAR = 11.0 ", PT),
    ("stop_paint.py", "BAR = 12.0 ", "BAR = 1200.0 ", PT),
    ("stop_paint.py", "KERB_STEP = 1.5 ", "KERB_STEP = 0.1 ", PT),
    ("stop_paint.py", "KERB_STEP = 1.5 ", "KERB_STEP = 150.0 ", PT),
    ("stop_paint.py", "f.zero = -float(record[\"from\"])", "f.zero = 0.0", PT),
    ("stop_paint.py", "record[\"side\"][0] - 10.0", "record[\"side\"][0]", PT),
    ("stop_paint.py", "np.fmin(low[q - a], d), np.fmax(high[q - a], d)", "np.fmax(low[q - a], d), np.fmax(high[q - a], d)", PT),
    ("stop_paint.py", "np.fmin(low[q - a], d), np.fmax(high[q - a], d)", "np.fmin(low[q - a], d), np.fmin(high[q - a], d)", PT),
    ("stop_paint.py", "np.abs(slope) <= 0.3 if set(kinds) <= set(LANE) else np.full(len(k), True)", "np.full(len(k), True)", PT),
    ("stop_paint.py", "if row.two_way == \"yes\" and np.hypot", "if np.hypot", PT),
    ("stop_paint.py", "lines_of(record, \"kc\")", "lines_of(record, \"k\")", PT),
    ("stop_paint.py", "lines_of(record, \"kc\")", "lines_of(record, \"c\")", PT),
    ("stop_paint.py", "np.maximum(before, after)", "before", PT),
    ("stop_paint.py", "np.maximum(before, after)", "after", PT),
    ("stop_paint.py", "np.maximum(before, after)", "np.minimum(before, after)", PT),
    ("stop_paint.py", "row.strip_m if whole else np.inf", "np.inf", PT),
    ("stop_paint.py", "row.strip_m if whole else np.inf", "row.strip_m", PT),
    ("stop_paint.py", "for n in (row.lanes, row.osm_lanes) if n == n", "for n in (row.lanes,) if n == n", PT),
    ("stop_paint.py", "np.minimum(this_side(record, frame, lo, hi, row), R[\"paint_across\"])", "this_side(record, frame, lo, hi, row)", PT),
    ("stop_paint.py", "np.minimum(this_side(record, frame, lo, hi, row), R[\"paint_across\"])", "np.full(hi - lo + 1, R[\"paint_across\"])", PT),
    ("stop_paint.py", "(d <= kerb[k - lo] + INSIDE)", "(d <= edge[k - lo])", PT),
    ("stop_paint.py", "far[q - a] = min(far[q - a], edge[q - a] - d)", "far[q - a] = edge[q - a] - d", PT),
    ("stop_paint.py", "if row.stop_form == \"bay\":", "if True:", PT),
    ("stop_paint.py", "if row.exit_taper_m == row.exit_taper_m else R[\"exit_taper\"]", "if row.exit_taper_m == row.exit_taper_m else 0.0", PT),
    ("stop_paint.py", "if len(at) >= long and at[0]", "if len(at) and at[0]", PT),
    ("stop_paint.py", "at[0] < row.front_m + R[\"box_just_past\"]:", "True:", PT),
    ("stop_paint.py", "R[\"box_just_past\"] + long, R", "R[\"box_just_past\"], R", PT),
    ("stop_paint.py", "min(found.values()) - row.front_m", "min(found.values())", PT),
    ("stop_paint.py", "min(found.values()) - row", "max(found.values()) - row", PT),
    ("stop_paint.py", "min(found.get(name, math.inf), float(at[0]))", "float(at[0])", PT),
    ("stop_paint.py", "-R[\"paint_before\"], R[\"paint_after\"]", "-R[\"paint_before\"], 0", PT),
    ("stop_paint.py", "-R[\"paint_before\"], R[\"paint_after\"]", "-60, R[\"paint_after\"]", PT),
    ("stop_paint.py", "R, row)) >= long else", "R, row)) else", PT),
    ("stop_paint.py", "if r.stop in plans]", "]", PT),
    ("stop_screen.py", "0 if all_turn_right(r) else changes(r.approach_lanes", "1 if all_turn_right(r) else changes(r.approach_lanes", SG),
    ("stop_screen.py", "if known(r.lanes) else max(at_junction, 1)", "if known(r.lanes) else at_junction", SG),
    ("stop_screen.py", "right | (other if 0 in n else set())", "right", SG),
    ("stop_screen.py", "math.floor(abs(x) + 0.5)", "math.floor(abs(x))", SG),
    ("stop_screen.py", "return f\"{math.floor(x):.0f}\"", "return f\"{x:.0f}\"", SG),
    ("stop_screen.py", "if abs(gap) < 1.5 else f\"{metres(gap)} m after", "if abs(gap) < 1 else f\"{metres(gap)} m after", SG),
    ("stop_screen.py", "about at {line}.\" if abs(gap) < 1.5", "about at {line}.\" if gap < 1.5", SG),
    ("stop_screen.py", "if gap < need <= float(metres(gap)) else", "if False else", SG),
    ("stop_screen.py", "if short >= 1 else 'less than 1 m'", "if True else 'less than 1 m'", SG),
    ("stop_screen.py", "r.give_way_line == YES or has_bus_lane(r)\n    if r.stop_form != \"bay\" or counted:", "r.give_way_line == YES\n    if r.stop_form != \"bay\" or counted:", SG),
    ("stop_screen.py", "if not (v == \"a yellow box\" and r.exit_box == YES)]", "]", SG),
    ("stop_screen.py", "* (r.lane_paint == YES and \"bus lane paint\" not in out)", "* (r.lane_paint == YES)", SG),
    ("stop_screen.py", "return r.lane_paint == YES and not has_bus_lane(r)", "return r.lane_paint == YES", SG),
    ("stop_screen.py", "if lane or [v for v in paint if v != \"a yellow box\"] else YES", "if lane or paint else YES", SG),
    ("stop_screen.py", "if lane or [v for v in paint if v != \"a yellow box\"] else YES", "if lane else YES", SG),
    ("stop_screen.py", "    if paint:\n", "    if False:\n", SG),
    ("stop_screen.py", "and r.exit_paint_from_m > 0 else", "and r.exit_paint_from_m > -99 else", SG),
    ("stop_screen.py", "    if lane_not_counted(r):\n", "    if False:\n", SG),
    ("stop_screen.py", "r.junction_gap_m < -R[\"past_line\"]", "r.junction_gap_m < 0", SG),
    ("stop_screen.py", "r.junction_gap_m < -R[\"past_line\"]", "r.junction_gap_m < -99", SG),
    ("stop_screen.py", "r.stop_form == \"bay\" and read_past(r, R):", "read_past(r, R):", SG),
    ("stop_screen.py", "if problem in (\"no_help_out\", \"too_short\") and r.stop_form == \"bay\" and read_past", "if problem == \"no_help_out\" and r.stop_form == \"bay\" and read_past", SG),
    ("stop_screen.py", "if r.signal_ahead_at == \"junction\" and R[\"near_design_distance\"] < more", "if R[\"near_design_distance\"] < more", SG),
    ("stop_screen.py", "R[\"near_design_distance\"] < more <= R", "0 < more <= R", SG),
    ("stop_screen.py", "< more <= R[\"same_junction\"]", "< more", SG),
    ("stop_screen.py", "    if second_line(r, R) >= need[0]:", "    if second_line(r, R) > need[0]:", SG),
    ("stop_screen.py", "        if known(second_line(r, R)):\n            soft", "        if False:\n            soft", SG),
    ("stop_screen.py", "if gap >= need[0] and turns_right(r) and all_turn_right(r):", "if gap >= need[0] and turns_right(r) and False:", SG),
    ("stop_screen.py", "if peak != busy else \"\"", "if False else \"\"", SG),
    ("stop_screen.py", "{5 * math.floor(20 * share + 0.5)}%", "{100 * share:.0f}%", SG),
    ("stop_screen.py", "if r.long_stop_listed == YES:\n            hard", "if False:\n            hard", SG),
    ("stop_screen.py", "if r.long_stop_listed == YES:\n        out", "if False:\n        out", SG),
    ("stop_screen.py", "r.speed_am_kmh > r.speed_limit_kmh + R[\"speed_over_limit\"]", "r.speed_am_kmh > r.speed_limit_kmh", SG),
    ("stop_screen.py", "if problem == \"slow_no_bus_lane\" and too_fast(r, R):", "if False:", SG),
    ("stop_screen.py", "    if too_fast(r, R):\n        out", "    if False:\n        out", SG),
    ("stop_screen.py", "for v in also_seen(r, R) if v not in doubt)", "for v in also_seen(r, R))", SG),
    ("stop_screen.py", "    if answers[\"slow_no_bus_lane\"] == YES:\n        return \"morning\"", "    if False:\n        return \"morning\"", SG),
    ("stop_screen.py", "in (YES, ESTIMATE) and found and found[\"peak\"]:", "== YES and found and found[\"peak\"]:", SG),
    ("stop_screen.py", "return \"morning\" if r.turn_right_am_per_h >= r.turn_right_pm_per_h else \"evening\"", "return \"morning\"", SG),
    ("stop_screen.py", "answers[\"no_help_out\"] != YES and answers[\"too_short\"] != YES and turns_right(r)", "turns_right(r)", SG),
    ("stop_screen.py", "turns_right(r) and right_buses(r) > 0:\n        return \"morning\"", "turns_right(r):\n        return \"morning\"", SG),
    ("stop_screen.py", "short = \"am\" if peak == \"morning\" else \"pm\"", "short = \"am\"", SG),
    ("stop_screen.py", "R[\"watch_minutes\"] * watch + R", "R[\"watch_minutes\"] + R", SG),
    ("stop_screen.py", "sum(not v[2] for v in todo)", "len(todo)", SG),
    ("stop_screen.py", "[f\"{v} beside the way out\" for v in", "[v for v in", SG),
    ("stop_screen.py", "* lane_not_counted(r)))", "* 0))", SG),
    ("stop_screen_check.py", "r[\"exit_paint\"] = without(r.exit_paint, \"a bus priority box\", \"give-way lines\")", "pass", SG),
    ("stop_screen_check.py", "r[\"exit_paint\"] = without(r.exit_paint, \"a yellow box\")", "pass", SG),
    ("stop_screen.py", "& set(answers.values()) or box or lane):", "& set(answers.values())):", SG),
    ("stop_screen.py", "    if box:\n        add", "    if False:\n        add", SG),
    ("stop_screen.py", "NOT_COUNTED in slow_no_bus_lane(r, R)[1]", "lane_not_counted(r)", SG),
    ("stop_screen.py", "has(lane, j.lane_paint == YES)", "has(j.lane_paint == YES, lane)", SG),
    ("stop_screen.py", "has(bay & (j.exit_box == YES)", "has((j.exit_box == YES)", SG),
    ("stop_screen_check.py", "        r[\"lane_paint\"] = \"no\"\n", "        pass\n", SG),
    ("stop_screen_check.py", "r[\"junction_gap_m\"] = r[\"signal_gap_m\"] = float(", "r[\"junction_gap_m\"] = float(", SG),
    ("stop_screen_check.py", "r.junction_gap_m == r.signal_gap_m and r.signal_gap_m + r.front_m <= SEEN:", "r.signal_gap_m + r.front_m <= SEEN:", SG),
    ("stop_screen_check.py", "r.junction_gap_m == r.signal_gap_m and r.signal_gap_m + r.front_m <= SEEN:", "r.junction_gap_m == r.signal_gap_m:", SG),
    ("stop_screen_check.py", "ss.judge(with_labels(r, x, True), R, advice)", "ss.judge(with_labels(r, x), R, advice)", SG),
    ("stop_screen_check.py", "sum(b == a for b, a in again if b == ss.YES)", "sum(b == a for b, a in again)", SG),
]


class HarnessError(RuntimeError):
    pass


def target(name):
    """A module in src/, or a path from the repository root."""
    return ROOT / name if "/" in name else SRC / name


def preflight():
    """Validate every target before any write; retain exact bytes for restoration."""
    originals = {m[0]: target(m[0]).read_bytes() for m in MUTANTS}
    for name, old, new, *_ in MUTANTS:
        # Replacement anchors use LF independently of the checkout's line endings.
        source = originals[name].decode("utf-8").replace("\r\n", "\n")
        if source.count(old) != 1 or old == new:
            raise HarnessError(f"target must occur exactly once and change {name}: {old[:70]}")
        if not name.endswith(".py"):
            continue
        try:
            compile(source.replace(old, new), str(target(name)), "exec")
        except (SyntaxError, ValueError) as exc:
            raise HarnessError(f"invalid mutant syntax in {name}: {exc}") from exc
    return originals


def child_environment(cache):
    env = os.environ.copy()
    # -B alone still reads existing pyc files. A fresh prefix also isolates reads
    # from old source and same-second, same-size mutants on every platform.
    env.update(PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE="1", PYTHONPYCACHEPREFIX=str(cache),
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    return env


def run_child(args, env):
    try:
        return subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=900)
    except subprocess.TimeoutExpired as exc:
        raise HarnessError("child process timed out; this is not a test kill") from exc


def diagnostics(result):
    return (result.stdout + "\n" + result.stderr).strip()[-3500:]


def pytest_result(directory, env, *, stop_early, files=None):
    report = directory / "pytest.xml"
    args = ["-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
    if stop_early:
        args.append("-x")
    targets = [str(TESTS / f) for f in files] if files else [str(TESTS)]
    result = run_child([*args, *targets], env)
    if result.returncode not in (0, 1) or not report.is_file():
        raise HarnessError(f"pytest infrastructure/collection failure (exit {result.returncode})\n{diagnostics(result)}")
    try:
        root = ET.parse(report).getroot()
        cases = list(root.iter("testcase"))
        executed = [case for case in cases if case.find("skipped") is None]
        failures = list(root.iter("failure"))
        errors = list(root.iter("error"))
        suite_errors = sum(int(suite.get("errors", "0")) for suite in root.iter("testsuite"))
    except (ET.ParseError, ValueError) as exc:
        raise HarnessError("pytest produced an invalid result report") from exc
    if not executed or errors or suite_errors or (result.returncode == 1) != bool(failures):
        raise HarnessError(f"pytest did not produce a clean test outcome\n{diagnostics(result)}")
    return bool(failures), len(executed), result


def main():
    originals = preflight()
    killed = escaped = 0
    with tempfile.TemporaryDirectory(prefix="sgbus-mutation-") as temporary:
        temp = Path(temporary)
        baseline = temp / "baseline"
        baseline.mkdir()
        failed, count, result = pytest_result(baseline, child_environment(baseline / "cache"), stop_early=False)
        if failed:
            raise HarnessError(f"unmodified full suite failed; no mutations were written\n{diagnostics(result)}")
        print(f"baseline: {count} tests passed", flush=True)
        for index, (name, old, new, *files) in enumerate(MUTANTS, 1):
            # Refuse to overwrite changes made after preflight (e.g. another reviewer).
            for filename, original in originals.items():
                if target(filename).read_bytes() != original:
                    raise HarnessError(f"source changed during this run: {filename}")
            path = target(name)
            original = originals[name]
            source = original.decode("utf-8").replace("\r\n", "\n")
            mutant = source.replace(old, new)
            if b"\r\n" in original:
                mutant = mutant.replace("\n", "\r\n")
            case = temp / f"mutant-{index}"
            case.mkdir()
            env = child_environment(case / "cache")
            try:
                path.write_bytes(mutant.encode("utf-8"))
                # This executes only the module's imports, not its __main__ pipeline.
                check = ("import importlib; from pathlib import Path; "
                         f"p = Path({str(path)!r}); compile(p.read_bytes(), str(p), 'exec'); "
                         f"m = importlib.import_module({path.stem!r}); "
                         "assert Path(m.__file__).resolve() == p.resolve()")
                imported = run_child(["-c", check], env) if name.endswith(".py") else None
                if imported is not None and imported.returncode != 0:
                    raise HarnessError(f"mutant failed compilation/import in {name}; not a kill\n{diagnostics(imported)}")
                failed, _, result = pytest_result(case, env, stop_early=True, files=files[0] if files else None)
            finally:
                path.write_bytes(original)
            killed += failed
            escaped += not failed
            label = " ".join(old.split())[:65]
            print(f"[{index}/{len(MUTANTS)}] {'killed' if failed else 'ESCAPED'} {name}: {label}", flush=True)
        print(f"{killed}/{len(MUTANTS)} mutants killed; {escaped} escaped", flush=True)
    return 1 if escaped else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except HarnessError as exc:
        print(f"HARNESS ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
