"""The second look at the drawings: src/stop_paint.py on hand-made drawings, and the committed table against the committed drawings."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_page as pg  # noqa: E402
import stop_paint as pt  # noqa: E402
import stop_plan as sp  # noqa: E402
import stop_screen as ss  # noqa: E402

R = ss.load_rules()
KERB = [(-60, 3.7), (-40, 3.7), (-20, 7.4), (10, 7.4), (30, 3.7), (180, 3.7)]                                    # a bay: straight part to 10 m, way out from 10 to 30 m, lanes' edge at 3.7 m
CENTRE, FAR = [(-60, -2), (180, -2)], [(-60, -14), (180, -14)]


def drawing(kerb=KERB, bay=True, way=((-60, 0), (180, 0)), **lines):
    """A record as in docs/plans/. The road line lies 7.4 m to the right of the kerb at the stop."""
    r = {"from": -60.0, "way": sp.small(way), "side": [17.4, -20.6], "lines": {"k": [sp.small(kerb), sp.small(FAR)], **{k: [sp.small(p) for p in v] for k, v in lines.items()}}}
    if bay:
        r["bay"] = sp.small([(-40, 3.7), (-20, 7.4), (10, 7.4), (30, 3.7), (-40, 3.7)])
    return r


def look(record, **changes):
    r = pt.look(record, SimpleNamespace(**{**dict(stop="10001", stop_form="bay", two_way="no", front_m=30.0, exit_taper_m=20.0), **changes}), R); return r["exit_paint"], None if math.isnan(r["exit_paint_from_m"]) else r["exit_paint_from_m"], r["lane_paint"]


NONE = ("", None, "no")


def box(a, b, low, high):
    return [[(a, low), (b, low), (b, high), (a, high), (a, low)], [(a, low), (b, high)]]


@pytest.mark.parametrize("lines, seen", [
    ({}, NONE), ({"n": box(12, 28, 0.5, 3.5)}, ("a yellow box", -18, "no")), ({"n": box(12, 28, 4, 6)}, ("a yellow box", -18, "no")),              # in the next lane; read as lying in the bay
    ({"n": box(39, 55, 0.5, 3.5)}, ("a yellow box", 9, "no")), ({"n": box(40, 55, 0.5, 3.5)}, NONE), ({"n": box(-5, 9, 0.5, 3.5)}, NONE), ({"n": box(-5, 11, 0.5, 3.5)}, NONE), ({"n": box(-5, 12, 0.5, 3.5)}, ("a yellow box", -20, "no")),
    ({"n": box(12, 28, -13, -7.5)}, NONE), ({"n": box(12, 28, -13, -7.3)}, ("a yellow box", -18, "no")),                                    # 11.1 m from the edge is the limit
    ({"p": [[(12, 2), (30, 2)]]}, ("a give-way box", -18, "no")), ({"q": [[(12, 2), (30, 2)]]}, ("give-way lines", -18, "no")), ({"b": [[(12, 0.2), (90, 0.2)]]}, ("bus lane paint", -18, "no")), ({"f": [[(12, 0.2), (90, 0.2)]]}, ("bus lane paint", -18, "no")),
    ({"n": box(12, 28, 0.5, 3.5), "p": [[(12, 2), (30, 2)]], "b": [[(15, 0.2), (90, 0.2)]], "f": [[(14, 0), (90, 0)]]}, ("a give-way box; a yellow box; bus lane paint", -18, "no")),
    ({"b": [[(12, 5), (14.9, -5), (17, -12)]]}, NONE), ({"w": [[(12, 2), (30, 2)]]}, NONE)])                                                        # paint across the road; a lane line
def test_paint_beside_the_way_out(lines, seen):
    assert look(drawing(**lines)) == seen


def test_nothing_counts_behind_a_kerb_or_a_centre_line():
    beyond = {"b": [[(12, -5), (90, -5)]]}; wall = lambda **more: look(drawing(**beyond, **more))[0]; assert wall() == "bus lane paint" and wall(c=[[(-60, -2), (180, -2)]]) == "" == look({**drawing(**beyond), "lines": {**drawing(**beyond)["lines"], "k": [sp.small(KERB), sp.small(CENTRE)]}})[0]
    bar = [[(-60, -2), (180, -2)]]; assert wall(m=bar) == "bus lane paint" and look(drawing(**beyond, m=bar), two_way="yes")[0] == "" and look(drawing(**beyond, m=[[(12, -2), (23.9, -2)], [(24, -2), (35, -2)]]), two_way="yes")[0] == "bus lane paint"      # on a road drawn as one line a long solid line is its middle


def test_only_a_bay_has_a_way_out_and_its_taper_may_be_unknown():
    d = drawing(n=box(12, 28, 0.5, 3.5)); assert look(d, stop_form="in-lane") == NONE == look(d, stop_form="unclear") and look(d, exit_taper_m=float("nan")) == ("a yellow box", -18, "no") and look(drawing(n=box(2, 9, 0.5, 3.5)), exit_taper_m=float("nan")) == NONE
    assert look(drawing(n=box(2, 9, 0.5, 3.5)), exit_taper_m=28.0)[0] == "a yellow box"


@pytest.mark.parametrize("line, there", [((-50, 0.2, 60, 0.2), "yes"), ((-50, 0.2, -12.5, 0.2), "yes"), ((-50, 0.2, -13.5, 0.2), "no"), ((0.5, 0.2, 60, 0.2), "yes"), ((1.5, 0.2, 60, 0.2), "no"), ((-50, -7.3, 60, -7.3), "yes"), ((-50, -7.6, 60, -7.6), "no"), ((-15, 5, 3, -5), "no")])
def test_a_bus_lane_beside_the_stop(line, there):
    """From 15 m before the stop to 3 m after it, at least 3 m of it, along the road and not across it."""
    d = drawing(b=[[line[:2], line[2:]]]); assert look(d)[2] == there and look(drawing(f=[[line[:2], line[2:]]]))[2] == there
    flat = drawing(kerb=[(-60, 7.4), (180, 7.4)], bay=False, b=[[line[:2], line[2:]]]); assert look(flat, stop_form="in-lane")[2] == ("no" if line[1] == -7.3 else there)           # without a bay the edge is the kerb, 3.7 m further left


def test_the_edge_follows_the_kerb_past_the_bay():
    """As at stop 45321: the road narrows after the bay, and its own kerb must not hide the box."""
    bend = [*KERB[:5], (32, 3.7), (45, -4), (180, -4)]; d = drawing(kerb=bend, n=box(33, 60, -11, -5)); assert look(d) == ("a yellow box", 3, "no")
    frame = pt.frame_of(d); low, high = pt.lanes_edge(d, frame, 25, 60); assert low[0] == pytest.approx(3.7) and high[0] == pytest.approx(4.625, abs=.05) and low[-1] == pytest.approx(-4, abs=.05)
    gap = drawing(kerb=[(-60, 3.7), (-40, 3.7)]); low, _ = pt.lanes_edge(gap, pt.frame_of(gap), 25, 60); assert low[-1] == pytest.approx(3.7)                              # no kerb drawn: its last place holds
    side = drawing(kerb=[*KERB[:5], (40, 3.7), (40, 60)]); low, _ = pt.lanes_edge(side, pt.frame_of(side), 35, 60); assert low[-1] == pytest.approx(3.7)


def test_metres_are_counted_along_a_road_that_bends():
    turn = [(-60, 0), (20, 0), (20, -160)]; d = {**drawing(bay=False), "way": sp.small(turn), "lines": {"k": [], "b": [sp.small([(24, -10), (24, -60)])]}}; frame = pt.frame_of(d); assert frame.sd([(24, -10)])[0][0] == pytest.approx(30) and frame.sd([(24, -10)])[1][0] == pytest.approx(4)
    assert pt.beside(d, frame, ("b",), 28.0, 40.0, R).tolist() == list(range(30, 41)) and pt.beside(d, frame, ("b",), 41.0, 40.0, R).tolist() == []


def test_the_table_has_a_row_for_every_drawing():
    layout = pd.DataFrame({"stop": ["10002", "10001", "10003"], "stop_form": "bay", "two_way": "no"}); facts = pd.DataFrame({"stop": ["10001", "10002", "10003"], "front_m": 30.0, "exit_taper_m": 20.0})
    t = pt.build({"10001": drawing(), "10002": drawing(n=box(12, 28, 0.5, 3.5))}, layout, facts, R); assert list(t) == list(pt.COLUMNS) and t.stop.tolist() == ["10001", "10002"] and t.exit_paint.tolist() == ["", "a yellow box"]


# ---------------------------------------------------------------- the committed files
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
