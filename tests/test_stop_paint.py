"""The second look at the drawings: src/stop_paint.py on hand-made drawings. The committed table is tested in test_stop_paint_results.py."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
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
    r = pt.look(record, SimpleNamespace(**{**dict(stop="10001", stop_form="bay", two_way="no", lanes=2.0, osm_lanes=2.0, strip_m=float("nan"), front_m=30.0, exit_taper_m=20.0), **changes}), R); return r["exit_paint"], None if math.isnan(r["exit_paint_from_m"]) else r["exit_paint_from_m"], r["lane_paint"]


NONE = ("", None, "no")


def box(a, b, low, high):
    return [[(a, low), (b, low), (b, high), (a, high), (a, low)], [(a, low), (b, high)]]


@pytest.mark.parametrize("lines, seen", [
    ({}, NONE), ({"n": box(12, 28, 0.5, 3.5)}, ("a yellow box", -18, "no")), ({"n": box(12, 28, 4, 6)}, ("a yellow box", -18, "no")),              # in the next lane; read as lying in the bay
    ({"n": box(39, 55, 0.5, 3.5)}, ("a yellow box", 9, "no")), ({"n": box(40, 55, 0.5, 3.5)}, NONE), ({"n": box(-5, 9, 0.5, 3.5)}, NONE), ({"n": box(-5, 11, 0.5, 3.5)}, NONE), ({"n": box(-5, 12, 0.5, 3.5)}, ("a yellow box", -20, "no")),
    ({"n": box(12, 28, -13, -7.5)}, NONE), ({"n": box(12, 28, -13, -7.3)}, ("a yellow box", -18, "no")),                                    # 11.1 m from the edge is the limit
    ({"p": [[(12, 2), (30, 2)]]}, ("a bus priority box", -18, "no")), ({"q": [[(12, 2), (30, 2)]]}, ("give-way lines", -18, "no")), ({"b": [[(12, 0.2), (90, 0.2)]]}, ("bus lane paint", -18, "no")), ({"f": [[(12, 0.2), (90, 0.2)]]}, ("bus lane paint", -18, "no")),
    ({"n": box(12, 28, 0.5, 3.5), "p": [[(12, 2), (30, 2)]], "b": [[(15, 0.2), (90, 0.2)]], "f": [[(14, 0), (90, 0)]]}, ("a bus priority box; a yellow box; bus lane paint", -18, "no")),
    ({"b": [[(12, 0.2), (90, 0.2)]], "f": [[(16, 0), (90, 0)]]}, ("bus lane paint", -18, "no")),                                                     # the first of two kinds with one name
    ({"b": [[(12, 5), (14.9, -5), (17, -12)]]}, NONE), ({"w": [[(12, 2), (30, 2)]]}, NONE)])                                                        # paint across the road; a lane line
def test_paint_beside_the_way_out(lines, seen):
    assert look(drawing(**lines)) == seen


def test_nothing_counts_behind_a_kerb_or_a_centre_line():
    beyond = {"b": [[(12, -5), (90, -5)]]}; wall = lambda **more: look(drawing(**beyond, **more))[0]; assert wall() == "bus lane paint" and wall(c=[[(-60, -2), (180, -2)]]) == "" == look({**drawing(**beyond), "lines": {**drawing(**beyond)["lines"], "k": [sp.small(KERB), sp.small(CENTRE)]}})[0]
    bar = [[(-60, -2), (180, -2)]]; assert wall(m=bar) == "bus lane paint" and look(drawing(**beyond, m=bar), two_way="yes")[0] == "" and look(drawing(**beyond, m=[[(x, -2), (x + 11.9, -2)] for x in range(-60, 168, 12)]), two_way="yes")[0] == "bus lane paint"      # on a road drawn as one line a long solid line is its middle


def test_an_opening_in_the_median_does_not_show_the_other_side():
    """As at 20 of the 42 stops that the first run found: a box for cars that turn across, on the other side of the road."""
    d = lambda *walls, k="k": {**drawing(n=box(20, 38, -6, -3.5)), "lines": {**drawing(n=box(20, 38, -6, -3.5))["lines"], k: [sp.small(KERB)] * (k == "k") + [sp.small(w) for w in walls]}}; first, then = [(-60, -3), (15, -3)], [(45, -3), (180, -3)]
    assert look(d())[0] == "a yellow box" and look(d(first, then))[0] == "" == look(d(first, then, k="c"))[0] and look(d(first))[0] == "a yellow box" == look(d(then))[0]            # an opening has two ends
    assert [look(d([(-60, -3), (a, -3)], [(b, -3), (180, -3)]))[0] for a, b in ((-3, 45), (-4, 45), (15, 62), (15, 63))] == ["", "a yellow box", "", "a yellow box"]             # each end within 40 m of the box, less the 3 m that have to be seen
    assert look(d([(-60, -3), (180, -3)], [(-60, -14), (180, -14)]))[0] == "" == look(d([(-60, -14), (180, -14)], [(-60, -3), (180, -3)]))[0]                                      # the nearer of two lines ends this side
    assert look(d([(-60, 1.5), (180, 1.5)]))[0] == "a yellow box" and look(d([(-60, 1.1), (180, 1.1)]))[0] == ""                                                                   # an island in the bay is not the median


def test_the_lanes_of_the_layout_table_end_this_side():
    d = drawing(n=box(12, 28, -6, -3.5)); assert look(d, strip_m=7.1)[0] == "" and look(d, strip_m=7.3)[0] == "a yellow box" and look(d, strip_m=7.1, osm_lanes=3.0)[0] == "a yellow box" == look(d, strip_m=7.1, lanes=3.0)[0] == look(d, strip_m=7.1, lanes=3.0, osm_lanes=float("nan"))[0]      # less than 2.5 m for each lane: cut short
    assert look(d, strip_m=7.1, lanes=float("nan"), osm_lanes=float("nan"))[0] == ""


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
    row = SimpleNamespace(two_way="no", lanes=2.0, osm_lanes=2.0, strip_m=float("nan")); turn = [(-60, 0), (20, 0), (20, -160)]; d = {**drawing(bay=False), "way": sp.small(turn), "lines": {"k": [], "b": [sp.small([(24, -10), (24, -60)])]}}; frame = pt.frame_of(d); assert frame.sd([(24, -10)])[0][0] == pytest.approx(30) and frame.sd([(24, -10)])[1][0] == pytest.approx(4)
    assert pt.beside(d, frame, ("b",), 28.0, 40.0, R, row).tolist() == list(range(30, 41)) and pt.beside(d, frame, ("b",), 41.0, 40.0, R, row).tolist() == []


def test_the_table_has_a_row_for_every_drawing():
    layout = pd.DataFrame({"stop": ["10002", "10001", "10003"], "stop_form": "bay", "two_way": "no", "lanes": 2.0, "osm_lanes": 2.0, "strip_m": 7.0}); facts = pd.DataFrame({"stop": ["10001", "10002", "10003"], "front_m": 30.0, "exit_taper_m": 20.0})
    t = pt.build({"10001": drawing(), "10002": drawing(n=box(12, 28, 0.5, 3.5))}, layout, facts, R); assert list(t) == list(pt.COLUMNS) and t.stop.tolist() == ["10001", "10002"] and t.exit_paint.tolist() == ["", "a yellow box"]
