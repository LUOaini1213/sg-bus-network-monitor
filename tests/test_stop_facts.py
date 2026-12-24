"""Extra facts about stops (src/stop_facts.py) on a small made-up road map and hand-made numbers with known answers."""
import csv
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_facts as sf  # noqa: E402
import stop_facts_check as ck  # noqa: E402
import stop_layout as sl  # noqa: E402

NAN = float("nan")


# ---------------------------------------------------------------- turns
@pytest.mark.parametrize("before, after, change", [(90, 90, 0), (90, 180, 90), (90, 0, -90), (350, 10, 20), (10, 350, -20), (-170, 170, -20), (0, 540, -180)])
def test_change_of_direction_is_clockwise_and_wraps(before, after, change):
    assert sf.turned(before, after) == pytest.approx(change)


@pytest.mark.parametrize("change, turn", [(0, "straight"), (44.9, "straight"), (-44.9, "straight"), (45, "right"), (-45, "left"), (90, "right"), (-90, "left"), (170, "right"),
                                          (-170, "left"), (-180, "right")])
def test_turn_limits(change, turn):
    assert sf.movement(change) == turn


@pytest.mark.parametrize("drive, table, off", [(420, 400, False), (499, 400, False), (510, 400, True), (300, 400, False), (290, 400, True), (1240, 1000, False), (1260, 1000, True),
                                               (740, 1000, True), (90, 0, False), (130, 0, True), (300, NAN, False)])
def test_length_check_needs_both_limits(drive, table, off):
    assert bool(sf.off_the_table(drive, table)) == off


# ---------------------------------------------------------------- room, front, boxes
@pytest.mark.parametrize("length, buses", [(0, 1), (18, 1), (29.9, 1), (30, 2), (43.9, 2), (44, 3), (57.9, 3), (58, 4), (71.9, 4), (72, 5), (110, 5)])
def test_spaces(length, buses):
    assert sf.spaces(length) == buses


def test_unknown_length_gives_unknown_spaces():
    assert np.isnan(sf.spaces(NAN))


@pytest.mark.parametrize("args, expected", [
    (("bay", 18.0, NAN, NAN), (18.0, "bay")), (("in-lane", NAN, 33.0, NAN), (33.0, "outline S")), (("in-lane", NAN, 33.0, 20.0), (33.0, "outline S")),
    (("in-lane", NAN, NAN, 20.0), (20.0, "outline G or L")), (("in-lane", NAN, NAN, NAN), (None, "unknown")), (("bay", NAN, 18.0, NAN), (None, "unknown")),
    (("unclear", 18.0, 18.0, NAN), (None, "unknown"))])
def test_room_comes_from_the_bay_or_the_outline(args, expected):
    length, source = sf.room(*args)
    assert source == expected[1] and (np.isnan(length) if expected[0] is None else length == expected[0])


def station(points):
    return np.interp(sl.STN, *zip(*points))


def test_taper_ends_where_the_kerb_is_back_even_if_it_never_touches_the_edge():
    exact = station([(1, 3.7), (21, 0.0)])                                                  # LTA's exit taper: 20 m
    assert sf.taper_end(exact, 13, 21) == 21
    beside = station([(1, 3.7), (21, 0.3), (50, 0.3), (51, 0.0)])                            # runs 0.3 m from the edge for 30 m more
    assert sf.taper_end(beside, 13, 51) == 23                                                # 0.5 m at station 20
    lost = np.where((sl.STN > 15) & (sl.STN < 40), np.nan, beside)                           # kerb missing at a side road
    assert sf.taper_end(lost, 13, 51) == 43
    assert sf.taper_end(np.full(len(sl.STN), 3.0), 13, 30) == 30                             # never back: where the two meet
    entry = beside[::-1]; entry = np.interp(sl.STN, -sl.STN[::-1], entry)                    # the same shape before the stop
    assert sf.taper_end(entry, -13, -51, -1) == -23


def painted(*lines):
    """(code, [(s, d), ...]) -> codes and points as stop_layout.marks returns them"""
    src, s, d = [], [], []
    for i, (_, p) in enumerate(lines):
        xy = shapely.get_coordinates(shapely.segmentize(shapely.linestrings(p), 1.0)); src += [i] * len(xy); s += list(xy[:, 0]); d += list(xy[:, 1])
    return np.array([c for c, _ in lines], object), (np.array(src), np.array(s), np.array(d))


EDGE = np.full(len(sl.STN), 3.5)


def test_lines_that_touch_make_one_yellow_box():
    outline, cross = [(5, 3.0), (25, 3.0), (25, 0.2), (5, 0.2), (5, 3.0)], [(5, 3.0), (25, 0.2)]
    code, lines = painted(("N", outline), ("N", cross), ("N", [(40, 3.0), (50, 3.0), (50, -3.0), (40, -3.0), (40, 3.0)]), ("Y", outline), ("N", [(70, 3), (71, 3)]))
    a, b = sf.yellow_boxes(code, lines, EDGE)                                                # the short line at 70 m is no box
    assert (a["from"], a["to"]) == (5, 25) and a["near"] == pytest.approx(0.5) and a["far"] == pytest.approx(3.3)
    assert (b["from"], b["to"]) == (40, 50) and b["far"] == pytest.approx(6.5)
    assert sf.yellow_boxes(*painted(("Y", outline)), EDGE) == []


def box(a, b, near=0.5, far=3.3):
    return {"from": float(a), "to": float(b), "near": near, "far": far}


@pytest.mark.parametrize("boxes, expected", [
    ([box(3, 21)], ("yes", 3, None)), ([box(20, 40)], ("no", None, None)), ([box(15, 40)], ("yes", 15, None)), ([box(17, 40)], ("no", None, None)),
    ([box(17, 23)], ("yes", 17, None)),                                                      # half of a short box lies beside the taper
    ([box(3, 21, near=3.4, far=6.5)], ("no", None, None)), ([box(3, 21, near=2.5, far=5.0)], ("yes", 3, None)), ([box(3, 21, near=-4.0, far=1.5)], ("no", None, None)),
    ([box(30, 45)], ("no", None, 9)), ([box(46, 60)], ("no", None, 25)), ([box(47, 60)], ("no", None, None)),
    ([box(3, 21), box(30, 45)], ("yes", 3, 9)), ([box(30, 45), box(40, 50)], ("no", None, 9)), ([box(-40, -25)], ("no", None, None)), ([], ("no", None, None))])
def test_box_at_the_exit_lies_beside_the_taper_in_the_kerb_lane(boxes, expected):
    r = sf.exit_box(boxes, 1.0, 21.0, EDGE)                                                  # straight part ends at 1 m, taper at 21 m
    assert (r["exit_box"], r.get("exit_box_from_m"), r.get("box_past_exit_m")) == expected


def test_the_width_of_a_box_counts_only_what_lies_on_the_lanes():
    assert sf.exit_box([box(3, 21, near=-1.0, far=3.0)], 1.0, 21.0, EDGE)["exit_box_width_m"] == 3.0 and sf.exit_box([box(3, 21, near=0.5, far=6.5)], 1.0, 21.0, EDGE)["exit_box_width_m"] == 6.0


def test_a_box_beside_a_gap_in_the_kerb_may_belong_to_a_side_road():
    kerb = np.where((sl.STN > 8) & (sl.STN < 22), np.nan, 3.5)
    assert sf.exit_box([box(3, 21)], 1.0, 21.0, kerb)["exit_box"] == "unknown"
    assert sf.exit_box([box(3, 21), box(-4, 8)], 1.0, 21.0, kerb) == {"exit_box": "yes", "exit_box_from_m": -4.0, "exit_box_to_m": 8.0, "exit_box_width_m": pytest.approx(2.8)}
    assert sf.exit_box([box(-4, 8), box(3, 21)], 1.0, 21.0, kerb)["exit_box_from_m"] == -4.0                                   # a sure box is not replaced by an unsure one
    small = np.where((sl.STN > 14) & (sl.STN < 22), np.nan, 3.5)
    assert sf.exit_box([box(3, 21)], 1.0, 21.0, small)["exit_box"] == "yes"


# ---------------------------------------------------------------- OpenStreetMap tags and relations
@pytest.mark.parametrize("tag, factor", [({"highway": "primary"}, 1), ({"highway": "service"}, 3), ({"highway": "service", "bus": "yes"}, 1), ({"highway": "service", "access": "private"}, 10),
                                         ({"highway": "residential", "access": "no", "psv": "yes"}, 1), ({"highway": "primary", "bus": "no"}, 10), ({"highway": "service", "motor_vehicle": "no"}, 10)])
def test_reluctance_to_use_a_road(tag, factor):
    assert sf.reluctance(tag) == factor


@pytest.mark.parametrize("value, limit", [("50", 50), ("500", None), ("5", None), ("none", None), (None, None), ("60 mph", None), ("110", 110), ("10", 10)])
def test_speed_limit_is_read_only_from_plain_numbers(value, limit):
    v = sf.speed_limit({} if value is None else {"maxspeed": value})
    assert np.isnan(v) if limit is None else v == limit


FROM_VIA_TO = [("way", 1, "from"), ("node", 5, "via"), ("way", 2, "to")]


@pytest.mark.parametrize("tags, members, rows", [
    ({"type": "restriction", "restriction": "no_right_turn"}, FROM_VIA_TO, [(1, 5, 0, 2, False)]),
    ({"type": "restriction", "restriction": "only_straight_on"}, FROM_VIA_TO, [(1, 5, 0, 2, True)]),
    ({"type": "restriction", "restriction": "no_right_turn", "except": "bicycle;bus"}, FROM_VIA_TO, []),
    ({"type": "restriction", "restriction": "no_right_turn", "except": "bicycle"}, FROM_VIA_TO, [(1, 5, 0, 2, False)]),
    ({"type": "restriction", "restriction:bus": "no_left_turn"}, FROM_VIA_TO, [(1, 5, 0, 2, False)]),
    ({"type": "restriction", "restriction:conditional": "no_right_turn @ (07:00-09:00)"}, FROM_VIA_TO, []),
    ({"type": "restriction", "restriction": "no_u_turn"}, [("way", 1, "from"), ("way", 7, "via"), ("way", 2, "to")], [(1, 0, 7, 2, False)]),
    ({"type": "restriction", "restriction": "no_right_turn"}, [("way", 1, "from"), ("way", 2, "to")], []),
    ({"type": "restriction", "restriction": "no_entry"}, FROM_VIA_TO + [("way", 3, "from")], [(1, 5, 0, 2, False), (3, 5, 0, 2, False)]),
    ({"type": "route", "restriction": "no_right_turn"}, FROM_VIA_TO, [])])
def test_banned_turns_that_hold_for_buses(tags, members, rows):
    assert sf.banned(tags, members) == rows


def test_relations_are_read_once_and_cached(tmp_path):
    osm = tmp_path / "x.osm.gz"
    text = """<osm><node id="5" lat="1.3" lon="103.8"/><way id="1"><nd ref="5"/></way>
<relation id="1"><member type="way" ref="1" role="from"/><member type="node" ref="5" role="via"/><member type="way" ref="2" role="to"/><tag k="type" v="restriction"/><tag k="restriction" v="no_right_turn"/></relation>
<relation id="2"><member type="node" ref="9" role="platform"/><member type="way" ref="1" role=""/><member type="way" ref="2" role=""/><member type="way" ref="3" role="platform"/><tag k="type" v="route"/><tag k="route" v="bus"/><tag k="ref" v="14e"/></relation>
<relation id="3"><member type="way" ref="4" role=""/><tag k="type" v="route"/><tag k="route" v="subway"/><tag k="ref" v="NS"/></relation></osm>"""
    osm.write_bytes(gzip.compress(text.encode())); bans, lines = sf.read_relations(osm, tmp_path / "cache")
    assert bans.values.tolist() == [[1, 5, 0, 2, False]] and lines.values.tolist() == [["14e", 1], ["14e", 2]]
    osm.unlink(); again = sf.read_relations(osm, tmp_path / "cache")
    assert again[0].equals(bans) and again[1].equals(lines)


# ---------------------------------------------------------------- a small road map
def town(half=6.0, slip=True, side_signals=True, main_signals=True, cross_ends=("N", "S"), split=None, extra=(), more=(), signals_at=()):
    """Traffic keeps left. Main Road runs east (y = +half) and west (y = -half); Cross Street runs north (x = -half) and south
    (x = +half). Before the junction, at x = -110, Side Lane meets the eastbound carriageway from the north; a signalised crossing lies
    before it at x = -125. A slip road leaves Main Road at x = -60 and joins Cross Street northbound at y = 60. All signals are at the
    stop lines, 25 m before the first carriageway of the other road. ``split``: from this x on, eastbound Main Road is way 11, not 1. ``more``: further nodes on Main Road; ``signals_at``: further signals.
    """
    h = half; line = h + 25; xy, ways, tagged = {}, [], []

    def way(number, tags, points):
        refs = []
        for p in points:
            refs.append(xy.setdefault((float(p[0]), float(p[1])), 1000 + len(xy)))
        ways.append((number, json.dumps({"highway": "primary", **tags}), refs))
    one = {"oneway": "yes", "lanes": "2"}; main, cross = {"name": "Main Road", **one}, {"name": "Cross Street", **one}
    east = [(x, h) for x in sorted({-400, -300, -200, -140, -125, -110, -60, -line, -h, h, line, 100, 200, 300, 400, *more})]; cut = next((i for i, p in enumerate(east) if p[0] == split), len(east) - 1)
    way(1, main, east[:cut + 1])
    if split is not None:
        way(11, main, east[cut:])
    way(2, main, [(x, -h) for x in sorted({400, 300, 200, 100, line, h, -h, -line, -100, -200, -300, -400, *more}, reverse=True)])
    ys = [300, 200, 100, 60, line, h, -h, -line, -100, -200, -300]
    south = [y for y in ys if (y >= -h or "S" in cross_ends) and (y <= h or "N" in cross_ends)]
    way(3, cross, [(h, y) for y in south]); way(4, cross, [(-h, y) for y in south[::-1]])
    way(5, {"highway": "residential", "name": "Side Lane"}, [(-110, h), (-110, 80), (-110, 200)])
    if slip:
        way(6, {"highway": "primary_link", "oneway": "yes"}, [(-60, h), (-30, 25), (-h, 60)])
    for number, tags, points in extra:
        way(number, tags, points)
    signal = lambda p, **t: tagged.append((xy[(float(p[0]), float(p[1]))], json.dumps(t or {"highway": "traffic_signals"})))
    signal((-125, h), highway="crossing", crossing="traffic_signals")
    for p in [(-line, h), (line, -h)] * main_signals + list(signals_at):
        signal(p)
    if side_signals:
        for p in ((h, line), (-h, -line)):
            if (float(p[0]), float(p[1])) in xy and (p[1] > 0) == (("N" in cross_ends) if p[1] > 0 else False) or p[1] < 0 and "S" in cross_ends:
                signal(p)
    nodes = pd.DataFrame([(n, *p) for p, n in xy.items()], columns=["node", "x", "y"])
    tagged = pd.DataFrame(tagged or [(-1, "{}")], columns=["node", "tags"])
    roads = sl.Roads(pd.DataFrame(ways, columns=["way", "tags", "refs"]), nodes, tagged)
    paint = [("J", [(-line, h - 3.4), (-line, h + 3.4)]), ("A4", [(-line + 4, h - 3.5), (-line + 4, h + 3.5)]), ("J", [(-128, h - 3.4), (-128, h + 3.4)]), ("A4", [(-124, h - 3.5), (-124, h + 3.5)])]
    ctx = SimpleNamespace(roads=roads, cross=sl.Layer(np.array([shapely.linestrings(p) for _, p in paint]), np.array([c for c, _ in paint], object)))
    ctx.node = {p: int(np.searchsorted(roads.node, n)) for p, n in xy.items()}
    return ctx


def spot(ctx, x, y, way):
    """(segment, foot) of a stop at (x, y) on the given way"""
    r = ctx.roads; e = [i for i in range(len(r.u)) if r.way_id[r.w[i]] == way]; p = np.array([x, y], float)
    d = [float(shapely.distance(shapely.linestrings([r.a[i], r.b[i]]), shapely.points(p))) for i in e]; i = e[int(np.argmin(d))]; t = np.clip((p - r.a[i]) @ r.h[i], 0, r.len[i])
    return i, r.a[i] + r.h[i] * t


def router(ctx, bans=(), weight=None):
    return sf.Router(ctx.roads, pd.DataFrame(list(bans), columns=["way_from", "node", "via", "way_to", "only"]), np.ones(len(ctx.roads.way_id)) if weight is None else weight)


def driven(ctx, a, b, **kw):
    return router(ctx, **kw).drive(*a, *b, 5000)


def turn_between(ctx, a, b):
    way = driven(ctx, a, b); return sf.read_turn(ctx.roads, sf.Junctions(ctx), way, a[1], b[1])


H = 6.0


# ---------------------------------------------------------------- turn lanes on the way up to the junction
@pytest.mark.parametrize("text, n", [("left|through|right", 1), ("left|through;right|right", 2), ("through|through", 0), ("right|right|right", 3), ("through|merge_to_right", 0), ("through|slight_right|sharp_right", 2), ("|none|right", 1), ("left;through;right", 1)])
def test_lanes_that_turn_right(text, n):
    assert sf.right_lanes(text) == n


def test_turn_lanes_belong_to_one_direction_of_travel():
    ctx = town(); r = ctx.roads; tags = {n: {} for n in r.way_id}; way = lambda n: {i for i in range(len(r.u)) if r.way_id[r.w[i]] == n}
    tags.update({1: {"turn:lanes": "left|right"}, 3: {"turn:lanes:forward": "through|right"}, 4: {"oneway": "-1", "turn:lanes:backward": "right"}, 5: {"turn:lanes:forward": "F", "turn:lanes:backward": "B", "turn:lanes": "x"}, 2: {"lanes": "2"}})
    t = sf.turn_lanes(r, tags); assert {t[e] for e in way(1)} == {"left|right"} and {t[e] for e in way(3)} == {"through|right"} and {t[e] for e in way(4)} == {"right"} and not way(2) & set(t) and len(way(5)) == 4
    assert all(t[e] == ("F" if r.b[e][1] > r.a[e][1] else "B") for e in way(5)) and set(t) == way(1) | way(3) | way(4) | way(5)               # Side Lane is drawn northwards


@pytest.mark.parametrize("split, tags, expected", [
    (None, {1: "left|through;right|right"}, ("left|through;right|right", 3, 2)), (None, {3: "right|right"}, None),                                   # the street it turns into does not count
    (-60.0, {1: "left|right", 11: "through|right|right"}, ("through|right|right", 3, 2)), (-60.0, {1: "left|right"}, ("left|right", 2, 1)),           # the nearest way that has any
    (-110.0, {1: "left|right"}, None)])                                                                                                               # it ends 79 m before the stop line
def test_the_turn_lanes_nearest_to_the_stop_line_count(split, tags, expected):
    ctx = town(split=split, slip=False); r = ctx.roads; lanes = sf.turn_lanes(r, {n: {"turn:lanes": tags[n]} if n in tags else {} for n in r.way_id}); a, b = spot(ctx, -200, H, 1), spot(ctx, H, -250, 3)
    got = sf.read_turn(r, sf.Junctions(ctx, lanes), driven(ctx, a, b), a[1], b[1]); assert got["turn"] == "right" and tuple(got.get(k) for k in sf.LANES) == (expected or (None, None, None))
    assert "approach_tag" not in sf.read_turn(r, sf.Junctions(ctx), driven(ctx, a, b), a[1], b[1])


def test_the_four_answers_at_one_junction():
    ctx = town(); a = spot(ctx, -200, H, 1)
    r = turn_between(ctx, a, spot(ctx, 250, H, 1))
    assert (r["turn"], r["by_link_road"], r["ways_out"]) == ("straight", False, "left straight right") and r["drive_m"] == pytest.approx(450) and r["change_deg"] == pytest.approx(0)
    assert r["signals_m"] == pytest.approx(200 - H - 25, abs=0.5) and r["signals_seen"] == "LTA+OSM" and (r["junction_from_m"], r["junction_to_m"]) == pytest.approx((194, 206))
    r = turn_between(ctx, a, spot(ctx, H, -250, 3)); assert r["turn"] == "right" and r["change_deg"] == pytest.approx(90)
    r = turn_between(ctx, a, spot(ctx, -H, 250, 4)); assert (r["turn"], r["by_link_road"]) == ("left", True) and r["signals_m"] == pytest.approx(169, abs=0.5)
    assert turn_between(ctx, a, spot(ctx, -90, H, 1)) == {"drive_m": pytest.approx(110), "turn": "none"}      # the crossing at x = -125 is no junction


def test_a_left_turn_at_the_signals_without_a_slip_road():
    ctx = town(slip=False); r = turn_between(ctx, spot(ctx, -200, H, 1), spot(ctx, -H, 250, 4))
    assert (r["turn"], r["by_link_road"]) == ("left", False) and r["change_deg"] == pytest.approx(-90)


def test_a_right_turn_behind_a_wide_median_is_not_read_as_straight_on():
    ctx = town(half=25.0); r = turn_between(ctx, spot(ctx, -200, 25, 1), spot(ctx, 25, -250, 3))                # the carriageways are 50 m apart
    assert r["turn"] == "right" and r["junction_to_m"] - r["junction_from_m"] == pytest.approx(100)


def test_a_street_of_another_name_50_m_further_is_another_junction():
    ctx = town(half=2.0, extra=[(8, {"highway": "residential", "name": "Far Lane"}, [(52, 2), (52, 100)])]); far = [(52.0, 2.0)]
    ways = [w for w in ctx.roads.way_id]; assert 8 in ways
    r = turn_between(ctx, spot(ctx, -200, 2, 1), spot(ctx, 250, 2, 1)); assert r["junction_to_m"] == pytest.approx(202) and far


def test_signals_that_only_the_side_road_shows_make_a_junction_and_a_crossing_beside_a_lane_does_not():
    ctx = town(side_signals=False, slip=False); a = spot(ctx, -200, H, 1)
    assert turn_between(ctx, a, spot(ctx, 250, H, 1))["turn"] == "none"                       # only Main Road has signals: a crossing beside Cross Street
    ctx = town(slip=False); lane = [p for p in ctx.node if p == (-110.0, H)][0]
    assert ctx.roads.arms(ctx.node[lane]) == 3 and sf.Junctions(ctx).first(sf.Way(ctx.roads, driven(ctx, a := spot(ctx, -200, H, 1), b := spot(ctx, 250, H, 1)), a[1], b[1]))["start"] == pytest.approx(194)


def test_dotted_lines_across_the_side_road_count_as_its_signals():
    ctx = town(side_signals=False, slip=False); more = shapely.linestrings([(H - 3.5, H + 12), (H + 3.5, H + 12)])
    ctx.cross = sl.Layer(np.r_[[shapely.linestrings([(-31, 2.6), (-31, 9.4)]), shapely.linestrings([(-27, 2.5), (-27, 9.5)])], [more]], np.array(["J", "A4", "A4"], object))
    assert turn_between(ctx, spot(ctx, -200, H, 1), spot(ctx, 250, H, 1))["turn"] == "straight"


def test_a_signal_mapped_on_the_crossing_point_itself_makes_a_junction():
    ctx = town(side_signals=False, slip=False); ctx.roads.signal.add(ctx.node[(-H, H)])
    assert turn_between(ctx, spot(ctx, -200, H, 1), spot(ctx, 250, H, 1))["turn"] == "straight"
    ctx.roads.crossing[ctx.node[(-H, H)]] = "signals"                                         # a pedestrian crossing drawn on the same node is not enough
    assert turn_between(ctx, spot(ctx, -200, H, 1), spot(ctx, 250, H, 1))["turn"] == "none"


def test_ways_out_of_a_t_junction():
    a = lambda c: turn_between(c, spot(c, -200, H, 1), spot(c, 250, H, 1))["ways_out"]
    assert a(town(slip=False, cross_ends=("S",))) == "straight right" and a(town(slip=False, cross_ends=("N",))) == "left straight"
    enter = [(8, {"highway": "tertiary", "name": "In Street", "oneway": "yes"}, [(-H, 200), (-H, H)])]; assert a(town(slip=False, cross_ends=("S",), extra=enter)) == "straight right"      # traffic only comes out of it


def test_a_road_that_only_splits_beside_a_crossing_is_no_junction():
    """Main Road is one line up to x = -150 and two carriageways from there; a signalised crossing stands at x = -160, the first real junction at x = 0."""
    one = {"highway": "primary", "name": "Main Road", "oneway": "yes"}; xy, ways = {}, []
    for number, tags, points in ((1, {"highway": "primary", "name": "Main Road"}, [(-400, 0), (-250, 0), (-160, 0), (-150, 0)]), (2, one, [(-150, 0), (-100, 6), (-20, 6), (0, 6), (100, 6), (300, 6)]),
                                 (3, one, [(300, -6), (100, -6), (20, -6), (0, -6), (-100, -6), (-140, -4), (-150, 0)]), (4, {"highway": "secondary", "name": "Side Street"}, [(0, 200), (0, 20), (0, 6), (0, -6), (0, -200)])):
        ways.append((number, json.dumps(tags), [xy.setdefault(q, 100 + len(xy)) for q in points]))
    nodes = pd.DataFrame([(n, *map(float, q)) for q, n in xy.items()], columns=["node", "x", "y"]); lights = [(-160, 0), (-140, -4), (-20, 6), (20, -6), (0, 20)]
    tagged = pd.DataFrame([(xy[q], json.dumps({"highway": "crossing", "crossing": "traffic_signals"} if q[0] < -100 else {"highway": "traffic_signals"})) for q in lights], columns=["node", "tags"])
    ctx = SimpleNamespace(roads=sl.Roads(pd.DataFrame(ways, columns=["way", "tags", "refs"]), nodes, tagged), cross=sl.Layer([shapely.linestrings([(0, 900), (5, 900)])], ["J"]))
    a = next(i for i in range(len(ctx.roads.u)) if tuple(ctx.roads.a[i]) == (-250, 0) and tuple(ctx.roads.b[i]) == (-160, 0)), np.array([-240.0, 0.0]); r = turn_between(ctx, a, spot(ctx, 0, -150, 4))
    assert r["turn"] == "right" and r["signals_m"] == pytest.approx(220, abs=2)


@pytest.mark.parametrize("name, highway, angle, only_divides", [("Main Road", "primary", 30, True), ("Other Road", "primary", 30, False), ("Main Road", "primary_link", 30, False), ("Main Road", "primary", 60, False)])
def test_a_street_divides_where_only_its_own_halves_meet_at_a_narrow_angle(name, highway, angle, only_divides):
    end = (100 + 200 * np.cos(np.radians(angle)), H + 200 * np.sin(np.radians(angle))); ctx = town(extra=[(9, {"highway": highway, "name": name, "oneway": "yes"}, [(100, H), end])])
    way = sf.Way(ctx.roads, driven(ctx, a := spot(ctx, 50, H, 1), b := spot(ctx, 250, H, 1)), a[1], b[1]); fork = next(p for p in way.met if p[1] == ctx.node[(100.0, H)])
    assert sf.Junctions(ctx).divides(fork) == only_divides


def test_painted_lines_before_a_turn_are_found_and_those_of_the_other_carriageway_are_not():
    ctx = town(); way = sf.Way(ctx.roads, driven(ctx, a := spot(ctx, -200, H, 1), b := spot(ctx, H, -250, 3)), a[1], b[1])
    got = sf.painted_across(ctx, way.pts, way.point(0.0), lambda s: False)
    assert [(round(s), c) for s, c in got] == [(72, "J"), (76, "A4"), (169, "J"), (173, "A4")]
    ctx.cross = sl.Layer([shapely.linestrings([(-31, -9.4), (-31, -2.6)]), shapely.linestrings([(-31, 5.9), (-31, 6.9)])], ["J", "J"])      # opposite side; a dash
    assert sf.painted_across(ctx, way.pts, way.point(0.0), lambda s: False) == []


@pytest.mark.parametrize("lines, codes", [
    ([(40, "M"), (44, "J"), (47, "J")], "M A4 A4"), ([(40, "M"), (44, "J")], "M A4"), ([(44, "J"), (47, "J")], "A4 A4"), ([(47, "J"), (51, "M")], "A4 M"), ([(40, "J")], "J"),
    ([(40, "J"), (41, "J")], "J J"), ([(40, "J"), (47, "J")], "J J"), ([(40, "M"), (49, "J")], "M J"), ([(40, "J"), (44, "A4"), (47, "A4")], "J A4 A4")])
def test_solid_crossing_lines_of_the_older_code_list(lines, codes):
    assert " ".join(c for _, c in sf.with_solid_crossings([(float(s), c) for s, c in lines])) == codes


def test_a_solid_line_across_both_halves_of_a_two_way_road_is_a_crossing_line():
    ctx = SimpleNamespace(cross=sl.Layer([shapely.linestrings([(50, -3.4), (50, 3.4)]), shapely.linestrings([(80, 0.1), (80, 3.4)]), shapely.linestrings([(20, -3.4), (20, 3.4)])], ["J", "J", "M"])); pts = np.array([(0.0, 0), (100, 0)])
    assert [(round(s), c) for s, c in sf.painted_across(ctx, pts, pts[0], lambda s: True)] == [(20, "M"), (50, "A4"), (80, "J")]
    assert [(round(s), c) for s, c in sf.painted_across(ctx, pts, pts[0], lambda s: False)] == [(20, "M"), (50, "J"), (80, "J")]


def test_a_junction_that_only_solid_lines_show():
    ctx = town(side_signals=False, main_signals=False, slip=False); a, b = spot(ctx, -200, H, 1), spot(ctx, 250, H, 1); ctx.cross = sl.Layer([shapely.linestrings([(-31, 2.6), (-31, 9.4)])], ["J"])
    assert turn_between(ctx, a, b)["turn"] == "none"
    paint = [("M", [(-31, 2.6), (-31, 9.4)]), ("J", [(-27, 2.5), (-27, 9.5)]), ("J", [(-24, 2.5), (-24, 9.5)]), ("J", [(2.5, 24), (9.5, 24)]), ("J", [(2.5, 27), (9.5, 27)])]
    ctx.cross = sl.Layer([shapely.linestrings(p) for _, p in paint], [c for c, _ in paint]); r = turn_between(ctx, a, b)
    assert (r["turn"], r["signals_seen"]) == ("straight", "LTA") and r["signals_m"] == pytest.approx(169, abs=0.5)


def test_turning_into_an_interchange_at_signals_is_a_turn():
    """The interchange road (a service road) crosses the median at x = 100; both carriageways have signals 25 m before it."""
    depot = [(9, {"highway": "service", "name": "Interchange"}, [(100, H), (100, -H), (100, -200)])]; ctx = town(slip=False, extra=depot, more=(75, 125), signals_at=((75, H), (125, -H)))
    a, b = spot(ctx, 40, H, 1), spot(ctx, 100, -150, 9); r = turn_between(ctx, a, b)
    assert (r["turn"], r["ways_out"]) == ("right", "straight right") and r["signals_m"] == pytest.approx(35) and turn_between(ctx, a, spot(ctx, 250, H, 1))["turn"] == "none"       # traffic going past meets a private road only


def test_on_a_road_drawn_as_one_line_only_the_left_half_counts():
    ctx = SimpleNamespace(cross=sl.Layer([shapely.linestrings([(50, 0.2), (50, 3.4)]), shapely.linestrings([(80, -3.4), (80, -0.2)])], ["J", "J"])); pts = np.array([(0.0, 0), (100, 0)])
    assert [round(s) for s, _ in sf.painted_across(ctx, pts, pts[0], lambda s: True)] == [50] and [round(s) for s, _ in sf.painted_across(ctx, pts, pts[0], lambda s: False)] == [50, 80]


@pytest.mark.parametrize("painted_, osm, expected", [
    ([(40, "J"), (44, "A4"), (47, "A4"), (80, "A4")], [42], [(40, 40, "LTA+OSM"), (80, 80, "LTA")]), ([(40, "J")], [], []), ([(40, "J")], [65], [(40, 40, "LTA+OSM")]),
    ([(40, "J")], [75], [(75, 75, "OSM")]), ([(44, "A4")], [], [(44, 44, "LTA")]), ([(70, "J"), (74, "A4")], [45], [(70, 45, "LTA+OSM")]), ([(90, "A4")], [45], [(45, 45, "OSM"), (90, 90, "LTA")]),
    ([(0.5, "J"), (3, "A4")], [], [(3, 3, "LTA")]), ([(40, "J"), (80, "A4")], [], [(80, 80, "LTA")]), ([], [], [])])
def test_signals_along_a_way(painted_, osm, expected):
    assert sf.signals([(float(s), c) for s, c in painted_], osm) == expected


def test_only_the_far_side_painted_gives_the_mapped_signal_as_stop_line():
    ctx = town(slip=False); ctx.cross = sl.Layer([shapely.linestrings([(12, 2.5), (12, 9.5)])], ["A4"]); r = turn_between(ctx, spot(ctx, -200, H, 1), spot(ctx, 250, H, 1))
    assert (r["turn"], r["signals_seen"]) == ("straight", "OSM") and r["signals_m"] == pytest.approx(169)
    ctx.roads.signal.discard(ctx.node[(-31.0, H)]); ctx.roads.signal.add(ctx.node[(-H, H)]); r = turn_between(ctx, spot(ctx, -200, H, 1), spot(ctx, 250, H, 1))       # mapped on the crossing point, 18 m before the paint
    assert r["signals_seen"] == "LTA+OSM" and r["signals_m"] == pytest.approx(194)


# ---------------------------------------------------------------- the search
def test_shortest_drive_keeps_the_direction_of_both_stops_and_never_turns_on_the_spot():
    ctx = town(); r = ctx.roads; a, b = spot(ctx, -200, H, 1), spot(ctx, -250, -H, 2)         # the next stop is across the road: all the way round
    way = driven(ctx, a, b); assert way is None or all(r.v[f] != r.u[e] for e, f in zip(way, way[1:]))
    east = driven(ctx, a, spot(ctx, 250, H, 1)); assert {r.way_id[r.w[e]] for e in east} == {1} and all(r.v[e] == r.u[f] for e, f in zip(east, east[1:]))
    assert driven(ctx, spot(ctx, 250, H, 1), a) is None                                       # one-way road, no way back


def test_no_turning_round_in_a_dead_end():
    ctx = town(); r = ctx.roads; up, down = ([i for i in range(len(r.u)) if r.way_id[r.w[i]] == 5 and r.h[i][1] == d][-1] for d in (1, -1)); at = np.array([-110.0, 150.0])
    assert driven(ctx, (down, at), spot(ctx, 250, H, 1)) and driven(ctx, (up, at), spot(ctx, 250, H, 1)) is None


def test_a_stop_behind_on_the_same_segment_is_reached_by_going_round():
    ring = [(9, {"highway": "service", "oneway": "yes", "name": "Loop"}, [(400, H), (450, 100), (400, 200), (-400, 200), (-450, 100), (-400, H)])]
    ctx = town(extra=ring); a, b = spot(ctx, -170, H, 1), spot(ctx, -180, H, 1); assert a[0] == b[0]
    round_ = driven(ctx, a, b); assert driven(ctx, b, a) == [a[0]] and round_[0] == round_[-1] == a[0] and sf.Way(ctx.roads, round_, a[1], b[1]).length > 1800


def test_banned_and_only_turns():
    ctx = town(slip=False); a, b = spot(ctx, -200, H, 1), spot(ctx, H, -250, 3); at = int(ctx.roads.node[ctx.node[(H, H)]]); assert driven(ctx, a, b) is not None
    assert driven(ctx, a, b, bans=[(1, at, 0, 3, False)]) is None and driven(ctx, a, b, bans=[(1, at, 0, 4, False)]) is not None
    assert driven(ctx, a, b, bans=[(1, at, 0, 1, True)]) is None and driven(ctx, a, b, bans=[(1, at, 0, 3, True)]) is not None
    for elsewhere in (99, 5):                                                                 # the way that is still allowed is not on the map, or not at this node: no ban
        assert driven(ctx, a, b, bans=[(1, at, 0, elsewhere, True)]) is not None


def test_a_ban_over_a_connecting_way_holds():
    link = [(9, {"highway": "primary_link", "oneway": "yes"}, [(-110, H), (-100, -H)])]; ctx = town(extra=link); a, b = spot(ctx, -200, H, 1), spot(ctx, -150, -H, 2)
    on = lambda way: {ctx.roads.way_id[ctx.roads.w[e]] for e in way}; turn = driven(ctx, a, b); assert on(turn) == {1, 9, 2}
    assert on(driven(ctx, a, b, bans=[(1, 0, 9, 2, False)])) == {1, 3, 2} and driven(ctx, a, b, bans=[(1, 0, 9, 4, False)]) == turn        # round by the junction


def test_a_reluctant_road_is_used_only_when_the_other_way_is_much_longer():
    short_cut = [(9, {"highway": "service", "name": "Yard"}, [(-200, H), (-200, 200), (-H, 200)])]; ctx = town(extra=short_cut, slip=False)
    a, b = spot(ctx, -250, H, 1), spot(ctx, -H, 250, 4); weight = np.where(np.array(ctx.roads.way_id) == 9, 3.0, 1.0); on = lambda w: {ctx.roads.way_id[ctx.roads.w[e]] for e in w}
    assert 9 not in on(driven(ctx, a, b, weight=weight)); far = np.where(np.isin(ctx.roads.way_id, [1]), 9.0, weight); assert 9 in on(driven(ctx, a, b, weight=far))


def test_give_up_beyond_the_longest_drive():
    ctx = town(); a, b = spot(ctx, -200, H, 1), spot(ctx, 250, H, 1); assert router(ctx).drive(*a, *b, 460) and router(ctx).drive(*a, *b, 300) is None


# ---------------------------------------------------------------- all pairs, all stops
def pair_calls(*rows):
    return pd.DataFrame(rows, columns=["BusStopCode", "next_stop", "ServiceNo", "table_m"])


def test_drives_use_the_mapped_route_where_the_shortest_drive_leaves_it():
    # from A to B over the junction (438 m), or by Yard Road, which turns off before the signals (446 m)
    ctx = town(slip=False, split=-140, extra=[(9, {"highway": "tertiary", "name": "Yard Road"}, [(-140, H), (-144, 200), (-H, 200)])]); ways = np.array(ctx.roads.way_id); row = lambda *n: np.flatnonzero(np.isin(ways, n))
    spots = {"A": spot(ctx, -200, H, 1), "B": spot(ctx, -H, 250, 4), "D": spot(ctx, -H, 250, 4)}; mapped = {"5": row(1, 11, 4), "7": row(1, 9, 4), "8": row(2), "11": row(1, 9, 4)}
    t = sf.drives(ctx.roads, spots, pair_calls(("A", "B", "5", 400.0), ("A", "B", "7", 400.0), ("A", "B", "8", 400.0), ("A", "B", "9", 400.0), ("A", "C", "5", 400.0), ("A", "B", "10", 900.0), ("A", "B", "11", 900.0), ("A", "D", "9", 400.0)),
                  router(ctx), sf.Junctions(ctx), mapped).set_index(["to_stop", "service"]); by = t.loc["B"]
    assert (by.loc["5", "drive"], by.loc["5", "turn"], by.loc["5", "on_route"]) == ("shortest", "left", 1.0) and (by.loc["7", "drive"], by.loc["7", "turn"]) == ("mapped route", "none") and by.loc["7", "on_route"] < 0.95
    assert (by.loc["8", "drive"], by.loc["8", "turn"], by.loc["8", "why"]) == ("shortest", "left", "")       # its mapped route does not lead there
    assert np.isnan(by.loc["9", "on_route"]) and by.loc["9", "turn"] == "left"
    for s in ("10", "11"):                                                                    # neither way is 900 m long
        assert (by.loc[s, "turn"], by.loc[s, "why"]) == ("unknown", "length differs from the route table") and by.loc[s, "drive_m"] == pytest.approx(438)
    assert (t.loc[("C", "5"), "turn"], t.loc[("C", "5"), "why"]) == ("unknown", "stop not on the road graph")
    assert t.loc[("D", "9"), "turn"] == "left"                                                # the search for one service leaves no trace in the next


def test_no_drive_is_said_to_be_unknown():
    ctx = town(); t = sf.drives(ctx.roads, {"A": spot(ctx, 250, H, 1), "B": spot(ctx, -200, H, 1)}, pair_calls(("A", "B", "5", 400.0)), router(ctx), sf.Junctions(ctx), {})
    assert (t.turn[0], t.why[0]) == ("unknown", "no drive found")


def test_joining_roads_count_only_from_behind_and_only_one_way_ones():
    ramp = lambda angle, one=True: [(9, {"highway": "primary_link", **({"oneway": "yes"} if one else {})}, [(-240 - 60 * np.cos(np.radians(angle)), H + 60 * np.sin(np.radians(angle))), (-240, H)])]
    base = [(8, {"highway": "residential", "name": "x"}, [(-240, H), (-240, H + 0.5)])]; at = lambda c, x=-200: sf.joins_before(c.roads, *spot(c, x, H, 1))
    split = lambda extra: town(extra=extra) if extra else town()
    for angle, one, back in ((20, True, 40), (44, True, 40), (46, True, None), (90, True, None), (20, False, None)):
        ctx = joined(ramp(angle, one)); got = at(ctx); assert (np.isnan(got) if back is None else got == pytest.approx(back)), (angle, one)
    ctx = joined(ramp(20)); assert np.isnan(at(ctx, -185)) and at(ctx, -191) == pytest.approx(49) and base and split


def joined(extra):
    """Main Road with a node at x = -240 where something can join"""
    ctx = town(extra=extra); r = ctx.roads; n = ctx.node[(-240.0, H)]; e = next(i for i in range(len(r.u)) if r.way_id[r.w[i]] == 1 and r.a[i][0] == -300)
    node = r.node; ways, xy = [], {int(node[i]): None for i in range(len(node))}
    for i in range(len(r.u)):
        xy[int(node[r.u[i]])], xy[int(node[r.v[i]])] = tuple(r.a[i]), tuple(r.b[i])
    main = [int(node[r.u[i]]) for i in range(len(r.u)) if r.way_id[r.w[i]] == 1] + [int(node[r.v[max(i for i in range(len(r.u)) if r.way_id[r.w[i]] == 1)]])]
    main.insert(main.index(int(node[r.u[e]])) + 1, int(node[n])); refs = [i for i in range(len(r.u)) if r.way_id[r.w[i]] == 9 and r.b[i][0] == -240]
    ways = [(1, json.dumps({"highway": "primary", "name": "Main Road", "oneway": "yes"}), main), (9, json.dumps(extra[0][1]), [int(node[r.u[refs[0]]]), int(node[n])])]
    ctx.roads = sl.Roads(pd.DataFrame(ways, columns=["way", "tags", "refs"]), pd.DataFrame([(k, *v) for k, v in xy.items()], columns=["node", "x", "y"]), pd.DataFrame({"node": [-1], "tags": ["{}"]}))
    return ctx


CALLS = pd.DataFrame([("A", "B", "14", 400.0, 6.0, 3.0), ("A", "C", "5", 300.0, 4.0, 4.0), ("A", "D", "7", 900.0, 2.0, 1.0), ("A", "E", "9", 500.0, 1.0, 1.0), ("A", None, "3", NAN, 5.0, 0.0),
                      ("A", "C", "14A", 300.0, 0.0, 0.0), ("B", None, "14", NAN, 6.0, 3.0)], columns=["BusStopCode", "next_stop", "ServiceNo", "table_m", "am", "pm"])
FOUND = pd.DataFrame([("A", "B", "14", 400.0, "right", 120.0), ("A", "C", "5", 300.0, "right", 118.0), ("A", "C", "14A", 300.0, "right", 118.0), ("A", "D", "7", 900.0, "right", 420.0),
                      ("A", "E", "9", 500.0, "unknown", 60.0)], columns=["from_stop", "to_stop", "service", "table_m", "turn", "signals_m"]).assign(signals_seen="OSM", ways_out="straight right")


def test_buses_per_hour_by_turn_add_up_and_belong_to_the_nearest_junction():
    t = sf.turns_at_stops(CALLS, FOUND); a = t.loc["A"]
    assert (a.turn_right_am_per_h, a.turn_right_pm_per_h) == (10, 7) and a.right_services == "5 14 14A"        # service 7 turns right at another junction, 420 m on
    assert (a.turn_none_am_per_h, a.turn_unknown_am_per_h, a.turn_left_am_per_h) == (2 + 5, 1, 0) and a.line_m == 118       # an unknown drive does not set the junction
    assert sum(a[f"turn_{k}_am_per_h"] for k in sf.TURNS) == CALLS[CALLS.BusStopCode == "A"].am.sum()
    assert t.loc["B", "turn_none_am_per_h"] == 6 and np.isnan(t.loc["B", "line_m"]) and t.loc["B", "right_services"] == ""


def test_turn_lanes_come_from_the_drive_of_most_buses_that_turn_right_at_this_junction():
    f = FOUND.assign(approach_tag=["right|right", "right", "right", "x|x|x", "y"], approach_lanes=[2, 1, 1, 3, 1], right_lanes=[2, 1, 1, 0, 0]); a = sf.turns_at_stops(CALLS, f).loc["A"]; assert (a.approach_tag, a.approach_lanes, a.right_lanes) == ("right|right", 2, 2)
    f.loc[0, ["approach_tag", "approach_lanes", "right_lanes"]] = None, NAN, NAN; a = sf.turns_at_stops(CALLS, f).loc["A"]; assert (a.approach_tag, a.right_lanes) == ("right", 1)                       # the next one that has any
    assert np.isnan(sf.turns_at_stops(CALLS, f.assign(turn="straight")).loc["A", "right_lanes"]) and np.isnan(sf.turns_at_stops(CALLS, FOUND).loc["A", "approach_tag"])


def test_services_that_share_a_drive_share_a_row():
    found = FOUND.assign(drive_m=[410.0, 305.0, 305.0, 880.0, 700.0], why="", drive="shortest", on_route=[1.0, 0.96, 1.0, 1.0, 1.0], by_link_road=False)
    t = sf.links_table(found, CALLS).set_index("to_stop")
    assert list(t.columns) == [c for c in sf.LINK_COLUMNS if c != "to_stop"] and t.loc["C", "services"] == "5 14A" and t.loc["C", "on_route"] == 0.96 and t.loc["C", "buses_am_per_h"] == 4
    assert t.loc["B", "by_link_road"] == "no" and len(t) == 4


def test_next_stop_and_metres_come_from_the_route_table():
    r = pd.DataFrame({"ServiceNo": ["5", "5", "5", "7"], "Direction": 1, "StopSequence": [3, 1, 2, 1], "BusStopCode": ["c", "a", "b", "z"], "Distance": [1.1, 0.0, 0.4, 0.0]})
    t = sf.calls_with_next(r); assert t.next_stop.fillna("").tolist() == ["b", "c", "", ""] and t.table_m.fillna(-1).tolist() == [400, 700, -1, -1]


@pytest.mark.parametrize("services, ordered", [(["14A", "100", "5", "14"], ["5", "14", "14A", "100"]), (["NR1", "2"], ["NR1", "2"])])
def test_service_numbers_sort_as_numbers(services, ordered):
    assert sorted(services, key=sf.by_number) == ordered


# ---------------------------------------------------------------- the whole build on one street
def town_files(tmp_path, monkeypatch, base, stops, trips, no_road=()):
    """Write the layout table and the network database for a made-up street and let stop_facts read them. stops: {code: position};
    trips: {service: ([(stop, km)], morning headway, evening headway)}; ``no_road``: stops that the layout table leaves without a road."""
    duckdb = pytest.importorskip("duckdb"); base.lta = {c: np.array(p, float) for c, p in stops.items()}; base.osm = {}; base.stop_codes = list(base.lta)
    base.stop_tree = shapely.STRtree(shapely.points(np.array(list(base.lta.values()))))
    found = [sl.describe(base, c) for c in stops if c not in no_road]; layout = sl.settle([{"stop": c, **r} for c, (r, _) in zip([c for c in stops if c not in no_road], found)], [x for _, claims in found for x in claims])
    layout["stop_name"] = layout["roof_no"] = layout["service_type"] = layout["shelter"] = layout["osm_shelter"] = layout["road_name"] = ""; layout["lta_x"] = layout["lta_y"] = 0.0; layout["development"] = False
    layout = sl.finish(layout); rows = [layout]
    for c in no_road:
        e = layout.iloc[[0]].copy(); e[["x", "y", "signal_ahead_m", "straight_m"]] = NAN; e["stop"], e["stop_form"], e["kerb_type"], e["bus_zone"] = c, "unclear", "unknown", "unknown"; rows.append(e)
    pd.concat(rows).to_csv(tmp_path / "layout.csv", index=False); r = base.roads
    ways = pd.DataFrame({"way": r.way_id, "tags": [json.dumps({"highway": t["highway"], **({"maxspeed": "60", "turn:lanes:forward": "left|right", "turn:lanes:backward": "through|through;right|right"} if i == 0 else {})}) for i, t in enumerate(r.tags)]})
    monkeypatch.setattr(sl, "Context", lambda *a: base); monkeypatch.setattr(sl, "read_osm", lambda *a: (ways, None, None)); (tmp_path / "x.osm.gz").write_bytes(gzip.compress(b"<osm/>"))
    routes = pd.DataFrame([{"ServiceNo": s, "Direction": 1, "StopSequence": i, "BusStopCode": c, "Distance": d, "WD_FirstBus": "0500", "WD_LastBus": "2300"} for s, (trip, _, _) in trips.items() for i, (c, d) in enumerate(trip, 1)])
    head = pd.DataFrame([{"ServiceNo": s, "Direction": 1, "AM_Peak_Freq": f"{am}-{am}", "AM_Offpeak_Freq": "15-15", "PM_Peak_Freq": f"{pm}-{pm}", "PM_Offpeak_Freq": "15-15"} for s, (_, am, pm) in trips.items()])
    con = duckdb.connect(str(tmp_path / "x.duckdb")); con.execute("create table bus_routes as select * from routes"); con.execute("create table bus_services as select * from head"); con.close()
    return ["--layout", str(tmp_path / "layout.csv"), "--geo", "x", "--db", str(tmp_path / "x.duckdb"), "--osm", str(tmp_path / "x.osm.gz"), "--out", str(tmp_path / "facts.csv"), "--cache", str(tmp_path / "cache")]


def with_marks(ctx, *marks):
    """The street's markings and more of them: (code, points)"""
    g = np.r_[ctx.mark.piece, [shapely.linestrings(p) for _, p in marks]]; ctx.mark = sl.Layer(g, np.r_[ctx.mark.code[ctx.mark.src], [c for c, _ in marks]]); ctx.mark_long = shapely.length(g) >= 8
    return ctx


def test_whole_build(tmp_path, monkeypatch):
    """Main Road with signals at Cross Street (x = 60). 10001: a bay with an exit box; 10002: in lane, past the junction; 10003: in Cross Street;
    10004: 120 m from the road, reached for the drive only; 10005: nowhere near a road; 10006: in lane, where a trip ends before the junction."""
    from test_stop_layout import street
    base = with_marks(street(), ("N", [(4, 3.2), (24, 3.2), (24, 0.4), (4, 0.4), (4, 3.2)])); base.roads.signal.add(int(np.searchsorted(base.roads.node, 1)))      # signals on Cross Street too
    east = [np.array([1.0, 0.0])]; base.road_name = {**{c: "MAIN ROAD" for c in ("10001", "10002", "10006")}, "10003": "CROSS STREET"}; base.ways = {"10001": east, "10002": east, "10006": east, "10003": [np.array([0.0, -1.0])]}
    monkeypatch.setattr(sf, "SIDE_ROAD", 250.0)                                                # they stand 200 m up that street
    solid = [shapely.linestrings([(x, -3.4), (x, 3.4)]) for x in (400, 403)]; base.cross = sl.Layer(np.r_[base.cross.piece, solid], np.r_[base.cross.code[base.cross.src], ["J", "J"]])       # a crossing that the layout table does not see
    stops = {"10001": (0, 8.6), "10002": (300, 5), "10003": (57, -150), "10004": (650, 120), "10005": (9999, 9999), "10006": (-300, 5)}
    trips = {"5": ([("10001", 0.0), ("10002", 0.3)], 10, 10), "7": ([("10001", 0.0), ("10003", 0.2)], 12, 15), "9": ([("10001", 0.0), ("10005", 0.2)], 20, 30), "3": ([("10001", 0.0), ("10004", 0.7)], 30, 30), "2": ([("10006", 0.0)], 30, 30)}
    sf.main(town_files(tmp_path, monkeypatch, base, stops, trips, no_road=("10004", "10005")))
    text = {c: str for c in ("stop", "from_stop", "to_stop", "right_services", "services")}; table, links = (pd.read_csv(tmp_path / f, dtype=text, keep_default_na=False, na_values=[""]) for f in ("facts.csv", "facts_links.csv"))
    facts = json.loads((tmp_path / "facts_meta.json").read_text(encoding="utf-8")); t = table.set_index("stop"); a = t.loc["10001"]
    assert list(table.columns) == list(sf.COLUMNS) and list(links.columns) == list(sf.LINK_COLUMNS) and set(table.stop) == set(stops) and len(table) == 6
    assert set(facts["columns"]) == set(sf.COLUMNS) and facts["layout table sha256"] == hashlib.sha256((tmp_path / "layout.csv").read_bytes()).hexdigest()
    assert (a.front_m, a.front_from, a.back_m, a.exit_taper_m) == (20, "end of the exit taper", -41, 19) and a.signal_gap_m == a.junction_gap_m == pytest.approx(45 - 20, abs=0.5) and a.junction_from == "bus route"
    assert (a.exit_box, a.exit_box_from_m, a.exit_box_to_m) == ("yes", 4, 24) and a.exit_box_width_m == pytest.approx(2.8, abs=0.1) and (a.room_m, a.room_from, a.spaces) == (18, "bay", 1)
    assert (a.turn_straight_am_per_h, a.turn_right_am_per_h, a.turn_unknown_am_per_h, a.turn_right_pm_per_h) == (6 + 2, 5, 3, 4) and a.right_services == "7" and a.speed_limit_kmh == 60 and a.joins_before == "no" and (a.approach_tag, a.approach_lanes, a.right_lanes) in (("left|right", 2, 1), ("through|through;right|right", 3, 2))
    assert np.isnan(t.loc["10002", "right_lanes"]) and links[links.turn == "right"].approach_tag.notna().all()
    b, c = t.loc["10002"], t.loc["10006"]; assert (b.front_from, b.room_from, b.turn_none_am_per_h) == ("stop position", "unknown", 6) and np.isnan(b.exit_box if b.exit_box == b.exit_box else NAN)
    assert (c.junction_from, c.junction_ways, c.turn_none_am_per_h) == ("road ahead", "left straight right", 2) and c.junction_gap_m == pytest.approx(345, abs=1)
    assert (a.signal_from, b.signal_from) == ("layout table", "lines read again") and b.signal_gap_m == pytest.approx(100, abs=0.5) and np.isnan(b.junction_gap_m)
    assert t.loc["10005", "joins_before"] == "unknown" and facts["turn"] == {"straight": 2, "right": 1, "unknown": 1} and links.set_index("to_stop").loc["10004", "drive_m"] == pytest.approx(650, abs=1)


def test_other_kerb_input_than_the_layout_table_stops_the_run():
    from test_stop_layout import street
    ctx = street(); row = SimpleNamespace(position_from="LTA", kerb_type="bay", straight_m=18.0, stop_form="bay"); assert sf.bay_and_outline(ctx, "10001", row)["front_m"] == 20
    for change in ({"straight_m": 32.0}, {"kerb_type": "in-lane"}):
        with pytest.raises(ValueError, match="other input files"):
            sf.bay_and_outline(ctx, "10001", SimpleNamespace(**{**vars(row), **change}))


def test_a_bay_that_only_the_paint_shows_ends_where_the_line_across_it_ends():
    from test_stop_layout import street
    ctx = street(bay=False); ctx.kerb = sl.Layer([shapely.linestrings([(-400, 3.5), (-76, 3.5), (-70, 6.9), (56, 6.9), (62, 3.5), (400, 3.5)]), shapely.linestrings([(-400, -3.5), (400, -3.5)])])
    ctx.mark = sl.Layer([shapely.linestrings(p) for p in ([(-40, 6.6), (-20, 3.5), (5, 3.5), (25, 6.6)], [(-400, 0), (400, 0)])], ["A", "B"]); ctx.mark_long = np.ones(2, bool)
    r = sf.bay_and_outline(ctx, "10001", SimpleNamespace(position_from="LTA", kerb_type="unclear", straight_m=NAN, stop_form="bay"))
    assert (r["front_m"], r["front_from"], r["back_m"], r["exit_box"]) == (25, "end of the line across the bay", -40, "no") and "exit_taper_m" not in r


def test_the_front_of_an_outline_drawn_with_another_yellow_line():
    from test_stop_layout import street
    ctx = with_marks(street(bay=False), ("G", [(-21, 3.4), (-21, 0.6), (3, 0.6), (3, 3.4)])); r = sf.bay_and_outline(ctx, "10001", SimpleNamespace(position_from="LTA", kerb_type="in-lane", straight_m=NAN, stop_form="in-lane"))
    assert r == {"front_m": 3.0, "front_from": "front of the yellow outline", "back_m": -21.0}
    ctx.osm = {"10001": np.array([10.0, 5.0])}; r = sf.bay_and_outline(ctx, "10001", SimpleNamespace(position_from="OSM", kerb_type="in-lane", straight_m=NAN, stop_form="in-lane")); assert (r["front_m"], r["back_m"]) == (-7, -31)
    ctx = with_marks(street(bay=False), ("G", [(-24, 3.4), (-24, 0.6), (-6, 0.6), (-6, 3.4)]), ("S", [(-3, 3.4), (-3, 0.6), (9, 0.6), (9, 3.4)]))       # a bus zone of code S, nearer, is not the outline asked for
    assert sf.bay_and_outline(ctx, "10001", SimpleNamespace(position_from="LTA", kerb_type="in-lane", straight_m=NAN, stop_form="in-lane"))["front_m"] == -6


# ---------------------------------------------------------------- the check by eye
def links(n=400):
    rng = np.random.default_rng(1); return pd.DataFrame({"from_stop": [f"{10000 + i}" for i in range(n)], "to_stop": [f"{20000 + i}" for i in range(n)], "turn": rng.choice(["straight", "straight", "left", "right", "none", "unknown"], n), "services": "5"})


def test_check_sample_is_random_among_turns_and_repeatable():
    t = links(); a, b = ck.sample(t), ck.sample(t.sample(frac=1, random_state=3)); assert a.equals(b) and list(a.number) == list(range(1, len(a) + 1))
    assert (a.part == "random").sum() == 40 and set(a.turn) <= {"left", "straight", "right"} and a.duplicated(["from_stop", "to_stop"]).sum() == 0
    e = a[a.part == "extra"].turn.value_counts(); assert (e["right"], e["left"]) == (12, 12) and not ck.sample(t, seed=1).from_stop.equals(a.from_stop)


def test_check_sample_of_pairs_without_signals_is_mixed_with_turns():
    a = ck.sample(links(), 20, 4, turns=["none"]); assert (a[a.part == "random"].turn == "none").all() and a.turn.value_counts().to_dict() == {"none": 20, "right": 4, "left": 4}


def test_box_sample_and_score():
    n = 60; t = pd.DataFrame({"stop": [f"{10000 + i}" for i in range(n)], "exit_box": ["yes"] * 20 + ["no"] * 30 + ["unknown"] * 10, "exit_box_from_m": [3.0] * 20 + [NAN] * 30 + [4.0] * 5 + [NAN] * 5, "exit_box_to_m": 9.0, "box_past_exit_m": [NAN] * 20 + [7.0] * 15 + [NAN] * 25})
    a = ck.sample_boxes(t); assert (a.exit_box == "yes").sum() == 10 and len(a) == 20 and a.stop.is_unique and a.equals(ck.sample_boxes(t.sample(frac=1, random_state=2)))
    other = a[a.exit_box != "yes"]; assert (other.box_past_exit_m.notna() | other.exit_box_from_m.notna()).all()
    key = pd.DataFrame({"number": [1, 2, 3, 4], "stop": list("abcd"), "exit_box": ["yes", "unknown", "no", "yes"]}); lab = pd.DataFrame({"number": [1, 2, 3, 4], "label": ["yes", "no", "yes", "cannot tell"], "note": ""})
    s = ck.score_boxes(key, lab); assert (s["drawn"], s["judged"], s["agree"]) == (4, 3, 2) and [d["stop"] for d in s["disagreements"]] == ["c"]


def test_score_counts_the_random_part_alone_and_the_called_rights_together():
    key = pd.DataFrame({"number": [1, 2, 3, 4, 5, 6], "from_stop": list("abcdef"), "to_stop": "z", "turn": ["straight", "left", "right", "right", "left", "straight"], "part": ["random"] * 3 + ["extra"] * 2 + ["random"]})
    lab = pd.DataFrame({"number": [1, 2, 3, 4, 5, 6], "label": ["straight", "straight", "right", "right", "left", "cannot tell"], "note": ""})
    s = ck.score(key, lab); assert (s["random"]["judged"], s["random"]["right"]) == (3, 2) and s["random"]["ci95"] == [round(v, 4) for v in ck.wilson(2, 3)] and s["cannot_tell"] == 1
    assert (s["called_right"]["judged"], s["called_right"]["right"]) == (2, 2) and [d["number"] for d in s["disagreements"]] == [2]


def test_turn_from_the_headings_of_the_two_stops():
    t = pd.DataFrame({"from_stop": ["a", "b", "c", "d"], "to_stop": ["b", "c", "a", "a"], "turn": ["right", "right", "left", "unknown"]}); layout = pd.DataFrame({"stop": list("abcd"), "heading_deg": [350.0, 80.0, 90.0, 10.0]})
    r = ck.by_headings(t, layout); assert r["compared"] == 3 and r["agree"] == 2 and r["table"]["right"] == {"right": 1, "straight": 1}


# ---------------------------------------------------------------- reference files
def reference(name):
    with open(ROOT / "data" / "reference" / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_design_rules_file():
    rows = reference("lta_stop_design_rules.csv"); by = {r["id"]: r for r in rows}
    assert list(rows[0]) == ["id", "applies_to", "condition", "value", "unit", "document", "page"] and len(by) == len(rows) and all(all(r[k] for k in r if k != "unit") for r in rows)
    assert all(re.search(r"PDF pages? \d+", r["page"]) for r in rows)
    v = lambda i: float(by[i]["value"]); assert [v(f"t_right_bay_{n}") for n in (1, 2, 3)] == [v(f"cross_right_bay_{n}") for n in (1, 2, 3)] == [80, 120, 160]
    assert [v(f"t_right_inlane_{n}") for n in (1, 2, 3)] == [v(f"cross_right_inlane_{n}") for n in (1, 2, 3)] == [40, 80, 120] and (v("t_noright_bay"), v("t_noright_inlane"), v("cross_noright"), v("t_left_side_road")) == (30, 40, 20, 20)
    assert [v(f"bay_size_from_{n}") for n in (1, 40, 60, 80, 100)] == [1, 2, 3, 4, 5] and (v("after_bay"), v("after_inlane"), v("inlane_speed"), v("inlane_one_lane_road")) == (30, 50, 60, 6.5)


@pytest.mark.parametrize("name, count", [("stops_with_b_signal_second_hand.csv", 31), ("bus_hub_stops_second_hand.csv", 35)])
def test_second_hand_lists_say_what_they_are(name, count):
    rows = reference(name); assert len({r["stop"] for r in rows}) == len(rows) == count and all(re.fullmatch(r"\d{5}", r["stop"]) for r in rows)
    assert all(r["status"] == "second-hand, incomplete" and r["source"].startswith("https://landtransportguru.net/") and r["date_read"] == "2026-12-25" for r in rows)


def test_every_column_is_described():
    for columns in (sf.COLUMNS, sf.LINK_COLUMNS):
        assert all(len(m) > 10 and unit for m, unit in columns.values())


def test_the_data_dictionary_lists_every_column_of_the_stop_tables():
    import stop_demand
    text = (ROOT / "docs" / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
    for columns in (sl.COLUMNS, stop_demand.COLUMNS, sf.COLUMNS, sf.LINK_COLUMNS):
        block = "\n".join(f"| `{c}` | {m} | {u or '-'} |" for c, (m, u) in columns.items()); assert block in text, f"docs/DATA_DICTIONARY.md is out of date: {next(iter(columns))} ..."
    assert all(f"`{f.name}`" in text for f in (ROOT / "data" / "reference").glob("*stop*.csv") if f.name != "busarrival_stops.csv")


def test_the_testing_notes_give_the_number_of_planted_bugs():
    import mutate
    rows = re.findall(r"^\| (`src/\w+\.py`(?:, `src/\w+\.py`)*) \| `test_\w+\.py`, \d+ \| (\d+) \|", (ROOT / "docs" / "TESTING.md").read_text(encoding="utf-8"), re.M); assert len(rows) == 4
    for files, count in rows:
        assert sum(m[0] in re.findall(r"src/(\w+\.py)", files) for m in mutate.MUTANTS) == int(count), files
