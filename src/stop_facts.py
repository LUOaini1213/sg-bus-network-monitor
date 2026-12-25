"""More facts about every bus stop, for the stop screen: the way out of the bay, room for buses, the turn at the next
signals, the speed limit.

    python src/stop_facts.py --layout outputs/stops_geo.csv --geo data/raw/lta_geo --db data/processed/sgbus.duckdb \\
                             --osm data/raw/Singapore.osm.gz --out outputs/stops_extra.csv

One row per stop of the layout table written by stop_layout.py. Next to <name>.csv it writes <name>_links.csv: one row
per pair of stops that a bus drives between without stopping, with the way found and the turn at the first signals.

Inputs: the layout table; LTA's kerb lines and lane markings (September 2026); OpenStreetMap roads, banned turns and bus
routes; the network database (stop sequences, distances, headways, first and last buses).

How it works
  1. Front of the stop: the end of the exit taper of a bay, or the front end of the yellow outline of an in-lane stop, read
     again from the kerb and the paint with the rules of stop_layout.py. Gaps to signals are measured from there.
  2. Yellow box at the bay exit: LTA's code N in the lane next to the kerb, beside the exit taper. A box that starts only
     past the taper is reported apart: in the drawn cases it belongs to a side road, a junction or a gap in the median.
  3. Room: how many buses fit, from the straight part of a bay or the length of the yellow outline.
  4. Turns: the shortest drive to the next stop on the directed road graph, without banned turns; along the service's own
     route in OpenStreetMap where the shortest drive leaves it. The turn is the change of direction from 30 m before to 30 m
     after the first junction with signals. Unknown where the drive is much longer or shorter than LTA's route table says.
  5. Right-turn lanes at that junction: OpenStreetMap's turn:lanes on the last way of the drive before it.
  6. Speed limit and joining roads from OpenStreetMap.
"""
import argparse
import gzip
import hashlib
import heapq
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stop_layout as sl  # noqa: E402
from timetable import buses_between, calls_at_stops  # noqa: E402

# ---- Limits fixed on 25 December 2026, before any turn, box or gap was counted for the screen.
STRAIGHT = 45.0                  # degrees: a smaller change of direction is straight on; half-way between 0 and a right angle
READ_AT, READ_OVER = 30.0, 20.0  # direction of travel: 30 m before and after the whole junction, over 20 m of road
SHARE_OFF, METRES_OFF = 0.25, 100.0   # drive against route table: the turn is unknown when it is off by more than both
SPACES = ((72.0, 5), (58.0, 4), (44.0, 3), (30.0, 2))   # LTA's 18, 32, 46 m for 1, 2, 3 buses, then 14 m each, less 2 m of reading error
JOIN_REACH, JOIN_ANGLE = 50.0, 45.0   # another one-way road that comes in from behind at less than 45 degrees, up to 50 m back
BOX_REACH = 25.0                 # a yellow box past the exit taper is reported up to this far from its end
# ---- Set on 40 drawn bays, before the count of bays with a box was used for anything.
BOX_BESIDE = 5.0                 # metres (or half of a shorter box) that must lie beside the exit taper
BOX_LANE = 3.0                   # its kerb side at most this far from the left edge of the lanes, its other side at least 2 m
BOX_OPEN = 0.5                   # with no kerb beside this share of it, it may belong to a side road: unknown
KERB_BACK, LAST_BIT = 0.5, 3.0   # the taper ends 3 m after the kerb is back within 0.5 m of the lanes' edge (LTA's 20 m taper: 2.7 m)
LTA_EXIT = 20.0                  # LTA's exit taper, for bays that only the paint shows
# ---- Distances that describe how junctions and routes are drawn in the map, not limits of the screen.
STOP_LINE_TO_JUNCTION = 40.0     # as in stop_layout.along
SAME_JUNCTION, SAME_NAME = 30.0, 70.0   # the next crossing point belongs to the same junction: this near, or this near and the same street
SLIP_AHEAD, SLIP_LONG = 120.0, 150.0    # a link road leaves at most this far before the signals and is at most this long
SIDE_ROAD = 45.0                 # metres of a side road searched for signals
ON_ROUTE, OFF_ROUTE = 0.95, 15.0 # a drive follows a mapped bus route when this share of it does; weight of other roads in that search
FAR_ROAD = 200.0                 # a stop with no road within 45 m (stop_layout) is joined to one this near, for the drive only
APPROACH = 30.0                  # turn lanes are read on a way that reaches at least this near to the stop line; fixed on 25 December 2026, before any was read
AHEAD = 600.0                    # road ahead searched for a junction where no bus passes one before its next stop, as in stop_layout
TURNS = ("left", "straight", "right", "none", "unknown")
LANES = ("approach_tag", "approach_lanes", "right_lanes")


# ============================================================ OpenStreetMap: banned turns, bus routes, way tags
def read_relations(path, cache):
    """Banned turns and bus routes, two tables cached like stop_layout.read_osm.

    bans: way_from, node, via, way_to, only. ``via`` is the connecting way of a ban that runs over one (then node is 0).
    A ban for buses goes before a general one; bans that except buses are left out. routes: service number and way.
    """
    names = [Path(cache) / f"stop_facts_osm_{k}.parquet" for k in ("bans", "routes")]
    if all(p.exists() for p in names):
        return [pd.read_parquet(p) for p in names]
    from lxml import etree
    bans, routes = [], []
    with gzip.open(path, "rb") as f:
        for _, el in etree.iterparse(f, events=("end",), tag=("node", "way", "relation")):
            if el.tag == "relation":
                tags = {t.get("k"): t.get("v") for t in el.iterfind("tag")}
                members = [(m.get("type"), int(m.get("ref")), m.get("role") or "") for m in el.iterfind("member")]
                bans += banned(tags, members)
                routes += [(tags["ref"], ref) for kind, ref, role in members
                           if tags.get("route") == "bus" and tags.get("ref") and kind == "way" and "platform" not in role]
            el.clear()
            while el.getprevious() is not None:
                del el.getparent()[0]
    out = [pd.DataFrame(bans, columns=["way_from", "node", "via", "way_to", "only"]), pd.DataFrame(routes, columns=["service", "way"]).drop_duplicates()]
    Path(cache).mkdir(parents=True, exist_ok=True)
    for t, p in zip(out, names):
        t.to_parquet(p, index=False)
    return out


def banned(tags, members):
    """The rows of one turn-restriction relation that hold for buses."""
    kind = tags.get("restriction:bus") or tags.get("restriction:psv") or tags.get("restriction") or ""
    if tags.get("type") != "restriction" and not str(tags.get("type")).startswith("restriction:") or not kind.startswith(("no_", "only_")) \
            or {"bus", "psv"} & set(str(tags.get("except", "")).split(";")):
        return []
    role = lambda r, k: [ref for kind_, ref, role_ in members if role_ == r and kind_ == k]
    via = role("via", "way"); node = role("via", "node")
    if len(via) > 1 or not via and len(node) != 1:
        return []
    return [(a, 0 if via else node[0], via[0] if via else 0, b, kind.startswith("only_")) for a in role("from", "way") for b in role("to", "way")]


def reluctance(tag):
    """How many metres one metre of this road counts in the search. Buses keep to public roads: a service road counts three
    times, a road closed to the public or to buses ten times, unless its tags open it to buses."""
    bus = tag.get("bus", tag.get("psv"))
    if bus in ("yes", "designated"):
        return 1.0
    if bus == "no" or tag.get("access") in ("private", "no") or tag.get("motor_vehicle") in ("private", "no"):
        return 10.0
    return 3.0 if tag.get("highway") == "service" else 1.0


def speed_limit(tag):
    """OpenStreetMap's maxspeed in km/h; missing when it is not tagged or not a plain number from 10 to 110."""
    v = str(tag.get("maxspeed", ""))
    return float(v) if v.isdigit() and 10 <= int(v) <= 110 else np.nan


def turn_lanes(roads, tags):
    """{segment: OpenStreetMap's turn:lanes for traffic that drives along it}, lanes from left to right, split by "|". ``tags``: way number ->
    all its tags. On a road drawn as one line for both directions only the tags that name a direction count."""
    out = {}
    for row, way in enumerate(roads.way_id):
        tag = tags[way]
        if not any(k.startswith("turn:lanes") for k in tag):
            continue
        a, b = np.searchsorted(roads.w, [row, row + 1]); half = (a + b) // 2          # Roads lists the segments of a way in its own direction first, then those against it
        if roads.tags[row]["two_way"]:
            sides = ((a, half, tag.get("turn:lanes:forward")), (half, b, tag.get("turn:lanes:backward")))
        else:
            sides = ((a, b, tag.get("turn:lanes") or tag.get(f"turn:lanes:{'backward' if tag.get('oneway') == '-1' else 'forward'}")),)
        out.update((int(e), text) for first, last, text in sides if text for e in range(first, last))
    return out


def right_lanes(text):
    """Number of lanes from which the painted arrows let a vehicle turn right: "left|through|through;right|right" -> 2. "merge_to_right" is no turn."""
    return sum(bool({"right", "slight_right", "sharp_right"} & set(lane.split(";"))) for lane in text.split("|"))


# ============================================================ front of the stop, room, yellow box
def taper_end(depth, deep_to, touch, step=1):
    """Where a taper ends, in metres from the stop. ``depth``: set-back per station; ``deep_to``: last station that is well set back;
    ``touch``: where kerb and lane edge meet. The two can run side by side for 20 m before they meet, so the end is taken LAST_BIT
    metres after the kerb is back within KERB_BACK of the edge. step -1: the entry taper, read backwards."""
    q = np.arange(int(deep_to), int(touch) + step, step); back = np.flatnonzero(np.nan_to_num(depth[q - sl.LO], nan=9.0) <= KERB_BACK)
    return float(touch) if not len(back) else float(min((q[back[0]] + step * LAST_BIT, touch), key=lambda v: v * step))


def spaces(length):
    """Buses that fit on ``length`` metres; missing when the length is not known."""
    return np.nan if not length == length else next((n for limit, n in SPACES if length >= limit), 1)


def room(form, straight, outline, other):
    """(length, where it came from): the straight part of a bay; the yellow outline of an in-lane stop, code S before G or L."""
    if form == "bay" and straight == straight:
        return float(straight), "bay"
    if form == "in-lane" and outline == outline:
        return float(outline), "outline S"
    if form == "in-lane" and other == other:
        return float(other), "outline G or L"
    return np.nan, "unknown"


def yellow_boxes(code, lines, left, touch=0.8):
    """Boxes of code N near the stop: lines that touch are one box. -> [{from, to, near, far}], metres along the road from the
    stop, and from the left edge of the lanes into the road (5th and 95th percentile, so that a stray end does not count)."""
    src, s, d = lines; part = []
    for i in np.unique(src):
        if code[i] == "N":
            m = src == i; x, y = s[m], d[m]; q = np.clip(np.round(x).astype(int), sl.LO, sl.HI) - sl.LO; part.append((x, y, left[q] - y))
    if not part:
        return []
    shape = shapely.simplify([shapely.linestrings(np.c_[x, y]) if len(x) > 1 else shapely.points(x[0], y[0]) for x, y, _ in part], 0.05); group = np.arange(len(part))
    for i in range(len(part)):
        for j in np.flatnonzero(shapely.distance(shape[i], shape[:i]) <= touch):
            group[group == group[i]] = group[j]
    out = []
    for g in np.unique(group):
        x, off = (np.concatenate([part[i][k] for i in np.flatnonzero(group == g)]) for k in (0, 2)); off = off[~np.isnan(off)]
        if len(off) and np.ptp(x) >= 3:
            out.append({"from": float(x.min()), "to": float(x.max()), "near": float(np.percentile(off, 5)), "far": float(np.percentile(off, 95))})
    return sorted(out, key=lambda b: b["from"])


def exit_box(boxes, straight_to, end, kerb):
    """The ordinary yellow box at the exit of a bay. ``straight_to``, ``end``: ends of the straight part and of the exit taper; ``kerb``:
    offset of the kerb per station. -> dict: exit_box yes, no or unknown (no kerb beside the box: it may be a side road's); from, to and
    width of the box; metres from the taper to the first box that starts past it."""
    out = {"exit_box": "no"}
    for b in [b for b in boxes if b["near"] <= BOX_LANE and b["far"] >= 2.0]:
        beside = min(b["to"], end) - max(b["from"], straight_to)
        if beside >= min(BOX_BESIDE, (b["to"] - b["from"]) / 2):
            q = np.arange(int(np.ceil(b["from"])), int(b["to"]) + 1); q = q[(q >= sl.LO) & (q <= sl.HI)]
            found = "unknown" if np.isnan(kerb[q - sl.LO]).mean() >= BOX_OPEN else "yes"
            if out["exit_box"] != "yes":
                out.update(exit_box=found, exit_box_from_m=b["from"], exit_box_to_m=b["to"], exit_box_width_m=b["far"] - max(b["near"], 0.0))
        elif 0 <= b["from"] - end <= BOX_REACH and "box_past_exit_m" not in out:
            out["box_past_exit_m"] = b["from"] - end
    return out


def bay_and_outline(ctx, code, row):
    """Front and back of the stopping place and the box at the exit, read again at the position the layout table used.

    -> dict for the stop's row. The kerb reading must repeat the table's, otherwise the inputs differ and the run stops.
    """
    pt = ctx.osm[code] if row.position_from == "OSM" else ctx.lta[code]
    m = sl.match_road(ctx.roads, pt, ctx.road_name.get(code, ""), ctx.ways.get(code, [])); site = sl.Site(ctx, pt, m, (ctx.lta[code], ctx.osm.get(code))).measure(ctx); sb = site.sb
    if sb["kerb_type"] != row.kerb_type or sb["kerb_type"] == "bay" and abs(sb["straight_m"] - row.straight_m) > 0.06:
        raise ValueError(f"stop {code}: the kerb reads {sb['kerb_type']}, the layout table says {row.kerb_type}: other input files?")
    if row.stop_form == "bay":
        kerb, edge = site.kerbs["left"], sl.left_edge(site)
        if sb["kerb_type"] == "bay":
            straight_to, end = sb["flat"][1], taper_end(kerb - edge, sb["bay_to_m"], sb["mouth"][1]); start = taper_end(kerb - edge, sb["bay_from_m"], sb["mouth"][0], -1)
            out = {"front_m": end, "front_from": "end of the exit taper", "back_m": start, "exit_taper_m": end - straight_to}
        else:                                                    # a bay by LTA's line A across its mouth: no straight part known
            line = sl.mouth_line(ctx, site); seen = sl.STN[~np.isnan(line)] if line is not None else []
            if not len(seen):
                return {"exit_box": "unknown"}
            end = float(seen[-1]); straight_to = end - LTA_EXIT; out = {"front_m": end, "front_from": "end of the line across the bay", "back_m": float(seen[0])}
        return {**out, **exit_box(yellow_boxes(ctx.mark.code, site.lines, edge), straight_to, end, kerb)}
    other = sl.nearest_box([z for z in site.boxes if z["code"] != "S"])         # the outline that the table lists with code G or L
    return {"front_m": other[0]["to"], "front_from": "front of the yellow outline", "back_m": other[0]["from"]} if other else {}


# ============================================================ driving from stop to stop
class Router:
    """Shortest drive between two stops over directed road segments (A*).

    A bus leaves in the direction of travel at its stop and arrives in that of the next one. It never turns back on the spot,
    and it keeps OpenStreetMap's banned turns. A metre counts ``reluctance`` metres.
    """

    def __init__(self, roads, bans, weight):
        self.r, self.weight = roads, np.asarray(weight, float); self.ban, self.over = set(), set(); rows = {}
        for i, way in enumerate(roads.way_id):
            rows.setdefault(way, []).append(i)
        for a, node, via, b, only in bans.itertuples(index=False):
            wa, wb = rows.get(a), rows.get(b)
            if not wa or not wb:
                continue
            if via:
                if not only and via in rows:
                    self.over.add((wa[0], rows[via][0], wb[0]))
                continue
            n = int(np.searchsorted(roads.node, node))
            if n < len(roads.node) and roads.node[n] == node:
                out = roads.out(n); to = np.isin(roads.w[out], wb); hit = out[~to] if only else out[to]
                if only and not to.any():
                    continue
                self.ban.update((int(e), int(f)) for e in roads.inn(n)[np.isin(roads.w[roads.inn(n)], wa)] for f in hit)

    def at(self, e, foot):
        """Metres from the start of segment e to ``foot``."""
        return float(np.clip((np.asarray(foot, float) - self.r.a[e]) @ self.r.h[e], 0, self.r.len[e]))

    def drive(self, e0, foot0, e1, foot1, longest):
        """Segments from ``foot0`` on e0 to ``foot1`` on e1, or None when nothing costs less than ``longest``. A drive that breaks a
        ban over a connecting way is searched again without the last turn of that ban."""
        closed = set()
        for _ in range(6):
            way = self._search(e0, foot0, e1, foot1, longest, closed)
            bad = None if way is None else self._over(way)
            if bad is None:
                return way
            closed.add(bad)
        return None

    def _over(self, way):
        """The last turn of a banned way - connecting way - way sequence in the drive, or None."""
        w = [int(self.r.w[e]) for e in way]; runs = [i for i in range(len(w)) if i == 0 or w[i] != w[i - 1]]
        for i, j, k in zip(runs, runs[1:], runs[2:]):
            if (w[i], w[j], w[k]) in self.over:
                return way[k - 1], way[k]
        return None

    def _search(self, e0, foot0, e1, foot1, longest, closed):
        r = self.r; goal = np.asarray(foot1, float); t0, t1 = self.at(e0, foot0), self.at(e1, foot1)
        if e0 == e1 and t1 >= t0:
            return [e0]
        g0 = (r.len[e0] - t0) * self.weight[r.w[e0]]; best, back, done = {e0: g0}, {}, set()
        heap = [(g0 + float(np.hypot(*(r.b[e0] - goal))), g0, e0)]
        while heap:
            _, g, e = heapq.heappop(heap)
            if e == -1:
                way = [e1]; e = back[-1]
                while e is not None:
                    way.append(e); e = back.get(e)
                return way[::-1]
            if e in done or g > longest:
                continue
            done.add(e)
            for f in r.out(r.v[e]):
                f = int(f)
                if r.v[f] == r.u[e] or (e, f) in self.ban or (e, f) in closed:
                    continue
                c = self.weight[r.w[f]]
                if f == e1 and g + t1 * c < best.get(-1, np.inf):
                    best[-1] = g + t1 * c; back[-1] = e; heapq.heappush(heap, (best[-1], best[-1], -1))
                h = g + r.len[f] * c
                if f not in done and h < best.get(f, np.inf):
                    best[f] = h; back[f] = e; heapq.heappush(heap, (h + float(np.hypot(*(r.b[f] - goal))), h, f))
        return None


class Way:
    """A drive drawn out: corner points with 60 m of road added at both ends, the nodes met, metres from the stop."""

    def __init__(self, roads, edges, foot0, foot1=None):
        self.edges = edges; r = roads; behind = r.walk(edges[0], foot0, 60, ahead=False)[0][1:][::-1]
        last = np.asarray(foot1 if foot1 is not None else r.b[edges[-1]], float); ahead = r.walk(edges[-1], last, 60)[0][1:]
        inner = [np.asarray(foot0, float)] + [r.b[e] for e in edges[:-1]] + [last]; s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(inner, axis=0).T))]
        self.length = float(s[-1]); self.met = [(float(s[i + 1]), int(r.v[edges[i]]), int(edges[i]), int(edges[i + 1])) for i in range(len(edges) - 1)]
        P = np.array(list(behind) + inner + list(ahead), float); q = np.r_[0.0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
        self.pts, self.s = P, q - q[len(behind)]

    def point(self, s):
        return np.array([np.interp(s, self.s, self.pts[:, 0]), np.interp(s, self.s, self.pts[:, 1])])

    def direction(self, s):
        """Direction of travel around ``s``, degrees clockwise from north, read over READ_OVER metres."""
        v = self.point(s + READ_OVER / 2) - self.point(s - READ_OVER / 2)
        return float(np.degrees(np.arctan2(v[0], v[1])))

    def edge_at(self, s):
        """Segment of the drive at ``s`` metres."""
        return self.edges[int(np.searchsorted([m[0] for m in self.met], s, "right"))]


def turned(before, after):
    """Change of direction in degrees, clockwise (to the right) positive, from -180 to 180."""
    return float((after - before + 180) % 360 - 180)


def movement(change):
    """straight, left or right from the change of direction. Turning right round to go back counts as right: it is made from the right
    lane too."""
    return "straight" if abs(change) < STRAIGHT else "left" if -180 < change < 0 else "right"


# ============================================================ signals on the way
def painted_across(ctx, pts, origin, two_way):
    """Stop lines (J, M) and crossing lines (A4, A8) painted across the bus's half of the road along the points: [(metres, code)].
    ``two_way(s)``: is the road there drawn as one line for both directions? The same test as stop_layout.across."""
    F = sl.Frame(pts, origin); src, s, d, _ = ctx.cross.near(F, 14); out = []      # corners stay sharp: the lines before a turn count
    if not len(src):
        return out
    order = np.argsort(src, kind="stable"); src, s, d = src[order], s[order], d[order]; cut = np.flatnonzero(np.r_[True, src[1:] != src[:-1]])
    for i, s0, s1, d0, d1 in zip(src[cut], np.minimum.reduceat(s, cut), np.maximum.reduceat(s, cut), np.minimum.reduceat(d, cut), np.maximum.reduceat(d, cut)):
        code, mid, at = ctx.cross.code[i], (d0 + d1) / 2, float((s0 + s1) / 2)
        both_halves = two_way(at) and d0 < -1.5 and d1 > 1.5                    # a stop line covers only one half of a two-way road
        if d1 - d0 >= 2.4 and s1 - s0 <= 0.6 * (d1 - d0) and (code in ("A4", "A8") or both_halves or (0.5 if two_way(at) else -7) <= mid <= 9):
            out.append((at, "A4" if both_halves and code == "J" else code))
    return with_solid_crossings(sorted(out))


def with_solid_crossings(lines):
    """Older parts of LTA's layer follow the code list of the DataMall guide (V1.4, July 2023): there M is the stop line, and J is also "painted
    at pedestrian crossings". So a line J that has another J 2 to 6 m away, or a stop line M 1 to 8 m away, marks a crossing: it is given the
    code of dotted crossing lines, A4. In the newer list J is the stop line; it then stands alone."""
    solid = lambda s, c: c == "J" and any(k == "J" and 2 <= abs(t - s) <= 6 or k == "M" and 1 <= abs(t - s) <= 8 for t, k in lines)
    return [(s, "A4" if solid(s, c) else c) for s, c in lines]


def signals(painted, osm):
    """Traffic signals along the way, nearest first: [(metres to the stop line, metres to the first mark of it, source)]. Marks up to 30 m
    beyond a stop line belong to it. The first one is that of stop_layout.along: a stop line counts when dotted crossing lines
    follow within 15 m or OpenStreetMap has a signal within 30 m; dotted lines and OpenStreetMap signals also count alone."""
    dots = np.array(sorted(s for s, c in painted if c in ("A4", "A8"))); osm = np.array(sorted(osm)); out = []; here = 1.0
    lines = np.array(sorted(s for s, c in painted if c in ("J", "M")))
    own = [v for v in lines if ((dots - v > -2) & (dots - v < 15)).any() or (np.abs(osm - v) < 30).any()]; lta = np.sort(np.r_[own, dots])
    while True:
        a, b = lta[lta > here], osm[osm > here - 1.0]
        if not len(a) and not len(b):
            return out
        x, y = a[0] if len(a) else np.nan, b[0] if len(b) else np.nan; early = float(np.fmin(x, y))
        both = len(a) and len(b) and np.abs(a[:, None] - b[None])[:, b <= early + 30].min(initial=99) <= 30
        near = float(x) if both or np.isnan(y) else early; out.append((near, early, "LTA+OSM" if both else "LTA" if near == x else "OSM")); here = near + 30


class Junctions:
    """Finds the first junction with signals on a drive or on the road ahead."""

    def __init__(self, ctx, lanes=None):
        self.ctx, self.r, self._side, self._past, self.lanes = ctx, ctx.roads, {}, {}, lanes or {}

    def two_way(self, way):
        return lambda s: self.r.tags[self.r.w[way.edge_at(s)]]["two_way"]

    def streets(self, n):
        """Names of the public roads at node n."""
        e = np.r_[self.r.out(n), self.r.inn(n)]; w = self.r.w[e]
        return set(self.r.name[w][~self.r.service[w]]) - {""}

    def divides(self, p):
        """Is node p only the place where the bus's own street splits into two carriageways or becomes one again? Then every public road there
        has its name and lies within STRAIGHT degrees of its line."""
        r = self.r; _, n, before, _ = p; e = np.r_[r.out(n), r.inn(n)]; e = e[~r.service[r.w[e]]]
        return bool(np.all(r.name[r.w[e]] == r.name[r.w[before]]) and not r.link[r.w[e]].any() and np.all(np.abs(r.h[e] @ r.h[before]) > np.cos(np.radians(STRAIGHT))))

    def whole(self, points, i):
        """Index of the last crossing point that belongs to the same junction as point i: the next one follows within SAME_JUNCTION
        metres, or within SAME_NAME metres on a street of the same name (its other carriageway)."""
        names = self.streets(points[i][1]); j = i
        while j + 1 < len(points):
            gap = points[j + 1][0] - points[j][0]; e, f = (self.r.name[self.r.w[k]] for k in points[j + 1][2:])
            other = self.streets(points[j + 1][1]) - ({e} if e == f else set())       # without the bus's own street, unless it turns here
            if gap > SAME_JUNCTION and not (gap <= SAME_NAME and other & names):
                break
            names |= other; j += 1
        return j

    def side_signals(self, e):
        """Does the road that enters by segment e have signals in its last SIDE_ROAD metres, mapped or painted?"""
        if e not in self._side:
            r = self.r; pts, met = r.walk(e, r.b[e], SIDE_ROAD, ahead=False); found = any(n in r.signal for _, n, _ in met)
            if not found and len(pts) > 1:
                two = r.tags[r.w[e]]["two_way"]; P = np.array(pts[::-1])
                found = any(c in ("A4", "A8") for _, c in painted_across(self.ctx, P, P[-1], lambda s: two))
            self._side[e] = found
        return self._side[e]

    def controlled(self, points, used):
        """Do the signals belong to the junction and not only to a pedestrian crossing beside a side road? Yes when one of these nodes is
        mapped as a signal, or a road other than the bus's own (``used``) enters with signals. A service road counts where the bus itself
        turns into or out of one."""
        r = self.r
        for _, n, before, after in points:
            if n in r.signal and r.crossing.get(n) != "signals":
                return True
            depot = r.service[r.w[before]] != r.service[r.w[after]]
            for e in r.inn(n):
                e = int(e)
                if e not in used and (depot or not r.service[r.w[e]]) and self.side_signals(e):
                    return True
        return False

    def first(self, way, limit=3000.0, slips=True):
        """The first junction with signals whose stop line lies on the way, at most ``limit`` metres ahead. -> dict(line: metres to the
        stop line, start, end: first and last crossing point, source, slip: passed on a link road) or None"""
        r = self.r; until = min(way.length, limit + STOP_LINE_TO_JUNCTION + 30); pts = way.pts[way.s <= until + 60]
        painted = [(s, c) for s, c in painted_across(self.ctx, pts, way.point(0.0), self.two_way(way)) if s < until] if len(pts) > 1 else []
        # crossing points: public roads meet, or the bus itself turns into or out of a service road (a bus interchange)
        points = [p for p in way.met if p[0] < until and (r.arms(p[1]) >= 3 and not self.divides(p) or r.service[r.w[p[2]]] != r.service[r.w[p[3]]])]; found = None
        own = set(way.edges) | {int(k) for e in way.edges for k in r.out(r.v[e]) if r.v[k] == r.u[e]}
        for line, early, source in signals(painted, [s for s, n, _, _ in way.met if n in r.signal and s < until]):
            i = next((i for i, p in enumerate(points) if early - 5 <= p[0] <= line + STOP_LINE_TO_JUNCTION), None)
            if early > limit:
                break
            if i is not None:
                j = self.whole(points, i)
                if self.controlled([p for p in way.met if points[i][0] - 1 <= p[0] <= points[j][0] + SAME_JUNCTION], own):
                    line = line if line <= points[i][0] + 5 else early       # only the far side of the junction is painted
                    found = {"line": line, "start": points[i][0], "end": points[j][0], "source": source, "slip": False}; break
        for k, p in enumerate(points if slips else []):
            if found is not None and p[0] >= found["line"]:
                break
            past = self.past(p) if r.link[r.w[p[3]]] and not r.link[r.w[p[2]]] else None
            nxt = next((q for q in points[k + 1:] if q[0] - p[0] <= SLIP_LONG), None)
            if past is not None and nxt is not None and np.hypot(*(way.point(nxt[0]) - past["at"])) <= SLIP_AHEAD:
                return {"line": p[0] + past["line"], "start": p[0], "end": nxt[0], "source": past["source"], "slip": True}
        return found

    def approach(self, way, junction):
        """OpenStreetMap's turn lanes where the bus drives up to the junction: those of the last way before its first crossing point that has
        any, no further back than APPROACH metres before the stop line. -> dict for the pairs table, empty where none is mapped."""
        ends = [m[0] for m in way.met] + [way.length]
        for e, end in reversed(list(zip(way.edges, ends))):
            if end > junction["start"] + 0.5:
                continue
            if end < min(junction["line"], junction["start"]) - APPROACH:
                break
            if e in self.lanes:
                text = self.lanes[e]; return {"approach_tag": text, "approach_lanes": text.count("|") + 1, "right_lanes": right_lanes(text)}
        return {}

    def past(self, p):
        """The bus leaves the road at crossing point p by a link road: the junction with signals that the road itself leads to within
        SLIP_AHEAD metres, or None. line: metres from p to its stop line; at: its first crossing point."""
        r = self.r; cont = r.follow(p[2])
        if cont is None or cont == p[3]:
            return None
        cont = int(cont)
        if cont not in self._past:
            way = Way(r, [int(k) for _, _, k in r.walk(cont, r.a[cont], SLIP_AHEAD + 90)[1]], r.a[cont]); j = self.first(way, SLIP_AHEAD, slips=False)
            self._past[cont] = None if j is None else {"line": j["line"], "at": way.point(j["start"]), "source": j["source"]}
        return self._past[cont]


# ============================================================ every pair of stops, every stop
def calls_with_next(routes):
    """The route table with the next stop of each call and the metres to it (Distance is given in steps of 100 m)."""
    r = routes.sort_values(["ServiceNo", "Direction", "StopSequence"]).reset_index(drop=True); g = r.groupby(["ServiceNo", "Direction"])
    return r.assign(next_stop=g.BusStopCode.shift(-1), table_m=((g.Distance.shift(-1) - r.Distance) * 1000).round())


def off_the_table(drive, table):
    """Is the drive longer or shorter than the route table says by more than SHARE_OFF of it and by more than METRES_OFF?"""
    gap = np.abs(np.asarray(drive, float) - np.asarray(table, float))
    return (gap > METRES_OFF) & (gap > SHARE_OFF * np.abs(np.asarray(table, float)))


def ways_out(roads, way, junction, reach=45.0):
    """Ways out of the junction as the bus sees them: any of left, straight, right. Public roads, and service roads the bus itself uses,
    that leave a circle around the junction (``reach`` metres beyond its crossing points) and hang together with it inside the circle; the
    way back is left out."""
    r = roads; a, b = way.point(junction["start"]), way.point(junction["end"]); mid = (a + b) / 2; far = reach + np.hypot(*(b - a)) / 2
    before = way.direction(junction["start"] - READ_AT); todo = [m[1] for m in way.met if junction["start"] <= m[0] <= junction["end"]]; seen = set(todo); out = set()
    while todo:
        n = todo.pop()
        for k, end, p in [(k, int(r.v[k]), r.b[k]) for k in r.out(n)] + [(k, int(r.u[k]), r.a[k]) for k in r.inn(n)]:
            v = p - mid
            if end in seen or r.service[r.w[k]] and k not in way.edges:
                continue
            if np.hypot(*v) <= far:
                seen.add(end); todo.append(end)
            elif end == r.v[k]:
                change = turned(before, np.degrees(np.arctan2(v[0], v[1])))
                if abs(change) <= 180 - STRAIGHT:
                    out.add(movement(change))
    return " ".join(m for m in ("left", "straight", "right") if m in out)


def read_turn(roads, junctions, edges, foot0, foot1):
    """The drive drawn out and the turn at its first junction with signals: a dict for the pairs table."""
    way = Way(roads, edges, foot0, foot1); j = junctions.first(way)
    if j is None:
        return {"drive_m": way.length, "turn": "none"}
    change = turned(way.direction(j["start"] - READ_AT), way.direction(j["end"] + READ_AT))
    return {"drive_m": way.length, "turn": movement(change), "change_deg": change, "signals_m": j["line"], "signals_seen": j["source"], "by_link_road": j["slip"],
            "junction_from_m": j["start"], "junction_to_m": j["end"], "ways_out": ways_out(roads, way, j), **junctions.approach(way, j)}


def drives(roads, spots, calls, router, junctions, mapped):
    """The drive and the turn for every pair of stops and every service on it.

    ``spots``: {stop: (segment, foot)}. ``calls``: rows with BusStopCode, next_stop, ServiceNo, table_m. ``mapped``: {service: rows of
    roads.tags on its route in OpenStreetMap}. The shortest drive is taken, unless less than ON_ROUTE of it lies on the service's mapped
    route or its length does not fit: then the drive along the mapped route is taken, if that one lies on it and fits.
    -> one row per pair, service and length by the route table. turn: left, straight, right, none (no junction with signals before
    the next stop) or unknown, and then why. on_route: share of the shortest drive on the mapped route.
    """
    rows, base = [], router.weight; share = lambda edges, ways: float(roads.len[edges][np.isin(roads.w[edges], ways)].sum() / roads.len[edges].sum())
    for (a, b), g in calls.groupby(["BusStopCode", "next_stop"]):
        known, short = {}, None; reach = 3 * max(g.table_m.max(), 0.0) + 2000

        def found(way):
            if tuple(way) not in known:
                known[tuple(way)] = read_turn(roads, junctions, way, spots[a][1], spots[b][1])
            return known[tuple(way)]
        if a in spots and b in spots:
            short = router.drive(*spots[a], *spots[b], reach)
        for s, t in zip(g.ServiceNo, g.table_m):
            row = {"from_stop": a, "to_stop": b, "service": s, "table_m": t, "turn": "unknown", "why": "no drive found"}; rows.append(row); ways = mapped.get(s)
            if a not in spots or b not in spots:
                row["why"] = "stop not on the road graph"; continue
            fits, best, by = False, short, "shortest"
            if short is not None:
                row["on_route"] = share(short, ways) if ways is not None else np.nan; fits = not off_the_table(found(short)["drive_m"], t)
            if ways is not None and not (fits and row["on_route"] >= ON_ROUTE):
                router.weight = base * OFF_ROUTE; router.weight[ways] = base[ways]; other = router.drive(*spots[a], *spots[b], OFF_ROUTE * reach); router.weight = base
                if other is not None and share(other, ways) >= ON_ROUTE and not off_the_table(found(other)["drive_m"], t):
                    fits, best, by = True, other, "mapped route"
            if best is not None:
                row.update(found(best), drive=by, why="" if fits else "length differs from the route table")
                row["turn"] = row["turn"] if fits else "unknown"
    return pd.DataFrame(rows)


# ============================================================ per stop
def joins_before(roads, e, foot):
    """Metres back from the stop to the place where another one-way public road joins the bus's road from behind, at less than
    JOIN_ANGLE degrees, or missing when there is none within JOIN_REACH. Directions are read over the last 20 m before the joint."""
    r = roads; first = r.walk(e, foot, JOIN_REACH, ahead=False)[1]
    for s, n, after in first:
        if s > JOIN_REACH:
            break
        own = r.follow(after, ahead=False)
        for k in r.inn(n):
            if k == own or r.u[k] == r.v[after] or r.service[r.w[k]] or r.tags[r.w[k]]["two_way"]:
                continue
            came = r.b[k] - r.walk(k, r.b[k], 20, ahead=False)[0][-1]; ahead = r.walk(after, r.a[after], 20)[0][-1] - r.a[after]
            if abs(turned(np.degrees(np.arctan2(*came)), np.degrees(np.arctan2(*ahead)))) < JOIN_ANGLE:
                return float(s)
    return np.nan


def by_number(service):
    """Sort key of a service number: 5, 14, 14A, 100."""
    digits = "".join(c for c in str(service) if c.isdigit())
    return int(digits or 0), str(service)


def turns_at_stops(calls, found):
    """Scheduled buses per hour at every stop by their turn at the first junction with signals ahead of the stop.

    ``calls``: calls_at_stops rows with next_stop, table_m and the buses per hour am and pm; ``found``: drives(). The junction is the
    nearest one that any bus of the stop passes before its next stop (``line_m``: metres to its stop line). A bus whose first junction
    with signals is another one, further on, has left this road before: it counts as none, like a bus that meets no signals before its
    next stop or ends its trip here.
    """
    c = calls.merge(found, how="left", left_on=["BusStopCode", "next_stop", "ServiceNo", "table_m"], right_on=["from_stop", "to_stop", "service", "table_m"])
    turning = c.turn.isin(["left", "straight", "right"]); c["turn"] = c.turn.where(c.next_stop.notna(), "none").fillna("unknown")
    near = c[turning].groupby("BusStopCode").signals_m.min(); c["line_m"] = c.BusStopCode.map(near)
    c.loc[turning & (c.signals_m > c.line_m + SAME_JUNCTION), "turn"] = "none"
    out = pd.DataFrame(index=pd.Index(sorted(c.BusStopCode.unique()), name="stop"))
    for t in TURNS:
        for p in ("am", "pm"):
            out[f"turn_{t}_{p}_per_h"] = c[p].where(c.turn == t, 0.0).groupby(c.BusStopCode).sum()
    right = c[c.turn == "right"].groupby("BusStopCode").ServiceNo.agg(lambda v: " ".join(sorted(set(v), key=by_number)))
    here = c[c.turn.isin(["left", "straight", "right"])].sort_values(["BusStopCode", "signals_m"]).drop_duplicates("BusStopCode").set_index("BusStopCode")
    out["right_services"] = right.reindex(out.index).fillna(""); out["line_m"] = near.reindex(out.index)
    c = c.reindex(columns=[*c.columns, *(k for k in LANES if k not in c)]); busy = c.am.fillna(0) + c.pm.fillna(0)      # turn lanes: from the drive of most buses that turn right there
    out = out.join(c[(c.turn == "right") & c.approach_tag.notna()].assign(busy=busy).sort_values(["BusStopCode", "busy", "ServiceNo"], ascending=[True, False, True]).drop_duplicates("BusStopCode").set_index("BusStopCode")[list(LANES)])
    return out.join(here[["signals_seen", "ways_out"]].rename(columns={"signals_seen": "junction_seen", "ways_out": "junction_ways"}))


# ============================================================ tables
# Column: (meaning, unit). Distances along the road are measured from the position the layout table used, positive ahead of the bus.
COLUMNS = {
    "stop": ("LTA bus stop code, 5 characters", "text"),
    "front_m": ("From the stop to the front of the stopping place: the end of the exit taper of a bay, or the front end of the yellow outline of an in-lane stop; 0 where neither is known", "m"),
    "front_from": ("What front_m is: end of the exit taper, end of the line across the bay (bays that only the paint shows), front of the yellow outline, or stop position (neither known)", "text"),
    "back_m": ("From the stop back to the start of the entry taper or the back end of the outline (negative); empty where neither is known", "m"),
    "exit_taper_m": ("Length of the exit taper, from the end of the straight part to front_m (LTA's drawing: 20 m; bays read from the kerb only)", "m"),
    "signal_gap_m": ("From the front of the stopping place to the stop line of the next traffic signal along the road, at a junction or a crossing; negative: the line lies beside the taper; empty: none within 600 m", "m"),
    "signal_from": ("Where that signal comes from: layout table, or lines read again (LTA's lines show one more than 10 m nearer, mostly by solid crossing lines, an older code that the layout table does not read)", "text"),
    "junction_gap_m": ("The same to the stop line of the next junction with signals; signals of a pedestrian crossing alone do not count", "m"),
    "junction_from": ("How that junction was found: bus route (the first one a bus of this stop passes before its next stop) or road ahead (within 600 m along the road; no bus passes it before its next stop)", "text"),
    "junction_seen": ("Source of its signals: LTA lines, OSM or both", "text"),
    "junction_ways": ("Ways out of that junction as the bus sees them: any of left, straight, right", "text"),
    "exit_box": ("Ordinary yellow box (code N) in the lane next to the kerb beside the exit taper: yes, no, unknown (no kerb beside the box, so it may belong to a side road, or the taper is not known); empty for stops that are not bays", "text"),
    "exit_box_from_m": ("Where that box starts, from the stop", "m"), "exit_box_to_m": ("Where it ends, from the stop", "m"),
    "exit_box_width_m": ("Its width across the lanes; a lane is about 3 to 3.5 m", "m"),
    "box_past_exit_m": ("From the end of the exit taper to the first yellow box that starts past it, up to 25 m; such boxes mostly keep a side road, a junction or a gap in the median clear", "m"),
    "room_m": ("Length that decides how many buses fit", "m"),
    "room_from": ("Where room_m comes from: bay (its straight part), outline S, outline G or L (yellow outline of an in-lane stop), or unknown", "text"),
    "spaces": ("Buses that fit: 1; 2 from 30 m, 3 from 44 m, 4 from 58 m, 5 from 72 m (LTA's lengths less 2 m of reading error)", "buses"),
    **{f"turn_{t}_{p}_per_h": (f"Scheduled buses, weekday {w} peak, that {d}", "buses per hour")
       for t, d in (("left", "turn left at the junction with signals that junction_gap_m leads to"), ("straight", "go straight on there"), ("right", "turn right there"),
                    ("none", "do not pass it: no junction with signals before the next stop, the bus leaves this road first, or the trip ends here"), ("unknown", "take a way that could not be derived"))
       for p, w in (("am", "morning (06:30-08:30)"), ("pm", "evening (17:00-19:00)"))},
    "right_services": ("Services that turn right there, on any day", "text"),
    "approach_tag": ("Turn lanes that OpenStreetMap maps where these services drive up to that junction, from left to right; empty where no bus turns right or none are mapped", "text"),
    "approach_lanes": ("Number of these lanes", "lanes"), "right_lanes": ("How many of them turn right", "lanes"),
    "speed_limit_kmh": ("Speed limit tagged in OpenStreetMap on the stop's road; empty where it is not tagged", "km/h"),
    "joins_before": ("Does another one-way road join from behind within 50 m before the stop: yes, no, unknown", "text"),
    "join_before_m": ("How far back it joins", "m"),
}
LINK_COLUMNS = {
    "from_stop": ("LTA code of the stop", "text"), "to_stop": ("LTA code of the next stop", "text"), "services": ("Services on this drive between the two stops", "text"),
    "buses_am_per_h": ("Their scheduled buses, weekday morning peak", "buses per hour"), "buses_pm_per_h": ("The same, evening peak", "buses per hour"),
    "table_m": ("Distance by LTA's route table, in steps of 100 m", "m"), "drive_m": ("Length of the drive found on the road graph", "m"),
    "drive": ("shortest drive, or drive along the service's own route in OpenStreetMap (mapped route) where the shortest one leaves it", "text"),
    "on_route": ("Share of the shortest drive that lies on the services' own routes in OpenStreetMap (the lowest over the services)", "0 to 1"),
    "turn": ("Turn at the first junction with signals: left, straight, right, none (no such junction before the next stop), unknown", "text"),
    "why": ("Why the turn is unknown", "text"), "change_deg": ("Change of direction from 30 m before to 30 m after the junction, to the right positive", "degrees"),
    "signals_m": ("From the stop to the stop line of that junction, along the drive", "m"), "signals_seen": ("Source of its signals: LTA lines, OSM or both", "text"),
    "by_link_road": ("The bus passes the junction on a link road", "text"), "junction_from_m": ("First crossing point of the junction, from the stop", "m"),
    "junction_to_m": ("Last crossing point", "m"), "ways_out": ("Ways out of the junction as the bus sees them", "text"),
    "approach_tag": ("Turn lanes that OpenStreetMap maps on the way up to the junction, from left to right", "text"),
    "approach_lanes": ("Number of these lanes", "lanes"), "right_lanes": ("How many of them turn right", "lanes"),
}
DECIMALS = {"m": 1, "buses per hour": 2, "0 to 1": 3, "degrees": 1}


def tidy(t, columns):
    """Fixed columns in fixed order, rounded by unit."""
    t = t.reindex(columns=list(columns)).copy()
    for c, (_, unit) in columns.items():
        if unit in DECIMALS:
            t[c] = t[c].astype(float).round(DECIMALS[unit]) + 0.0            # no -0.0
        elif unit in ("buses", "km/h", "lanes"):
            t[c] = t[c].astype(float).astype("Int64")
        else:
            t[c] = [("yes" if v else "no") if isinstance(v, (bool, np.bool_)) else "" if v is None or v != v else v for v in t[c]]
    return t


def links_table(found, calls):
    """drives() with the services that share a drive in one row."""
    n = calls.groupby(["BusStopCode", "next_stop", "ServiceNo", "table_m"])[["am", "pm"]].sum().reset_index()
    f = found.merge(n, how="left", left_on=["from_stop", "to_stop", "service", "table_m"], right_on=["BusStopCode", "next_stop", "ServiceNo", "table_m"])
    f["length"] = f.drive_m.round(1).fillna(-1.0); keys = ["from_stop", "to_stop", "table_m", "length", "turn", "why"]; g = f.groupby(keys, sort=True)
    out = g.first(); out["services"] = g.service.agg(lambda v: " ".join(sorted(set(v), key=by_number))); out["on_route"] = g.on_route.min()
    out["buses_am_per_h"], out["buses_pm_per_h"] = g.am.sum(), g.pm.sum()
    return tidy(out.reset_index(), LINK_COLUMNS)


def build(layout, geo, db, osm, cache=ROOT / "data" / "processed", say=print):
    """-> (one row per stop, one row per drive, facts about the run)"""
    import duckdb
    t0 = time.time(); clock = lambda text: say(f"{time.time() - t0:5.0f} s  {text}", flush=True)
    t = pd.read_csv(layout, dtype={"stop": str}, keep_default_na=False, na_values=[""]).set_index("stop", drop=False)
    ctx = sl.Context(geo, db, osm, cache); roads = ctx.roads; clock("layers read")
    tags = {int(w): json.loads(v) for w, v in sl.read_osm(osm, cache)[0][["way", "tags"]].itertuples(index=False)}
    bans, lines = read_relations(osm, cache); router = Router(roads, bans, [reluctance(tags[w]) for w in roads.way_id]); junctions = Junctions(ctx, turn_lanes(roads, tags))
    row_of = pd.Series(np.arange(len(roads.way_id)), index=roads.way_id); mapped = {s: row_of[row_of.index.isin(g.way)].to_numpy() for s, g in lines.groupby("service")}; clock("roads, banned turns and bus routes ready")

    spots, rows = {}, []
    for r in t.itertuples(index=False):
        row = {"stop": r.stop, "front_m": 0.0, "front_from": "stop position", "exit_box": "unknown" if r.stop_form == "bay" else "", "joins_before": "unknown"}; rows.append(row)
        if r.x == r.x:
            m = sl.match_road(roads, ctx.osm[r.stop] if r.position_from == "OSM" else ctx.lta[r.stop], ctx.road_name.get(r.stop, ""), ctx.ways.get(r.stop, []))
            spots[r.stop] = m["edge"], m["foot"]; join = joins_before(roads, m["edge"], m["foot"])
            row.update(speed_limit_kmh=speed_limit(tags[roads.way_id[roads.w[m["edge"]]]]), joins_before=join == join, join_before_m=join)
        if r.stop_form == "in-lane" and r.bus_zone == "yes":
            row.update(front_m=r.bus_zone_to_m, front_from="front of the yellow outline", back_m=r.bus_zone_from_m)
        elif r.stop_form == "bay" or r.stop_form == "in-lane" and r.bus_zone_other_code == r.bus_zone_other_code:
            row.update(bay_and_outline(ctx, r.stop, r))
        row["room_m"], row["room_from"] = room(r.stop_form, r.straight_m, r.bus_zone_m, r.bus_zone_other_m); row["spaces"] = spaces(row["room_m"])
    out = pd.DataFrame(rows).set_index("stop", drop=False); clock(f"{len(out):,} stops read again")

    with duckdb.connect(str(db), read_only=True) as con:
        routes, services = con.execute("select * from bus_routes").df(), con.execute("select * from bus_services").df()
    far = {}                                                                       # stops without a road near them, mostly interchanges: for the drive only
    for code in sorted(set(routes.BusStopCode) - set(spots)):
        pt = ctx.lta.get(code, ctx.osm.get(code)); m = None if pt is None else sl.match_road(roads, pt, ctx.road_name.get(code, ""), ctx.ways.get(code, []), reach=FAR_ROAD)
        if m is not None:
            far[code] = m["edge"], m["foot"]
    calls = calls_at_stops(calls_with_next(routes), services); calls["am"], calls["pm"] = buses_between(calls, 390, 510) / 2, buses_between(calls, 1020, 1140) / 2
    pairs = calls[calls.next_stop.notna()][["BusStopCode", "next_stop", "ServiceNo", "table_m"]].drop_duplicates()
    found = drives(roads, {**spots, **far}, pairs, router, junctions, mapped); clock(f"{len(found):,} drives"); turns = turns_at_stops(calls, found)

    out = out.join(turns); quiet = [c for c in out.columns if c.startswith("turn_")]; out[quiet] = out[quiet].fillna(0.0); out["junction_from"] = np.where(out.line_m.notna(), "bus route", "")
    ahead, near = {c: Way(roads, [int(k) for _, _, k in roads.walk(e, foot, AHEAD + 90)[1]], foot) for c, (e, foot) in spots.items()}, {}
    for code, way in ahead.items():
        marks = signals(painted_across(ctx, way.pts, way.point(0.0), junctions.two_way(way)), [s for s, n, _, _ in way.met if n in roads.signal]); near[code] = marks[0][0] if marks else np.nan
        j = junctions.first(way, AHEAD, slips=False) if out.line_m.isna()[code] else None
        if j is not None:
            out.loc[code, ["line_m", "junction_seen", "junction_ways", "junction_from"]] = [j["line"], j["source"], ways_out(roads, way, j), "road ahead"]
    # The layout table's figure stands, unless the lines read again (with the solid crossing lines, which it does not know) show a signal more than 10 m nearer.
    line, near = t.signal_ahead_m, pd.Series(near).reindex(out.index); near = near.where(near <= AHEAD); nearer = near < line.fillna(np.inf) - 10
    out["signal_from"] = np.where(nearer, "lines read again", np.where(line.notna(), "layout table", "")); line = near.where(nearer, line)
    same = (out.line_m - line).abs() <= 10; out["line_m"] = out.line_m.where(~same, line)       # the same stop line: one figure for both
    out["signal_gap_m"], out["junction_gap_m"] = line - out.front_m, out.line_m - out.front_m; clock("done")
    on = found.on_route.dropna(); facts = {"layout table sha256": hashlib.sha256(Path(layout).read_bytes()).hexdigest(), "stops": len(out), "stop pairs": len(pairs[["BusStopCode", "next_stop"]].drop_duplicates()), "pairs and services": len(found),
        "with a mapped route": len(on), "shortest drive on the mapped route": int((on >= ON_ROUTE).sum()), "drive": found.drive.value_counts().to_dict(),
        "turn": found.turn.value_counts().to_dict(), "why unknown": found[found.turn == "unknown"].why.value_counts().to_dict()}
    return tidy(out, COLUMNS), links_table(found, calls), facts


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--layout", default=ROOT / "outputs/stops_geo.csv")
    p.add_argument("--geo", default=ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=ROOT / "data/processed/sgbus.duckdb")
    p.add_argument("--osm", default=ROOT / "data/raw/Singapore.osm.gz"); p.add_argument("--out", default=ROOT / "outputs/stops_extra.csv")
    p.add_argument("--cache", default=ROOT / "data/processed", help="folder for the parts read from the OpenStreetMap extract"); a = p.parse_args(argv)
    table, links, facts = build(a.layout, a.geo, a.db, a.osm, a.cache); out = Path(a.out); beside = out.with_name(out.stem + "_links.csv")
    table.to_csv(out, index=False); links.to_csv(beside, index=False)
    facts["columns"] = {k: {"meaning": m, "unit": u} for k, (m, u) in COLUMNS.items()}; facts["columns of the links file"] = {k: {"meaning": m, "unit": u} for k, (m, u) in LINK_COLUMNS.items()}
    out.with_name(out.stem + "_meta.json").write_text(json.dumps(facts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(table):,} stops -> {out}\n{len(links):,} drives -> {beside}"); print(json.dumps({k: v for k, v in facts.items() if "columns" not in k}, indent=1))


if __name__ == "__main__":
    main()
