"""School holidays against term, and the numbers of docs/speed.html, with what the stop screen found at both ends."""
import datetime as dt
import json

import duckdb
import numpy as np
import pandas as pd
from common import DB, ROOT, SCHOOL_HOLIDAYS, TERM, by_hour, clear, day_class, is_school_day, minute, morning_means, mornings_needed, quiet, speeds, times
from scipy import stats

V, U = speeds()
ts = times()
quarters = range(30, 41)  # 07:30 to 10:00; earlier ones have too few mornings
usual = np.array([V[[i for i, t in enumerate(ts) if is_school_day(t, *TERM) and round(minute(t) / 15) == q]].mean(0) for q in quarters])
term, holidays = (morning_means(V, ts, (478, 542), days)[1] for days in (TERM, SCHOOL_HOLIDAYS))
change = holidays.mean(0) - term.mean(0)
sure = clear(stats.ttest_ind(holidays, term).pvalue)
need = np.ceil(mornings_needed(term.std(0, ddof=1), 3))
stops = duckdb.connect(str(DB), read_only=True).execute("select BusStopCode, Description, RoadName from stops").df().set_index("BusStopCode")
hourly, days_seen = by_hour(V, ts, (dt.date(2026, 9, 26), TERM[1]))
free, day = quiet(hourly), day_class(hourly)
PROBLEMS = ("no_help_out", "near_signals", "too_short", "slow_no_bus_lane")  # in the order of docs/stops.html
screen = pd.read_csv(ROOT / "outputs" / "stop_screen.csv", dtype=str).set_index("stop")
found = {k: None if r[PROBLEMS[0]] == "left out" else [i for i, p in enumerate(PROBLEMS) if r[p] == "yes"] for k, r in screen.iterrows()}
links = [[r.from_stop, r.to_stop, round((r.from_Longitude - 103.6) * 1e4), round((r.from_Latitude - 1.2) * 1e4),
          round((r.to_Longitude - 103.6) * 1e4), round((r.to_Latitude - 1.2) * 1e4), round(r.AM_Peak_bph), round(r.link_km * 1000),
          *[round(float(x)) for x in usual[:, u]], round(float(change[u]), 1), int(sure[u]), int(min(need[u], 99)), *[round(float(x)) for x in hourly[:, u]], "".join(str(int(x)) for x in free[:, u]), int(day[u])] for u, r in U.iterrows()]
page = {"columns": ["from", "to", "x1", "y1", "x2", "y2", "buses_per_hour", "metres", *[f"{q // 4:02d}{q % 4 * 15:02d}" for q in quarters],
                    "holiday_change", "holiday_sure", "mornings_for_3kmh", *[f"hour_{h}" for h in range(24)], "quiet_hours", "day_class"],
        "days_seen_by_hour": days_seen.tolist(), "origin": [103.6, 1.2], "unit": 1e-4,
        "problems": ["no help to pull out", "too close to signals", "too short for its buses", "slow traffic, no bus lane"],
        # name, road, and the problems found at the stop; null if the stop was not checked
        "stops": {k: [stops.Description.get(k, ""), stops.RoadName.get(k, ""), found.get(k)] for k in sorted({x for r in links for x in r[:2]})}, "links": links}
(ROOT / "docs" / "speed.json").write_text(json.dumps(page, separators=(",", ":"), ensure_ascii=False), encoding="utf-8", newline="\n")
print("10:00 to 17:00: busy all day, between, quiet all day", np.bincount(day).tolist(), "days by hour", days_seen.tolist())
print("share quiet by hour", [round(float(x), 2) for x in free.mean(1)])
print(len(links), "stretches,", int((sure & (change > 0)).sum()), "faster,", int((sure & (change < 0)).sum()), "slower;", len(term), "term and", len(holidays), "holiday mornings")
