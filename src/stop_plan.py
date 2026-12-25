"""Small scale drawings of every bus stop, and the base map, for the page of the stop screen.

    python src/stop_plan.py ways  --layout outputs/stops_geo.csv --db data/processed/sgbus.duckdb --osm data/raw/Singapore.osm.gz
    python src/stop_plan.py lines --geo data/raw/lta_geo
    python src/stop_plan.py plans --layout outputs/stops_geo.csv --facts outputs/stops_extra.csv --out docs/plans
    python src/stop_plan.py map   --areas data/raw/mp2019_planning_area.geojson --osm data/raw/Singapore.osm.gz --out docs/basemap.json

One record per street stop whose kerb could be read (every stop that stop_screen.py judges is among them): LTA's kerb lines
and road paint from 60 m before to 180 m after the stop, turned so that the bus travels to the right. One file per hundred
stop codes: docs/plans/523.json holds the stops 52300 to 52399, so a page finds the file from the stop code alone. The
format is described in docs/DATA_DICTIONARY.md; docs/stop_plan.js draws a record.

How it works
  1. ways: the road that the layout table used is found again on the OpenStreetMap roads and followed 300 m each way.
     Distances in the stop tables are metres along this road, so a drawing needs it to place them.
  2. lines: LTA's two layers are read once, in parts, and the lines near these roads are kept (memory: a part at a time).
  3. plans: per stop the kerb beside the stop is read again with the rules of stop_layout.py. It must repeat the table, or
     the run stops. Then the lines are cut to a strip along the road, turned, simplified by at most 0.1 m and rounded to 0.1 m.
  4. map: outline of the island and the main roads, in degrees.

The steps are separate commands because each needs a lot of memory; what they hand on lies in data/processed/.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stop_facts as sf  # noqa: E402
import stop_layout as sl  # noqa: E402

BEFORE, AFTER = 60.0, 180.0      # metres of road drawn before and after the stop (from the task)
LEFT, RIGHT = 10.0, 28.0         # metres drawn to the left (footpath) and to the right (road) of the kerb at the stop
BEYOND = 20.0                    # where the mapped road ends sooner, at a T-junction, the strip goes straight on for this far
FOLLOWED = 300.0                 # metres of road kept each way: the drawing and the 190 m that stop_layout's kerb reading uses
REACH = 75.0                     # lines this near to that road are kept: stop_layout looks 34 m; where the mapped road is off, the strip lies up to 71 m from it
FINE, UNIT = 0.1, 0.1            # simplification and rounding, metres
DOT = 0.5                        # a crossing line whose parts are all shorter than this is stored dot by dot, metres
SHORT = 0.2                      # pieces left by the cut that are shorter than this are dropped, metres
STOP_LINE = 25.0                 # code J is a stop line or the line along an expressway's shoulder: longer than this, the latter
BAND_OFF, BAND = 1.0, 60.0       # a yellow line at most this far from a kerb is a band on the kerb, as in stop_layout; at other kerbs only up to 60 m of it
RED_BESIDE = 1.0                 # the yellow line of a full-day bus lane runs at most this far beside the red one, metres
MIDDLE = 0.25                    # the diagonals of a crossed box meet this near to the middle of both, as a share of their length
OUTLINE_OFF, TOUCH = (1.5, 5.2), 0.8   # the long side of a yellow outline lies this far from the kerb; ends this near belong together (stop_layout.boxes)
PARALLEL, CROSSING_WIDE = 15.0, (2.0, 6.0)      # two solid lines this nearly parallel (degrees) and this far apart (metres) are the edges of a crossing
TO_CROSSING = (1.0, 8.0)         # a solid line this far before a crossing is its stop line; both spacings as in stop_facts.with_solid_crossings
POLE_FITS = (0.0, 6.0)           # metres from the kerb to LTA's pole, behind it positive; outside this the stop is drawn 1 m behind the kerb
LEAN = 0.5                       # the bus stands at most this much askew to the mapped road (metres per metre)
BUS = 18.0                       # length of the bus shape, metres: an articulated bus, and LTA's stopping length for one bus

# Kind in the record: (what it is, LTA codes of the Lane Marking layer). Meanings: LTA GIS Data Hub, Data Collection
# Specification, section 16.22, the list that stop_layout.py uses.
KINDS = {
    "k": ("kerb line", ()),
    "w": ("broken white line between lanes", ("B", "B1", "B2", "C", "A5")),
    "e": ("broken white edge line: across the mouth of a bay, beside a turning lane", ("A", "A2", "C1")),
    "c": ("broken white centre line", ("E",)),
    "m": ("solid white line: centre line, edge line, painted island, turning pocket", ("F", "H", "M", "R", "T")),
    "z": ("white zigzag line before a zebra crossing", ("K",)),
    "t": ("stop line", ("J",)),
    "x": ("edge of a pedestrian or bicycle crossing with signals", ("A4", "A8")),
    "g": ("double white give-way line of a side road", ("D",)),
    "s": ("yellow outline of a stop in the lane", ("S",)),
    "v": ("yellow band along a kerb", ()),
    "b": ("bus lane, yellow line", ("L", "A1", "A3")),
    "f": ("full-day bus lane, red line and the yellow one beside it", ("Q", "Q1", "Q2", "A6", "A7")),
    "p": ("bus priority box: yellow box of the give-way-to-buses scheme", ("Y",)),
    "q": ("give-way line of that scheme", ("D1",)),
    "n": ("yellow box", ("N",)),
    "o": ("line on another level: a bridge above or a road below", ()),
}
KIND_OF = {code: kind for kind, (_, codes) in KINDS.items() for code in codes}
LEFT_OUT = ("G", "I", "O", "P", "U", "V", "W", "X", "Z")     # parking lines, signs on the road, rumble and calming strips
MAIN_ROADS = {"motorway": 1, "trunk": 1, "primary": 2, "secondary": 3}
MAP_UNIT, MAP_FINE = 1e-4, {0: 40.0, 1: 15.0, 2: 15.0, 3: 20.0}      # degrees (11 m); simplification of the outline and the roads, metres
BRIDGE = 400.0                   # metres of road kept beyond the coast, for bridges between islands
SMALL_ISLAND = 150_000.0         # islands under 15 hectares are not drawn, square metres


# ============================================================ files that the steps hand on
def pack(lines):
    """Lists of points -> one array of coordinates and the start of each list."""
    return np.concatenate([np.asarray(p, float).reshape(-1, 2) for p in lines] or [np.empty((0, 2))]), np.r_[0, np.cumsum([len(p) for p in lines])].astype("int64")


def unpack(xy, start):
    return [xy[a:b] for a, b in zip(start[:-1], start[1:])]


def read_table(path):
    return pd.read_csv(path, dtype={"stop": str}, keep_default_na=False, na_values=[""]).set_index("stop", drop=False)


def drawn(layout):
    """Stops that get a drawing: on a street, with a kerb that could be read."""
    return layout[(layout.status == "ok") & (layout.place == "street")]


# ============================================================ 1. the road at each stop
def stop_points(geo):
    """Exact position of LTA's poles and the level of the road they stand on (2 is the ground)."""
    import geopandas as gpd
    t = gpd.read_file(next(iter(sorted(Path(geo).glob("BusStopLocation/**/BusStop.shp")))), columns=["BUS_STOP_N", "LVL_NUM"])
    code = t.BUS_STOP_N.str.strip()
    return {k: np.array([p.x, p.y]) for k, p in zip(code, t.geometry)}, dict(zip(code, t.LVL_NUM.astype(int)))


def network(db, lta):
    """Road names, OpenStreetMap stop nodes and the directions of the bus routes, as stop_layout.Context reads them."""
    import duckdb
    from pyproj import Transformer
    with duckdb.connect(str(db), read_only=True) as con:
        t = con.execute("select BusStopCode, RoadName, Latitude, Longitude, osm_lat, osm_lon from stops").df()
        r = con.execute("select ServiceNo, Direction, StopSequence, BusStopCode from bus_routes order by 1, 2, 3").df()
    tr = Transformer.from_crs(4326, 3414, always_xy=True); xy = np.c_[tr.transform(t.Longitude.values, t.Latitude.values)]
    o = np.c_[tr.transform(t.osm_lon.fillna(0).values, t.osm_lat.fillna(0).values)]
    return {k: sl.norm_road(v) for k, v in zip(t.BusStopCode, t.RoadName) if v}, {k: p for k, p, ok in zip(t.BusStopCode, o, t.osm_lat.notna()) if ok}, \
        sl.route_directions(r, {**dict(zip(t.BusStopCode, xy)), **lta})


def follow_road(roads, pt, name, ways, dist=FOLLOWED):
    """The road at a stop position, followed both ways. -> (points behind, nearest first; points ahead; OpenStreetMap way number)"""
    m = sl.match_road(roads, pt, name, ways)
    behind, ahead = (roads.walk(m["edge"], m["foot"], dist, ahead=a)[0] for a in (False, True))
    return np.array(behind), np.array(ahead), int(roads.way_id[roads.w[m["edge"]]])


def make_ways(layout, geo, db, osm, parsed, cache):
    """Step 1. Writes stop_plan_ways.npz: per stop the position used, both positions known, the road behind and ahead."""
    lta, level = stop_points(geo); name, node, ways = network(db, lta); t = drawn(read_table(layout)); roads = sl.Roads(*sl.read_osm(osm, parsed)); back, fwd, at, other, wrong = [], [], [], [], []
    for r in t.itertuples(index=False):
        pt = node[r.stop] if r.position_from == "OSM" else lta[r.stop]; b, f, way = follow_road(roads, pt, name.get(r.stop, ""), ways.get(r.stop, []))
        back.append(b); fwd.append(f); at.append(pt); other.append(node.get(r.stop, (np.nan, np.nan))); wrong += [r.stop] if way != int(r.osm_way) else []
    if wrong:
        raise ValueError(f"{len(wrong)} stops lie on another road than the layout table says, first {wrong[:5]}: other input files?")
    (bx, bs), (fx, fs) = pack(back), pack(fwd)
    np.savez_compressed(Path(cache) / "stop_plan_ways.npz", stop=t.stop.to_numpy(str), at=np.array(at), lta=np.array([lta[c] for c in t.stop]), node=np.array(other, float),
                        level=np.array([level[c] for c in t.stop]), back=bx, back_start=bs, ahead=fx, ahead_start=fs)
    return len(t)


# ============================================================ 2. the lines near these roads
def undotted(line, code):
    """A crossing line that is stored dot by dot (86 of 9,376 lines of code A4) as one line from the first dot to the last."""
    dots = shapely.get_parts(line)
    if code not in ("A4", "A8") or len(dots) < 3 or shapely.length(dots).max() >= DOT:
        return line
    xy = shapely.get_coordinates(line); far = xy[np.hypot(*(xy - xy[0]).T).argmax()]; other = xy[np.hypot(*(xy - far).T).argmax()]
    return shapely.linestrings(xy[np.argsort((xy - far) @ (other - far), kind="stable")])


def near_lines(path, column, zones, part=25_000):
    """Lines of a layer that come near one of the ``zones``. The file is read once, ``part`` lines at a time.
    -> (points, starts, code per line, level per line, lines in the file)"""
    import pyogrio
    total = pyogrio.read_info(path)["features"]; tree = shapely.STRtree(zones); xy, size, code, level = [], [], [], []
    for skip in range(0, total, part):
        meta, _, wkb, fields = pyogrio.raw.read(path, columns=[column, "LVL_NUM"] if column else [], skip_features=skip, max_features=part)
        field = dict(zip(meta["fields"], fields)); whole = shapely.from_wkb(wkb); there = ~shapely.is_missing(whole)      # the reader gives the columns in the order of the file
        for i in np.flatnonzero(there & (shapely.get_num_geometries(whole) > 2)) if column else []:
            whole[i] = undotted(whole[i], field[column][i])
        lines, src = shapely.get_parts(whole[there], return_index=True)
        hit = np.unique(tree.query(lines, predicate="intersects")[0]); src = np.flatnonzero(there)[src]
        xy.append(shapely.get_coordinates(lines[hit])); size.append(shapely.get_num_coordinates(lines[hit]))
        row = src[hit]
        code.append(field[column][row].astype(str) if column else np.full(len(hit), "")); level.append(field["LVL_NUM"][row].astype(int) if column else np.full(len(hit), 2))
    return np.concatenate(xy), np.r_[0, np.cumsum(np.concatenate(size))], np.concatenate(code), np.concatenate(level), total


def make_lines(geo, cache):
    """Step 2. Writes stop_plan_lines.npz: kerb lines and markings near the drawn stops, whole lines, exact coordinates."""
    w = np.load(Path(cache) / "stop_plan_ways.npz"); zones = np.array([shapely.linestrings(np.r_[b[::-1], a[1:]]) for b, a in zip(unpack(w["back"], w["back_start"]), unpack(w["ahead"], w["ahead_start"]))])
    zones = shapely.simplify(shapely.buffer(zones, REACH, quad_segs=3), 1.0); shapely.prepare(zones); one = lambda p: next(iter(sorted(Path(geo).glob(p)))); out, said = {}, {}
    for key, pattern, column in (("kerb", "KerbLine/**/KerbLine.shp", None), ("mark", "LaneMarking/**/LaneMarking.shp", "TYP_CD")):
        out[key], out[key + "_start"], code, level, total = near_lines(one(pattern), column, zones); said[key] = (len(code), total)
        if column:
            out["code"], out["level"] = code, level
    np.savez_compressed(Path(cache) / "stop_plan_lines.npz", **out)
    return said


# ============================================================ 3. one record
class Lines:
    """The lines kept by step 2: for the kerb reading of stop_layout (``layer``) and whole for the drawing."""

    def __init__(self, geoms, code=None, level=None):
        self.geoms = np.asarray(geoms); self.code = code; self.level = level; self.layer = sl.Layer(self.geoms, code); self.small = sl.small_islands(self.geoms) if code is None else None

    def near(self, frame, reach):
        """As stop_layout.Layer.near; kerb loops that are only small islands are left out there too."""
        src, s, d, piece = self.layer.near(frame, reach)
        if self.small is None or not len(src):
            return src, s, d, piece
        keep = ~self.small[src]
        return src[keep], s[keep], d[keep], piece[keep]

    def within(self, area):
        """Numbers of the lines that touch an area."""
        return np.unique(self.layer.src[self.layer.tree.query(area, predicate="intersects")])


def read_site(kerb, mark, at, stands, behind, before):
    """The stop as stop_layout.py measures it, with the road from step 1 instead of the road graph."""
    walked = SimpleNamespace(walk=lambda edge, foot, dist, ahead=True: (list(before if ahead else behind), []))
    ctx = SimpleNamespace(roads=walked, kerb=kerb, mark=SimpleNamespace(near=mark.near, code=mark.code))
    return sl.Site(ctx, at, {"edge": 0, "foot": before[0]}, stands).measure(ctx), ctx


def long_frame(back, ahead, near):
    """stop_layout's straightened frame, long enough for the drawing: the road smoothed in the same way, metres from the stop. ``near`` is the
    frame that the stop was measured in. Near a dead end the road comes back beside itself; the stop belongs to the pass that ``near`` uses."""
    line = np.r_[back[::-1], ahead[1:]]; s = np.r_[0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]; s -= s[len(back) - 1]
    i = np.flatnonzero((s >= -250) & (s <= AFTER + 80)); i = np.arange(max(i[0] - 1, 0), min(i[-1] + 2, len(s)))
    out = sl.Frame(sl.smooth_line(line[i]), line[0]); here = points_at(near, 0.0); way = points_at(near, 0.5) - here; t = np.clip(((here - out.a) * out.h).sum(1), 0, out.L)
    away = np.hypot(*(out.a + out.h * t[:, None] - here).T) + np.where(out.h @ way > 0, 0.0, 1e3); j = int(np.argmin(away)); out.zero = float(out.s0[j] + t[j])
    if away[j] > 2.0:
        raise ValueError(f"the road of the drawing passes the stop at {away[j]:.0f} m")
    return out


def points_at(frame, s, d=0.0):
    """Map position of ``s`` metres along the road and ``d`` metres to the left of it. Beyond the ends the road goes straight on."""
    s, d = np.broadcast_arrays(np.asarray(s, float), np.asarray(d, float)); t = s + frame.zero
    j = np.clip(np.searchsorted(frame.s0, t, "right") - 1, 0, len(frame.L) - 1); h = frame.h[j]
    return frame.a[j] + h * (t - frame.s0[j])[..., None] + np.stack([-h[..., 1], h[..., 0]], -1) * d[..., None]


def strip(frame, kerb_d, before=BEFORE, after=AFTER):
    """The drawn area: along the road, from ``LEFT`` metres left of the stop's kerb to ``RIGHT`` metres right of it.
    -> (area, first and last metre)"""
    last = float(frame.s0[-1] + frame.L[-1] - frame.zero); first = -float(frame.zero); a, b = max(-before, first - BEYOND), min(after, last + BEYOND)
    s = np.unique(np.r_[a, np.arange(np.ceil(a / 4) * 4, b, 4.0), b]); p, q = points_at(frame, s, kerb_d + LEFT), points_at(frame, s, kerb_d - RIGHT)
    half = np.concatenate([np.stack([p[:-1], q[:-1], p[1:]], 1), np.stack([q[:-1], q[1:], p[1:]], 1)])      # triangles, because the inner side of a sharp bend folds back
    area = shapely.polygons(half); area = shapely.union_all(area[shapely.area(area) > 1e-6])
    return shapely.buffer(area, 0.01, join_style="mitre"), (a, b)


def turn(xy, at, heading):
    """Map metres -> drawing metres: x along the travel of the bus at the stop, y to its left."""
    h = np.radians(heading); along = np.array([np.sin(h), np.cos(h)]); left = np.array([-along[1], along[0]]); r = np.asarray(xy, float) - np.asarray(at, float)
    return np.stack([r @ along, r @ left], -1)


def small(xy):
    """Points in drawing metres -> whole tenths of a metre: the first point, then the step to each next one. None when nothing is left."""
    q = np.round(np.asarray(xy, float) / UNIT).astype(int); q = q[np.r_[True, (np.diff(q, axis=0) != 0).any(1)]]
    return None if len(q) < 2 else [int(v) for v in np.r_[q[:1], np.diff(q, axis=0)].ravel()]


def large(numbers):
    """The reverse of ``small``: metres."""
    return np.cumsum(np.asarray(numbers, float).reshape(-1, 2), axis=0) * UNIT


def pieces(geoms, area):
    """Lines cut to the area, joined where one simply runs on in the next, without crumbs shorter than SHORT. A line that the layer holds more
    than once is drawn once (at stop 28361 one hatched area is stored about thirty times)."""
    cut = shapely.get_parts(shapely.intersection(np.asarray(geoms), area)); cut = shapely.get_parts(cut[shapely.get_dimensions(cut) == 1])
    if not len(cut):
        return []
    cut = cut[np.unique(shapely.to_wkb(shapely.normalize(cut)), return_index=True)[1]]; cut = shapely.get_parts(shapely.line_merge(shapely.multilinestrings(cut)))
    return list(shapely.simplify(cut[shapely.length(cut) >= SHORT], FINE))


def across(frame, geoms, code):
    """Which stop lines and crossing lines run across the bus's road, and which of them are the solid crossing lines of older drawings.
    -> {line number: "t" or "x"}. The tests are those of stop_layout.across and stop_facts.with_solid_crossings."""
    found = []
    for i, (g, c) in enumerate(zip(geoms, code)):
        if c in ("J", "M", "A4", "A8"):
            s, d = frame.sd(shapely.get_coordinates(shapely.segmentize(g, 1.0)))
            if np.ptp(d) >= 2.4 and np.ptp(s) <= 0.6 * np.ptp(d):
                found.append((float(s.min() + s.max()) / 2, c, i))
    found.sort(); new = sf.with_solid_crossings([(s, c) for s, c, _ in found])
    return {i: "x" if c in ("A4", "A8") else "t" for (_, _, i), (_, c) in zip(found, new)}


def on_other_roads(geoms, code, done):
    """The same for short lines J and M that do not cross the bus's road (side roads, the other carriageway), read from the lines alone: two
    parallel lines J a crossing's width apart are its edges, and a line J or M just before a crossing is a stop line. Any other J is a stop line,
    any other M stays an edge line. -> {line number: "t" or "x"}"""
    c = np.asarray(code); short = shapely.length(geoms) <= STOP_LINE; todo = [i for i in np.flatnonzero(short & np.isin(c, ["J", "M"])) if i not in done]
    ends = lambda i: shapely.get_coordinates(geoms[i])[[0, -1]]; way = lambda i: np.degrees(np.arctan2(*(ends(i)[1] - ends(i)[0])))
    beside = lambda i, j, gap: abs((way(i) - way(j) + 90) % 180 - 90) <= PARALLEL and gap[0] <= shapely.distance(shapely.points(ends(i).mean(0)), geoms[j]) <= gap[1]
    solid = [i for i in todo if c[i] == "J"]; edge = {i for i in solid if any(beside(i, j, CROSSING_WIDE) for j in solid)}
    crossing = [i for i in range(len(c)) if i in edge or done.get(i) == "x" or c[i] in ("A4", "A8")]
    return {**{i: "x" if i in edge else "t" for i in solid}, **{i: "t" for i in todo if c[i] == "M" and any(beside(i, j, TO_CROSSING) for j in crossing)}}


def joined(geoms):
    """Groups of lines whose ends touch: a group number per line."""
    group = np.arange(len(geoms)); ends = [shapely.multipoints(shapely.get_coordinates(g)[[0, -1]]) for g in geoms]
    for i in range(len(geoms)):
        for j in range(i):
            if min(shapely.distance(ends[i], geoms[j]), shapely.distance(ends[j], geoms[i])) <= TOUCH:
                group[group == group[i]] = group[j]
    return group


def crossed_boxes(geoms):
    """Which yellow lines make a box with a cross in it: a yellow box drawn with the code of a bus lane (stops 28289 and 28299). Two short lines whose ends touch
    the same lines cross each other near the middle of both; they and all lines between their four ends are the box. Bus lanes and outlines of stops do
    not cross, and where an outline has strokes across its long side, these cross it at their ends."""
    out = np.zeros(len(geoms), bool); group = joined(geoms); short = shapely.length(geoms) <= BAND
    for i in np.flatnonzero(short):
        for j in np.flatnonzero(short[:i] & (group[:i] == group[i])):
            if shapely.crosses(geoms[i], geoms[j]) and all(abs(shapely.line_locate_point(geoms[k], shapely.centroid(shapely.intersection(geoms[i], geoms[j])), normalized=True) - 0.5) <= MIDDLE for k in (i, j)):
                out |= shapely.within(geoms, shapely.buffer(shapely.convex_hull(shapely.multilinestrings([geoms[i], geoms[j]])), TOUCH))
    return out


def outlines(geoms, kerb):
    """Which yellow lines of codes L and G outline a stop, for instance the one across the road: together at most 60 m long, they start at a kerb,
    run 1.5 to 5.2 m from it and have at least one end bar square to the long side. (Those of the stop itself come from stop_layout.boxes.)"""
    out = np.zeros(len(geoms), bool); group = joined(geoms)
    for g in np.unique(group):
        part = geoms[group == g]; xy = [shapely.get_coordinates(shapely.segmentize(p, 0.5)) for p in part]; step = np.concatenate([np.diff(p, axis=0) for p in xy]); long = np.hypot(*step.T)
        if not 8 <= long.sum() <= BAND:
            continue
        turn = np.degrees(np.arctan2(step[:, 1], step[:, 0])) % 180; main = turn[np.argsort(turn)][np.searchsorted(np.cumsum(long[np.argsort(turn)]), long.sum() / 2)]
        square = long[np.abs((turn - main) % 180 - 90) < 30].sum(); off = shapely.distance(shapely.points(np.concatenate(xy)), kerb)
        out[group == g] = square >= 1.2 and off.min() <= BAND_OFF and OUTLINE_OFF[0] <= np.percentile(off, 80) <= OUTLINE_OFF[1]
    return out


def on_kerb(site, line, left):
    """Does a line run along the kerb of the stop itself?"""
    s, d = site.frame.sd(shapely.get_coordinates(shapely.segmentize(line, 1.0))); q = np.round(s).astype(int); on = (q >= sl.LO) & (q <= sl.HI)
    off = np.abs(left[q[on] - sl.LO] - d[on]); off = off[~np.isnan(off)]
    return bool(on.mean() >= 0.5 and len(off) and np.percentile(off, 90) <= BAND_OFF)


def kinds(frame, site, mark, number, level, kerb):
    """Kind of every marking line in the strip, or "" for those that are not drawn. ``kerb``: the kerb lines there, as one shape."""
    g, code = mark.geoms[number], mark.code[number]; out = np.array([KIND_OF.get(c, "") for c in code], object); own = across(frame, g, code); own.update(on_other_roads(g, code, own))
    left = sl.bridge(site.kerbs["left"], 60); outline = {i for b in site.boxes for i in b["src"]}; box = shapely.union_all(g[code == "N"]); red = shapely.union_all(g[np.isin(code, KINDS["f"][1])]); yellow = []
    for i, (c, n) in enumerate(zip(code, number)):
        if i in own:
            out[i] = own[i]
        elif c == "J" and shapely.length(g[i]) > STOP_LINE:
            out[i] = "m"
        elif n in outline:
            out[i] = "s"
        elif c in ("S", "L", "A1", "A3", "G", "N"):
            points = shapely.points(shapely.get_coordinates(shapely.segmentize(g[i], 1.0))); long = shapely.length(g[i]); short = long <= BAND
            if c in ("L", "A1", "A3") and np.median(shapely.distance(points, red)) <= RED_BESIDE:
                out[i] = "f"                                   # a full-day bus lane is a yellow line and a red one side by side
            elif c in ("A1", "A3"):
                pass
            elif long >= 5 and np.percentile(shapely.distance(points, kerb), 90) <= BAND_OFF and (c in ("S", "L") and short or on_kerb(site, g[i], left)):
                out[i] = "v"                                   # painted along a kerb
            elif c == "L" and short and max(shapely.distance(points[[0, -1]], box), default=9) <= TOUCH:
                out[i] = "n"                                   # a side or diagonal of a yellow box with the wrong code
            elif c in ("L", "G"):
                yellow.append(i)
    if yellow:
        yellow = np.array(yellow); cross = crossed_boxes(g[yellow]); out[yellow[cross]] = "n"
        out[yellow[~cross][outlines(g[yellow[~cross]], kerb)]] = "s"
    out[(out != "") & (mark.level[number] != level)] = "o"
    return out


def bay_shape(ctx, site, row, fact):
    """Outline of the bay in the road frame, or None: the kerb from the start of the entry taper to the end of the exit taper, and back along
    the edge of the lanes (the string over its mouth, or LTA's line A where only the paint shows the bay)."""
    if row.stop_form != "bay" or fact.front_m != fact.front_m or fact.back_m != fact.back_m:
        return None
    kerb = sl.bridge(site.kerbs["left"], 60); edge = sl.left_edge(site) if site.sb["kerb_type"] == "bay" else sl.mouth_line(ctx, site)
    if edge is None:
        return None
    q = sl.STN[(sl.STN >= fact.back_m) & (sl.STN <= fact.front_m)].astype(int); k, e = kerb[q - sl.LO], edge[q - sl.LO]; ok = ~np.isnan(k) & ~np.isnan(e)
    return None if ok.sum() < 2 else (np.r_[q[ok], q[ok][::-1]], np.r_[np.maximum(k, e)[ok], e[ok][::-1]])


def bus_place(site, row, fact):
    """Where to draw the bus: metres of its front from the stop, map position of the front end of its kerb side, and its direction (a unit vector).
    It stands at the pole, as far as the straight part of the bay or the yellow outline allows, along the kerb there, and 0.3 m off the kerb where
    that comes nearest over its length."""
    a, b = -np.inf, np.inf; near = sl.nearest_box(site.boxes, 10)
    if row.stop_form == "bay" and fact.exit_taper_m == fact.exit_taper_m and row.straight_m == row.straight_m:
        b = fact.front_m - fact.exit_taper_m; a = b - row.straight_m
    elif row.stop_form == "in-lane" and fact.back_m == fact.back_m:
        a, b = fact.back_m, fact.front_m
    elif row.stop_form == "unclear" and near:
        a, b = near[0]["from"], near[0]["to"]
    front = float(min(b, max(0.0, a + BUS))); q = np.arange(int(np.ceil(front - BUS)) - 6, int(np.floor(front)) + 7); q = q[(q >= sl.LO) & (q <= sl.HI)]
    kerb = sl.bridge(site.kerbs["left"], 60)[q - sl.LO]; ok = ~np.isnan(kerb); q, kerb = q[ok], points_at(site.frame, q[ok], kerb[ok]); beside = (q >= max(a, front - BUS)) & (q <= front)
    if not len(q):
        return None
    way = points_at(site.frame, front) - points_at(site.frame, front - BUS); way /= np.hypot(*way)
    if beside.sum() >= 6:
        lean = np.polyfit(*((kerb[beside] - kerb[beside][0]) @ np.stack([way, [-way[1], way[0]]], 1)).T, 1)[0]; way = way + np.clip(lean, -LEAN, LEAN) * np.array([-way[1], way[0]]); way /= np.hypot(*way)
    left = np.array([-way[1], way[0]]); start = points_at(site.frame, front, 0.0); s, d = (kerb - start) @ way, (kerb - start) @ left; under = (s >= -BUS) & (s <= 0)
    return None if not under.any() else (front, start + left * (d[under].min() - 0.3), way)


def stop_place(site, pole):
    """Where the stop is drawn, in the road frame: (metres along, metres to the left, is it the position given). LTA's pole is sometimes mapped on
    the road or in the bay; then the place along the road is kept and the stop is drawn on the footpath, 1 m behind the kerb."""
    s, d = (float(v[0]) for v in site.frame.sd([pole])); kerb = sl.bridge(site.kerbs["left"], 60)[int(np.clip(round(s), sl.LO, sl.HI)) - sl.LO]
    kerb = kerb_at(site) if np.isnan(kerb) else float(kerb); fits = POLE_FITS[0] <= d - kerb <= POLE_FITS[1]
    return s, d if fits else kerb + 1.0, fits


def kerb_at(site):
    """Offset of the stop's kerb from the road line, metres to the left."""
    near = site.kerbs["left"][-12 - sl.LO:6 - sl.LO]
    return float(np.nanmedian(near)) if not np.isnan(near).all() else float(site.kerbs["start"][1])


def record(kerb, mark, row, fact, at, stands, level, back, ahead):
    """The drawing of one stop. -> (record, metres of paint not drawn per LTA code)"""
    site, ctx = read_site(kerb, mark, at, stands, back, ahead); sb = site.sb; turned = abs((site.frame.heading() - row.heading_deg + 180) % 360 - 180)
    if sb["kerb_type"] != row.kerb_type or sb["kerb_type"] == "bay" and abs(sb["straight_m"] - row.straight_m) > 0.06 or turned > 0.06:
        raise ValueError(f"stop {row.stop}: the kerb reads {sb['kerb_type']}, the layout table says {row.kerb_type}: other input files?")
    here = (row.x, row.y); frame = long_frame(back, ahead, site.frame); d0 = kerb_at(site); area, (a, b) = strip(frame, d0); draw = lambda xy: turn(xy, here, row.heading_deg)
    road = shapely.simplify(shapely.linestrings(draw(points_at(frame, np.unique(np.r_[a, np.arange(np.ceil(a / 4) * 4, b, 4.0), b])))), FINE)
    out = {"at": [row.x, row.y], "deg": row.heading_deg, "from": round(a, 1), "way": small(shapely.get_coordinates(road)), "side": [round(d0 + LEFT, 1), round(d0 - RIGHT, 1)]}
    bay, bus = bay_shape(ctx, site, row, fact), bus_place(site, row, fact)
    if bay is not None:
        shape = shapely.simplify(shapely.linestrings(draw(points_at(site.frame, *bay))), FINE); out["bay"] = small(np.r_[shapely.get_coordinates(shape), shapely.get_coordinates(shape)[:1]])
    if bus is not None:
        corner, way = draw(bus[1]), draw(np.array(here) + bus[2]); out["bus"] = [round(bus[0], 1), *(round(float(v), 1) + 0.0 for v in corner), round(float(np.degrees(np.arctan2(way[1], way[0]))), 1) + 0.0]
    s, d, fits = stop_place(site, at); point = lambda xy: [round(float(v), 1) + 0.0 for v in draw(xy)]; out["stop"] = [0.0, 0.0] if fits else point(points_at(site.frame, s, d))
    if row.position_from == "OSM" or not fits:                 # LTA's own point, where the drawing does not use it
        out["pole"] = point(np.array(stands[0]))
    number, beside = mark.within(area), kerb.geoms[kerb.within(area)]; kind = kinds(frame, site, mark, number, level, shapely.multilinestrings(beside)); groups = {"k": beside, **{k: mark.geoms[number[kind == k]] for k in KINDS if k != "k"}}
    lines = {k: [n for n in (small(draw(shapely.get_coordinates(p))) for p in pieces(g, area)) if n] for k, g in groups.items() if len(g)}; out["lines"] = {k: v for k, v in lines.items() if v}
    rest = number[kind == ""]; missing = {}
    for c, m in zip(mark.code[rest], shapely.length(shapely.intersection(mark.geoms[rest], area)) if len(rest) else []):
        missing[c] = missing.get(c, 0.0) + float(m)
    return out, missing


def make_plans(layout, facts, cache, only=None, say=print):
    """Step 3. -> {stop: record}, metres of paint not drawn per LTA code"""
    w, z = (np.load(Path(cache) / f"stop_plan_{n}.npz") for n in ("ways", "lines")); t, f = read_table(layout), read_table(facts); out, missing = {}, {}
    line = lambda k: shapely.linestrings(z[k], indices=np.repeat(np.arange(len(z[k + "_start"]) - 1), np.diff(z[k + "_start"])))
    kerb, mark = Lines(line("kerb")), Lines(line("mark"), z["code"].astype(object), z["level"]); back, ahead = unpack(w["back"], w["back_start"]), unpack(w["ahead"], w["ahead_start"])
    at, lta, node, level = w["at"], w["lta"], w["node"], w["level"]
    for i, code in enumerate(w["stop"]):
        if only is not None and code not in only:
            continue
        stands = (lta[i], None if np.isnan(node[i]).any() else node[i]); out[str(code)], left = record(kerb, mark, t.loc[code], f.loc[code], at[i], stands, level[i], back[i], ahead[i])
        for c, m in left.items():
            missing[c] = missing.get(c, 0.0) + m
        if say and i % 1000 == 999:
            say(f"{i + 1:,} stops", flush=True)
    return out, missing


def file_of(stop):
    """Name of the file that holds a stop: its first three digits."""
    return f"{stop[:3]}.json"


def write_plans(plans, folder, about):
    """One file per hundred stop codes, compact JSON, and about.json. Files of an earlier run that are not written again are removed."""
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True); groups = {}
    for stop in sorted(plans):
        groups.setdefault(file_of(stop), {})[stop] = plans[stop]
    for old in folder.glob("[0-9][0-9][0-9].json"):
        if old.name not in groups:
            old.unlink()
    for name, g in groups.items():
        body = ",\n".join(f"{json.dumps(s)}:{json.dumps(r, separators=(',', ':'))}" for s, r in g.items())
        (folder / name).write_text('{"unit_m":%s,"stops":{\n%s\n}}\n' % (UNIT, body), encoding="utf-8", newline="\n")
    size = [(folder / n).stat().st_size for n in groups]
    about = {**about, "stops": len(plans), "files": len(groups), "bytes": sum(size), "largest_file_bytes": max(size), "most_stops_in_a_file": max(map(len, groups.values()))}
    (folder / "about.json").write_text(json.dumps(about, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return about


# ============================================================ 4. the base map
def small_map(lines):
    """Lines in degrees -> whole steps of MAP_UNIT, first point then steps, as in ``small``."""
    out = []
    for p in lines:
        q = np.round(np.asarray(p) / MAP_UNIT).astype(int); q = q[np.r_[True, (np.diff(q, axis=0) != 0).any(1)]]
        if len(q) > 1:
            out.append([int(v) for v in np.r_[q[:1], np.diff(q, axis=0)].ravel()])
    return out


def outline(areas):
    """Coast of the main island and of the larger islands: the union of the planning areas (SVY21), small holes closed."""
    land = shapely.buffer(shapely.union_all(shapely.buffer(np.asarray(areas), 5.0)), -5.0); rings = shapely.get_exterior_ring(shapely.get_parts(land))
    return [r for r in rings if shapely.area(shapely.polygons(r)) >= SMALL_ISLAND]


def main_roads(tags, lines):
    """{class: lines} of the main roads without their slip roads, joined end to end."""
    groups = {}
    for t, g in zip(tags, lines):
        c = MAIN_ROADS.get(t.get("highway"))
        if c and g is not None:
            groups.setdefault(c, []).append(g)
    return {c: list(shapely.get_parts(shapely.line_merge(shapely.multilinestrings(g)))) for c, g in sorted(groups.items())}


def in_singapore(lines, land):
    """Lines cut to the land and BRIDGE metres around it: the OpenStreetMap extract also holds roads of Johor."""
    cut = shapely.get_parts(shapely.intersection(np.asarray(lines), shapely.buffer(shapely.union_all(shapely.polygons(land)), BRIDGE)))
    return list(cut[shapely.length(cut) > 0])


def make_map(areas, osm, cache, out):
    """Step 4. Writes the base map: longitude and latitude, whole steps of MAP_UNIT degrees."""
    import geopandas as gpd
    from pyproj import Transformer
    back = Transformer.from_crs(3414, 4326, always_xy=True); land = outline(gpd.read_file(areas).to_crs(3414).geometry.values)
    ways, nodes, _ = sl.read_osm(osm, cache); tags = [json.loads(v) for v in ways.tags]; keep = [t.get("highway") in MAIN_ROADS for t in tags]; ways, tags = ways[keep], [t for t, k in zip(tags, keep) if k]
    n = nodes.sort_values("node"); number, x, y = n.node.to_numpy(), n.x.to_numpy(), n.y.to_numpy(); lines = []
    for refs in ways.refs:
        refs = np.asarray(refs, "int64"); i = np.minimum(np.searchsorted(number, refs), len(number) - 1); i = i[number[i] == refs]; lines.append(shapely.linestrings(np.c_[x[i], y[i]]) if len(i) > 1 else None)
    degrees = lambda g, c: [np.c_[back.transform(*shapely.get_coordinates(p).T)] for p in shapely.simplify(np.asarray(g), MAP_FINE[c])]
    data = {"unit_deg": MAP_UNIT, "land": small_map(degrees(land, 0)), "roads": {str(c): small_map(degrees(in_singapore(g, land), c)) for c, g in main_roads(tags, lines).items()}}
    Path(out).write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    return data


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("step", choices=["ways", "lines", "plans", "map"])
    p.add_argument("--layout", default=ROOT / "outputs/stops_geo.csv"); p.add_argument("--facts", default=ROOT / "outputs/stops_extra.csv")
    p.add_argument("--geo", default=ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=ROOT / "data/processed/sgbus.duckdb"); p.add_argument("--osm", default=ROOT / "data/raw/Singapore.osm.gz")
    p.add_argument("--areas", default=ROOT / "data/raw/mp2019_planning_area.geojson"); p.add_argument("--cache", default=ROOT / "data/processed", help="folder for what the steps hand on")
    p.add_argument("--osm-cache", help="folder with the tables stop_layout.py made from the OpenStreetMap extract; by default --cache"); p.add_argument("--out"); p.add_argument("--only", nargs="*", help="plans: only these stops")
    a = p.parse_args(argv); parsed = a.osm_cache or a.cache; Path(a.cache).mkdir(parents=True, exist_ok=True)
    if a.step == "ways":
        print(f"{make_ways(a.layout, a.geo, a.db, a.osm, parsed, a.cache):,} roads")
    elif a.step == "lines":
        print({k: f"{n:,} of {total:,} lines kept" for k, (n, total) in make_lines(a.geo, a.cache).items()})
    elif a.step == "plans":
        plans, missing = make_plans(a.layout, a.facts, a.cache, a.only); moved = sum(r["stop"] != [0.0, 0.0] for r in plans.values())
        about = {"made_by": "python src/stop_plan.py plans", "drawings": "LTA DataMall, Kerb Line and Lane Marking, September 2026", "road_line": "OpenStreetMap", "from_m": -BEFORE, "to_m": AFTER, "unit_m": UNIT,
                 "simplified_by_at_most_m": FINE, "stops_drawn_behind_the_kerb_and_not_at_the_mapped_pole": moved, "inputs_sha256": {Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in (a.layout, a.facts)},
                 "paint_not_drawn_km": {c: round(m / 1000, 1) for c, m in sorted(missing.items())}}
        print(json.dumps(write_plans(plans, a.out or ROOT / "docs/plans", about), indent=1))
    else:
        out = Path(a.out or ROOT / "docs/basemap.json"); d = make_map(a.areas, a.osm, parsed, out); print(f"{out}: {out.stat().st_size:,} bytes, {len(d['land'])} coasts, " + ", ".join(f"class {c}: {len(g)} lines" for c, g in d["roads"].items()))


if __name__ == "__main__":
    main()
