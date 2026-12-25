"""The committed second look at the paint against the committed drawings and the committed screen. The rules are tested in test_stop_paint.py; the planted
bugs do not run this file."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_paint as pt  # noqa: E402
import stop_plan as sp  # noqa: E402
import stop_screen as ss  # noqa: E402


@pytest.fixture(scope="module")
def plans():
    return pt.read_plans()


def test_the_committed_table_follows_from_the_committed_drawings(tmp_path):
    pt.main(["--out", str(tmp_path)]); assert (tmp_path / ss.PAINT).read_text() == (ss.OUT / ss.PAINT).read_text(), "run python src/stop_paint.py"


def test_no_card_denies_what_its_own_drawing_shows(plans):
    """Read in another way than stop_paint.py does it: straight from the numbers of the drawing, between the stop's kerb and the first kerb or centre line."""
    t = ss.read(ss.OUT / "stop_screen.csv").set_index("stop", drop=False); f = ss.read(ss.OUT / "stop_facts.csv").set_index("stop"); wrong = []
    inside = lambda xy, a, b: ((xy[:, 0] >= a) & (xy[:, 0] <= b) & (xy[:, 1] <= 0) & (xy[:, 1] >= -9)).sum() >= 8
    for s in t.stop[(t.no_help_out == "yes") | (t.slow_no_bus_lane == "yes")]:
        r = plans[s]; kerb = r["side"][0] - 10; dense = lambda k: [np.concatenate([np.linspace(p, q, max(int(np.hypot(*(q - p)) * 2), 2)) for p, q in zip(v[:-1], v[1:])]) - [0, kerb] for v in map(sp.large, r["lines"].get(k, []))]
        walls = [v for k in "kc" for v in dense(k)]; free = lambda xy, a, b: not any(((w[:, 0] > a) & (w[:, 0] < b) & (w[:, 1] < -4.5) & (w[:, 1] > xy[(xy[:, 0] >= a) & (xy[:, 0] <= b), 1].max(initial=-99) + .5)).any() for w in walls)
        seen = lambda kinds, a, b: any(inside(v, a, b) and free(v, a, b) for k in kinds for v in dense(k))
        if t.no_help_out[s] == "yes" and r["bay"] and f.exit_taper_m[s] == f.exit_taper_m[s] and seen("pqnbf", f.front_m[s] - f.exit_taper_m[s], f.front_m[s]):
            wrong.append((s, "way out"))
        if t.slow_no_bus_lane[s] == "yes" and seen("bf", -12, 0):
            wrong.append((s, "stop"))
    assert wrong == [] and len(plans) > 4900


def test_the_stops_that_two_reviews_named():
    t = ss.read(ss.OUT / "stop_screen.csv").set_index("stop"); named = "91059 78119 70201 46571 44709 40249 54489 23371 28289 28299 60269 61039 62021 75379 45321 66599".split(); assert set(t.no_help_out[named]) == {"cannot tell"} and t.paint_in_drawing[named].str.contains("beside the way out").all()
    assert set(t.slow_no_bus_lane[["04019", "06129", "75379"]]) == {"cannot tell"} and (t.bus_lane[["83101", "05069", "60159"]] == "normal").all() and set(t.slow_no_bus_lane[["83101", "05069", "60159"]]) == {"no"}
    assert t.measures[["28289", "91059"]].fillna("").str.contains("box").sum() == 0
