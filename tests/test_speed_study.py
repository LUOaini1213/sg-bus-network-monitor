"""studies/speed: the statistics on made-up speeds, and the published numbers against each other."""
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "studies" / "speed"
sys.path[:0] = [str(STUDY), str(ROOT / "src")]
import common  # noqa: E402


def text(path):
    return (ROOT / path).read_text(encoding="utf-8")


@pytest.mark.parametrize("sd, gain", [(1.0, 1.5), (2.0, 3.0), (3.0, 3.0)])
def test_the_mornings_it_asks_for_are_enough_and_not_too_many(sd, gain):
    """Simulated, not taken from the formula: about 80 % of real gains must be found."""
    n = int(np.ceil(common.mornings_needed(np.array([sd]), gain)[0]))
    rng = np.random.default_rng(1)

    def found(k):
        a, b = rng.normal(gain, sd, (k, 20000)), rng.normal(0, sd, (k, 20000))
        return (common.stats.ttest_ind(a, b).pvalue < 0.05).mean()
    assert found(n) > 0.79 and found(n - 1) < 0.81


def test_a_noisier_stretch_and_a_smaller_gain_need_more_mornings():
    need = common.mornings_needed(np.array([1.0, 2.0, 4.0]), 3)
    assert need[0] < need[1] < need[2]
    assert (common.mornings_needed(np.array([1.0, 2.0, 4.0]), 2) >= need).all()


def test_the_false_discovery_rate_drops_lucky_hits():
    p = np.array([0.001, 0.2, 0.012, 0.04, 0.9, np.nan])
    assert common.clear(p).tolist() == [True, False, True, False, False, False]
    assert not common.clear(np.full(5, 0.5)).any()


def test_a_band_that_never_moves_is_seen():
    band = np.array([[3, 1], [3, 2], [3, 1], [3, 5]], dtype=np.uint8)
    assert common.stuck_share(band).tolist() == [1.0, 0.5]


def test_a_morning_that_started_late_is_not_counted_as_faster():
    """Every morning has the same course, slower by the quarter hour. The second one misses the first two."""
    start = dt.datetime(2026, 10, 19, 8, 0)
    ts = [start + dt.timedelta(minutes=15 * k) for k in range(5)] + [start + dt.timedelta(days=1, minutes=15 * k) for k in range(2, 5)]
    v = np.array([[40 - 5 * ((t.hour * 60 + t.minute - 480) // 15)] * 3 for t in ts], dtype=np.float32)
    days, y = common.morning_means(v, ts, (478, 542), common.TERM)
    assert [d.day for d in days] == [19, 20] and np.allclose(y[0], y[1])


def test_weekends_and_public_holidays_are_no_school_days():
    day = [common.is_school_day(dt.datetime(2026, 11, d, 8), *common.TERM) for d in (6, 7, 8, 9, 10, 23)]
    assert day == [True, False, False, False, True, False]


def test_an_hour_is_the_mean_of_its_days_not_of_its_snapshots():
    """Three snapshots of one day must not outweigh the single one of another; a Saturday must not count."""
    ts = [dt.datetime(2026, 11, 5, 8, m) for m in (0, 15, 30)] + [dt.datetime(2026, 11, 6, 8), dt.datetime(2026, 11, 7, 8)]
    speed, days = common.by_hour(np.array([[20.], [20.], [20.], [40.], [90.]], np.float32), ts, common.TERM)
    assert speed[8, 0] == 30 and days[8] == 2 and days.sum() == 2 and np.isnan(speed[9, 0])


def test_the_classes_of_a_day():
    night, hours = 50.0, np.full((24, 4), 50.0)
    hours[10:17] = [39, 45, 39, 41]            # 78 %, 90 %, 78 % and 82 % of the night speed
    hours[12, 2] = 41                          # one hour at 82 %: no longer busy all day
    assert common.day_class(hours).tolist() == [0, 2, 1, 1]
    hours[9], hours[17] = 10, 10               # the hours outside the working day do not matter
    assert common.day_class(hours).tolist() == [0, 2, 1, 1]
    q = common.quiet(hours)
    assert q[10].tolist() == [False, True, False, False] and q[1:5].all() and night == hours[2, 0]


def test_the_page_counts_the_classes_of_its_data():
    page = json.loads(text("docs/speed.json"))
    at = {k: i for i, k in enumerate(page["columns"])}
    n = [sum(r[at["day_class"]] == k for r in page["links"]) for k in range(3)]
    never = sum("1" not in r[at["quiet_hours"]][10:17] for r in page["links"])
    js, study = text("docs/speed.js"), text("studies/speed/README.md")
    assert f"On {n[0]:,} stretches every hour" in js and f"on {n[2]:,} every hour" in js and f"For the other {n[1]:,}," in js
    assert f"On {never:,} stretches no hour" in text("docs/speed.html") and f"only {n[0]:,} do all stay" in text("docs/speed.html")
    assert f"{n[0]:,} stretches busy all day, {n[2]:,} quiet all day, {n[1]:,} in between" in study
    for r in page["links"]:
        q = r[at["quiet_hours"]]
        assert len(q) == 24 and (r[at["day_class"]] != 2 or q[10:17] == "1" * 7) and (r[at["day_class"]] != 0 or q[10:17] == "0" * 7)
    seen = page["days_seen_by_hour"]
    assert (min(seen[11:]), max(seen[11:])) == (2, 5) and "there are only 2 to 5 days" in text("docs/speed.html")


def test_the_page_says_what_its_data_say():
    page = json.loads(text("docs/speed.json"))
    at = {k: i for i, k in enumerate(page["columns"])}
    sure = [r[at["holiday_change"]] for r in page["links"] if r[at["holiday_sure"]]]
    faster, slower, n = sum(x > 0 for x in sure), sum(x < 0 for x in sure), len(page["links"])
    assert f"{faster} stretches are clearly faster, {slower} clearly slower; on the other {n - faster - slower:,}" in text("docs/speed.js")
    assert f"{n:,} stretches of road" in text("docs/speed.html")
    assert f"{faster} of {n:,} stretches clearly faster, {slower} clearly slower" in text("studies/speed/README.md")
    assert {s for r in page["links"] for s in r[:2]} == set(page["stops"])


def test_the_readme_has_the_numbers_of_the_study():
    r, page = json.loads(text("studies/speed/study.json"))["0800-0900"], text("studies/speed/README.md")
    gains = [r[f"mornings_for_{k}_kmh"] for k in (2, 3, 5)]
    assert " / ".join(str(round(g["median"])) for g in gains) + " for the median stretch" in page
    assert " / ".join(str(round(g["four_in_five"])) for g in gains) + " for four in five" in page
    s = r["random_split"]
    assert f'{s["false_alarms"]:.1%}'.replace("%", " %") in page and f'{s["added_5_found"]:.0%}'.replace("%", " %") + " found" in page


def test_the_models_are_the_ones_the_plan_fixed():
    for line in text("studies/speed/MODELS.sha256").splitlines():
        digest, name = line.split()
        assert hashlib.sha256((STUDY / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest


def test_the_plan_quotes_the_scores():
    plan = text("studies/speed/PLAN.md")
    for h in (15, 30):
        for part, words in (("term_held_out", "term mornings"), ("holiday", "holiday mornings")):
            s = json.loads(text(f"studies/speed/ml_{h}.json"))[str(h)][part]
            row = next(x for x in plan.splitlines() if x.startswith(f"| {h} min") and words in x)
            assert [float(c) for c in re.findall(r"\| (\d\.\d\d)", row)] == [round(s[k], 2) for k in ("same_as_now", "usual", "blend", "model")]


def test_no_path_of_one_computer():
    assert not [f.name for f in STUDY.glob("*.py") if "Users/" in f.read_text(encoding="utf-8")]


def test_the_ways_between_the_pages():
    """Home page to the map, a stop's card to its road, and back; and a changed file gets a new address."""
    import dashboard
    import stop_page
    assert text("docs/index.html").count('href="speed.html"') == 1 and dashboard.speed_link() in text("docs/index.html") and "{speed_link}" in dashboard.PAGE
    assert '"speed.html#" + s.stop' in text("docs/stops.js") and '"stops.html#" + s' in text("docs/speed.js")
    for name in ("speed.js", "speed.css"):
        assert f"{name}?v={stop_page.version(text('docs/' + name))}" in text("docs/speed.html")


def test_the_stop_flags_are_those_of_the_screen():
    import csv
    with open(ROOT / "outputs" / "stop_screen.csv", encoding="utf-8") as f:
        screen = {r["stop"]: r for r in csv.DictReader(f)}
    problems = ("no_help_out", "near_signals", "too_short", "slow_no_bus_lane")
    for stop, (_, _, flags) in json.loads(text("docs/speed.json"))["stops"].items():
        row = screen.get(stop)
        assert flags == (None if row is None or row["no_help_out"] == "left out" else [i for i, p in enumerate(problems) if row[p] == "yes"]), stop
