"""The committed drawings (docs/plans/), base map (docs/basemap.json) and their check (outputs/stop_plan_check.json) fit the stop tables, the
size limits and the data dictionary. The rules behind them are tested in test_stop_plan.py; the planted bugs do not run this file."""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_plan as sp  # noqa: E402
import stop_plan_check as ck  # noqa: E402

PLANS, MAP = ROOT / "docs/plans", ROOT / "docs/basemap.json"


@pytest.fixture(scope="module")
def plans():
    return ck.load(PLANS)


def test_every_judged_stop_has_a_drawing(plans):
    t = pd.read_csv(ROOT / "outputs/stop_screen.csv", dtype=str, keep_default_na=False); judged = set(t[t.left_out == ""].stop); assert judged <= set(plans) and len(judged) > 4900
    f = pd.read_csv(ROOT / "outputs/stop_facts.csv", dtype=str, keep_default_na=False).set_index("stop"); bays = set(t[(t.left_out == "") & (t.stop_kind == "bay")].stop)
    assert {s for s in bays if "bay" not in plans[s]} == {s for s in bays if f.back_m[s] == ""} and not [s for s in judged - bays if "bay" in plans[s]]      # no shape where only a bus priority box shows that it is a bay


def test_size_limits_and_about_json(plans):
    files = sorted(PLANS.glob("[0-9][0-9][0-9].json")); size = [f.stat().st_size for f in files]; about = json.loads((PLANS / "about.json").read_text(encoding="utf-8"))
    assert sum(size) < 25e6 and max(size) < 60e3 and MAP.stat().st_size < 400e3 and (about["stops"], about["files"], about["bytes"], about["largest_file_bytes"]) == (len(plans), len(files), sum(size), max(size))
    for f in files:
        assert all(s.startswith(f.stem) and len(s) == 5 for s in json.loads(f.read_text(encoding="utf-8"))["stops"])


def test_records_are_whole_and_the_stop_is_on_the_left(plans):
    for s, r in plans.items():
        assert set(r) - {"bay", "pole"} == {"at", "deg", "from", "way", "side", "stop", "bus", "lines"} and set(r["lines"]) <= set(sp.KINDS) and "k" in r["lines"] and r["side"][0] - r["side"][1] == pytest.approx(38, abs=0.11), s
        front, x, y, turn = r["bus"]; left = np.array([-np.sin(np.radians(turn)), np.cos(np.radians(turn))]); off = (np.array(r["stop"]) - [x, y]) @ left; assert (off > 0 or abs(front) > 1) and front <= 60 and abs(turn) <= 90, s      # traffic keeps left
        if "bay" in r:                                                                          # the kerb of a bay is set back to the left of the lanes
            assert shapely.make_valid(shapely.Polygon(sp.large(r["bay"]))).area > 5, s


def test_the_committed_check_found_no_lost_line(plans):
    c = json.loads((ROOT / "outputs/stop_plan_check.json").read_text(encoding="utf-8")); size = [f.stat().st_size for f in PLANS.glob("[0-9][0-9][0-9].json")]
    assert c["stops"] == len(plans) and c["bytes_all_plans"] == sum(size) and c["bytes_largest_file"] == max(size) and c["stops_with_more_paint_right_of_the_kerb"] > 0.96 * len(plans) and c["stops_with_more_paint_left_of_the_kerb"] < 0.01 * len(plans)
    assert c["lost_m"] < 1e-4 * 1000 * c["raw_line_in_the_strips_km"] and c["extra_m"] < 1e-4 * 1000 * c["raw_line_in_the_strips_km"]


def test_base_map_lies_in_singapore():
    m = json.loads(MAP.read_text(encoding="utf-8")); assert set(m) == {"unit_deg", "land", "roads"} and set(m["roads"]) == {"1", "2", "3"} and m["unit_deg"] == sp.MAP_UNIT
    xy = [np.cumsum(np.reshape(p, (-1, 2)), axis=0) * m["unit_deg"] for p in m["land"] + sum(m["roads"].values(), [])]; every = np.concatenate(xy); assert every.min(0) == pytest.approx((103.6, 1.2), abs=0.06) and every.max(0) == pytest.approx((104.06, 1.47), abs=0.06)
    land = shapely.buffer(shapely.union_all([shapely.make_valid(shapely.Polygon(p)) for p in xy[:len(m["land"])]]), 600 / 111_200); assert all(land.contains(shapely.linestrings(p)) for p in xy[len(m["land"]):])       # no roads of Johor
    main = max((shapely.Polygon(p) for p in xy[:len(m["land"])]), key=lambda p: p.area); assert main.contains(shapely.Point(103.85298, 1.33974)) and main.area * 111.2 * 111.2 == pytest.approx(700, abs=80)       # km2; the stop 52361


def test_the_dictionary_describes_the_format(plans):
    text = (ROOT / "docs/DATA_DICTIONARY.md").read_text(encoding="utf-8"); part = text[text.index("### `docs/plans/"):text.index("### `docs/basemap.json`")]; about = json.loads((PLANS / "about.json").read_text(encoding="utf-8")); c = json.loads((ROOT / "outputs/stop_plan_check.json").read_text(encoding="utf-8"))
    table = {k: (what, codes) for k, what, codes in re.findall(r"^\| `(\w)` \| (.+?) \| (.*?) \|$", part, re.M)}; assert set(table) == set(sp.KINDS)
    for k, (what, codes) in sp.KINDS.items():
        assert table[k][0].startswith(what) and all(re.search(rf"\b{c}\b", table[k][1]) for c in codes), k
    assert all(f"| `{k}` |" in part for k in ("at", "deg", "from", "way", "side", "stop", "pole", "bay", "bus", "lines"))
    for figure in (f"{about['stops']:,} stops", f"{about['files']} files", f"{about['bytes'] / 1e6:.1f} MB", f"{about['largest_file_bytes'] / 1000:.0f} KB", f"{c['raw_line_in_the_strips_km']:,.0f} km", f"{about['stops_drawn_behind_the_kerb_and_not_at_the_mapped_pole']:,} stops", f"{c['lost_m']:.1f} m"):
        assert figure in part, figure
    left = re.search(r"Not drawn: (.+)", part)[1]; assert all(re.search(rf"\b{x}\b", left) for x in sp.LEFT_OUT)
