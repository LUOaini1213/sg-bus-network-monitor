"""The committed second look at the paint against the committed drawings and the committed screen. The rules are tested in test_stop_paint.py; the planted
bugs do not run this file."""
import sys
from pathlib import Path

import numpy as np
import pytest
import shapely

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


# Drawn and looked at one by one on 25 December 2026: here the box lies on the other side of the road and is seen through an opening in the median. Going straight
# down from the bay does not notice that; stop_paint.py does.
OTHER_SIDE = {"17071", "28509", "28539", "44119", "44801", "66301", "77221"}


def test_no_card_denies_what_its_own_drawing_shows(plans):
    """Read in another way than stop_paint.py does it, straight on the paper: go down from the bay, or from the kerb at the stop, for three lanes. No box and no
    bus lane may come before the first kerb, centre line or long solid line."""
    t = ss.read(ss.OUT / "stop_screen.csv").set_index("stop", drop=False); f = ss.read(ss.OUT / "stop_facts.csv").set_index("stop"); wrong = []; flagged = t[(t.no_help_out == "yes") | (t.slow_no_bus_lane == "yes")]
    for s, help_, slow in flagged[["stop", "no_help_out", "slow_no_bus_lane"]].itertuples(index=False):
        r = plans[s]; line = lambda kinds, least=0.0: shapely.union_all([g for g in (shapely.linestrings(sp.large(v)) for k in kinds for v in r["lines"].get(k, [])) if g.length >= least]); end = line("kc").union(line("m", 12.0))

        def seen(kinds, places, top):
            """Metres of road beside which such paint comes first."""
            paint, n = line(kinds), 0
            for x in places:
                down = shapely.linestrings([(x, top(x) - .3), (x, top(x) - 11.1)]); hit, stop = shapely.intersection(paint, down), shapely.intersection(end, down); n += not hit.is_empty and (stop.is_empty or hit.bounds[3] > stop.bounds[3])
            return n
        if help_ == "yes" and "bay" in r and f.exit_taper_m[s] == f.exit_taper_m[s]:
            bay = shapely.make_valid(shapely.polygons(sp.large(r["bay"]))); floor = lambda x: (lambda g: g.bounds[1] if not g.is_empty else np.nan)(bay.intersection(shapely.linestrings([(x, -99), (x, 99)])))
            here = [x for x in np.arange(f.front_m[s] - f.exit_taper_m[s] + 1, f.front_m[s]) if floor(x) == floor(x)]
            if seen("pqnbf", here, floor) > 3 and s != "76329":                                             # there the road bends so much that straight down is not across the road
                wrong.append((s, "way out"))
        if slow == "yes" and seen("bf", np.arange(-11, 1), lambda x: r["side"][0] - 10) > 3:
            wrong.append((s, "stop"))
    assert {s for s, _ in wrong} <= OTHER_SIDE, sorted({s for s, _ in wrong} - OTHER_SIDE)
    assert len(plans) > 4900 and len(flagged) > 1500


def test_the_stops_that_two_reviews_named():
    t = ss.read(ss.OUT / "stop_screen.csv").set_index("stop"); named = "91059 78119 70201 46571 44709 40249 54489 23371 28289 28299 60269 61039 62021 75379 45321 66599".split(); assert set(t.no_help_out[named]) == {"cannot tell"} and t.paint_in_drawing[named].str.contains("beside the way out").all()
    assert set(t.slow_no_bus_lane[["04019", "06129", "75379"]]) == {"cannot tell"} and (t.bus_lane[["83101", "05069", "60159"]] == "normal").all() and set(t.slow_no_bus_lane[["83101", "05069", "60159"]]) == {"no"}
    assert t.measures[["28289", "91059"]].fillna("").str.contains("box").sum() == 0
