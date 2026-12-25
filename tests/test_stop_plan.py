"""Scale drawings of the stops: src/stop_plan.py and src/stop_plan_check.py on small made-up streets with known answers, and docs/stop_plan.js
run by Node. The committed drawings are tested in test_stop_plan_results.py. No test reads LTA's or OpenStreetMap's files."""
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_layout as sl  # noqa: E402
import stop_plan as sp  # noqa: E402
import stop_plan_check as ck  # noqa: E402
from test_stop_layout import street  # noqa: E402

NAN = float("nan")


def lines(*points):
    return np.array([shapely.linestrings(p) for p in points])


def flat_frame(last=400.0):
    """A straight road east along y = 0 with the stop at x = 0."""
    return sl.Frame([(-300.0, 0.0), (last, 0.0)], (0.0, 5.0))


# ---------------------------------------------------------------- numbers of a record
def test_small_keeps_the_first_point_and_the_steps():
    assert sp.small([(1.04, -2.0), (1.06, -2.0), (3.0, 0.5)]) == [10, -20, 1, 0, 19, 25]
    assert sp.small([(1.01, 2.0), (1.02, 2.01)]) is None                                     # nothing left after rounding
    assert sp.small([(0, 0), (0.01, 0), (1, 0), (1, 0), (0, 0)]) == [0, 0, 10, 0, -10, 0]      # repeated points go, a way back stays


def test_large_undoes_small():
    p = np.array([(-59.94, 3.3), (0.0, 3.0), (12.3, -7.7)]); assert np.abs(sp.large(sp.small(p)) - p).max() <= 0.05


@pytest.mark.parametrize("heading, east, north", [(90, (10, 0), (0, 10)), (0, (0, -10), (10, 0)), (180, (0, 10), (-10, 0)), (270, (-10, 0), (0, -10))])
def test_turn_puts_the_travel_to_the_right_and_the_left_of_the_bus_up(heading, east, north):
    got = sp.turn([(110, 200), (100, 210)], (100, 200), heading); assert got == pytest.approx(np.array([east, north]), abs=1e-9)


def test_the_check_turns_back_by_its_own_formula():
    r = {"at": [100.0, 200.0], "deg": 37.0}; p = np.array([(110.0, 200.0), (93.0, 250.0)]); assert ck.to_map(sp.turn(p, r["at"], r["deg"]), r) == pytest.approx(p)


# ---------------------------------------------------------------- the strip along the road
def test_points_at_follows_the_road_and_goes_straight_on_past_its_ends():
    f = sl.Frame([(-100, 0), (50, 0), (50, 100)], (0, 3)); got = sp.points_at(f, [-110, 0, 60, 160], [2, 5, 1, 0])
    assert got == pytest.approx(np.array([(-110, 2), (0, 5), (49, 10), (50, 110)]), abs=1e-6)


def test_strip_runs_from_60_m_before_to_180_m_after_the_stop():
    area, ends = sp.strip(flat_frame(), 4.0); assert ends == (-60, 180) and area.bounds == pytest.approx((-60, 4 - 28, 180, 4 + 10), abs=0.02)
    area, ends = sp.strip(flat_frame(last=70), 9.0); assert ends == (-60, 90) and area.bounds == pytest.approx((-60, -19, 90, 19), abs=0.02)     # the road ends at a T-junction


def test_strip_has_no_gap_at_a_sharp_bend_however_far_the_kerb():
    f = sl.Frame([(-100, 0), (30, 0), (30, -300)], (0, 3))
    for d in (5.0, -40.0):
        area, _ = sp.strip(f, d); assert area.geom_type == "Polygon" and all(area.buffer(0.01).contains(shapely.Point(p)) for p in sp.points_at(f, [-59, -10, 60, 179], d))


def test_pieces_are_cut_joined_simplified_and_without_crumbs():
    area = shapely.box(0, 0, 100, 10); got = sp.pieces(lines([(-5, 1), (50, 1)], [(50, 1), (70, 1.05), (90, 1)], [(20, 9.9), (20, 30)], [(30, 5), (40, 5)], [(30, 5), (40, 5)], [(40, 5), (30, 5)]), area)
    xy = sorted(shapely.get_coordinates(p).tolist() for p in got); assert len(got) == 2                                    # the 0.1 m crumb at x = 20 is gone, the repeated line is there once
    assert sorted([sorted(xy[0]), sorted(xy[1])]) == [[[0, 1], [90, 1]], [[30, 5], [40, 5]]]                                # the joint and the 5 cm kink are gone
    assert sp.pieces(lines([(0, 50), (9, 50)]), area) == [] and len(sp.pieces(lines([(0, 1), (50, 1.5), (90, 1)]), area)[0].coords) == 3


# ---------------------------------------------------------------- what a line is
def test_stop_lines_and_crossings_on_the_buss_road():
    g = lines([(50, -3), (50, 3)], [(54, -3), (54, 3)], [(47, -3), (47, 3)], [(80, 1), (120, 1)], [(150, 0), (150, 2.3)], [(200, -3), (207, 3)], [(300, -3), (300, 3)], [(303, -3), (303, 3)])
    assert sp.across(flat_frame(), g, ["J", "J", "M", "J", "J", "J", "A4", "A4"]) == {0: "x", 1: "x", 2: "t", 6: "x", 7: "x"}       # 3: along the road; 4: too short; 5: askew
    assert sp.across(flat_frame(), g[[0]], ["J"]) == {0: "t"} and sp.across(flat_frame(), g[[0]], ["B"]) == {}


def test_stop_lines_and_crossings_on_other_roads():
    g = lines([(50, 20), (60, 20)], [(50, 23), (60, 23)], [(50, 26), (60, 26)], [(100, 20), (110, 20)], [(100, 27), (110, 27)], [(0, 40), (24, 40)], [(0, 43), (27, 43)], [(200, 20), (200, 30)], [(203, 25), (213, 25)])
    assert sp.on_other_roads(g, ["J", "J", "M", "J", "J", "M", "M", "J", "J"], {}) == {0: "x", 1: "x", 2: "t", 3: "t", 4: "t", 7: "t", 8: "t"}      # 3, 4: 7 m apart; 5, 6: only edge lines; 7, 8: square to each other
    assert sp.on_other_roads(g, ["A4", "A4", "M", "J", "B", "M", "M", "J", "J"], {3: "t"}) == {2: "t", 7: "t", 8: "t"}


def site_of(ctx, stands=((0.0, 8.6), (0.0, 9.0))):
    road = np.array([(0.0, 0.0), (300.0, 0.0)]); kerb, mark = sp.Lines(ctx.kerb.piece), sp.Lines(ctx.mark.piece, ctx.mark.code[ctx.mark.src], np.full(len(ctx.mark.piece), 2))
    at = np.array(stands[0]); return sp.read_site(kerb, mark, at, stands, road * -1, road), kerb, mark


def with_lines(ctx, *more):
    ctx.mark = sl.Layer(np.r_[ctx.mark.piece, lines(*[p for _, p in more])], np.r_[ctx.mark.code[ctx.mark.src], [c for c, _ in more]]); return ctx


def kind_of(more, bay=True, box=False, level=2, levels=None, island=None):
    """Kinds that the added lines get at the made-up street"""
    ctx = with_lines(street(bay=bay, box=box), *more)
    if island:
        ctx.kerb = sl.Layer(np.r_[ctx.kerb.piece, lines(island)])
    (site, _), _, mark = site_of(ctx); n = len(mark.geoms); mark.level = np.full(n, 2); k = len(more)
    if levels:
        mark.level[-k:] = levels
    return sp.kinds(sl.Frame([(-300.0, 0.0), (400.0, 0.0)], (0.0, 8.6)), site, mark, np.arange(n), level, shapely.multilinestrings(ctx.kerb.piece))[-k:].tolist()


def test_kinds_by_code():
    codes = {"B": "w", "B1": "w", "B2": "w", "C": "w", "A5": "w", "A": "e", "A2": "e", "C1": "e", "E": "c", "F": "m", "H": "m", "M": "m", "R": "m", "T": "m", "K": "z", "A4": "x", "A8": "x", "D": "g", "S": "s", "L": "b", "A1": "b",
             "A3": "b", "Q": "f", "Q1": "f", "Q2": "f", "A6": "f", "A7": "f", "Y": "p", "D1": "q", "N": "n", "J": "t", "G": "", "I": "", "O": "", "P": "", "U": "", "V": "", "W": "", "X": "", "Z": ""}
    assert dict(zip(codes, kind_of([(c, [(100, -8.0), (112, -8.0)] if c != "N" and codes[c] != "f" else [(200, -8.0), (212, -8.0)]) for c in codes]))) == {**codes}                         # on the median, away from the stop


def test_every_code_of_the_layer_is_drawn_or_named_as_left_out():
    known = {"A", "A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "B", "B1", "B2", "C", "C1", "D", "D1", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "Q1", "Q2", "R", "S", "T", "U", "V", "W", "X", "Y", "Z"}
    assert set(sp.KIND_OF) | set(sp.LEFT_OUT) == known and not set(sp.KIND_OF) & set(sp.LEFT_OUT) and set(ck.FITS) == set(sp.KIND_OF) and set(ck.NOT_DRAWN) | {ck.YELLOW} == set(sp.LEFT_OUT)
    assert all(sp.KIND_OF[c] in k for c, k in ck.FITS.items())


def test_long_solid_lines_are_the_shoulder_not_stop_lines():
    assert kind_of([("J", [(100, -8), (124.9, -8)]), ("J", [(100, -8.0), (125.1, -8.0)])]) == ["t", "m"]


def test_yellow_lines_at_the_stop():
    band, lane, outline = ("L", [(-15, 6.9), (0, 6.9)]), ("L", [(100, 0.2), (140, 0.2)]), ("G", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)])
    assert kind_of([band, lane]) == ["v", "b"]                                               # on the bay's kerb; a bus lane
    assert kind_of([outline, ("G", [(-60, 3.2), (-30, 3.2)]), ("G", [(80, 0.5), (90, 0.5)])], bay=False) == ["s", "v", ""]      # a parking line drawn on the stop's kerb shows as a yellow kerb
    assert kind_of([("S", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)]), ("S", [(-18, 3.0), (0, 3.0)])], bay=False) == ["s", "v"]


def test_a_yellow_outline_across_the_road_is_no_bus_lane():
    """The other carriageway has its kerbs at -10.5 and -17.5; a stop there faces the other way."""
    side, end, end2 = [(10, -14.5), (28, -14.5)], [(10, -14.6), (10, -17.4)], [(28, -14.4), (28, -17.4)]; whole = [(10, -17.4), (10, -14.5), (28, -14.5), (28, -17.4)]
    assert kind_of([("L", whole)]) == kind_of([("G", whole)]) == ["s"] and kind_of([("L", side), ("G", end), ("L", end2)]) == ["s"] * 3
    assert kind_of([("L", side)]) == ["b"] and kind_of([("L", [(-10, -17.0), (0, -14.5), (40, -14.5)])]) == ["b"]                      # no end bar; a bus lane that starts at a slant
    assert kind_of([("L", [(-30, -14.5), (60, -14.5), (60, -17.4)])]) == ["b"] and kind_of([("G", [(10, -17.2), (28, -17.2), (28, -19)])]) == [""]      # too long; a parking line into a driveway
    assert kind_of([("L", [(10, -13.0), (10, -14.5), (28, -14.5), (28, -13)])]) == ["b"]                                                # touches no kerb


def test_yellow_paint_along_other_kerbs_and_on_boxes():
    box = [("N", [(100, -7.5), (110, -7.5), (110, -4), (100, -4), (100, -7.5)]), ("N", [(100, -7.5), (110, -4)])]
    assert kind_of([("L", [(10, -17.0), (30, -17.0)]), ("S", [(10, -17.0), (30, -17.0)]), ("L", [(-30, -17.0), (60, -17.0)]), ("G", [(10, -17.0), (30, -17.0)])]) == ["v", "v", "b", ""]
    assert kind_of([*box, ("L", [(100, -4), (110, -7.5)]), ("L", [(110, -5.5), (150, -6.5)])]) == ["n", "n", "n", "b"] and kind_of([("N", [(-15, 6.9), (0, 6.9)])]) == ["v"]


def test_a_box_with_a_cross_in_it_is_a_yellow_box_whatever_its_code():
    """As at stops 28289 and 28299, where LTA's layer has the whole box with the code of a bus lane."""
    ring, one, two = [(100, -7.5), (110, -7.5), (110, 4), (100, 4), (100, -7.5)], [(100, -7.5), (110, 4)], [(100, 4), (105, -1.5), (110, -7.5)]; assert kind_of([("L", ring), ("L", one), ("L", two), ("L", [(110, 0.2), (150, 0.2)])], bay=False) == ["n"] * 3 + ["b"]
    ladder = [("L", [(100, 0.6), (120, 0.6)]), *(("L", [(x, 0.4), (x, 3.4)]) for x in (100.2, 105, 110, 115, 119.8))]; assert kind_of(ladder, bay=False) == ["s"] * 6 == kind_of(ladder[::-1], bay=False)                         # an outline with strokes across it (03111, 62171)
    assert kind_of([("L", ring), ("L", one)], bay=False) == ["b", "b"] and kind_of([("L", [(0, -8.3), (150, -7.7)]), ("L", [(0, -7.7), (150, -8.3)])], bay=False) == ["b", "b"] == kind_of([("L", one), ("L", two)], bay=False)          # nothing crosses; too long for a box; a cross without a box


def test_an_outline_that_only_the_layout_rules_see_and_a_line_on_an_island():
    assert kind_of([("G", [(-18, 3.4), (-14, 0.6), (-4, 0.6), (0, 3.4)])], bay=False) == ["s"]                                       # its ends are slanted, not square
    assert kind_of([("G", [(-8, 0.9), (8, 0.9)])], bay=False, island=[(-10, 0.3), (10, 0.3), (10, 0.6), (-10, 0.6), (-10, 0.3)]) == [""]      # beside an island, 2.6 m from the stop's kerb


def test_crossings_of_a_side_road_are_seen_too():
    assert kind_of([("J", [(56, 20), (64, 20)]), ("J", [(56, 23), (64, 23)]), ("M", [(56, 26), (64, 26)]), ("M", [(100, -8), (110, -8)])]) == ["x", "x", "t", "m"]


def test_the_yellow_line_beside_a_red_one_belongs_to_the_full_day_lane():
    assert kind_of([("Q1", [(80, 0.0), (140, 0.0)]), ("L", [(80, -0.5), (140, -0.5)]), ("A1", [(80, 0.6), (120, 0.6)]), ("L", [(80, -1.4), (140, -1.4)])]) == ["f", "f", "f", "b"]


def test_ticks_of_a_bus_lane_and_boxes_at_the_kerb_are_no_yellow_kerb():
    assert kind_of([("L", [(100, 3.4), (100, 2.6)]), ("N", [(-60, 3.4), (-52, 3.4)])], bay=False) == ["b", "v"] and kind_of([("N", [(53, 3.5), (65, 3.5)])], bay=False) == ["n"]      # the last one closes the box across the side road


def test_lines_on_another_level_are_set_apart():
    assert kind_of([("B", [(20, 9), (60, 9)]), ("I", [(20, 9), (60, 9)]), ("B", [(20, 9), (60, 9)])], levels=[9, 9, 2]) == ["o", "", "w"]


# ---------------------------------------------------------------- one stop from the lines to the record
def rows(form="bay", kerb="bay", front=20.0, back=-41.0, taper=19.0, straight=18.0, x=0.0, y=8.6, used="LTA", heading=90.0):
    return SimpleNamespace(stop="10001", x=x, y=y, heading_deg=heading, kerb_type=kerb, stop_form=form, straight_m=straight, position_from=used), SimpleNamespace(front_m=front, back_m=back, exit_taper_m=taper)


def make(ctx, row, fact, stands=((0.0, 8.6), (0.0, 9.0)), at=None):
    _, kerb, mark = site_of(ctx); road = np.array([(x, 0.0) for x in range(0, 301, 20)]); at = np.array(stands[0] if at is None else at, float)
    return sp.record(kerb, mark, row, fact, at, stands, 2, road * -1, road)


def metres(r, kind):
    return [np.round(sp.large(p), 1).tolist() for p in r["lines"].get(kind, [])]


def test_record_of_a_bay():
    r, missing = make(with_lines(street(), ("I", [(60, -3.3), (100, -3.3)]), ("N", [(4, 3.2), (24, 3.2), (24, 0.4), (4, 0.4), (4, 3.2)])), *rows())
    assert r["at"] == [0.0, 8.6] and r["deg"] == 90 and r["from"] == -60 and sp.large(r["way"]).tolist() == pytest.approx(np.array([(-60, -8.6), (180, -8.6)]), abs=0.01)
    assert r["side"] == [7.2 + 10, 7.2 - 28] and r["stop"] == [0, 0] and "pole" not in r                  # the kerb of the bay is 7.2 m from the road line
    bay = np.array(shapely.Polygon(sp.large(r["bay"])).bounds); assert bay == pytest.approx((-41, 3.5 - 8.6, 20, 7.2 - 8.6), abs=0.15) and shapely.Polygon(sp.large(r["bay"])).area == pytest.approx(3.7 * (18 + 45 / 2), abs=2)
    assert r["bus"] == [1.0, 1.0, -1.7, 0.0]                                                                          # the straight part ends 1 m past the pole and is 18 m long
    k = [p for p in metres(r, "k") if [1.0, -1.4] in p]; assert len(k) == 1 and [-17.0, -1.4] in k[0] and k[0][0] == [-60, -5.1]
    assert [[45, -12], [45, -5.2]] in metres(r, "t") and len(r["lines"]["x"]) == 2 and metres(r, "p") == [[[5, -6.8], [23, -6.8]]] and len(r["lines"]["q"]) == len(r["lines"]["n"]) == 1 and missing == {"I": pytest.approx(40)}


def test_the_road_side_of_the_stop_is_up_and_the_line_is_not_mirrored():
    """The same street turned on the map: the record must not change, so north, the pole and the kerb stay on the left of the bus."""
    a, _ = make(street(), *rows()); turned = street(); spin = lambda g: shapely.transform(np.asarray(g), lambda p: np.c_[-p[:, 1], p[:, 0]])          # a quarter turn to the left: the road now runs north
    kerb, mark = sp.Lines(spin(turned.kerb.piece)), sp.Lines(spin(turned.mark.piece), turned.mark.code[turned.mark.src], np.full(len(turned.mark.piece), 2)); road = np.array([(0.0, x) for x in range(0, 301, 20)])
    b, _ = sp.record(kerb, mark, *rows(x=-8.6, y=0.0, heading=0.0), np.array([-8.6, 0.0]), ((-8.6, 0.0), None), 2, road * -1, road)
    assert {k: v for k, v in b.items() if k not in ("at", "deg", "lines")} == {k: v for k, v in a.items() if k not in ("at", "deg", "lines")} and {k: len(v) for k, v in b["lines"].items()} == {k: len(v) for k, v in a["lines"].items()}
    near = [p for p in metres(b, "k") if [1.0, -1.4] in p]; assert near and metres(b, "p") == metres(a, "p") == [[[5, -6.8], [23, -6.8]]]


def test_other_input_files_stop_the_run():
    for change in ({"straight": 32.0}, {"kerb": "in-lane"}, {"heading": 95.0}):
        with pytest.raises(ValueError, match="other input files"):
            make(street(), *rows(**change))


def test_record_of_a_stop_in_the_lane():
    r, _ = make(street(bay=False, box=True), *rows("in-lane", "in-lane", front=0.0, back=-18.0, taper=NAN, straight=NAN)); assert "bay" not in r and r["bus"] == [0.0, 0.0, -5.4, 0.0] and len(r["lines"]["s"]) == 1 and r["side"] == [13.5, -24.5]


def test_the_bus_stands_at_the_pole_as_far_as_bay_and_outline_allow():
    site = SimpleNamespace(boxes=[], frame=flat_frame(), kerbs={"left": np.where((sl.STN >= -17) & (sl.STN <= 1), 7.2, 3.5)}); lane = {"taper": NAN, "straight": NAN}

    def place(*a, **k):
        front, corner, way = sp.bus_place(site, *rows(*a, **k)); assert way == pytest.approx([1, 0], abs=1e-6) and corner[0] == pytest.approx(front, abs=1e-6); return front, round(float(corner[1]), 2)
    assert place(front=-1.0, taper=3.0, straight=13.0) == (-4, 3.2)                          # the straight part ends before the pole; the tail reaches the taper, so the bus stands out
    assert place(front=1.0, taper=0.0, straight=18.0) == (1, 6.9)
    site.kerbs["left"] = np.full(len(sl.STN), 3.5); assert place(front=60.0, taper=20.0, straight=60.0) == (0, 3.2)      # long bay from -20 to 40: at the pole
    assert place(front=60.0, taper=20.0, straight=35.0)[0] == 23.0                           # it starts at 5: a bus length further on
    assert place(front=30.0, taper=20.0, straight=5.0)[0] == 10.0                            # shorter than a bus: its front at the end of it
    assert place("unclear", "unclear", front=0.0, back=NAN, **lane)[0] == 0.0
    assert place("in-lane", "in-lane", front=12.0, back=-20.0, **lane) == (0, 3.2) and place("in-lane", "in-lane", front=-5.0, back=-23.0, **lane)[0] == -5.0
    site.boxes = [{"from": -30.0, "to": -7.0}]; assert place("unclear", "unclear", front=0.0, back=NAN, **lane)[0] == -7.0 and place("in-lane", "in-lane", front=0.0, back=NAN, **lane)[0] == 0.0
    site.boxes = [{"from": -40.0, "to": -11.0}]; assert place("unclear", "unclear", front=0.0, back=NAN, **lane)[0] == 0.0
    site.kerbs["left"] = np.full(len(sl.STN), np.nan); assert sp.bus_place(site, *rows()) is None


def test_the_bus_stands_along_the_kerb_where_that_is_askew_to_the_road():
    site = SimpleNamespace(boxes=[], frame=flat_frame(), kerbs={"left": 5.0 + 0.2 * sl.STN}); row, fact = rows("in-lane", "in-lane", front=0.0, back=-20.0, taper=NAN, straight=NAN)
    front, corner, way = sp.bus_place(site, row, fact); kerb = shapely.linestrings([(-60, -7), (60, 17)]); assert way[1] / way[0] == pytest.approx(0.2, abs=0.01)
    assert [shapely.distance(kerb, shapely.Point(corner - way * back)) for back in (0, 9, 18)] == pytest.approx([0.3] * 3, abs=0.02) and corner[1] < 5                 # 0.3 m off all along, on the road side
    site.kerbs["left"] = 5.0 + 2.0 * sl.STN; way = sp.bus_place(site, row, fact)[2]; assert way[1] / way[0] == pytest.approx(0.5)                                      # never more than half a metre per metre


def test_near_a_dead_end_the_stop_keeps_its_own_side_of_the_road():
    """The mapped road runs 100 m east and comes back on the same line; the stop is on the way back, 60 m from the end."""
    back = np.array([(40.0, 0.0), (100.0, 0.0), (-150.0, 0.0)]); ahead = np.array([(40.0, 0.0), (-260.0, 0.0)]); near = sl.Frame(sl.smooth_line(np.r_[back[::-1], ahead[1:]]), (40, 5))
    for zero, way in ((300.0, -1), (190.0, 1)):                                                        # on the way back, and on the way out
        near.zero = zero; f = sp.long_frame(back, ahead, near); here = sp.points_at(near, 0.0); assert sp.points_at(f, [0, 30, -30]) == pytest.approx(np.array([here, here + [30 * way, 0], here - [30 * way, 0]]), abs=0.3)
    with pytest.raises(ValueError, match="passes the stop at"):
        sp.long_frame(back + [0, 30], ahead + [0, 30], near)


@pytest.mark.parametrize("pole, drawn, given", [((0.0, 8.6), 8.6, True), ((0.0, 7.3), 7.3, True), ((0.0, 7.1), 8.2, False), ((0.0, 13.1), 13.1, True), ((0.0, 13.3), 8.2, False), ((30.0, 2.0), 4.5, False)])
def test_a_pole_mapped_on_the_road_is_drawn_behind_the_kerb(pole, drawn, given):
    (site, _), _, _ = site_of(street()); s, d, fits = sp.stop_place(site, pole); assert (s, d, fits) == (pytest.approx(pole[0]), pytest.approx(drawn, abs=0.05), given)


def test_ltas_own_point_is_kept_where_the_drawing_does_not_use_it():
    moved, _ = make(street(), *rows(y=2.0), stands=((0.0, 2.0), None)); assert moved["stop"] == pytest.approx([0, 6.2], abs=0.1) and moved["pole"] == [0, 0]
    osm, _ = make(street(), *rows(y=9.0, used="OSM"), stands=((40.0, 8.6), (0.0, 9.0)), at=(0.0, 9.0)); assert osm["stop"] == [0, 0] and osm["pole"] == [40, -0.4]


def test_a_bay_that_only_the_paint_shows():
    ctx = street(bay=False); ctx.kerb = sl.Layer(lines([(-400, 3.5), (-76, 3.5), (-70, 6.9), (56, 6.9), (62, 3.5), (400, 3.5)], [(-400, -3.5), (400, -3.5)]))
    ctx.mark = sl.Layer(lines([(-40, 6.6), (-20, 3.5), (5, 3.5), (25, 6.6)], [(-400, 0), (400, 0)]), ["A", "B"]); r, _ = make(ctx, *rows(kerb="unclear", front=25.0, back=-40.0, taper=NAN, straight=NAN))
    assert shapely.Polygon(sp.large(r["bay"])).area == pytest.approx(3.4 * 25 + 40 / 2 * 3.4, abs=8)                                         # between line A and the kerb
    assert "bay" not in make(ctx, *rows("unclear", "unclear", front=0.0, back=NAN, taper=NAN, straight=NAN))[0]
    lane = with_lines(street(bay=False), ("A", [(-30, 3.4), (-15, 0.8), (2, 0.8), (15, 3.4)])); assert "bay" not in make(lane, *rows("in-lane", "in-lane", front=0.0, back=-18.0, taper=NAN, straight=NAN))[0]      # line A alone makes no bay


# ---------------------------------------------------------------- files
def test_lines_of_a_shapefile_are_read_in_parts_and_only_near_the_roads(tmp_path):
    gpd = pytest.importorskip("geopandas"); g = [shapely.LineString([(i * 10, 0), (i * 10, 5)]) for i in range(7)]; g[4] = shapely.MultiLineString([[(40, 0), (40, 5)], [(900, 0), (900, 5)]])
    gpd.GeoDataFrame({"LVL_NUM": [2, 2, 9, 2, 2, 7, 2], "TYP_CD": list("ABCDEFG")}, geometry=g, crs=3414).to_file(tmp_path / "x.shp"); zone = shapely.box(15, 0, 55, 5)
    xy, start, code, level, total = sp.near_lines(tmp_path / "x.shp", "TYP_CD", np.array([zone]), part=2)
    assert "".join(code) == "CDEF" and level.tolist() == [9, 2, 2, 7] and total == 7 and [p[0].tolist() for p in sp.unpack(xy, start)] == [[20, 0], [30, 0], [40, 0], [50, 0]]
    xy, start, code, level, total = sp.near_lines(tmp_path / "x.shp", None, np.array([zone]), part=100); assert len(start) == 5 and set(code) == {""} and set(level) == {2}


def test_a_dotted_crossing_line_becomes_one_line():
    dots = [[(x + 3, 2 * x), (x + 3.09, 2 * x + 0.18)] for x in np.arange(0, 4, 0.25)]; g = shapely.MultiLineString([dots[i] for i in (3, 0, 5, 1, 2, 4, *range(6, 16))]); got = sp.undotted(g, "A4")
    assert got.geom_type == "LineString" and got.length == pytest.approx(np.hypot(3.84, 7.68), abs=0.01) and sorted([got.coords[0], got.coords[-1]]) == [(3, 0), (6.84, 7.68)]
    assert sp.undotted(g, "F") is g and sp.undotted(shapely.MultiLineString([[(i, 0), (i + 0.6, 0)] for i in range(5)]), "A4").geom_type == "MultiLineString"


def test_plans_go_to_one_file_per_hundred_codes_and_old_files_go(tmp_path):
    (tmp_path / "999.json").write_text("{}"); (tmp_path / "keep.json").write_text("{}"); about = sp.write_plans({"52361": {"a": [1]}, "52399": {"a": []}, "01012": {"a": [2]}}, tmp_path, {"x": 1})
    assert sorted(f.name for f in tmp_path.iterdir()) == ["010.json", "523.json", "about.json", "keep.json"] and json.loads((tmp_path / "523.json").read_text()) == {"unit_m": 0.1, "stops": {"52361": {"a": [1]}, "52399": {"a": []}}}
    assert (about["stops"], about["files"], about["most_stops_in_a_file"], about["x"]) == (3, 2, 2, 1) and about["bytes"] == sum((tmp_path / f).stat().st_size for f in ("010.json", "523.json")) and about == json.loads((tmp_path / "about.json").read_text())


def test_only_street_stops_with_a_kerb_are_drawn():
    t = pd.DataFrame({"stop": list("abc"), "status": ["ok", "ok", "no kerb line at the stop"], "place": ["street", "interchange or terminal", "street"]}); assert list(sp.drawn(t).stop) == ["a"]


def files_for(tmp_path, monkeypatch, way=1):
    """Raw files of the made-up street for the first three steps"""
    gpd = pytest.importorskip("geopandas"); duckdb = pytest.importorskip("duckdb"); ctx = street(); geo = tmp_path / "geo"
    for folder, name, data in (("BusStopLocation/a", "BusStop", {"BUS_STOP_N": ["10001 "], "LVL_NUM": [2], "geometry": [shapely.Point(0, 8.6)]}), ("KerbLine/a", "KerbLine", {"OBJECTID": range(len(ctx.kerb.piece)), "geometry": list(ctx.kerb.piece)}),
                               ("LaneMarking/a", "LaneMarking", {"TYP_CD": ctx.mark.code[ctx.mark.src].astype(str), "LVL_NUM": 2, "geometry": list(ctx.mark.piece)})):
        (geo / folder).mkdir(parents=True); gpd.GeoDataFrame(data, crs=3414).to_file(geo / folder / f"{name}.shp")
    con = duckdb.connect(str(tmp_path / "x.duckdb")); con.execute("create table stops as select '10001' BusStopCode, 'Main Rd' RoadName, 1.0 Latitude, 103.0 Longitude, null::double osm_lat, null::double osm_lon")
    con.execute("create table bus_routes as select '5' ServiceNo, 1 Direction, 1 StopSequence, '10001' BusStopCode"); con.close(); monkeypatch.setattr(sl, "read_osm", lambda *a: ()); monkeypatch.setattr(sl, "Roads", lambda *a: ctx.roads)
    row, fact = rows(); pd.DataFrame([{**vars(row), "osm_way": way, "status": "ok", "place": "street", "lta_x": 0.0, "lta_y": 8.6}]).to_csv(tmp_path / "layout.csv", index=False); pd.DataFrame([{"stop": "10001", **vars(fact)}]).to_csv(tmp_path / "facts.csv", index=False)
    return ["--layout", str(tmp_path / "layout.csv"), "--facts", str(tmp_path / "facts.csv"), "--geo", str(geo), "--db", str(tmp_path / "x.duckdb"), "--cache", str(tmp_path / "cache"), "--out", str(tmp_path / "plans")]


def test_the_three_steps_and_the_check_on_files(tmp_path, monkeypatch):
    args = files_for(tmp_path, monkeypatch); [sp.main([step, *args]) for step in ("ways", "lines", "plans")]; plans = ck.load(tmp_path / "plans"); alone, _ = make(street(), *rows())
    assert list(plans) == ["10001"] and plans["10001"]["bus"] == alone["bus"] and {k: len(v) for k, v in plans["10001"]["lines"].items()} == {k: len(v) for k, v in alone["lines"].items()}
    about = json.loads((tmp_path / "plans/about.json").read_text()); assert about["stops"] == 1 and about["stops_drawn_behind_the_kerb_and_not_at_the_mapped_pole"] == 0
    ck.main(["lines", "--plans", str(tmp_path / "plans"), "--geo", args[args.index("--geo") + 1], "--out", str(tmp_path / "check.json"), "--part", "3"]); c = json.loads((tmp_path / "check.json").read_text())
    assert c["lost_m"] == c["extra_m"] == 0 and c["stops_with_more_than_1_m_lost_or_extra"] == 0 and (c["stops_with_more_paint_right_of_the_kerb"], c["stops_with_more_paint_left_of_the_kerb"]) == (1, 0) and c["raw_line_in_the_strips_km"] > 1


def test_another_road_than_the_table_says_stops_the_run(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="another road"):
        sp.main(["ways", *files_for(tmp_path, monkeypatch, way=7)])


# ---------------------------------------------------------------- the check finds what it is meant to find
def raw_layers():
    ctx = street(); return [(np.asarray(ctx.kerb.piece), np.full(len(ctx.kerb.piece), "kerb")), (np.asarray(ctx.mark.piece), ctx.mark.code[ctx.mark.src].astype(str))]


@pytest.mark.parametrize("spoil, found", [
    (lambda r: None, False), (lambda r: r["lines"].pop("p"), True), (lambda r: r["lines"]["k"].pop(0), True), (lambda r: r["lines"].update(w=r["lines"].pop("b")), True),
    (lambda r: r.update(deg=r["deg"] + 2), True), (lambda r: r.update(at=[r["at"][0], r["at"][1] + 0.6]), True),
    (lambda r: r["lines"].update({k: [[n if i % 2 == 0 else -n for i, n in enumerate(p)] for p in v] for k, v in r["lines"].items()}), True),              # mirrored
    (lambda r: r["lines"]["e"].append([0, -100, 0, -50, 30, 0]), True)])                                                                                  # a line that is not there
def test_the_check_sees_a_lost_moved_mirrored_or_invented_line(spoil, found):
    r, _ = make(street(), *rows()); spoil(r); per, codes = ck.compare({"10001": r}, raw_layers()); assert bool(per.lost_m.iloc[0] > 1 or per.extra_m.iloc[0] > 1) == found
    assert codes["kerb"][0] > 400


def test_the_check_sees_on_which_side_the_road_is():
    r, _ = make(street(), *rows()); right, left = ck.paint_beside(r); assert right > 60 and left == 0; r["lines"] = {k: [[n if i % 2 == 0 else -n for i, n in enumerate(p)] for p in v] for k, v in r["lines"].items()}; r["bus"][2] *= -1
    right, left = ck.paint_beside(r); assert left > 60 and right == 0 and ck.paint_beside({**r, "lines": {}}) == (0, 0)


def test_the_check_counts_parking_lines_apart():
    r, _ = make(street(), *rows()); layers = raw_layers(); layers.append((lines([(60, -3.3), (100, -3.3)], [(60, -3.0), (90, -3.0)]), np.array(["I", "G"]))); per, codes = ck.compare({"10001": r}, layers)
    before = per.raw_m.iloc[0]; assert per.lost_m.iloc[0] < 0.1 and codes["I"][1] == pytest.approx(40) and codes["G"][1] == pytest.approx(30)
    assert ck.compare({"10001": r}, layers + [layers[0]])[0].raw_m.iloc[0] == pytest.approx(before)                              # a line stored twice counts once


# ---------------------------------------------------------------- the base map
def test_base_map_joins_roads_drops_small_islands_and_rounds_to_steps():
    got = sp.main_roads([{"highway": "motorway"}, {"highway": "motorway"}, {"highway": "primary"}, {"highway": "motorway_link"}, {"highway": "residential"}, {"highway": "secondary"}, {"highway": "trunk"}],
                        [*lines([(0, 0), (9, 0)], [(9, 0), (20, 0)], [(0, 5), (9, 5)], [(0, 7), (9, 7)], [(0, 8), (9, 8)]), None, lines([(0, 9), (5, 9)])[0]])
    assert {c: sorted(g.length for g in v) for c, v in got.items()} == {1: [5, 20], 2: [9]}
    big, touching, islet = shapely.box(0, 0, 1000, 1000), shapely.box(1003, 0, 2000, 1000), shapely.box(5000, 0, 5300, 300); land = sp.outline([big, touching, islet])
    assert len(land) == 1 and shapely.Polygon(land[0]).area == pytest.approx(2e6, rel=0.01)          # the 3 m gap between two areas is closed, 9 hectares are left out
    assert [g.length for g in sp.in_singapore(lines([(500, 500), (500, 5000)], [(500, 3000), (500, 5000)]), land)] == [900]      # 400 m past the coast; the second road is abroad
    assert sp.small_map([[(103.80004, 1.30001), (103.80012, 1.30001), (103.80013, 1.30001)], [(103.8, 1.3), (103.80001, 1.3)]]) == [[1038000, 13000, 1, 0]]


# ---------------------------------------------------------------- the drawing function, run by Node
NODE = shutil.which("node")
if os.environ.get("CI") and not NODE:
    raise RuntimeError("Node is needed to test docs/stop_plan.js")
js = pytest.mark.skipif(not NODE, reason="Node is not installed")
SIMPLE = {"at": [1000.0, 2000.0], "deg": 90.0, "from": -60.0, "way": [-600, -80, 2400, 0], "side": [15.0, -23.0], "stop": [0.0, 0.0], "bus": [0.0, 0.0, -3.3, 0.0], "bay": [-400, -30, 200, 30, 300, 0, 100, -30, -600, 0],
          "lines": {"k": [[-600, -30, 2400, 0]], "w": [[-600, -80, 2400, 0]], "t": [[500, -110, 0, 80]], "n": [[600, -110, 0, 80, 100, 0, 0, -80, -100, 0]]}}


def run_js(expression, *data):
    """Value of a JavaScript expression with the module as P and the data as D[0], D[1] ..."""
    code = f"const P=require({json.dumps(str(ROOT / 'docs/stop_plan.js'))});let t='';process.stdin.on('data',c=>t+=c).on('end',()=>{{const D=JSON.parse(t);process.stdout.write(JSON.stringify({expression}))}})"
    r = subprocess.run([NODE, "-e", code], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8", timeout=60); assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


def draw(options=None, record=None):
    """The drawing as text and as a tree without name spaces"""
    text = run_js("P.svg(D[0], D[1])", record or SIMPLE, options or {}); return text, ET.fromstring(text.replace('xmlns="http://www.w3.org/2000/svg"', ""))


def path(e):
    return np.array([[float(v) for v in p.split(",")] for p in re.split(r"[ML]", e.get("d").rstrip("Z")) if p])


def one(tree, name, tag="path"):
    return [e for e in tree.iter(tag) if name in (e.get("class") or "").split()]


@js
def test_the_scale_bar_the_bus_and_the_road_have_one_scale():
    _, t = draw({"width": 700, "from": -60, "to": 180}); scale = (700 - 12) / 240; kerb, bus = path(one(t, "k")[0]), path(one(t, "bus")[0])
    assert np.ptp(kerb[:, 0]) == pytest.approx(240 * scale, abs=0.2) and np.ptp(bus[:, 0]) == pytest.approx(18 * scale, abs=0.2) and np.ptp(bus[:, 1]) == pytest.approx(2.55 * scale, abs=0.2)
    rule = one(t, "rule")[0].get("d"); long = float(re.search(r"h([\d.]+)", rule)[1]); label = [e.text for e in one(t, "foot", "text") if re.fullmatch(r"\d+ m", e.text)][0]; assert long == pytest.approx(int(label.split()[0]) * scale, abs=0.1) and 50 <= long <= 130


@js
def test_left_of_the_bus_is_up_and_ahead_is_right():
    _, t = draw({"from": -60, "to": 180}); kerb, lane, line, bus = (path(one(t, k)[0]) for k in ("k", "w", "t", "bus")); stop = one(t, "stop", "circle")[0]
    assert float(stop.get("cy")) < kerb[0, 1] < bus[:, 1].min() < lane[0, 1] and line[0, 0] > float(stop.get("cx")) == pytest.approx(bus[:, 0].max(), abs=0.1) and kerb[0, 0] < kerb[1, 0]


@js
def test_distances_start_and_end_where_the_caller_says():
    text, t = draw({"width": 700, "distances": [{"from": 20, "to": 50, "label": "30 m to the stop line"}, {"from": 20, "to": 100, "label": "80 m asked", "asked": True}, {"from": 20, "to": 400, "label": "380 m", "asked": True}]})
    line = path(one(t, "t")[0])[0, 0]; marks = one(t, "mark"); a, b, c = map(path, marks); per_m = (line - float(one(t, "stop", "circle")[0].get("cx"))) / 50
    assert a[-1, 0] == pytest.approx(line, abs=0.2) and np.ptp(a[:, 0]) == pytest.approx(30 * per_m, abs=0.2) and np.ptp(b[:, 0]) == pytest.approx(80 * per_m, abs=0.2) and [("asked" in m.get("class")) for m in marks] == [False, True, True]
    assert a[0, 1] - b[0, 1] >= 20 and a[0, 1] < path(one(t, "k")[0])[0, 1] and len(one(t, "end")) == 2 + 2 + 2 and c[-1, 0] <= 700      # the last one runs out of the drawing: an arrow head and no end mark
    assert {e.text for e in one(t, "label", "text")} == {"30 m to the stop line", "80 m asked", "380 m"}


@js
def test_the_window_follows_the_distances_unless_the_caller_sets_it():
    s = lambda o: run_js("(o => { const r = P.svg(D[0], o); const m = /viewBox=\"0 0 ([\\d.]+) ([\\d.]+)\"/.exec(r); return [P.text(D[0], o), +m[1], +m[2]]; })(D[1])", SIMPLE, o)
    assert "from 40 m before to 60 m after" in s({})[0] and "from 40 m before to 118 m after" in s({"distances": [{"from": 8, "to": 100, "label": "x"}]})[0] and "from 20 m before to 90 m after" in s({"from": -20, "to": 90, "distances": [{"from": 8, "to": 100, "label": "x"}]})[0]
    assert "from 60 m before to 180 m after" in s({"from": -500, "to": 500})[0] and s({"width": 343})[1] == 343 and s({"width": 10})[1] == 240


@js
def test_the_arrow_of_travel_never_touches_the_north_arrow():
    for width in range(280, 720, 20):
        _, t = draw({"width": width, "from": -30, "to": 50}); way, north = one(t, "way")[0].get("d"), next(e for e in one(t, "foot", "text") if e.text == "N"); x, y = map(float, re.match(r"M([\d.]+),([\d.]+)h22", way).groups()); assert abs(y - float(north.get("y"))) > 12 or x + 22 + 6 < float(north.get("x")) - 9, width


@js
def test_the_text_alternative_names_the_stop_the_side_and_the_distances():
    text = run_js("P.text(D[0], D[1])", SIMPLE, {"stop": "52361", "name": "Blk 1", "distances": [{"from": 8, "to": 50, "label": "42 m to the stop line"}, {"from": 8, "to": 90, "label": "82 m asked for", "asked": True}]})
    for part in ("stop 52361, Blk 1", "left to right", "upper side of the road, on the left of the bus", "The stop is a bay", "A bus 18 m long", "show here: stop line, yellow box and lane line.", "Marked: 42 m to the stop line.", "Asked for: 82 m asked for."):
        assert part in text
    plain = run_js("P.text(D[0], {bus: false})", {**{k: v for k, v in SIMPLE.items() if k != "bay"}, "lines": {"k": SIMPLE["lines"]["k"]}}); assert "bay" not in plain and "bus 18 m" not in plain and "layers show" not in plain
    svg, t = draw({"stop": "52361", "name": "Blk 1"}); assert t.get("role") == "img" and t.get("aria-labelledby").split() == [t.find("title").get("id"), t.find("desc").get("id")] and t.find("title").text == "Plan of stop 52361, to scale" and "Blk 1" in t.find("desc").text


@js
def test_only_what_can_be_seen_is_named():
    far = run_js("P.text(D[0], {from: -40, to: 45})", SIMPLE); assert "stop line" not in far and "yellow box" not in far
    _, t = draw({"from": -40, "to": 55}); names = [e.text for e in one(t, "foot", "text")]; assert "stop line" in names and "yellow box" not in names and "lane line" in names and "bus 18 m long, for size" in names and "bay" in names
    assert "kerb" not in [e.text for e in one(draw({"key": False})[1], "foot", "text")]


@js
def test_text_from_the_caller_cannot_become_markup():
    bad = '<img src=x onerror="alert(1)">&\''; text, t = draw({"stop": bad, "name": bad, "distances": [{"from": 0, "to": 30, "label": bad}]}); assert "<img" not in text and 'onerror="' not in text and bad in t.find("desc").text and bad in [e.text for e in one(t, "label", "text")]
    assert re.fullmatch(r"[\w-]+", t.get("class")) and t.get("class") + "-t" == t.find("title").get("id")


@js
def test_nothing_is_loaded_from_elsewhere():
    source = (ROOT / "docs/stop_plan.js").read_text(encoding="utf-8"); links = set(re.findall(r"https?://[\w./]+", source)); assert links == {"http://www.w3.org/2000/svg"} and "import" not in re.findall(r"\bimport\b", source) and "url(#" in source


def contrast(a, b):
    lum = lambda h: sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))); x, y = sorted((lum(a), lum(b)), reverse=True); return (x + 0.05) / (y + 0.05)


@js
def test_light_and_dark_colours_can_be_read():
    """Letters 4.5 to 1 on the page and on the drawing, lines 3 to 1 on the drawing (WCAG 2.1)."""
    looks = {}
    for theme in ("light", "dark"):
        text, _ = draw({"theme": theme}); c = dict(re.findall(r"--(\w+):(#\w{6})", text)); looks[theme] = c; page = {"light": "#ffffff", "dark": "#12171c"}[theme]; assert "prefers-color-scheme" not in text
        assert min(contrast(c["ink"], c[g]) for g in ("ground", "halo", "bay")) >= 4.5 and min(contrast(c[k], page) for k in ("ink", "soft")) >= 4.5 and contrast(c["buslabel"], c["bus"]) >= 4.5
        assert {k: round(contrast(c[k], c["ground"]), 1) for k in sp.KINDS if contrast(c[k], c["ground"]) < (3 if k not in "mzo" else 2)} == {} and contrast(c["bus"], c["ground"]) >= 3
    text, _ = draw(); both = re.findall(r"--ink:(#\w{6})", text); assert both == [looks["light"]["ink"], looks["dark"]["ink"]] and text.index("prefers-color-scheme:dark") > text.index(both[0])


@js
def test_lines_that_share_a_colour_differ_in_dashes_or_clearly_in_width():
    kinds = run_js("P.KINDS"); assert set(kinds) == set(sp.KINDS); text, _ = draw({"theme": "light"}); c = dict(re.findall(r"--(\w+):(#\w{6})", text)); order = list(kinds)
    same = [i + j for n, i in enumerate(order) for j in order[:n] if c[i] == c[j] and kinds[i][2] == kinds[j][2] and abs(kinds[i][1] - kinds[j][1]) < 0.8]; assert same == ["zm"]       # thin white lines, both plain; the zigzag shows by its shape


@js
def test_buses_where_the_caller_wants_them():
    front = lambda o: [round(float(path(b)[:, 0].max()), 1) for b in one(draw({"from": -60, "to": 180, "width": 700, **o})[1], "bus")]; scale = 688 / 240; x = lambda s: pytest.approx(6 + (60 + s) * scale, abs=0.15)
    assert front({}) == [x(0)] and front({"bus": False}) == [] and front({"bus": 12}) == [x(12)] and front({"bus": [0, -20]}) == [x(0), x(-20)] and front({"record": 1}) == [x(0)]


@js
def test_a_give_way_box_is_shown_3_m_wide_around_ltas_line():
    _, t = draw({"from": -60, "to": 180, "width": 700}, {**SIMPLE, "lines": {**SIMPLE["lines"], "p": [[100, -55, 200, 0]]}}); band, box = one(t, "band")[0], one(t, "p")[0]
    assert float(band.get("stroke-width")) == pytest.approx(3 * 688 / 240, abs=0.05) and band.get("d") == box.get("d") and "bus priority box, shown 3 m wide" in [e.text for e in one(t, "foot", "text")] and not one(draw()[1], "band")


@js
def test_a_bend_is_followed():
    bend = {**SIMPLE, "way": [-600, 0, 900, 0, 0, -1500], "from": -60.0}; at = run_js("[[-70, 0], [0, 2], [40, 3], [30, 0]].map(q => P.road(D[0]).at(q[0], q[1]))", bend); assert np.array(at) == pytest.approx(np.array([(-70, 0), (0, 2), (33, -10), (30, 0)]), abs=1e-6)
    assert run_js("P.points([10, 20, -5, 0, 0, 7])") == [[1, 2], [0.5, 2], [0.5, 2.7]] and run_js("P.road(D[0]).last", bend) == pytest.approx(180)


@js
@pytest.mark.parametrize("side, turn, area, near", [
    ([15.0, -23.0], -1, 38 * 240 + 15 * 15 / 2 - 23 * 23, 0), ([15.0, -23.0], 1, 38 * 240 + 23 * 23 / 2 - 15 * 15, 0), ([-33.0, -71.0], -1, 38 * 240 - 38 * 38, 0), ([-33.0, -71.0], 1, 38 * 240 + (71 * 71 - 33 * 33) / 2, 33 * 0.5 ** 0.5),
    ([71.0, 33.0], -1, 38 * 240 + (71 * 71 - 33 * 33) / 2, 33 * 0.5 ** 0.5), ([71.0, 33.0], 1, 38 * 240 - 38 * 38, 0)])
def test_the_strip_has_no_hole_and_no_spike_at_a_sharp_bend(side, turn, area, near):
    """90 m east, a right angle to the right (-1) or left (1), 150 m on. On the outer side the corner is cut straight, on the inner side the two arms overlap."""
    bend = {**SIMPLE, "way": [-600, 0, 900, 0, 0, 1500 * turn], "side": side}; t = [shapely.Polygon(p) for p in run_js("P.strip(D[0], -60, 180)", bend)]; whole = shapely.union_all(shapely.buffer(t, 0.001))
    assert whole.geom_type == "Polygon" and not [h for h in whole.interiors if shapely.Polygon(h).area > 0.1] and whole.area == pytest.approx(area, abs=5) and all(p.exterior.is_ccw for p in t)
    assert shapely.distance(whole, shapely.linestrings([(-60, 0), (30, 0), (30, 150 * turn)])) == pytest.approx(near, abs=0.1)


@js
def test_north_and_file_names():
    tip = lambda deg: (lambda p: p[1] - p[0])(path(one(draw(record={**SIMPLE, "deg": deg})[1], "north")[0])); assert [np.sign(np.round(tip(d))).tolist() for d in (0, 90, 180, 270)] == [[1, 0], [0, -1], [-1, 0], [0, 1]]       # bus to the north: north is right; to the east: up
    for width in (240, 343, 900):
        text, t = draw({"width": width}); row = {}
        for e in one(t, "foot", "text"):
            row.setdefault(e.get("y"), []).append((float(e.get("x")) - (0 if e.get("text-anchor") is None else 6 * len(e.text)), 6 * len(e.text)))
        assert all(x + w <= x2 for v in row.values() for (x, w), (x2, _) in zip(sorted(v), sorted(v)[1:]))                              # no two texts on one another
        assert len(one(t, "way")) == 1 and "Buses travel this way" in [e.text for e in one(t, "foot", "text")] and max(float(e.get("y")) for e in t.iter("text")) < float(t.get("viewBox").split()[3])
    assert run_js("[P.file('52361'), P.file('01012', 'x/')]") == ["plans/523.json", "x/010.json"] == ["plans/" + sp.file_of("52361"), "x/" + sp.file_of("01012")]
