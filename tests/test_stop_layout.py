"""Road layout at stops (src/stop_layout.py) on hand-made kerbs and one small made-up street with known answers."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import stop_layout as sl  # noqa: E402
import stop_layout_check as ck  # noqa: E402

S = sl.STN
FLAT = np.full(len(S), 3.5)
RIGHT = np.full(len(S), -3.5)
SINGLE = [-42, -17, 1, 21]          # LTA single bus bay: 25 m in, 18 m straight, 20 m out


def recess(at, depth=3.7):
    return np.interp(S, at, [0, depth, depth, 0])


def judge(left, right=RIGHT):
    return sl.set_back({"left": np.asarray(left, float), "right": np.asarray(right, float)})


# ---------------------------------------------------------------- set-back
@pytest.mark.parametrize("name, at", [("single", SINGLE), ("double", [-56, -31, 1, 21]), ("triple", [-70, -45, 1, 21])])
def test_standard_lta_bays_are_measured_to_the_metre(name, at):
    r = judge(FLAT + recess(at))
    assert r["kerb_type"] == "bay"
    assert r["set_back_m"] == pytest.approx(3.7, abs=0.01) and r["deepest_m"] == pytest.approx(3.7, abs=0.01)
    assert r["straight_m"] == sl.BAY_STRAIGHT[name]
    assert r["taper_in_m"] == pytest.approx(25, abs=2) and r["taper_out_m"] == pytest.approx(20, abs=2)
    # room for the widest legal vehicle: the straight part plus the ends of the tapers that are still 2.6 m deep
    assert r["room_m"] == pytest.approx(at[2] - at[1] + (25 + 20) * (1 - 2.6 / 3.7), abs=2)


def test_straight_kerb_is_in_lane():
    r = judge(FLAT)
    assert r["kerb_type"] == "in-lane" and r["set_back_m"] == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize("depth, kind", [(1.8, "in-lane"), (2.3, "bay")])
def test_depth_limit_is_two_metres(depth, kind):
    assert judge(FLAT + recess(SINGLE, depth))["kerb_type"] == kind


def test_a_shallow_bay_gives_no_room_for_the_widest_vehicle():
    assert judge(FLAT + recess(SINGLE, 2.3))["room_m"] == 0


def test_a_recess_shorter_than_a_bus_is_not_a_bay():
    assert judge(FLAT + recess([-14, -10, -4, 0]))["kerb_type"] == "in-lane"


def test_a_long_shallow_recess_is_a_wide_lane_but_a_deep_one_is_a_bay():
    at = [-80, -60, 5, 25]                             # 65 m straight: longer than LTA's longest bay (46 m)
    assert judge(FLAT + recess(at, 2.3))["kerb_type"] != "bay"
    assert judge(FLAT + recess(at, 3.4))["kerb_type"] == "bay"


def test_a_recess_longer_than_any_set_of_bays_is_unclear():
    r = judge(FLAT + recess([-76, -70, 56, 62], 3.4))                                   # 126 m straight
    assert (r["kerb_type"], r["unclear_why"]) == ("unclear", "set back, but not a closed recess")


def test_a_deep_bay_inside_a_long_shallow_recess_is_found():
    left = FLAT + recess([-105, -100, 55, 60], 2.0) + np.interp(S, [-25, -8, 10], [0, 4.0, 0])       # pointed: no straight part
    r = judge(left)
    assert r["kerb_type"] == "bay" and r["bay_from_m"] > -30 and r["bay_to_m"] < 15


def test_the_straight_part_is_measured_at_the_back_of_the_bay():
    # beyond the bay the kerb runs level for 24 m and then falls away with the road: that level piece is not the bay
    left = np.interp(S, [-40, -15, 3, 24, 48, 72], [3.5, 7.0, 7.0, 3.0, 2.8, 0.1]); left[S > 72] = np.nan; right = np.full(len(S), np.nan)
    r = judge(left, right)
    assert r["kerb_type"] == "bay" and r["straight_m"] == 18 and r["set_back_m"] == pytest.approx(3.8, abs=0.2)


def test_a_stretch_ends_where_the_kerb_is_missing_for_long():
    v = np.where(np.abs(S) <= 40, 3.0, 0.0); short, long = v.copy(), v.copy(); short[(S > 5) & (S <= 15)] = np.nan; long[(S > 5) & (S <= 25)] = np.nan
    assert sl.stretch(short, -12, 1.5) == (-40, 40) and sl.stretch(long, -12, 1.5) == (-40, 5)


def test_a_bay_away_from_the_stop_does_not_count():
    assert judge(FLAT + recess([30, 45, 63, 80]))["kerb_type"] == "in-lane"


def test_road_that_shifts_sideways_is_not_a_bay_but_a_bay_on_it_is():
    bulge = 3.0 * np.exp(-((S + 5) / 28) ** 2)         # both kerbs swing out by 3 m and back
    assert judge(FLAT + bulge, RIGHT + bulge)["kerb_type"] == "in-lane"
    dip = -bulge                                       # both kerbs swing the other way and hide part of the bay
    r = judge(FLAT + dip + recess(SINGLE), RIGHT + dip)
    assert r["kerb_type"] == "bay" and r["reference"] == "opposite kerb" and r["set_back_m"] == pytest.approx(3.7, abs=0.2)


def test_a_bay_on_the_other_side_of_the_road_does_not_make_one_here():
    assert judge(FLAT, RIGHT - recess(SINGLE))["kerb_type"] == "in-lane"


@pytest.mark.parametrize("left, why", [
    (FLAT + np.interp(S, [-55, -35], [0, 3.3]), "kerb steps back before the stop and stays back"),
    (FLAT + np.interp(S, [20, 40], [3.3, 0]), "kerb comes in after the stop")])
def test_a_kerb_that_steps_on_one_side_only_is_unclear(left, why):
    r = judge(left)
    assert (r["kerb_type"], r["unclear_why"]) == ("unclear", why)


def test_recess_that_runs_into_a_side_road_is_unclear():
    left = FLAT + np.interp(S, [-60, -40, 30, 31], [0, 3.5, 3.5, 0]); left[(S > 30) & (S < 48)] = np.nan
    r = judge(left)
    assert (r["kerb_type"], r["unclear_why"]) == ("unclear", "recess runs into a side road")


def test_a_deep_set_back_that_never_closes_is_not_called_in_lane():
    left = FLAT + np.interp(S, [-60, -40, 40, 60], [0, 6.0, 6.0, 5.2]); left[S > 62] = np.nan; right = RIGHT.copy(); right[S > 62] = np.nan
    assert judge(left, right)["kerb_type"] == "unclear"


def test_bay_that_opens_from_a_side_road_stays_a_bay():
    left = FLAT + np.interp(S, [-31, -30, 1, 21], [0, 3.7, 3.7, 0]); left[(S > -45) & (S < -30)] = np.nan
    r = judge(left)
    assert r["kerb_type"] == "bay" and r["opens_from_side_road"] and not r["runs_into_side_road"]


def test_of_two_joined_recesses_only_the_one_at_the_stop_is_measured():
    left = FLAT + np.interp(S, [-125, -110, -60, -45, -30, -20, 5, 25], [0, 6, 6, 2.6, 2.6, 6, 6, 0])
    r = judge(left)
    assert r["kerb_type"] == "bay" and r["bay_from_m"] > -45 and r["bay_to_m"] < 25


def test_unknown_when_the_kerb_is_missing_at_the_stop():
    left = FLAT.copy(); left[(S > -50) & (S < 40)] = np.nan
    assert judge(left)["kerb_type"] == "unknown"


def test_string_touches_a_straight_kerb_and_spans_a_recess():
    line = sl.string_line(FLAT + recess(SINGLE))
    assert np.allclose(line, 3.5)
    assert np.isnan(sl.string_line(np.where(S < 0, np.nan, FLAT))[S < 0]).all()


def test_driveway_notches_are_removed_and_a_bay_is_kept():
    kerb = FLAT + recess(SINGLE); kerb[(S >= 40) & (S < 47)] += 5
    clean = sl.without_notches(kerb)
    assert clean[(S >= 40) & (S < 47)].max() == pytest.approx(3.5)
    assert clean[(S >= -15) & (S <= 0)].min() == pytest.approx(7.2)


# ---------------------------------------------------------------- following the kerb
def lines_at(offsets):
    """Station crossings (k, d) from {offset array or constant: (first, last)}."""
    k, d = [], []
    for y, a, b in offsets:
        m = (S >= a) & (S <= b); k.append(S[m].astype(int)); d.append(np.broadcast_to(y, len(S))[m] if np.ndim(y) else np.full(m.sum(), y))
    return np.concatenate(k), np.concatenate(d)


def test_follower_bridges_a_side_road_and_takes_the_kerb_that_lines_up():
    k, d = lines_at([(3.5, -130, 10), (3.6, 25, 110), (-1.2, 11, 60)])       # an island edge 4.7 m to the right starts in the gap
    kerb = sl.follow_kerb(k, d, 0, 3.5)
    assert np.isnan(kerb[(S > 10) & (S < 25)]).all()
    assert np.allclose(kerb[S >= 25], 3.6)


def test_follower_never_crosses_to_the_other_side_of_the_road():
    k, d = lines_at([(3.0, -130, 10), (-1.0, 11, 110)])
    floor = np.full(len(S), 0.0)
    assert np.isnan(sl.follow_kerb(k, d, 0, 3.0, floor)[S > 10]).all()


def test_carriageway_is_the_strip_that_holds_the_road_line_with_the_pole_at_its_left():
    k, d = lines_at([(-12.0, -20, 20), (-4.0, -20, 20), (4.0, -20, 20), (9.0, -20, 20)])
    q, left, right, cost = sl.carriageway(k, d, 5.0)
    assert (left, right) == (4.0, -4.0)


def test_a_stop_on_a_parallel_road_is_not_given_the_main_road_kerb():
    # main road -4..5.5, separator 5.5..7.3, side strip 7.3..12.7 with the pole just behind it
    k, d = lines_at([(-4.0, -20, 20), (5.5, -20, 20), (7.3, -20, 20), (12.7, -20, 20)])
    assert sl.carriageway(k, d, 13.0)[1] == 12.7


def test_a_pole_drawn_on_the_road_does_not_turn_the_divider_into_a_carriageway():
    # divider -7.2..-3.6, road -3.6..7.7; LTA's pole stands on the road near the divider, OSM's node behind the left kerb
    k, d = lines_at([(-20.0, -130, 110), (-7.2, -130, 110), (-3.6, -130, 110), (7.7, -130, 110)])
    assert sl.kerbs(k, d, [-0.3])["left"][130] == -3.6 and sl.kerbs(k, d, [-0.3, -0.3, 10.8])["left"][130] == 7.7


def test_a_bay_behind_a_long_island_keeps_its_own_kerb():
    # road -7..4, island 4..7, bay 7..12: the pole stands behind the bay's kerb, OSM's node on the island
    k, d = lines_at([(-7.0, -130, 110), (4.0, -130, 110), (7.0, -130, 110), (12.0, -130, 110)])
    assert sl.kerbs(k, d, [13.5, 13.5, 5.5])["left"][130] == 12.0


def test_a_median_that_ends_does_not_hand_over_to_the_left_kerb():
    # one lane beside a median that ends 13 m after the stop; there the left kerb comes back to within 4 m of its line
    left = np.interp(S, [-36, -12, 8, 22], [-0.3, 3.0, 3.9, -0.3]); k, d = lines_at([(left, -130, 110), (-4.0, -130, 13), (-10.6, -130, 110)])
    got = sl.kerbs(k, d, [7.1]); r = sl.set_back(got)
    assert np.allclose(got["left"][S >= 22], -0.3) and not (np.abs(got["right"] + 0.3) < 0.5).any() and r["kerb_type"] == "bay"


def named(offsets):
    """lines_at plus the line number of each crossing; offsets carry (y, first, last, line)"""
    k, d = lines_at([o[:3] for o in offsets]); return k, d, np.concatenate([np.full(int(((S >= a) & (S <= b)).sum()), i) for _, a, b, i in offsets])


def test_a_strip_between_two_sides_of_one_kerb_line_is_a_divider():
    # road -7.5..0, divider 0..4.3 (one kerb line around it), road 4.3..11.6 with the pole at its left kerb
    k, d, line = named([(-7.5, -20, 20, 0), (0.0, -20, 20, 1), (4.3, -20, 20, 1), (11.6, -20, 20, 2)]); q = np.arange(-20, 21); lanes = np.r_[q, q], np.r_[q * 0 + 8.0, q * 0 - 3.5]
    assert sl.carriageway(k, d, 10.6, line, lanes)[1:3] == (11.6, 4.3)
    assert sl.carriageway(k, d, 10.6, line, (np.empty(0), np.empty(0)))[1:3] == (4.3, 0.0)           # no paint anywhere: nothing to go by
    k, d, line = named([(-4.0, -20, 20, 0), (5.5, -20, 20, 1), (7.3, -20, 20, 2), (12.7, -20, 20, 3)])
    assert sl.carriageway(k, d, 13.0, line, (q, q * 0 + 1.0))[1] == 12.7                             # a side strip of one lane has no lane line either


def test_a_wide_road_with_a_painted_median_is_one_road():
    k, d = lines_at([(-23.0, -20, 20), (9.6, -20, 20)])
    assert sl.carriageway(k, d, 14.0)[1:3] == (9.6, -23.0)


@pytest.mark.parametrize("lta, osm", [((0.0, 8.6), (0.0, 9.0)), ((0.0, 4.0), (0.0, 3.9)), ((0.0, -1.5), (0.0, -1.5))])
def test_a_former_kerb_across_the_mouth_does_not_hide_the_bay(lta, osm):
    r, _ = sl.describe(street(old_kerb=True, lta_at=lta, osm_at=osm), "10001")         # pole behind the bay, at the former kerb, on the road
    assert (r["kerb_type"], r["straight_m"], r["lanes"], r["lanes_from"]) == ("bay", 18, 2, "LTA markings") and r["set_back_m"] == pytest.approx(3.7, abs=0.1)


def test_a_line_behind_a_bay_does_not_make_the_bay_deeper():
    ctx = street(); behind = shapely.linestrings([(-46, 3.5), (-17, 9.9), (1, 9.9), (25, 3.5)])
    ctx.kerb = sl.Layer(list(shapely.linestrings([[(-400, 3.5), (-42, 3.5), (-17, 7.2)], [(-17, 7.2), (1, 7.2), (1, 7.2)]])) + [shapely.linestrings([(1, 7.2), (21, 3.5), (400, 3.5)]), behind, shapely.linestrings([(-400, -3.5), (400, -3.5)])])
    r, _ = sl.describe(ctx, "10001")
    assert r["kerb_type"] == "bay" and r["set_back_m"] == pytest.approx(3.7, abs=0.1)


def test_small_islands_are_told_from_medians_and_kerbs():
    ring = lambda x, w: shapely.linestrings([(0, 0), (x, 0), (x, w), (0, w), (0, 0)])
    got = sl.small_islands([ring(30, 0.6), ring(200, 1.5), ring(30, 12), shapely.linestrings([(0, 0), (30, 0)])])
    assert list(got) == [True, False, False, False]


def test_stations_interpolate_offsets_between_points():
    piece = np.array([0, 0, 0, 1, 1]); s = np.array([-1.5, 0.5, 1.4, 3.2, 4.1]); d = np.array([0.0, 2.0, 2.0, 9.0, 9.0])
    k, off, slope, _ = sl.cross_stations(piece, s, d)
    assert dict(zip(k, off.round(6))) == {-1: 0.5, 1: 2.0, 4: 9.0}     # nothing is joined across two lines


# ---------------------------------------------------------------- frame, lanes, painted lines
def test_frame_left_is_positive_and_heading_is_from_north():
    f = sl.Frame([(0, 0), (100, 0), (100, 100)], (40, 2))
    s, d = f.sd([(50, 3), (60, -4), (97, 50)])
    assert s == pytest.approx([10, 20, 110]) and d == pytest.approx([3, -4, 3])
    assert f.heading() == pytest.approx(90) and sl.compass(f.heading()) == "E" and sl.compass(f.heading() - 90) == "N"


def cross(*lines):
    """(code, offset, first, last) -> crossings as marks() returns them; the source number is the position in the list"""
    q, d, src, code = [], [], [], []
    for i, (c, y, a, b) in enumerate(lines):
        n = np.arange(a, b + 1); q.append(n); d.append(np.full(len(n), float(y))); src.append(np.full(len(n), i)); code += [c] * len(n)
    return {"q": np.concatenate(q), "d": np.concatenate(d), "src": np.concatenate(src), "code": np.array(code)}


LONG = np.ones(9, bool)


def test_lanes_are_counted_between_the_left_edge_and_the_median():
    c = cross(("B", 0.0, -60, 60), ("B", -3.4, -60, 60), ("I", 3.1, -60, 60))
    n, share, width = sl.count_lanes(c, FLAT, np.full(len(S), -6.9), False, LONG)
    assert (n, share) == (3, 1.0) and width == pytest.approx(10.4)


def test_a_centre_line_ends_the_count_even_where_osm_says_one_way():
    c = cross(("B", 0.0, -60, 60), ("F", -3.4, -60, 60), ("B", -6.8, -60, 60))
    assert sl.count_lanes(c, FLAT, np.full(len(S), -10.2), False, LONG)[0] == 2
    short = np.array([True, False, True])                      # an F line shorter than 8 m is hatching, not a centre line
    assert sl.count_lanes(c, FLAT, np.full(len(S), -10.2), False, short)[0] == 3


def test_lane_count_needs_a_visible_centre_line_on_a_wide_two_way_road():
    c = cross(("I", 3.1, -60, 60))
    assert np.isnan(sl.count_lanes(c, FLAT, np.full(len(S), -6.9), True, LONG)[0])


def test_bus_lane_kind_break_start_and_end():
    r = sl.bus_lane(cross(("L", 0.0, -60, 40)), FLAT)
    assert (r["bus_lane"], r["bus_lane_line"], r["bus_lane_starts_m"], r["bus_lane_ends_m"]) == ("normal", "solid", -60, 40)
    r = sl.bus_lane(cross(("Q", 0.0, -130, -40), ("A6", 0.0, -39, 110)), FLAT)
    assert (r["bus_lane"], r["bus_lane_line"]) == ("full-day", "broken")
    assert np.isnan(r["bus_lane_starts_m"]) and np.isnan(r["bus_lane_ends_m"])          # beyond 100 m both ways
    assert sl.bus_lane(cross(("L", 0.0, 30, 110)), FLAT)["bus_lane"] == "nearby: normal"
    for code, kind, line in (("L", "normal", "solid"), ("A1", "normal", "broken"), ("Q", "full-day", "solid"), ("Q1", "full-day", "solid"), ("Q2", "full-day", "broken"), ("A6", "full-day", "broken")):
        r = sl.bus_lane(cross((code, 0.0, -60, 40)), FLAT); assert (r["bus_lane"], r["bus_lane_line"]) == (kind, line)


def test_a_red_line_beside_the_yellow_one_makes_a_full_day_lane():
    r = sl.bus_lane(cross(("L", 0.0, -60, 40), ("L", 0.1, -60, 40), ("Q1", -0.3, -60, 40)), FLAT)
    assert (r["bus_lane"], r["bus_lane_line"]) == ("full-day", "solid")


def test_yellow_band_on_the_kerb_and_box_outline_are_not_a_bus_lane():
    assert sl.bus_lane(cross(("L", 3.2, -60, 40)), FLAT)["bus_lane"] == "none"
    assert sl.bus_lane(cross(("L", 0.4, -18, 0)), FLAT, skip=[0])["bus_lane"] == "none"


def test_the_guide_line_for_traffic_from_a_side_road_carries_a_bus_lane_on_but_makes_none():
    r = sl.bus_lane(cross(("A1", 0.0, -60, -30), ("A3", 0.0, -29, 20), ("L", 0.0, 21, 60)), FLAT); assert (r["bus_lane"], r["bus_lane_line"], r["bus_lane_starts_m"], r["bus_lane_ends_m"]) == ("normal", "broken", -60, 60)
    assert sl.bus_lane(cross(("A3", 0.0, -29, 20)), FLAT)["bus_lane"] == "none"
    r = sl.bus_lane(cross(("A3", 0.0, -29, 20), ("L", 0.0, 50, 90)), FLAT); assert (r["bus_lane"], r["bus_lane_starts_m"]) == ("nearby: normal", 50)               # 30 m further on: another lane


@pytest.mark.parametrize("first, last, part", [(-18, 0, True), (-21, 0, True), (-21.1, 0, False), (-18, 3, True), (-18, 3.1, False), (-50, 0, False)])
def test_a_bus_lane_line_that_touches_a_stop_outline_is_not_part_of_it(first, last, part):
    """As at stops 83101 and 05069: the line of the bus lane runs along the long side of the outline and past it."""
    code, lines = painted(("S", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)]), ("L", [(first, 0.3), (last, 0.3)])); z, = sl.boxes(code, lines, FLAT); assert (z["from"], z["to"], z["src"]) == (-18, 0, [0, 1] if part else [0])
    code, lines = painted(("L", [(-30, 3.4), (-30, 0.6), (5, 0.6), (5, 3.4)])); assert sl.boxes(code, lines, FLAT)[0]["src"] == [0]                               # an outline drawn with code L alone stays whole
    code, lines = painted(("L", [(-18, 3.4), (-18, 0.6)]), ("L", [(-18, 0.6), (0, 0.6)]), ("L", [(0, 0.6), (0, 3.4)]), ("G", [(0, 0.6), (30, 0.6)])); assert sl.boxes(code, lines, FLAT)[0]["src"] == [0, 1, 2, 3]            # the rule is for outlines of code S


def painted(*lines):
    """(code, [(s, d), ...]) -> codes and points as marks() returns them"""
    src, s, d = [], [], []
    for i, (_, p) in enumerate(lines):
        xy = shapely.get_coordinates(shapely.segmentize(shapely.linestrings(p), 1.0)); src += [i] * len(xy); s += list(xy[:, 0]); d += list(xy[:, 1])
    return np.array([c for c, _ in lines], object), (np.array(src), np.array(s), np.array(d))


def test_box_outline_in_one_piece_or_three():
    one = painted(("S", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)]))
    three = painted(("G", [(-18, 0.6), (0, 0.6)]), ("S", [(-18, 3.4), (-18, 0.6)]), ("S", [(0, 0.6), (0, 3.4)]), ("I", [(-60, 3.1), (40, 3.1)]))
    for code, lines in (one, three):
        z, = sl.boxes(code, lines, FLAT)
        assert (z["code"], z["from"], z["to"]) == ("S", -18, 0)
    parts = [(-18, 3.4), (-18, 0.6)], [(-18, 0.6), (0, 0.6)], [(0, 0.6), (0, 3.4)]
    for code, lines in (painted(("G", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)])), painted(*[("G", q) for q in parts])):
        assert sl.boxes(code, lines, FLAT)[0]["code"] == "G"        # outline painted, but not coded as a bus zone
    code, lines = painted(*zip(("G", "G", "S"), parts)); z, = sl.boxes(code, lines, FLAT)
    assert (z["code"], z["from"], z["to"]) == ("S", -18, 0)         # one part coded S is enough


@pytest.mark.parametrize("deep, by_code", [(1.3, {"S": True, "G": False}), (2.8, {"S": True, "G": True}), (5.6, {"S": True, "G": False}), (7.0, {"S": False, "G": False})])
def test_code_s_needs_no_standard_depth_other_yellow_lines_do(deep, by_code):
    for c, expected in by_code.items():
        code, lines = painted((c, [(-18, 3.4), (-18, 3.5 - deep), (0, 3.5 - deep), (0, 3.4)]))
        assert bool(sl.boxes(code, lines, FLAT)) == expected, c


def test_a_line_of_code_s_along_the_kerb_is_reported_apart():
    code, lines = painted(("S", [(-17, 3.4), (1, 3.4)]), ("G", [(-40, 3.2), (30, 3.2)]), ("S", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)]))
    z, = sl.kerb_bands(code, lines, FLAT)
    assert (z["src"], z["from"], z["to"]) == ([0], -17, 1)
    t = sl.settle([{"stop": "1", "status": "ok"}, {"stop": "2", "status": "ok"}], [("band", 0, "1", 0.0, "S", -17.0, 1.0), ("band", 0, "2", 9.0, "S", -57.0, -39.0)])
    assert t.bus_zone_kerb_m["1"] == 18 and np.isnan(t.bus_zone_kerb_m["2"]) and list(t.bus_zone) == ["no", "no"]


def test_a_yellow_line_that_touches_a_bus_zone_does_not_lengthen_it():
    code, lines = painted(("S", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)]), ("G", [(0, 0.6), (40, 1.4)]))
    z, = sl.boxes(code, lines, FLAT)
    assert (z["code"], z["from"], z["to"]) == ("S", -18, 0)


def test_lines_along_the_kerb_and_lane_lines_are_not_boxes():
    code, lines = painted(("L", [(-30, 3.2), (10, 3.2)]), ("L", [(-30, 0.0), (30, 0.0)]))
    assert sl.boxes(code, lines, FLAT) == []


def test_two_end_bars_make_one_box():
    code, lines = painted(("S", [(-18, 3.4), (-18, 0.6)]), ("S", [(0, 0.6), (0, 3.4)]))
    z, = sl.boxes(code, lines, FLAT)
    assert (z["from"], z["to"]) == (-18, 0)


def test_a_box_goes_to_the_stop_it_lies_nearest_to():
    rows = [{"stop": "1", "status": "ok"}, {"stop": "2", "status": "ok"}, {"stop": "3", "status": "no road within 45 m"}]
    claims = [("S", 7, "1", 12.0, "S", 12.0, 30.0), ("S", 7, "2", 0.0, "S", -18.0, 0.0), ("Y", 9, "1", 2.0, "Y", 5.0, 23.0)]
    t = sl.settle(rows, claims)
    assert list(t.bus_zone) == ["no", "yes", "unknown"] and t.bus_zone_m["2"] == 18
    assert list(t.give_way_box) == ["yes", "no", "unknown"] and list(t.give_way_line) == ["no", "no", "unknown"]


@pytest.mark.parametrize("kerb, mouth, box, yellow, expected", [
    ("bay", "yes", "no", False, "agrees"), ("bay", "no", "yes", False, "agrees"), ("bay", "no", "no", True, "conflicts"),
    ("in-lane", "no", "no", True, "agrees"), ("in-lane", "yes", "no", False, "conflicts"), ("in-lane", "yes", "no", True, "mixed"),
    ("bay", "no", "no", False, "no paint"), ("unclear", "no", "no", True, "")])
def test_paint_check(kerb, mouth, box, yellow, expected):
    assert sl.paint_check(kerb, mouth, box, yellow) == expected


@pytest.mark.parametrize("kerb, mouth, box, yellow, expected", [
    ("bay", "yes", "no", False, ("bay", "kerb and paint")), ("in-lane", "no", "no", False, ("in-lane", "kerb only")),
    ("bay", "no", "no", True, ("unclear", "kerb and paint disagree")), ("in-lane", "no", "yes", False, ("unclear", "kerb and paint disagree")),
    ("unclear", "no", "no", True, ("in-lane", "paint only")), ("unclear", "yes", "no", False, ("bay", "paint only")),
    ("unclear", "yes", "no", True, ("unclear", "kerb unclear and no paint")), ("unknown", "no", "no", False, ("unclear", "no kerb line and no paint"))])
def test_kerb_and_paint_read_together(kerb, mouth, box, yellow, expected):
    assert sl.stop_form(kerb, mouth, box, yellow) == expected


@pytest.mark.parametrize("straight, size", [(8, "shorter"), (18, "single"), (24.9, "single"), (25, "double"), (32, "double"), (46, "triple"), (60, "longer"), (np.nan, "")])
def test_bay_size_is_the_nearest_lta_standard(straight, size):
    assert sl.bay_size(straight) == size


@pytest.mark.parametrize("roof, expected", [("B01", "yes"), ("B02a", "yes"), ("RWS8", "yes"), ("NIL", "no number"), ("nil", "no number"),
                                            ("NIL\r\nNIL", "no number"), ("NA", "no number"), ("0", "unknown"), ("UNK", "unknown"),
                                            (None, "unknown"), ("", "unknown")])
def test_shelter_from_roof_number(roof, expected):
    assert sl.shelter(roof) == expected


# ---------------------------------------------------------------- a small street
def street(bay=True, box=False, osm_at=(0.0, 9.0), lta_at=(0.0, 8.6), busway=True, old_kerb=False):
    """Main Rd runs east along y = 0 as a one-way road of two 3.5 m lanes; Cross St meets it at x = 60, with signals.
    The kerb stops at the corner of Cross St. All answers can be read off the numbers below."""
    x = list(range(-700, 701, 20)); node = {v: 1000 + 10 * i for i, v in enumerate(x)}
    ways = [(1, {"highway": "primary", "name": "Main Road", "oneway": "yes", "lanes": "2", **({"busway:left": "lane"} if busway else {})}, [node[v] for v in x]),
            (2, {"highway": "secondary", "name": "Cross Street"}, [1, node[60], 2]),
            (3, {"highway": "service"}, [3, node[-60]]),
            (4, {"highway": "primary", "name": "Main Road", "oneway": "yes", "lanes": "2"}, [4, 5])]            # the other carriageway
    nodes = pd.DataFrame([(node[v], v, 0.0) for v in x] + [(1, 60, 200.0), (2, 60, -200.0), (3, -60, 60.0), (4, 700, -14.0), (5, -700, -14.0)],
                         columns=["node", "x", "y"])
    tagged = pd.DataFrame([(node[40], json.dumps({"highway": "traffic_signals"})), (node[-200], json.dumps({"highway": "crossing", "crossing": "zebra"})),
                           (node[-300] - 3, json.dumps({"highway": "traffic_signals"}))], columns=["node", "tags"])     # the last is on no road
    roads = sl.Roads(pd.DataFrame([(w, json.dumps(t), r) for w, t, r in ways], columns=["way", "tags", "refs"]), nodes, tagged)
    left = [(-400, 3.5), *([(-42, 3.5), (-17, 7.2), (1, 7.2), (21, 3.5)] if bay else []), (50, 3.5), (54, 5), (56, 20)]
    kerb = [left, [(64, 20), (66, 5), (70, 3.5), (400, 3.5)], [(-400, -3.5), (400, -3.5)], [(-400, -10.5), (400, -10.5)], [(-400, -17.5), (400, -17.5)]]
    kerb += [[(-42, 3.5), (21, 3.5)]] if old_kerb else []
    mark = [("L", [(-90, 0), (30, 0)]), ("A1", [(30, 0), (44, 0)]), ("B", [(-400, 0), (-90, 0)]), ("J", [(45, -3.4), (45, 3.4)]), ("A4", [(48, -3.5), (48, 3.5)]), ("A4", [(51, -3.5), (51, 3.5)]),
            ("J", [(-130, -17), (-130, -11)]), ("J", [(30, -1.0), (30, -0.2)])]          # the last two: other carriageway; a short dash
    if bay:
        mark += [("A", [(-42, 3.5), (21, 3.5)]), ("Y", [(5, 1.8), (23, 1.8)]), ("D1", [(3, 0.4), (3, 3.1)]), ("L", [(-17, 7.0), (1, 7.0)])]
    if box:
        mark += [("S", [(-18, 3.4), (-18, 0.6), (0, 0.6), (0, 3.4)])]
    ctx = type("Ctx", (), {})(); g = np.array([shapely.linestrings(p) for _, p in mark]); c = np.array([m for m, _ in mark], object)
    ctx.roads = roads; ctx.kerb = sl.Layer([shapely.linestrings(p) for p in kerb]); ctx.mark = sl.Layer(g, c); ctx.mark_long = shapely.length(g) >= 8
    k = np.isin(c, ["J", "M", "D", "A4", "A8"]); ctx.cross = sl.Layer(g[k], c[k])
    ctx.lta = {"10001": np.array(lta_at)}; ctx.osm = {"10001": np.array(osm_at)}; ctx.road_name = {"10001": "MAIN ROAD"}; ctx.ways = {"10001": [np.array([1.0, 0.0])]}
    ctx.stop_codes = list(ctx.lta); ctx.stop_tree = shapely.STRtree(shapely.points(np.array(list(ctx.lta.values()))))
    return ctx


def test_whole_chain_on_a_bus_bay():
    r, claims = sl.describe(street(), "10001")
    assert (r["status"], r["kerb_type"], r["straight_m"]) == ("ok", "bay", 18) and r["set_back_m"] == pytest.approx(3.7, abs=0.1)
    assert (r["heading"], r["side"], r["osm_road"], r["osm_way"], r["position_from"]) == ("E", "N", "Main Road", 1, "LTA")
    assert (r["lanes"], r["lanes_from"], r["osm_lanes"]) == (2, "LTA markings", 2)
    assert (r["bus_lane"], r["bus_lane_line"], r["osm_bus_lane"]) == ("normal", "solid", True)
    assert (r["bus_lane_starts_m"], r["bus_lane_ends_m"]) == pytest.approx((-90, 44), abs=1)
    assert r["signal_ahead_m"] == pytest.approx(45, abs=1) and (r["signal_ahead_seen"], r["signal_ahead_at"]) == ("LTA+OSM", "junction")
    assert r["stop_line_ahead_m"] == pytest.approx(45, abs=1) and np.isnan(r["stop_line_behind_m"])       # the other carriageway's line is ignored
    assert np.isnan(r["signal_behind_m"]) and r["signal_behind_seen"] == ""
    assert r["junction_ahead_m"] == pytest.approx(60, abs=1) and np.isnan(r["junction_behind_m"])          # a service road is not a junction
    assert r["crossing_m"] == pytest.approx(48, abs=1) and r["crossing_type"] == "signals" and r["junction_position"] == "just before"
    assert r["mouth_line"] == "yes" and r["pole_to_kerb_m"] == pytest.approx(1.4, abs=0.1)
    assert sorted(c[0] for c in claims) == ["D1", "Y"]


def test_whole_chain_on_an_in_lane_stop_with_a_bus_zone():
    r, claims = sl.describe(street(bay=False, box=True, busway=False), "10001")
    assert (r["kerb_type"], r["mouth_line"], r["osm_bus_lane"]) == ("in-lane", "no", False)
    assert [(c[0], round(c[5]), round(c[6])) for c in claims] == [("S", -18, 0)]


def test_mouth_line_must_leave_the_kerb_beside_the_stop():
    ctx = street(bay=False)
    for line, expected in (([(-30, 3.2), (15, 3.2)], False), ([(-30, 3.4), (-15, 0.8), (2, 0.8), (15, 3.4)], True)):
        ctx.mark = sl.Layer([shapely.linestrings(line)], ["A"]); got = sl.mouth_line(ctx, sl.locate(ctx, "10001")[0].measure(ctx)); assert (got is not None) == expected
    assert got[S == 0] == pytest.approx(0.8) and np.isnan(got[S == 20])


def test_give_way_marks_lie_in_the_next_lane_and_never_on_the_other_half_of_the_road():
    ctx = street(bay=False); ctx.mark = sl.Layer(list(shapely.linestrings([[(5, -1.8), (23, -1.8)], [(3, -3.3), (3, -0.4)]])), ["Y", "D1"]); site = sl.locate(ctx, "10001")[0].measure(ctx)
    assert [x[1] for x in sl.give_way(ctx, site, FLAT, 7.0)] == ["Y", "D1"]        # second lane beside a bus that stops in the first
    assert sl.give_way(ctx, site, FLAT, 3.5) == []                                  # one lane each way: the mark is on the other half
    assert sl.give_way(ctx, site, FLAT + 2.0, 12.0) == []                           # third lane


def test_lanes_are_counted_from_line_a_where_the_kerb_alone_is_unclear():
    ctx = street(bay=False); ctx.kerb = sl.Layer([shapely.linestrings([(-400, 3.5), (-76, 3.5), (-70, 6.9), (56, 6.9), (62, 3.5), (400, 3.5)]), shapely.linestrings([(-400, -3.5), (400, -3.5)])])
    ctx.mark = sl.Layer(list(shapely.linestrings([[(-76, 3.5), (62, 3.5)], [(-400, 0), (400, 0)]])), ["A", "B"]); ctx.mark_long = np.ones(2, bool)
    r, _ = sl.describe(ctx, "10001")
    assert (r["kerb_type"], r["mouth_line"], r["lanes"], r["lanes_from"]) == ("unclear", "yes", 2, "LTA markings")


def test_one_lane_where_osm_has_three_is_a_cut_strip():
    ctx = street(); ctx.mark = sl.Layer([shapely.linestrings([(-400, 0), (400, 0)])], ["F"]); ctx.mark_long = np.ones(1, bool)       # lane line coded as centre line
    for t in ctx.roads.tags:
        t["lanes"] = "3"
    r, _ = sl.describe(ctx, "10001")
    assert (r["lanes_marked"], r["osm_lanes"], r["lanes"], r["lanes_from"]) == (1, 3, 3, "OSM tag")


def test_pole_on_the_wrong_carriageway_gives_way_to_the_osm_node():
    ctx = street(lta_at=(0.0, -12.0)); site, info = sl.locate(ctx, "10001")
    assert info["position_from"] == "OSM" and info["osm_same_carriageway"] == "no" and site.d_pole > 0


def test_a_stop_whose_pole_is_drawn_on_the_road_is_still_read_at_its_kerb():
    r, _ = sl.describe(street(lta_at=(0.0, -1.0)), "10001")
    assert (r["position_from"], r["kerb_type"]) == ("LTA", "bay") and r["pole_to_kerb_m"] == pytest.approx(-8.2, abs=0.1)


def test_just_after_is_measured_from_the_stop_line_not_from_the_exit_crossing():
    a = {"signal_ahead_m": np.nan, "signal_ahead_at": "", "_approach_ahead": np.nan, "signal_behind_m": 60.0, "signal_behind_at": "junction", "_approach_behind": 95.0}
    assert sl.beside_junction(a) == "not near" and sl.beside_junction({**a, "_approach_behind": 74.0}) == "just after"
    assert sl.beside_junction({**a, "_approach_behind": np.nan}) == "just after" and sl.beside_junction({**a, "signal_behind_at": "crossing only"}) == "not near"
    assert sl.beside_junction({**a, "_approach_behind": 74.0, "signal_ahead_m": 60.0, "signal_ahead_at": "junction", "_approach_ahead": 60.0}) == "between two"


def test_a_kerb_far_from_both_positions_is_not_the_stops_kerb():
    r, claims = sl.describe(street(lta_at=(0.0, 21.0), osm_at=(3.0, 20.0)), "10001")
    assert (r["status"], r["kerb_type"], claims) == ("no kerb line at the stop", "unknown", [])
    assert sl.describe(street(lta_at=(0.0, 21.0), osm_at=(3.0, 9.0)), "10001")[0]["kerb_type"] == "bay"      # OSM's node is at the kerb


def test_the_route_direction_decides_between_two_carriageways():
    west = [np.array([-1.0, 0.0])]; ctx = street(lta_at=(0.0, 8.6), osm_at=(0.0, -20.5)); ctx.ways = {"10001": west}      # the routes run west
    site, info = sl.locate(ctx, "10001")
    assert info["position_from"] == "OSM" and site.m["agree"] == pytest.approx(1)
    ctx.ways = {"10001": [np.array([1.0, 0.0])]}
    assert sl.locate(ctx, "10001")[1]["position_from"] == "LTA"


def test_lanes_come_from_osm_where_the_layer_lacks_a_lane_line():
    ctx = street(); ctx.mark = sl.Layer([shapely.linestrings([(-42, 3.5), (21, 3.5)])], ["A"]); ctx.mark_long = np.array([True])      # 7 m, no line
    r, _ = sl.describe(ctx, "10001")
    assert (r["lanes_marked"], r["lanes"], r["lanes_from"]) == (1, 2, "OSM tag")


def test_osm_node_at_the_bay_beats_a_pole_40_m_past_it_unless_the_bay_is_taken():
    ctx = street(lta_at=(-60.0, 4.6)); site, info = sl.locate(ctx, "10001")
    assert info["position_from"] == "OSM" and info["osm_along_m"] == pytest.approx(60, abs=1) and "bay" in info["position_why"]
    ctx.lta["10002"] = np.array([-5.0, 8.6]); ctx.stop_codes = list(ctx.lta); ctx.stop_tree = shapely.STRtree(shapely.points(np.array(list(ctx.lta.values()))))
    assert sl.locate(ctx, "10001")[1]["position_from"] == "LTA"


def test_traffic_keeps_left_and_the_route_direction_counts():
    ctx = street(); m = sl.match_road(ctx.roads, (0, 5), "MAIN ROAD", [np.array([1.0, 0.0])])
    assert ctx.roads.way_id[ctx.roads.w[m["edge"]]] == 1 and m["left"] and m["same_name"] and m["agree"] == pytest.approx(1)
    m = sl.match_road(ctx.roads, (0, -6.5), "MAIN ROAD", [np.array([-1.0, 0.0])])         # between the two: the routes run west
    assert ctx.roads.way_id[ctx.roads.w[m["edge"]]] == 4


def test_walk_stays_on_the_road_and_stops_at_its_end():
    r = street().roads; m = sl.match_road(r, (0, 5), "MAIN ROAD", [np.array([1.0, 0.0])]); pts, met = r.walk(m["edge"], m["foot"], 2000)
    assert np.allclose([p[1] for p in pts], 0) and met[-1][0] == pytest.approx(700)


def test_walk_does_not_turn_into_the_cross_street_at_the_end_of_a_road():
    nodes = pd.DataFrame({"node": [1, 2, 3, 4], "x": [0.0, 100, 100, 100], "y": [0.0, 0, 90, -90]}); tagged = pd.DataFrame({"node": [1], "tags": ["{}"]})
    ways = pd.DataFrame({"way": [1, 2], "refs": [[1, 2], [3, 2, 4]], "tags": [json.dumps({"highway": "residential", "name": n}) for n in ("Short Road", "Long Road")]})
    r = sl.Roads(ways, nodes, tagged); m = sl.match_road(r, (50, 4), "SHORT ROAD", [np.array([1.0, 0.0])]); pts, met = r.walk(m["edge"], m["foot"], 500)
    assert met[-1][0] == pytest.approx(50) and r.arms(met[-1][1]) == 3


def test_route_directions_point_from_stop_to_stop():
    r = pd.DataFrame({"ServiceNo": "1", "Direction": 1, "StopSequence": [1, 2, 3], "BusStopCode": ["a", "b", "c"]})
    d = sl.route_directions(r, {"a": (0, 0), "b": (0, 10), "c": (10, 10)})
    assert sorted(map(tuple, np.round(d["b"], 6))) == [(0.0, 1.0), (1.0, 0.0)] and len(d["a"]) == 1


# ---------------------------------------------------------------- the check by eye
def table(n=400):
    codes = [f"{10000 + i}" for i in range(n)]; rng = np.random.default_rng(1)
    return pd.DataFrame({"stop": codes, "status": "ok", "kerb_type": rng.choice(["bay", "in-lane"], n), "set_back_m": 1.0,
                         "road_class": rng.choice(["primary", "tertiary", "residential"], n), "heading_deg": 0.0})


def test_check_sample_leaves_out_development_stops_and_is_repeatable():
    t = table(); a, b = ck.sample(t, 60, 5), ck.sample(t, 60, 5)
    assert a.equals(b) and len(a) == 60 and not a.stop.map(sl.is_development).any()
    assert a.group.value_counts().min() == a.group.value_counts().max() == 10          # two classes x three road types, equal
    assert not ck.sample(t, 60, 6).stop.equals(a.stop) and list(a.number) == list(range(1, 61))
    e = t[~t.stop.map(sl.is_development)]; g = "bay / main road"
    assert (a[a.group == g].group_size == ((e.kerb_type == "bay") & (e.road_class == "primary")).sum()).all()


def test_check_sample_takes_all_of_a_small_group_and_keeps_the_class_shares():
    t = table(); t.loc[t.index[:60], "kerb_type"] = "unclear"; t.loc[t.index[:58], "road_class"] = "primary"; t.loc[t.index[58:60], "road_class"] = "residential"
    a = ck.sample(t, 100, 3); k = a.group.str.split(" / ").str[0].value_counts()
    assert k["bay"] == k["in-lane"] == 40 and k["unclear"] == 20                        # 0.4 : 0.4 : 0.2 of 100
    assert (a.group == "unclear / small road").sum() == (~t.stop[58:60].map(sl.is_development)).sum()
    b = ck.sample(t, 100, 3, used=set(a.stop))
    assert not set(a.stop) & set(b.stop)


def test_paint_score_uses_only_stops_with_one_kind_of_paint():
    codes = [c for c in (f"{20000 + i}" for i in range(99)) if not sl.is_development(c)][:6]; dev = next(c for c in (f"{20000 + i}" for i in range(99)) if sl.is_development(c))
    t = pd.DataFrame({"stop": codes + [dev], "status": "ok", "kerb_type": ["bay", "in-lane", "in-lane", "bay", "bay", "in-lane", "in-lane"],
                      "mouth_line": ["yes", "yes", "no", "no", "yes", "no", "yes"], "give_way_box": "no",
                      "bus_zone": ["no", "no", "yes", "no", "yes", "no", "no"], "bus_zone_other_code": ["", "", "", "G", "", "", ""]})
    r = ck.paint_score(t)          # agree, conflict, agree, conflict, both kinds, none, development stop
    assert (r["stops"], r["with_bay_paint"], r["of_these_bay"], r["with_yellow_outline"], r["of_these_not_bay"], r["both"], r["agree"], r["of"]) == (6, 2, 1, 2, 1, 1, 2, 4)


def test_wilson_interval_known_value():
    assert ck.wilson(45, 50) == pytest.approx((0.7864, 0.9565), abs=1e-4)


def test_agreement_is_weighted_by_the_size_of_the_groups():
    est, lo, hi = ck.stratified([1, 1, 1, 1, 0, 0, 0, 0], list("aaaabbbb"), [900] * 4 + [100] * 4)
    assert est == pytest.approx(0.9) and lo < 0.9 < hi


def test_score_leaves_out_what_was_not_answered_and_lists_disagreements():
    t = pd.DataFrame({"stop": list("abcde"), "kerb_type": ["bay", "bay", "in-lane", "unclear", "in-lane"], "stop_form": ["bay", "unclear", "in-lane", "in-lane", "in-lane"],
                      "set_back_m": 3.0, "road_class": "primary"})
    key = pd.DataFrame({"number": range(1, 6), "stop": list("abcde"), "group": ["b", "b", "i", "u", "i"], "group_size": 10})
    lab = pd.DataFrame({"number": range(1, 6), "label": ["bay", "in-lane", "cannot tell", "in-lane", "lane added"], "note": ""})
    s = ck.score(t, key, lab); k, f = s["kerb_type"], s["stop_form"]
    assert (s["drawn"], s["cannot_tell"], k["answered"], k["agree"]) == (5, 1, 3, 2)          # b is wrong, d gives no answer, e has no bay
    assert (k["called_bay"], k["called_bay_right"], k["called_in_lane"], k["called_in_lane_right"]) == (2, 1, 1, 1)
    assert (f["answered"], f["agree"]) == (3, 3) and s["unclear_kerbs_labelled"] == {"in-lane": 1}
    assert [d["stop"] for d in s["disagreements"]] == ["b"]
