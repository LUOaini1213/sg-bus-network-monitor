"""Road layout at every bus stop, read from LTA's published kerb lines, lane markings and stop poles.

    python src/stop_layout.py --geo data/raw/lta_geo --db data/processed/sgbus.duckdb \\
                              --osm data/raw/Singapore.osm.gz --out outputs/stops_geo.csv

One row per stop code in LTA's BusStopLocation layer. For each stop the script answers: which side of which road, and
which way the buses run; is the kerb set back (a bus bay) or not; how many lanes; is there a bus lane, a yellow bus
zone, a give-way-to-buses marking; how far to the next stop line, signal, crossing and junction; is there a shelter.

Inputs
  LTA DataMall, September 2026 files: KerbLine, LaneMarking, BusStopLocation (SVY21 metres, Singapore Open Data Licence).
  OpenStreetMap extract (roads, signals, crossings; ODbL). DuckDB from build_db.py (stop sequences, road names).

How it works
  1. The pole is matched to a directed OpenStreetMap road: near, on its left (traffic keeps left), same road name, and
     running the way the routes run from the previous stop to the next one.
  2. Everything near the stop is redrawn along that road: s = metres along the road from the stop (positive ahead of
     the bus), d = metres to the left of the road line.
  3. The left kerb is followed for 130 m before and 110 m after the stop. Side roads and driveways are skipped.
  4. Set-back: a string is pulled tight along the kerb from the road side. A bay is where the kerb lies at least 2.0 m
     behind the string for at least 12 m. LTA's bay and stop markings are not used here, so that they stay an independent
     check; lane lines only help to tell a road from a central divider.
  5. Lanes, bus lanes, boxes and stop lines are read from the marking codes in the same frame.

Marking codes: LTA GIS Data Hub, Data Collection Specification V2.9, section 16.22. DataMall's own user guide V1.4
(July 2023) still prints an older list in which R is the bus zone and S a red bus-lane line. The September 2026 file
follows V2.9: it holds A6-A8, B2, C1, D1, Q1, Q2, W and Z, which exist only there.
"""
import argparse
import gzip
import json
import multiprocessing as mp
import re
import sys
import time
from array import array
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from priority import norm_road  # noqa: E402

# ---- Limits for a bay, set on 24 December 2026 before the first check sample was drawn and not changed since.
# Length: the longest rigid vehicle allowed on the road is 12 m x 2.6 m (Road Traffic (Motor Vehicles, Construction and
# Use) Rules). Depth: first the 2.6 m width of that vehicle; lowered to 2.0 m on the development stops, where bays that
# LTA marks itself are set back by as little as 1.7 m and errors are fewest between 1.8 and 2.2 m.
# LTA bus bay, drawing LTA/SDRE14/11/BUS1: 3.7 m wide, 3.3 m at least (3.0 m in the 2017 edition); straight part 18 m
# (one bus), 32 m (two), 46 m (three); 25 m taper in, 20 m taper out.
BUS_WIDTH, BAY_LENGTH = 2.6, 12.0
BAY_DEPTH = 2.0
BAY_STRAIGHT = {"single": 18.0, "double": 32.0, "triple": 46.0}
NEAR_JUNCTION = 75.0   # Highway Capacity Manual 2000, ch. 16: a stop this close to the stop line affects the junction
BUS_LANE_WINDOW = 100  # metres each way in which a bus lane's start or end is reported (from the task)
# ---- Tolerances that follow from the data, chosen on development stops (see is_development), except WIDEST_ROAD.
LO, HI = -130, 110     # stretch of kerb examined, metres from the stop
POLE_REACH = 10.0      # a left kerb further than this from both LTA's pole and the OSM node is not the stop's kerb: some
                       # new roads and most interchanges are not in LTA's kerb layer
WIDEST_ROAD = 40.0     # metres between two kerbs of one road: five lanes each way and a painted median. Raised from 32
                       # after a look at all stops, because six stops on wide roads had been left without a kerb
POLE_SLACK = 15        # the pole may be this far outside the straight part and still belong to the bay
LONGEST_BAY = 50.0     # LTA's longest single bay has 46 m of straight kerb; 4 m allowed for reading it off the kerb line
MAX_ROOM = 110.0       # longest set-back that is still a bay: LTA's largest set (32 + 10 + 46 m straight) plus tapers
LONG = 600             # distance along the road searched for stop lines, signals, crossings and junctions

STN = np.arange(LO, HI + 1).astype(float)
BOX_CODES = {"S", "L", "G"}                                                       # yellow lines used for box outlines
LANE_CODES = {"B", "B1", "B2", "C", "A", "A5", "L", "Q", "Q1", "Q2", "A1", "A6"}   # lines between two lanes
BUS_LANE = {"L": "normal", "A1": "normal", "Q": "full-day", "Q1": "full-day", "Q2": "full-day", "A6": "full-day"}
GUIDE = "A3"                       # bus lane guide line for emerging traffic: a normal bus lane, but only together with another bus lane code
BROKEN = {"A1", GUIDE, "A6", "Q2"}
RUNS_ON = 3.0                      # a yellow line that runs on more than this many metres past a stop outline of code S is a bus lane line that touches it, not a
                                   # part of the outline. This and GUIDE: 25 December 2026, after a review found bus lanes at 83101, 05069 and 60159 that were read as none
USED_TAGS = ("highway", "name", "lanes", "lanes:forward", "busway:left", "lanes:bus", "bus:lanes")
ROAD_TYPES = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "service",
              "living_street", "busway", "bus_guideway", "road"}


def is_development(code):
    """One stop in five, by a hash of its code: used to build the rules, never to report accuracy."""
    import zlib
    return zlib.crc32(("geo-dev:" + code).encode()) % 5 == 0


# ============================================================ OpenStreetMap roads
def read_osm(path, cache):
    """Drivable ways, their nodes, and tagged road nodes. The parse takes about two minutes, so it is cached."""
    cache = Path(cache); names = [cache / f"stop_layout_osm_{k}.parquet" for k in ("ways", "nodes", "tagged")]
    if all(p.exists() for p in names):
        return [pd.read_parquet(p) for p in names]
    from lxml import etree
    from pyproj import Transformer
    ids, lat, lon, tagged, ways = array("q"), array("d"), array("d"), [], []
    with gzip.open(path, "rb") as f:
        for _, el in etree.iterparse(f, events=("end",), tag=("node", "way")):
            tags = {t.get("k"): t.get("v") for t in el.iterfind("tag")} if len(el) else {}
            if el.tag == "node":
                ids.append(int(el.get("id"))); lat.append(float(el.get("lat"))); lon.append(float(el.get("lon")))
                if tags.get("highway") in ("traffic_signals", "crossing") or "crossing" in tags:
                    tagged.append((ids[-1], json.dumps(tags, ensure_ascii=False)))
            elif re.sub("_link$", "", tags.get("highway", "")) in ROAD_TYPES:
                ways.append((int(el.get("id")), json.dumps(tags, ensure_ascii=False),
                             [int(n.get("ref")) for n in el.iterfind("nd")]))
            el.clear()
            while el.getprevious() is not None:
                del el.getparent()[0]
    ways = pd.DataFrame(ways, columns=["way", "tags", "refs"])
    tagged = pd.DataFrame(tagged, columns=["node", "tags"])
    nodes = pd.DataFrame({"node": np.frombuffer(ids, "int64"), "lat": np.frombuffer(lat), "lon": np.frombuffer(lon)})
    nodes = nodes[nodes.node.isin({n for r in ways.refs for n in r})].copy()
    nodes["x"], nodes["y"] = Transformer.from_crs(4326, 3414, always_xy=True).transform(nodes.lon.values, nodes.lat.values)
    cache.mkdir(parents=True, exist_ok=True)
    for df, p in zip((ways, nodes, tagged), names):
        df.to_parquet(p, index=False)
    return ways, nodes, tagged


class Roads:
    """Directed road segments with their neighbours, held in plain arrays (600,000 segments for the whole island).

    Nodes are numbered 0, 1, 2 ... in ``node`` order. u, v: start and end node of a segment; a, b: their coordinates;
    h: direction; len: metres; w: row in ``tags``.
    """

    def __init__(self, ways, nodes, tagged):
        order = np.argsort(nodes.node.to_numpy()); self.node = nodes.node.to_numpy()[order]; xy = np.c_[nodes.x.to_numpy(), nodes.y.to_numpy()][order]
        find = lambda n: np.minimum(np.searchsorted(self.node, n), len(self.node) - 1); U, V, W, self.tags, self.way_id = [], [], [], [], []
        for t, refs, number in zip(ways.tags, ways.refs, ways.way):
            t = json.loads(t)
            if t.get("service") in ("parking_aisle", "driveway", "drive-through") or t.get("area") == "yes":
                continue
            h, ow = t["highway"], t.get("oneway"); fwd = ow != "-1"
            back = ow not in ("yes", "true", "1") and t.get("junction") not in ("roundabout", "circular") \
                and not (h.startswith("motorway") and ow != "no")
            refs = np.asarray(refs, "int64"); i = find(refs); known = self.node[i] == refs; p, q = i[:-1], i[1:]
            use = known[:-1] & known[1:] & (p != q); p, q = p[use], q[use]
            for ok, m, n in ((fwd, p, q), (back, q, p)):
                if ok:
                    U.append(m); V.append(n); W.append(np.full(len(m), len(self.tags)))
            self.tags.append({k: sys.intern(t[k]) for k in USED_TAGS if k in t}); self.tags[-1]["two_way"] = fwd and back; self.way_id.append(int(number))
        self.u, self.v, self.w = np.concatenate(U).astype("int32"), np.concatenate(V).astype("int32"), np.concatenate(W).astype("int32")
        self.a, self.b = xy[self.u], xy[self.v]
        d = self.b - self.a; self.len = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6); self.h = d / self.len[:, None]
        self.name = np.array([norm_road(t["name"]) if t.get("name") else "" for t in self.tags], dtype=object)
        self.service = np.array([t["highway"] == "service" for t in self.tags])
        self.link = np.array([t["highway"].endswith("_link") for t in self.tags])
        n = np.arange(len(self.node) + 1); self._leave, self._enter = np.argsort(self.u, kind="stable"), np.argsort(self.v, kind="stable")
        self._from, self._to = np.searchsorted(self.u[self._leave], n), np.searchsorted(self.v[self._enter], n)
        self.signal, self.crossing = set(), {}
        at = find(tagged.node.to_numpy()); on_road = self.node[at] == tagged.node.to_numpy()       # not nodes of footpaths only
        for n, t in zip(at[on_road], tagged.tags[on_road]):
            t = json.loads(t); n = int(n); kind = t.get("crossing", "")
            if t.get("highway") == "traffic_signals" or kind in ("traffic_signals", "pedestrian_signals"):
                self.signal.add(n)
            if t.get("highway") == "crossing" and kind not in ("no", "informal") and t.get("crossing:markings") != "no":
                self.crossing[n] = "signals" if n in self.signal else "zebra" if "zebra" in (kind, t.get("crossing:markings")) \
                    else "unmarked" if kind == "unmarked" else "marked"
        self.tree = shapely.STRtree(shapely.linestrings(np.stack([self.a, self.b], axis=1)))

    def out(self, n):
        """Segments that leave node n, in map order."""
        return self._leave[self._from[n]:self._from[n + 1]]

    def inn(self, n):
        """Segments that arrive at node n, in map order."""
        return self._enter[self._to[n]:self._to[n + 1]]

    def arms(self, n):
        """Number of public road arms (service roads not counted) that meet at node n."""
        i, j = self.out(n), self.inn(n)
        return len(set(self.v[i][~self.service[self.w[i]]]) | set(self.u[j][~self.service[self.w[j]]]))

    def follow(self, e, ahead=True):
        """The segment that continues e: smallest turn, preferring the same road."""
        best, cost = None, 1e9
        for f in self.out(self.v[e]) if ahead else self.inn(self.u[e]):
            if self.u[f] == self.v[e] and self.v[f] == self.u[e]:
                continue
            turn = np.degrees(np.arccos(np.clip(self.h[e] @ self.h[f], -1, 1)))
            we, wf = self.w[e], self.w[f]
            c = turn + 25 * (self.name[we] != self.name[wf]) + 30 * (self.link[wf] and not self.link[we]) \
                + 40 * (self.service[wf] and not self.service[we])
            if turn <= 60 and c < cost:
                best, cost = f, c
        return best

    def walk(self, e, foot, dist, ahead=True):
        """Points and nodes met when driving on from (or back from) ``foot``: xy list, [(metres, node, edge)]."""
        pts, met, s, cur, seen = [np.asarray(foot, float)], [], 0.0, e, {e}
        while s < dist:
            p = self.b[cur] if ahead else self.a[cur]
            s += float(np.hypot(*(p - pts[-1]))); pts.append(p)
            met.append((s, int(self.v[cur] if ahead else self.u[cur]), cur))
            cur = self.follow(cur, ahead)
            if cur is None or cur in seen:
                break
            seen.add(cur)
        return pts, met


# ============================================================ the straightened frame
def smooth_line(pts, step=4.0, sigma=8.0):
    """Resample every ``step`` m and smooth, so corners between map points do not look like kerb steps."""
    pts = np.asarray(pts, float); seg = np.hypot(*np.diff(pts, axis=0).T); keep = np.r_[True, seg > 0.05]
    pts = pts[keep]; s = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
    n = max(int(s[-1] / step), 2); q = np.linspace(0, s[-1], n + 1)
    P = np.c_[np.interp(q, s, pts[:, 0]), np.interp(q, s, pts[:, 1])]
    k = int(3 * sigma / step)
    if n > 2 * k:
        w = np.exp(-0.5 * (np.arange(-k, k + 1) * step / sigma) ** 2); w /= w.sum()
        pad = np.r_[2 * P[0] - P[k:0:-1], P, 2 * P[-1] - P[-2:-k - 2:-1]]   # mirrored ends stay in place
        P = np.c_[np.convolve(pad[:, 0], w, "valid"), np.convolve(pad[:, 1], w, "valid")]
    return P


class Frame:
    """(s, d) along a polyline: s metres from ``origin`` in the direction of travel, d metres to the left."""

    def heading(self, first=-20, last=5):
        """Mean direction of travel at the stop, degrees clockwise from north."""
        mid = self.s0 + self.L / 2 - self.zero; near = (mid >= first - 4) & (mid <= last + 4); near = near if near.any() else np.abs(mid) == np.abs(mid).min()
        v = (self.h * self.L[:, None])[near].sum(0)
        return float(np.degrees(np.arctan2(v[0], v[1])) % 360)

    def __init__(self, line, origin):
        P = np.asarray(line, float); P = P[np.r_[True, np.hypot(*np.diff(P, axis=0).T) > 1e-6]]; v = np.diff(P, axis=0)
        self.a, self.L = P[:-1], np.hypot(v[:, 0], v[:, 1]); self.h = v / self.L[:, None]
        self.s0 = np.r_[0, np.cumsum(self.L)[:-1]]; self.zero = 0.0; self.line = shapely.linestrings(P)
        self.zero = float(self.sd([origin])[0][0])

    def sd(self, pts):
        pts = np.asarray(pts, float).reshape(-1, 2)
        if not len(pts):
            return np.empty(0), np.empty(0)
        s = shapely.line_locate_point(self.line, shapely.points(pts))
        j = np.clip(np.searchsorted(self.s0, s, "right") - 1, 0, len(self.L) - 1); r = pts - self.a[j]; h = self.h[j]
        off = r - h * (s - self.s0[j])[:, None]
        return s - self.zero, np.sign(h[:, 0] * r[:, 1] - h[:, 1] * r[:, 0]) * np.hypot(off[:, 0], off[:, 1])


def split_lines(geoms, size=32):
    """Cut long lines into runs of at most ``size`` points so that the spatial index is useful. -> pieces, source row"""
    parts, src = shapely.get_parts(geoms, return_index=True)
    xy, idx = shapely.get_coordinates(parts, return_index=True)
    first = np.r_[0, np.flatnonzero(np.diff(idx)) + 1]; count = np.diff(np.r_[first, len(idx)])
    small = count <= size; keep = np.repeat(small, count)
    new = np.cumsum(small) - 1; n = int(small.sum())
    XY, IDX, SRC = [xy[keep]], [np.repeat(new[small], count[small])], [src[idx[first]][small]]
    for i in np.flatnonzero(~small):
        for b in range(0, count[i] - 1, size - 1):
            run = xy[first[i] + b:first[i] + min(b + size, count[i])]
            XY.append(run); IDX.append(np.full(len(run), n)); SRC.append([src[idx[first[i]]]]); n += 1
    return shapely.linestrings(np.concatenate(XY), indices=np.concatenate(IDX)), np.concatenate(SRC)


class Layer:
    """Lines with an index and an optional code per source line."""

    def __init__(self, geoms, code=None):
        self.piece, self.src = split_lines(np.asarray(geoms)); self.tree = shapely.STRtree(self.piece)
        self.code = None if code is None else np.asarray(code, dtype=object)

    def near(self, frame, reach):
        """Points every metre or less along the lines within ``reach`` of the road: source line, s, d."""
        i = self.tree.query(frame.line, predicate="dwithin", distance=reach)
        if not len(i):
            return np.empty(0, int), np.empty(0), np.empty(0), np.empty(0, int)
        xy, k = shapely.get_coordinates(shapely.segmentize(self.piece[i], 1.0), return_index=True)
        s, d = frame.sd(xy)
        return self.src[i[k]], s, d, i[k]


def small_islands(geoms, length=60.0, width=4.0):
    """Closed kerb loops shorter and narrower than this: dividers inside a bay or refuges, not the road's edge."""
    geoms = np.asarray(geoms); out = np.zeros(len(geoms), bool)
    ring = np.flatnonzero(shapely.is_closed(geoms) & (shapely.get_num_coordinates(geoms) >= 4))
    if not len(ring):
        return out
    n = np.repeat(np.arange(len(ring)), shapely.get_num_coordinates(geoms[ring]))
    area = shapely.area(shapely.polygons(shapely.linearrings(shapely.get_coordinates(geoms[ring]), indices=n)))
    half = shapely.length(geoms[ring]) / 2
    out[ring] = (half < length) & (area / np.maximum(half, 1e-6) < width)
    return out


def cross_stations(piece, s, d, lo=LO, hi=HI):
    """Offsets at which lines cross whole-metre stations: station, offset, slope, index of the point before."""
    same = np.flatnonzero(piece[1:] == piece[:-1]); s0, s1, d0, d1 = s[same], s[same + 1], d[same], d[same + 1]
    k = np.ceil(np.minimum(s0, s1)); ds = s1 - s0
    ok = (k <= np.maximum(s0, s1)) & (np.abs(ds) > 1e-9) & (np.abs(ds) < 3) & (k >= lo) & (k <= hi)
    slope = (d1[ok] - d0[ok]) / ds[ok]
    return k[ok].astype(int), d0[ok] + slope * (k[ok] - s0[ok]), slope, same[ok]


# ============================================================ kerbs beside the stop
def carriageway(k, d, stands, line=None, lanes=None, first=-12, last=3):
    """The strip between two kerbs that the stop is served from. -> (station, left kerb, right kerb, cost) or None

    ``stands``: offset of the stop position, or of several; the best fit counts. Cost in metres: 1.5 x the distance from
    the road line to the strip, the distance from the position to the strip's left kerb (1.3 x when the position is on
    the road side), and 5 for every other kerb between the two.
    ``line``: source line of each crossing, ``lanes``: stations and offsets of painted lane lines. A strip with the same
    kerb line on both sides and no lane line inside, while another strip here has one, is a central divider, not a road.
    """
    best = None
    for q in range(first, last + 1):
        o = np.flatnonzero(k == q); o = o[np.argsort(d[o], kind="stable")]
        if not len(o):
            continue
        o = o[np.r_[True, np.diff(d[o]) > 0.3]]; c = d[o]; name = np.arange(len(o)) if line is None else line[o]
        strips = [(-np.inf, c[0], False)] + [(a, b, u == v) for a, b, u, v in zip(c[:-1], c[1:], name[:-1], name[1:]) if 2.8 <= b - a <= WIDEST_ROAD]
        paint = np.empty(0) if lanes is None else lanes[1][np.abs(lanes[0] - q) <= 6]
        painted = [bool(np.any((paint > a + 1.5) & (paint < b - 1.5))) for a, b, _ in strips]
        for (a, b, wraps), has in zip(strips, painted):
            if wraps and not has and any(painted):
                continue
            fit = min((p - b if p >= b else 1.3 * (b - p)) + 5 * np.sum((c > min(b, p) + 0.5) & (c < max(b, p) - 0.5)) for p in np.atleast_1d(stands))
            cost = 1.5 * max(a, -b, 0.0) + fit + 0.05 * abs(q + 3) + 3 * np.isinf(a)
            if best is None or cost < best[3]:
                best = (q, float(b), float(a), float(cost))
    return best


def follow_kerb(k, d, q0, d0, floor=None, jump=5.0, longest=60, lo=LO, hi=HI):
    """Offset of the kerb through (q0, d0) at every whole metre; NaN where it turns off or is missing.

    From one metre to the next the kerb may move 0.6 m. When it is lost (a side road, a driveway) the next ``longest`` m are
    searched for a line within ``jump`` m of the last steady offset that runs on for 4 m; the best has the smallest
    sideways jump plus 0.06 m per metre of gap. ``floor``: offsets at or below this are the other side of the road.
    """
    order = np.argsort(k, kind="stable"); k, d = k[order], d[order]
    at = np.searchsorted(k, np.arange(lo, hi + 2)); out = np.full(hi - lo + 1, np.nan); out[q0 - lo] = d0

    def options(q):
        if not lo <= q <= hi:
            return np.empty(0)
        c = d[at[q - lo]:at[q - lo + 1]]
        return c if floor is None else c[c > floor[q - lo]]

    def runs_on(q, x, step):
        for m in range(1, 5):
            c = options(q + step * m)
            if not len(c):
                return False
            y = c[np.argmin(np.abs(c - x))]
            if abs(y - x) > 0.45:
                return False
            x = y
        return True

    for step in (1, -1):
        last, hist, q = d0, [d0], q0 + step
        while lo <= q <= hi:
            c = options(q)
            if len(c) and np.abs(c - last).min() <= 0.6:
                last = float(c[np.argmin(np.abs(c - last))]); out[q - lo] = last; hist.append(last); q += step
                continue
            steady = float(np.median(hist[-14:-4] if len(hist) > 14 else hist))
            for z in range(q - step, q - 7 * step, -step):        # take back the corner that led into the opening
                if z == q0 or not lo <= z - step <= hi or np.isnan(out[z - step - lo]) or abs(out[z - lo] - out[z - step - lo]) < 0.2:
                    break
                out[z - lo] = np.nan
            best = None
            for gap in range(1, longest + 1):
                z = q + step * (gap - 1)
                if best is not None and 0.06 * gap >= best[0]:
                    break
                for x in options(z):
                    cost = abs(x - steady) + 0.06 * gap
                    if abs(x - steady) <= jump and (best is None or cost < best[0]) and runs_on(z, x, step):
                        best = (cost, z, float(x))
            if best is None:
                break
            _, q, last = best; out[q - lo] = last; hist = hist[-10:] + [last]; q += step
    return out


def without_notches(kerb, width=9):
    """Take out set-backs narrower than ``width`` m (driveways): running minimum, then running maximum."""
    h = width // 2; n = len(kerb); lost = np.isnan(kerb)
    x = np.pad(np.where(lost, np.inf, kerb), h, constant_values=np.inf)
    low = np.lib.stride_tricks.sliding_window_view(x, 2 * h + 1).min(1)
    y = np.pad(np.where(np.isinf(low), -np.inf, low), h, constant_values=-np.inf)
    top = np.lib.stride_tricks.sliding_window_view(y, 2 * h + 1).max(1)
    out = np.minimum(top, np.where(lost, np.inf, kerb)); out[lost | ~np.isfinite(out)] = np.nan
    return out[:n]


def bridge(v, longest=40):
    """Fill gaps of at most ``longest`` metres by straight lines."""
    i = np.flatnonzero(~np.isnan(v))
    if len(i) < 2:
        return v.copy()
    x = np.arange(len(v)); out = np.interp(x, i, v[i], left=np.nan, right=np.nan)
    j = np.searchsorted(i, x); gap = i[np.clip(j, 0, len(i) - 1)] - i[np.clip(j - 1, 0, len(i) - 1)]
    out[(gap > longest) & np.isnan(v)] = np.nan
    return out


def unbroken(k, d, q0, d0):
    """The kerb through (q0, d0) as far as it runs on without a gap of more than 3 m."""
    return follow_kerb(k, d, q0, d0, jump=1.8, longest=3)


def between_meetings(one, two, q0, reach=75, touch=0.6):
    """Stations between the last place before ``q0`` and the first after it where two kerb lines meet, or None."""
    gap = np.abs(one - two); i = q0 - LO; u = np.flatnonzero(gap[max(i - reach, 0):i + 1] <= touch); v = np.flatnonzero(gap[i:i + reach + 1] <= touch)
    return (max(i - reach, 0) + u[-1] + LO, q0 + v[0]) if len(u) and len(v) else None


def crossings_of(k, d, course, span):
    """Mask of the crossings that belong to the line ``course`` strictly between two stations."""
    return (k > span[0]) & (k < span[1]) & (np.abs(d - course[np.clip(k, LO, HI) - LO]) < 0.3)


def old_kerb(k, d, start):
    """Some new bays have the former straight kerb still drawn across their mouth. -> (its crossings as a mask, station and
    offset of the bay's own kerb), or None

    Seen from the line taken as the left kerb: a second line, at most 8 m behind it, meets it before and after the stop.
    """
    q0, b = start; c = np.sort(d[k == q0]); c = c[(c > b + 0.5) & (c < b + 8)]
    if not len(c):
        return None
    front = unbroken(k, d, q0, b); span = between_meetings(front, unbroken(k, d, q0, float(c[0])), q0)
    return None if span is None else (crossings_of(k, d, front, span), (q0, float(c[0])))


def kerbs(k, d, stands, line=None, lanes=None, start=None):
    """Left and right kerb offsets per station, or None when there is no kerb by the stop. ``start``: a known point of the
    left kerb (station, offset); without it the strip is chosen by ``carriageway``.

    ``stands``: offset of the position used, then of LTA's pole and OSM's node. Normally the first one decides. A left
    kerb to the right of the road line cannot be the stop's (traffic keeps left): then the position is drawn on the road
    and the central divider was taken for the carriageway, so the other positions are asked as well.
    """
    if start is None:
        c = carriageway(k, d, stands[0], line, lanes)
        if c is not None and c[1] < -1:
            c = carriageway(k, d, stands, line, lanes)
        if c is None:
            return None
        q0, b, a, _ = c
    else:
        q0, b = start; c = d[(k == q0) & (d < b - 2.8)]; a = float(c.max()) if len(c) else -np.inf
    right = np.full(len(STN), np.nan)
    if np.isfinite(a):
        own, other = unbroken(k, d, q0, b), -unbroken(k, -d, q0, -a); span = between_meetings(own, other, q0)
        if span:                                           # former kerb across the mouth of the bay the stop stands in
            keep = ~crossings_of(k, d, other, span)
            return kerbs(k[keep], d[keep], stands, start=(q0, b))
        # what runs on from the stop without a break is the left kerb; it cannot be the right one too (where a median ends)
        right = -without_notches(follow_kerb(k, -d, q0, -a, np.nan_to_num(2.4 - own, nan=-np.inf), jump=4.0))
    floor = np.nan_to_num(bridge(right) + 2.4, nan=-np.inf)
    return {"left": without_notches(follow_kerb(k, d, q0, b, floor)), "right": right, "start": (q0, b)}


# ============================================================ set-back
def string_line(kerb, first=LO, last=HI):
    """A string pulled tight along the kerb from the road side, between two stations: its offset per station.

    (The lower convex hull of the kerb.) Where the road runs straight the string touches the kerb; it spans the mouth
    of a bay from the end of the kerb before it to the start of the kerb after it.
    """
    i = np.flatnonzero(~np.isnan(kerb) & (STN >= first) & (STN <= last)); out = np.full(len(kerb), np.nan)
    if len(i) < 2:
        return out
    hull = []
    for x, y in zip(STN[i], kerb[i]):
        while len(hull) >= 2 and (hull[-1][0] - hull[-2][0]) * (y - hull[-2][1]) <= (hull[-1][1] - hull[-2][1]) * (x - hull[-2][0]):
            hull.pop()
        hull.append((x, y))
    h = np.array(hull); j = np.arange(i[0], i[-1] + 1); out[j] = np.interp(STN[j], h[:, 0], h[:, 1])
    return out


def without_spikes(kerb, width=7):
    """Take out parts that stick out towards the road for less than ``width`` m: running maximum, then minimum."""
    return -without_notches(-kerb, width)


def best_window(v, length=BAY_LENGTH, near=(-12 - POLE_SLACK, POLE_SLACK)):
    """Largest set-back held over ``length`` m in a stretch that starts between ``near`` metres of the stop."""
    n = int(length); best, at = np.nan, None
    for q in range(near[0], near[1] + 1):
        w = v[q - LO:q - LO + n + 1]; w = w[~np.isnan(w)]
        if len(w) >= 0.7 * (n + 1) and not (w.min() <= best):
            best, at = float(w.min()), q
    return best, at


def stretch(v, at, need, length=BAY_LENGTH, gap=12):
    """Ends of the unbroken stretch around the window at ``at`` where the set-back is at least ``need``. The kerb may be
    missing for up to ``gap`` metres (a driveway) inside the stretch."""
    hidden = np.isnan(v); run = np.flatnonzero(np.diff(np.r_[False, hidden, False].astype(int)))
    ok = np.nan_to_num(v, nan=-1.0) >= need
    for i, j in zip(run[::2], run[1::2]):
        ok[i:j] = j - i <= gap
    a = b = int(at + length // 2 - LO)
    if not ok[a]:
        return None
    while a > 0 and ok[a - 1]:
        a -= 1
    while b < len(ok) - 1 and ok[b + 1]:
        b += 1
    seen = np.flatnonzero(~hidden[a:b + 1]) + a
    return (int(STN[seen[0]]), int(STN[seen[-1]])) if len(seen) else None


def held_low(v, first, last, length=8):
    """Smallest offset that the kerb keeps to for ``length`` m between two stations (the kerb nearest the traffic)."""
    w = v[max(int(first) - LO, 0):max(int(last) - LO + 1, 0)]; best = np.nan
    for i in range(0, len(w) - length + 1):
        x = w[i:i + length]
        if not np.isnan(x).any() and not (x.max() >= best):
            best = float(x.max())
    return best


def level_run(depth, a, b, slope=0.06):
    """Longest part at the back of the bay (at least 3/4 of its depth) that runs parallel to the string: slope below 6%;
    LTA's tapers slope 15-18%."""
    x = bridge(depth, 15)[a - LO:b - LO + 1]; back = x >= 0.75 * np.nanmax(x)
    flat = (np.abs(np.diff(x)) <= slope) & back[1:] & back[:-1]; best = (a, a); start = a
    for i, f in enumerate(flat):
        if not f:
            start = a + i + 1
        elif a + i + 1 - start > best[1] - best[0]:
            best = (start, a + i + 1)
    return best


def references(kerb):
    """The left kerb measured in two ways: against the mapped road line, and against the opposite kerb.

    Map lines miss some bends of the real road. A bend moves both kerbs, a bay only one. The second measure is left out
    where the opposite kerb is not seen beside the stop. Each comes with its crookedness: total sideways movement of the
    kerb, read every 4 m from 90 m before to 80 m after the stop.
    """
    left = without_spikes(kerb["left"]); right = bridge(kerb["right"], 60); width = left - right; out = {"road line": left}
    if (~np.isnan(width[-40 - LO:31 - LO])).mean() > 0.6 and (~np.isnan(width)).sum() >= 0.6 * (~np.isnan(left)).sum():
        out["opposite kerb"] = width + float(np.nanmedian(right))
    q = np.arange(-90 - LO, 81 - LO, 4); seen = np.all([~np.isnan(y[q]) for y in out.values()], axis=0)
    return {k: (y, float(np.abs(np.diff(y[q][seen])).sum())) for k, y in out.items()}


def look_for_bay(y, first, last, need):
    """Pull the string between two stations and look for a recess of ``need`` m at the stop. -> dict or None"""
    depth = y - string_line(y, first, last); m, at = best_window(depth)
    ends = stretch(depth, at, need) if at is not None and m >= need else None
    if ends is None:
        return None
    a, b = ends; deep = float(np.nanmedian(y[a - LO:b - LO + 1]))
    # the kerb itself must come back towards the road at both ends, not only the end of the string
    if not min(deep - held_low(y, a - 40, a), deep - held_low(y, b, b + 40)) >= need / 2:
        return None
    flat = level_run(depth, a, b); touch = np.flatnonzero(depth <= 0.2) + LO       # where kerb and string meet again
    u = float(touch[touch < a].max()) if (touch < a).any() else np.nan; v = float(touch[touch > b].min()) if (touch > b).any() else np.nan
    full = stretch(depth, at, BUS_WIDTH) if m >= BUS_WIDTH else None
    # a side road at an end: the kerb is lost for 10 m or more while it is still well set back
    lost = lambda q, step: np.isnan(y[np.clip(np.arange(q + step, q + 11 * step, step) - LO, 0, len(y) - 1)]).all()
    return {"depth": depth, "set_back_m": m, "deepest_m": float(np.nanmax(depth[a - LO:b - LO + 1])), "bay_from_m": a, "bay_to_m": b,
            "room_m": full[1] - full[0] if full else 0, "straight_m": flat[1] - flat[0], "taper_in_m": flat[0] - u, "taper_out_m": v - flat[1],
            "opens_from_side_road": bool(lost(a, -1) and depth[a - LO] >= 0.7 * m), "runs_into_side_road": bool(lost(b, 1) and depth[b - LO] >= 0.7 * m),
            "mouth": (u, v), "flat": flat}


def closest_look(y, need):
    """look_for_bay on the whole kerb, then on less of it: 40 m beyond the bay, then 43 m beyond its straight part (the
    longest usual taper plus 8 m of kerb), so that bends and other lanes further off do not count."""
    bay = look_for_bay(y, -110, 95, need)
    if bay:
        bay = look_for_bay(y, bay["bay_from_m"] - 40, bay["bay_to_m"] + 40, need) or bay
        if bay["straight_m"] >= 6:
            bay = look_for_bay(y, bay["flat"][0] - 43, bay["flat"][1] + 43, need) or bay
        if bay["bay_to_m"] - bay["bay_from_m"] > MAX_ROOM:      # joined to another recess: take the deeper part
            bay = look_for_bay(y, -110, 95, max(need, 0.6 * bay["set_back_m"])) or bay
    return bay


def set_back(kerb):
    """Is the kerb by the stop set back, and from what?

    bay         a recess at least BAY_DEPTH deep over BAY_LENGTH m, at most MAX_ROOM long, closed by the kerb coming
                back in before the next side road; if its straight part is longer than LONGEST_BAY it must also be deep
                enough to clear a bus (BUS_WIDTH), otherwise it is a wide kerb lane
    unclear     no bay, but the kerb is not simply straight either: it steps out by BAY_DEPTH within 75 m before the stop
                and stays out, or comes in after it, or the recess is not closed or runs into a side road
    in-lane     none of these
    Each needs the full depth against one reference and half of it against the other (see references).
    """
    refs = references(kerb); look = {}
    for name, (y, crooked) in refs.items():
        depth = y - string_line(y, -110, 95); m, at = best_window(depth)
        here = y[-12 - LO:1 - LO]; here = here if (~np.isnan(here)).any() else y[-27 - LO:16 - LO]
        level = float(np.nanmedian(here)) if (~np.isnan(here)).any() else np.nan
        look[name] = {"reference": name, "crooked": crooked, "depth": depth, "set_back_m": m, "bay": closest_look(y, 0.75 * BAY_DEPTH),
                      "step_before_m": level - held_low(y, -87, -12), "step_after_m": level - held_low(y, 0, 75)}
    look = {k: v for k, v in look.items() if not np.isnan(v["set_back_m"])}
    if "road line" not in look:
        return {"kerb_type": "unknown", "depth": None}
    order = sorted(look.values(), key=lambda v: v["crooked"]); common = ("reference", "depth", "set_back_m", "step_before_m", "step_after_m")
    half = lambda me, field: all(v[field] >= BAY_DEPTH / 2 for v in order if v is not me)

    def also_seen(me, bay):
        """At least half the depth against the other reference, over the same piece of kerb. A reference that is not
        seen for 8 m on both sides of the recess is not asked."""
        a, b = bay["flat"][0] - 43, bay["flat"][1] + 43
        for v in order:
            y = refs[v["reference"]][0]; seen = ~np.isnan(y)
            sides = min((seen & (STN >= a) & (STN <= bay["bay_from_m"])).sum(), (seen & (STN >= bay["bay_to_m"]) & (STN <= b)).sum())
            if v is not me and sides >= 8 and not best_window(y - string_line(y, a, b))[0] >= BAY_DEPTH / 2:
                return False
        return True

    side_road = None
    for v in order:
        bay = v["bay"]
        if bay and bay["set_back_m"] >= (BUS_WIDTH if bay["straight_m"] > LONGEST_BAY else BAY_DEPTH) and also_seen(v, bay) \
                and BAY_LENGTH <= bay["bay_to_m"] - bay["bay_from_m"] <= MAX_ROOM:
            if not bay["runs_into_side_road"]:
                return {**{k: v[k] for k in common}, **bay, "kerb_type": "bay"}
            side_road = v
    v = side_road or order[0]; out = {**{k: v[k] for k in common}, "kerb_type": "unclear"}
    # the smaller of the two readings, unless the recess itself was found
    out["set_back_m"] = side_road["bay"]["set_back_m"] if side_road else min(w["set_back_m"] for w in order)
    if side_road:
        return {**out, "unclear_why": "recess runs into a side road"}
    for w in order:
        if w["step_before_m"] >= BAY_DEPTH > w["step_after_m"] and half(w, "step_before_m"):
            return {**out, "unclear_why": "kerb steps back before the stop and stays back"}
        if w["step_after_m"] >= BAY_DEPTH > w["step_before_m"] and half(w, "step_after_m"):
            return {**out, "unclear_why": "kerb comes in after the stop"}
    if out["set_back_m"] >= BAY_DEPTH:
        return {**out, "unclear_why": "set back, but not a closed recess"}
    return {**out, "kerb_type": "in-lane"}


# ============================================================ which road, which way
def match_road(roads, pt, name, ways, reach=45):
    """Best directed road for a stop position. Costs in metres: distance; wrong (right-hand) side counts double plus 6;
    another road name 12; a service road 10; up to 20 for running against the routes (``ways``: unit vectors)."""
    pt = np.asarray(pt, float); c = roads.tree.query(shapely.points(pt), predicate="dwithin", distance=reach)
    if not len(c):
        return None
    h, r, w = roads.h[c], pt - roads.a[c], roads.w[c]
    t = np.clip((r * h).sum(1), 0, roads.len[c]); foot = roads.a[c] + h * t[:, None]; dist = np.hypot(*(pt - foot).T)
    left = h[:, 0] * r[:, 1] - h[:, 1] * r[:, 0] > 0
    agree = np.mean([h @ v for v in ways], axis=0) if len(ways) else np.zeros(len(c))
    same = roads.name[w] == name
    cost = dist + np.where(left, 0, 6 + dist) + 12 * ~same + 10 * roads.service[w] + 10 * (1 - agree)
    i = int(np.argmin(cost))
    return {"edge": int(c[i]), "foot": foot[i], "dist": float(dist[i]), "cost": float(cost[i]), "left": bool(left[i]),
            "same_name": bool(same[i]), "agree": float(agree[i]) if len(ways) else np.nan}


class Site:
    """Everything measured around one stop position: road, frame, kerbs."""

    def __init__(self, ctx, pt, m, stands=()):
        self.m, self.pt, self.stands, r = m, np.asarray(pt, float), [p for p in stands if p is not None] or [pt], ctx.roads
        back, self.behind = r.walk(m["edge"], m["foot"], LONG, ahead=False); fwd, self.ahead = r.walk(m["edge"], m["foot"], LONG)
        line = np.array(back[::-1] + fwd[1:]); self.path = line
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]; s -= s[len(back) - 1]
        keep = (s >= LO - 60) & (s <= HI + 60)
        i = np.flatnonzero(keep); i = np.arange(max(i[0] - 1, 0), min(i[-1] + 2, len(s))) if len(i) else np.arange(len(s))
        self.frame = Frame(smooth_line(line[i]), self.pt)
        self.d_pole = float(self.frame.sd([self.pt])[1][0])
        src, a, b, piece = ctx.kerb.near(self.frame, 34); self.kerb_lines = (src, a, b, piece)
        self.k, self.d, _, at = cross_stations(piece, a, b); self.lines, self.cross = marks(ctx, self)
        s, d = self.frame.sd(self.stands); lane = np.isin(self.cross["code"], list(LANE_CODES) + ["E", "F", "H"])
        self.offsets = np.r_[self.d_pole, d[np.abs(s) <= 60]]; self.lane_lines = self.cross["q"][lane], self.cross["d"][lane]
        self.line = src[at]; self.kerbs = kerbs(self.k, self.d, self.offsets, self.line, self.lane_lines)

    def fit_of_position(self):
        """Lower is better: how well this position sits just behind the left kerb of its road."""
        if self.kerbs is None:
            return 15.0
        near = self.kerbs["left"][-8 - LO:5 - LO]
        if np.isnan(near).all():
            return 15.0
        b = float(np.nanmedian(near)); lo, hi = min(b, self.d_pole) + 0.5, max(b, self.d_pole) - 0.5
        between = max((np.sum((self.k == q) & (self.d > lo) & (self.d < hi)) for q in (-3, 0, 3)), default=0)
        return max(self.d_pole - b, 1.5 * (b - self.d_pole)) + 4.0 * between

    def near_kerb(self):
        """Is the left kerb within POLE_REACH of LTA's pole or the OSM node, each at its own place along the road?"""
        s, d = self.frame.sd(self.stands)
        for q, off in zip(np.round(s).astype(int), d):
            near = self.kerbs["left"][max(q - 8 - LO, 0):max(q + 9 - LO, 0)]
            if not np.isnan(near).all() and abs(off - np.nanmedian(near)) <= POLE_REACH:
                return True
        return False

    def measure(self, ctx):
        """Set-back, marking lines and painted boxes beside this position (worked out once)."""
        if not hasattr(self, "sb"):
            seen = self.kerbs is not None and np.isnan(self.kerbs["left"][-30 - LO:21 - LO]).mean() <= 0.6 and self.near_kerb()
            self.sb = set_back(self.kerbs) if seen else {"kerb_type": "unknown", "depth": None}
            old = old_kerb(self.k, self.d, self.kerbs["start"]) if seen and self.sb["kerb_type"] != "bay" else None
            if old is not None:
                again = kerbs(self.k[~old[0]], self.d[~old[0]], self.offsets, start=old[1]); sb = set_back(again)
                if sb["kerb_type"] == "bay":
                    self.kerbs, self.sb = again, sb
            self.boxes = boxes(ctx.mark.code, self.lines, bridge(self.kerbs["left"], 60)) if seen else []
        return self

    def at_feature(self, ctx, slack=8):
        """Stretch of the bay or painted box at this position, or None."""
        self.measure(ctx); z = nearest_box(self.boxes, slack)
        return (self.sb["bay_from_m"], self.sb["bay_to_m"]) if self.sb["kerb_type"] == "bay" else (z[0]["from"], z[0]["to"]) if z else None

    def taken(self, ctx, code, feature):
        """True when another stop on this kerb stands at the feature."""
        left = np.nanmedian(self.kerbs["left"][int(feature[0]) - LO:int(feature[1]) - LO + 1]) if self.kerbs is not None else np.nan
        for i in ctx.stop_tree.query(shapely.points(self.pt), predicate="dwithin", distance=120):
            other = ctx.stop_codes[i]
            if other != code:
                s, d = self.frame.sd([ctx.lta[other]])
                if feature[0] - 10 <= s[0] <= feature[1] + 10 and -3 <= d[0] - left <= 10:
                    return True
        return False


def locate(ctx, code):
    """Choose between LTA's pole and OpenStreetMap's stop node. -> (Site or None, facts about the two positions)

    LTA's pole is used, except when
    - the two lie on different carriageways and OSM's runs with the bus routes while LTA's runs against them, or, if the
      routes do not tell, OSM's fits its road and kerb better, or
    - they are more than 10 m apart along the road and only OSM's stands at a bus bay or painted bus box that no other
      stop uses. (Neither source is better in general: see position_why in the table.)
    """
    lta, osm = ctx.lta[code], ctx.osm.get(code); both = (lta, osm); name, ways = ctx.road_name.get(code, ""), ctx.ways.get(code, [])
    a = match_road(ctx.roads, lta, name, ways); b = match_road(ctx.roads, osm, name, ways) if osm is not None else None
    info = {"position_from": "LTA", "position_why": "", "osm_gap_m": np.nan, "osm_along_m": np.nan, "osm_same_carriageway": ""}
    if osm is not None:
        info["osm_gap_m"] = float(np.hypot(*(np.subtract(osm, lta))))
    if a is None and b is None:
        return None, info
    if a is None:
        return Site(ctx, osm, b, both), {**info, "position_from": "OSM", "position_why": "no road at the LTA pole", "osm_same_carriageway": "no"}
    A = Site(ctx, lta, a, both)
    if b is None:
        return A, info
    F = Frame(A.path, a["foot"]); s, d = F.sd([b["foot"], osm]); j = min(np.searchsorted(F.s0, s[0] + F.zero, "right"), len(F.h)) - 1
    if abs(d[0]) < 2.5 and F.h[max(j, 0)] @ ctx.roads.h[b["edge"]] > 0.5 and abs(s[0]) < 300:
        info.update(osm_along_m=float(s[1]), osm_same_carriageway="yes")
        if 10 < abs(s[1]) <= 150 and A.at_feature(ctx) is None:
            B = Site(ctx, osm, b, both); f = B.at_feature(ctx)
            if f is not None and not B.taken(ctx, code, f):
                return B, {**info, "position_from": "OSM", "position_why": "only the OSM node is at a bay or bus box"}
        return A, info
    B = Site(ctx, osm, b, both); info["osm_same_carriageway"] = "no"
    with_routes, against = max(a["agree"], b["agree"]) > 0.3, min(a["agree"], b["agree"]) < -0.3
    better = b["agree"] > a["agree"] if with_routes and against else \
        b["cost"] - b["dist"] + B.fit_of_position() < a["cost"] - a["dist"] + A.fit_of_position()
    return (B, {**info, "position_from": "OSM", "position_why": "the LTA pole is on another carriageway"}) if better else (A, info)


# ============================================================ markings beside the stop
def marks(ctx, site):
    """Marking lines near the stop in the road frame, and where they cross whole-metre stations.
    -> (source line, s, d) per point; dict of arrays q, d, src, code for crossings of lines that run along the road"""
    src, s, d, piece = ctx.mark.near(site.frame, 24); k, off, slope, i = cross_stations(piece, s, d); i = i[np.abs(slope) <= 0.3]
    on = np.abs(slope) <= 0.3; line = src[i]
    return (src, s, d), {"q": k[on], "d": off[on], "src": line, "code": ctx.mark.code[line].astype(str) if len(line) else np.empty(0, str)}


def left_edge(site):
    """Left edge of the through lane per station: the kerb, or across the mouth of a bay the string."""
    left = site.kerbs["left"]
    if site.sb["kerb_type"] == "bay":
        u, v = site.sb["mouth"]; inside = (STN >= np.nan_to_num(u, nan=LO)) & (STN <= np.nan_to_num(v, nan=HI))
        left = np.where(inside, left - site.sb["depth"], left)
    return bridge(left, 60)


def boxes(code, lines, left, touch=0.8):
    """Yellow outlines painted against the left kerb. -> list of dicts: src (source lines), code, from, to

    One outline may be one line or several (long side and two ends, not always with the same code), so lines whose ends
    touch are joined first. An outline starts at the kerb, is 5 to 70 m long and has a long side out in the road: 1.8 to
    5.2 m from the kerb, or 1 to 6 m when it is coded S (bus zone), because that code has no other meaning. Two separate
    end bars of code S less than 60 m apart also make one. ``code`` is S when any part is coded S, otherwise the commonest
    code of the parts.
    """
    src, s, d = lines; part = []
    for i in np.unique(src):
        if code[i] not in BOX_CODES:
            continue
        m = src == i; x, y = s[m], d[m]
        if x.min() < LO + 2 or x.max() > HI - 2 or np.ptp(x) > 70:
            continue
        off = left[np.round(x).astype(int) - LO] - y                 # metres from the kerb into the road
        least, most = (1.0, 6.0) if code[i] == "S" else (1.4, 5.2)
        if np.isnan(off).mean() < 0.5 and np.nanmin(off) > -1.2 and least <= np.nanpercentile(off, 90) <= most:
            part.append((i, x, y, off))
    group = list(range(len(part)))
    for i in range(len(part)):
        for j in range(i):
            e = np.c_[part[i][1][[0, -1]], part[i][2][[0, -1]]][:, None] - np.c_[part[j][1], part[j][2]][None]
            f = np.c_[part[j][1][[0, -1]], part[j][2][[0, -1]]][:, None] - np.c_[part[i][1], part[i][2]][None]
            if min(np.hypot(e[..., 0], e[..., 1]).min(), np.hypot(f[..., 0], f[..., 1]).min()) <= touch:
                old, new = group[i], group[j]; group = [new if g == old else g for g in group]
    out, bars = [], []
    for g in sorted(set(group)):
        p = [part[i] for i in range(len(part)) if group[i] == g]; x = np.concatenate([q[1] for q in p]); off = np.concatenate([q[3] for q in p])
        size = np.ptp(x); codes = [code[q[0]] for q in p]; one = "S" if "S" in codes else max(set(codes), key=codes.count)
        own = np.concatenate([q[1] for q, c in zip(p, codes) if c == one]); own = own if np.ptp(own) >= 5 else x    # not a yellow line that touches it
        a, b = float(own.min()), float(own.max()); inside = [one != "S" or c == "S" or q[1].min() >= a - RUNS_ON and q[1].max() <= b + RUNS_ON for q, c in zip(p, codes)]
        box = {"src": [int(q[0]) for q, k in zip(p, inside) if k], "code": one, "from": a, "to": b}
        deep = np.nanpercentile(off, 90); side = len(np.unique(np.round(x[off >= 0.55 * deep]))) / max(size, 1)
        if np.nanmin(off) <= 1.5 and deep >= (1.0 if one == "S" else 1.8) and size >= 5 and side >= 0.5:
            out.append(box)
        elif one == "S" and size < 5 and np.nanmax(off) >= 1.8:
            bars.append(box)
    bars.sort(key=lambda v: v["from"])
    while len(bars) > 1:
        a, b = bars[0], bars[1]
        if 5 <= b["to"] - a["from"] <= 60:
            out.append({"src": a["src"] + b["src"], "code": "S", "from": a["from"], "to": b["to"]}); bars = bars[2:]
        else:
            bars = bars[1:]
    return out


def kerb_bands(code, lines, left):
    """Lines of code S painted along the kerb itself, mostly at the back of a bay: at most 1 m from it. Same dicts as boxes."""
    src, s, d = lines; out = []
    for i in np.unique(src):
        if code[i] == "S":
            m = src == i; x, y = s[m], d[m]; off = np.abs(left[np.clip(np.round(x).astype(int), LO, HI) - LO] - y)
            if np.ptp(x) >= 5 and np.isnan(off).mean() < 0.5 and np.nanpercentile(off, 90) <= 1.0:
                out.append({"src": [int(i)], "code": "S", "from": float(x.min()), "to": float(x.max())})
    return out


def nearest_box(found, slack=30):
    """The outline that covers the stop or lies nearest to it, if within ``slack`` metres. -> (box, metres away)"""
    gap = [max(b["from"], -b["to"], 0.0) for b in found]
    return (found[int(np.argmin(gap))], min(gap)) if found and min(gap) <= slack else None


def count_lanes(cross, left, right, two_way, long_enough, skip=(), first=-25, last=5):
    """Lanes in the bus's direction near the stop: strips between the left edge and the centre line or median.
    -> (most common count over the stations, share of stations with it, median width of all lanes together in metres)

    E and F are centre lines by definition; H (double white) is one only on a two-way road, K (zigzag) likewise.
    """
    keep = (cross["q"] >= first) & (cross["q"] <= last) & ~np.isin(cross["src"], list(skip)); q, d, code = (cross[n][keep] for n in ("q", "d", "code"))
    mid = np.isin(code, ["E", "F", "H", "K"] if two_way else ["E", "F"]) & long_enough[cross["src"][keep].astype(int)]
    split = np.isin(code, list(LANE_CODES) + ([] if two_way else ["H", "K"])); counts, wide = [], []
    for x in range(first, last + 1):
        L, R = left[x - LO], right[x - LO]
        if np.isnan(L):
            continue
        c = d[(q == x) & mid]; c = c[(c < L - 2.3) & (c > (R + 1.5 if not np.isnan(R) else -np.inf))]
        if len(c):
            lim = c.max()
        elif np.isnan(R) or (two_way and L - R > 5.5):
            continue                                       # two-way road without a visible centre line
        else:
            lim = R
        c = np.sort(d[(q == x) & split]); c = c[(c < L - 1.8) & (c > lim + 1.8)]
        counts.append(1 + (len(c) > 0) + int((np.diff(c) > 1.5).sum())); wide.append(L - lim)
    if len(counts) < 5:
        return np.nan, np.nan, np.nan
    v, n = np.unique(counts, return_counts=True); i = int(np.argmax(n))
    return int(v[i]), float(n[i] / n.sum()), float(np.median(wide))


def bus_lane(cross, left, skip=(), window=BUS_LANE_WINDOW):
    """Bus lane beside the left edge: its kind at the stop, solid or broken there, where it starts and ends.

    Codes L, Q, Q1 (solid) and A1, A3, A6, Q2 (broken: other traffic may enter to turn), 2.3 to 5.4 m from the left edge. A3 alone,
    the guide line for traffic from a side road, is not taken for a bus lane.
    A full-day lane is drawn as a yellow line and a red one side by side, so a red line decides.
    The same code L is also used for bus boxes and for the yellow band on the platform kerb; those are left out.
    """
    out = {"bus_lane": "none", "bus_lane_line": "", "bus_lane_starts_m": np.nan, "bus_lane_ends_m": np.nan}
    off = left[cross["q"] - LO] - cross["d"]
    keep = np.isin(cross["code"], [*BUS_LANE, GUIDE]) & ~np.isin(cross["src"], list(skip)) & (off >= 2.3) & (off <= 5.4)
    own, n = np.unique(cross["src"][keep], return_counts=True)       # lines that run beside the left edge for 8 m or more
    keep = np.isin(cross["src"], own[n >= 8]); q, code = cross["q"][keep], cross["code"][keep]; i = np.unique(q)
    if not len(i):
        return out
    cut = np.flatnonzero(np.diff(i) > 15); runs = [(int(a), int(b)) for a, b in zip(i[np.r_[0, cut + 1]], i[np.r_[cut, len(i) - 1]]) if b - a >= 8]
    runs = [(a, b) for a, b in runs if (code[(q >= a) & (q <= b)] != GUIDE).any()]
    gap = [max(a, -12 - b, 0) for a, b in runs]
    if not runs or min(gap) > window:
        return out
    a, b = runs[int(np.argmin(gap))]; on = (q >= a) & (q <= b); red = np.array([BUS_LANE.get(c) == "full-day" for c in code[on]])
    kind = "full-day" if len(np.unique(q[on][red])) >= 0.3 * len(np.unique(q[on])) else "normal"
    if min(gap) <= 3:
        here = code[on & (q >= -15) & (q <= 3)]; here = here if len(here) else code[on]
        out.update(bus_lane=kind, bus_lane_line="broken" if np.isin(here, list(BROKEN)).mean() > 0.5 else "solid")
    else:
        out["bus_lane"] = "nearby: " + kind
    if abs(a) <= window:
        out["bus_lane_starts_m"] = a
    if abs(b) <= window:
        out["bus_lane_ends_m"] = b
    return out


def mouth_line(ctx, site):
    """Broken white line A (edge of the carriageway beside a lay-by or bus bay) that leaves the kerb before the stop and
    meets it again after it. Independent evidence for a bay: the kerb test does not use it. -> its offsets per station
    (NaN elsewhere), or None"""
    src, s, d = site.lines; left = bridge(site.kerbs["left"], 60)
    for i in np.unique(src):
        if ctx.mark.code[i] == "A":
            m = src == i; x, y = s[m], d[m]; ok = (x > LO) & (x < HI)
            if ok.sum() < 10 or x[ok].min() > 0 or x[ok].max() < -12:
                continue
            q = np.round(x[ok]).astype(int); off = left[q - LO] - y[ok]; near = off[(q >= -15) & (q <= 3)]
            a, b = off[q <= q.min() + 3], off[q >= q.max() - 3]
            if len(near) and np.nanmedian(near) >= 2.0 and np.nanmin(np.abs(a), initial=9) <= 1.5 and np.nanmin(np.abs(b), initial=9) <= 1.5:
                j = np.argsort(x[ok]); return np.interp(STN, x[ok][j], y[ok][j], left=np.nan, right=np.nan)
    return None


def give_way(ctx, site, left, strip, first=-30, last=70):
    """Give-way-to-buses marks beside the stop: yellow box Y and double line D1 (code meanings: GIS Data Hub specification
    V2.9). They lie in the lane next to the bus: the first one beside a bay, the second one beside a bus that stops in
    the first. So the middle of the mark is at most 6.5 m from the left edge and within the ``strip`` of lanes in the bus's
    direction. -> [(source line, code, from, to)]"""
    src, s, d = site.lines; out = []; reach = min(6.5, strip + 0.5) if strip == strip else 5.0
    for i in np.unique(src):
        c = ctx.mark.code[i]
        if c not in ("Y", "D1"):
            continue
        m = src == i; x, y = float(np.mean(s[m])), float(np.mean(d[m]))
        if first <= x <= last and -1.0 <= left[int(round(x)) - LO] - y <= reach:
            out.append((int(i), c, float(s[m].min()), float(s[m].max())))
    return out


# ============================================================ along the road
def across(ctx, site):
    """Lines painted across the bus's half of the road within LONG metres: [(s, code)], stop lines and crossings."""
    F = Frame(smooth_line(site.path, step=8.0), site.pt); two = ctx.roads.tags[ctx.roads.w[site.m["edge"]]]["two_way"]
    src, s, d, _ = ctx.cross.near(F, 14); out = []
    if not len(src):
        return out
    g = pd.DataFrame({"i": src, "s": s, "d": d}).groupby("i"); lo, hi = g.min(), g.max()
    for i, s0, s1, d0, d1 in zip(lo.index, lo.s, hi.s, lo.d, hi.d):
        mid = (d0 + d1) / 2
        if d1 - d0 >= 2.4 and s1 - s0 <= 0.6 * (d1 - d0) and ((0.5 if two else -7) <= mid <= 9 or ctx.cross.code[i] in ("A4", "A8")):
            out.append((float((s0 + s1) / 2), ctx.cross.code[i]))
    return sorted(out)


def along(ctx, site):
    """Next and previous signal, stop line and junction, and the nearest crossing, in metres from the stop.

    signal_ahead_m    to the painted stop line of the next signal (or OSM's signal where no line is found)
    signal_behind_m   back to the nearest sign of the last signal: usually the dotted crossing at the junction's exit
    stop_line_*_m     to the nearest line painted across the bus's lanes, signalled or not
    _approach_*       to the stop line of the bus's approach to that signal (for beside_junction only)
    """
    r = ctx.roads; res = {}; painted = across(ctx, site)
    dots = np.array([s for s, c in painted if c in ("A4", "A8")]); lines = np.array([s for s, c in painted if c in ("J", "M")])
    for key, sign in (("ahead", 1), ("behind", -1)):
        met = getattr(site, key); osm = np.array([s for s, n, _ in met if n in r.signal]); joint = np.array([s for s, n, _ in met if r.arms(n) >= 3])
        x = np.sort(lines[lines * sign > 1] * sign); dot = np.sort(dots[dots * sign > 1] * sign)
        # a stop line belongs to a signal when dotted crossing lines follow within 15 m or OSM has a signal within 30 m
        own = np.array([v for v in x if ((dots - sign * v > -2) & (dots - sign * v < 15)).any() or (np.abs(osm - v) < 30).any()])
        lta = np.sort(np.r_[own, dot]); a, b = lta[0] if len(lta) else np.nan, osm[0] if len(osm) else np.nan
        both = len(lta) and len(osm) and np.abs(lta[:, None] - osm[None])[:, osm <= np.fmin(a, b) + 30].min(initial=99) <= 30
        near = a if both or np.isnan(b) else np.fmin(a, b)
        res[f"signal_{key}_m"] = float(near); res[f"signal_{key}_seen"] = "" if np.isnan(near) else "LTA+OSM" if both else "LTA" if near == a else "OSM"
        res[f"signal_{key}_at"] = "" if np.isnan(near) else "junction" if len(joint) and np.abs(joint - near).min() <= 40 else "crossing only"
        res[f"stop_line_{key}_m"] = float(x[0]) if len(x) else np.nan; res[f"_approach_{key}"] = float(own[0]) if len(own) else np.nan
        res[f"junction_{key}_m"] = float(joint[0]) if len(joint) else np.nan
    found = [(sign * s, r.crossing[n]) for key, sign in (("ahead", 1), ("behind", -1)) for s, n, _ in getattr(site, key)
             if r.crossing.get(n, "unmarked") != "unmarked"] + [(float(s), "signals") for s in dots]
    at, kind = min(found, key=lambda t: abs(t[0]), default=(np.nan, ""))
    if kind == "marked" and any(k == "signals" and abs(s - at) <= 8 for s, k in found):
        kind = "signals"
    res["crossing_m"], res["crossing_type"] = at, kind
    return res


def beside_junction(a):
    """Position against signalled junctions, by distance to the stop line of the bus's approach, 75 m each way (HCM 2000).
    Where that line is not found within 60 m of the signal, the distance to the signal itself is used."""
    def near(k):
        d, line = a[f"signal_{k}_m"], a[f"_approach_{k}"]
        return a[f"signal_{k}_at"] == "junction" and (line if -5 <= line - d <= 60 else d) <= NEAR_JUNCTION
    b, f = near("ahead"), near("behind")
    return "between two" if b and f else "just before" if b else "just after" if f else "not near"


COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def compass(deg):
    return COMPASS[int(((deg % 360) + 22.5) // 45) % 8]


def shelter(roof):
    """BUS_ROOF_N: a number (B01...) is painted on a shelter's roof. NIL and NA mean no number was recorded, which is
    not proof of no shelter. 0, UNK and blanks mean the field was not filled in."""
    v = str(roof or "").strip().upper().split()
    v = v[0] if v else ""
    return "unknown" if v in ("", "0", "UNK", "NONE", "NAN") else "no number" if v in ("NIL", "NA") else "yes"


# ============================================================ data and table
class Context:
    """All layers in memory. ``db`` is only read (stop sequences, road names, OpenStreetMap stop nodes)."""

    def __init__(self, geo, db, osm, cache=ROOT / "data" / "processed"):
        import duckdb
        import geopandas as gpd
        from pyproj import Transformer
        one = lambda pattern: next(iter(sorted(Path(geo).glob(pattern))))
        self.roads = Roads(*read_osm(osm, cache))
        kerb = gpd.read_file(one("KerbLine/**/KerbLine.shp"), columns=[]).geometry.values
        kerb = np.asarray(kerb); self.kerb = Layer(kerb[~small_islands(kerb)])
        m = gpd.read_file(one("LaneMarking/**/LaneMarking.shp"), columns=["TYP_CD"]); g, c = np.asarray(m.geometry.values), m.TYP_CD.to_numpy()
        self.mark = Layer(g, c); length = shapely.length(g); self.mark_long = length >= 8
        x = np.isin(c, ["J", "M", "D", "A4", "A8"]) & (length < 60); self.cross = Layer(g[x], c[x])
        self.stops = gpd.read_file(one("BusStopLocation/**/BusStop.shp")); self.stops["stop"] = self.stops.BUS_STOP_N.str.strip()
        self.lta = {k: np.array([p.x, p.y]) for k, p in zip(self.stops.stop, self.stops.geometry)}
        self.stop_codes = list(self.lta); self.stop_tree = shapely.STRtree(shapely.points(np.array(list(self.lta.values()))))
        con = duckdb.connect(str(db), read_only=True)
        t = con.execute("select BusStopCode, RoadName, Description, Latitude, Longitude, osm_lat, osm_lon, shelter from stops").df()
        r = con.execute("select ServiceNo, Direction, StopSequence, BusStopCode from bus_routes order by 1, 2, 3").df(); con.close()
        tr = Transformer.from_crs(4326, 3414, always_xy=True)
        xy = np.c_[tr.transform(t.Longitude.values, t.Latitude.values)]; o = np.c_[tr.transform(t.osm_lon.fillna(0).values, t.osm_lat.fillna(0).values)]
        self.osm = {k: p for k, p, ok in zip(t.BusStopCode, o, t.osm_lat.notna()) if ok}
        self.raw_road = dict(zip(t.BusStopCode, t.RoadName)); self.road_name = {k: norm_road(v) for k, v in self.raw_road.items() if v}
        self.osm_shelter = {k: v for k, v in zip(t.BusStopCode, t.shelter) if v}
        self.ways = route_directions(r, {**dict(zip(t.BusStopCode, xy)), **self.lta})


def route_directions(r, pos):
    """Unit vectors previous stop -> stop and stop -> next stop over all services, per stop."""
    g = r.groupby(["ServiceNo", "Direction"]).BusStopCode; out = {}
    for here, prev, nxt in set(zip(r.BusStopCode, g.shift(1).fillna(""), g.shift(-1).fillna(""))):
        for a, b in ((prev, here), (here, nxt)):
            if a in pos and b in pos:
                v = np.subtract(pos[b], pos[a]); n = np.hypot(*v)
                if n > 1:
                    out.setdefault(here, []).append(v / n)
    return out


def tagged_lanes(tag):
    """Lanes in one direction according to OpenStreetMap, or NaN."""
    n = tag.get("lanes:forward") if tag["two_way"] else tag.get("lanes")
    if n is None and tag["two_way"] and str(tag.get("lanes", "")).isdigit():
        n = str(max(int(tag["lanes"]) // 2, 1))
    return int(n) if str(n).isdigit() and int(n) > 0 else np.nan


def describe(ctx, code):
    """One output row (a dict) for a stop code, plus the claims on painted boxes to be settled between stops."""
    row = {"stop": code}; site, info = locate(ctx, code); row.update(info)
    if site is None:
        return {**row, "status": "no road within 45 m"}, []
    m, r = site.m, ctx.roads; way = r.w[m["edge"]]; tag = r.tags[way]; h = site.frame.heading(); osm_lanes = tagged_lanes(tag)
    row.update(x=float(site.pt[0]), y=float(site.pt[1]), osm_road=tag.get("name", ""), osm_way=r.way_id[way], road_class=tag["highway"],
               two_way=bool(tag["two_way"]), heading_deg=round(h, 1), heading=compass(h), side=compass(h - 90), route_cos=m["agree"],
               same_name=m["same_name"], osm_lanes=osm_lanes, lanes=osm_lanes, lanes_from="OSM tag" if osm_lanes == osm_lanes else "",
               osm_bus_lane=tag.get("busway:left") == "lane" or "lanes:bus" in tag or "designated" in str(tag.get("bus:lanes", "")))
    road = along(ctx, site); row.update({k: v for k, v in road.items() if k[0] != "_"}); row["junction_position"] = beside_junction(road)
    if site.measure(ctx).sb["kerb_type"] == "unknown":
        return {**row, "status": "no kerb line at the stop", "kerb_type": "unknown"}, []
    row.update({k: v for k, v in site.sb.items() if k not in ("depth", "mouth", "flat", "step_before_m", "step_after_m")})
    near = site.kerbs["left"][-8 - LO:5 - LO]
    row["pole_to_kerb_m"] = float(site.d_pole - np.nanmedian(near)) if not np.isnan(near).all() else np.nan
    row["kerb_seen"] = float(1 - np.isnan(site.kerbs["left"][-60 - LO:51 - LO]).mean())
    edge = left_edge(site); skip = [i for z in site.boxes for i in z["src"]]; mouth = mouth_line(ctx, site)
    if mouth is not None and site.sb["kerb_type"] != "bay":
        edge = np.fmin(edge, mouth)                        # LTA's line A is the edge of the carriageway, whatever the kerb does
    n, _, strip = count_lanes(site.cross, edge, bridge(site.kerbs["right"], 60), tag["two_way"], ctx.mark_long, skip)
    row.update(lanes_marked=n, strip_m=strip)
    # over 5.5 m without any lane line, or over 7 m a lane: a line is missing from the layer; one lane where OSM has three or
    # more: the strip is cut short by a lane line coded as centre line or by lines of a viaduct. Both times take OSM's number.
    if n == n and not (osm_lanes == osm_lanes and (strip / n > (5.5 if n == 1 else 7.0) or n == 1 and osm_lanes >= 3)):
        row.update(lanes=n, lanes_from="LTA markings")
    row.update(bus_lane(site.cross, edge, skip)); row["mouth_line"] = "no" if mouth is None else "yes"
    claims = []
    band = kerb_bands(ctx.mark.code, site.lines, bridge(site.kerbs["left"], 60))
    for kind, pick in (("S", nearest_box([z for z in site.boxes if z["code"] == "S"])), ("other", nearest_box([z for z in site.boxes if z["code"] != "S"])),
                       ("band", nearest_box(band))):
        if pick:
            z, gap = pick; claims.append((kind, min(z["src"]), code, gap, z["code"], z["from"], z["to"]))
    for i, c, a, b in give_way(ctx, site, edge, strip):
        claims.append((c, i, code, abs(a - 7), c, a, b))
    return {**row, "status": "ok"}, claims


def settle(rows, claims):
    """A painted box belongs to one stop: the one it lies nearest to. Writes the box columns."""
    t = pd.DataFrame(rows).set_index("stop", drop=False)
    for c in ("bus_zone", "bus_zone_other_code", "give_way_box", "give_way_line"):
        t[c] = "" if c == "bus_zone_other_code" else np.where(t.status.eq("ok"), "no", "unknown")
    for c in ("bus_zone_m", "bus_zone_from_m", "bus_zone_to_m", "bus_zone_kerb_m", "bus_zone_other_m", "give_way_box_from_m"):
        t[c] = np.nan
    c = pd.DataFrame(claims, columns=["kind", "line", "stop", "gap", "code", "from", "to"])
    c = c.sort_values(["kind", "line", "gap", "stop"]).drop_duplicates(["kind", "line"]).sort_values(["kind", "stop", "gap"]).drop_duplicates(["kind", "stop"])
    for x in c.itertuples(index=False):
        k, line, stop, gap, code, a, b = x
        if k == "S":
            t.loc[stop, ["bus_zone", "bus_zone_m", "bus_zone_from_m", "bus_zone_to_m"]] = ["yes", b - a, a, b]
        elif k == "band":
            t.loc[stop, "bus_zone_kerb_m"] = b - a
        elif k == "other":
            t.loc[stop, ["bus_zone_other_code", "bus_zone_other_m"]] = [code, b - a]
        elif k == "Y":
            t.loc[stop, ["give_way_box", "give_way_box_from_m"]] = ["yes", a]
        else:
            t.loc[stop, "give_way_line"] = "yes"
    return t


def bay_size(straight):
    """Nearest LTA standard by length of the straight part: 18, 32 or 46 m; half-way points 25 and 39 m."""
    return "" if np.isnan(straight) else "shorter" if straight < 12 else "single" if straight < 25 else "double" if straight < 39 else \
        "triple" if straight <= 53 else "longer"


def paint_check(kerb, mouth, box, yellow):
    """Do LTA's painted lines say the same as the kerb? A broken white line across the mouth or a bus priority box belongs to
    a bay; a yellow outline is LTA's marking for a stop without a bay (drawing SDRE14/11/BUS1)."""
    bay, flat = mouth == "yes" or box == "yes", bool(yellow)
    if kerb not in ("bay", "in-lane") or bay == flat:
        return "" if kerb not in ("bay", "in-lane") else "mixed" if bay else "no paint"
    return "agrees" if bay == (kerb == "bay") else "conflicts"


def stop_form(kerb, mouth, box, yellow):
    """Best reading of the stop from the kerb and LTA's paint together, and what it rests on."""
    bay, flat = mouth == "yes" or box == "yes", bool(yellow); paint = "bay" if bay and not flat else "in-lane" if flat and not bay else ""
    if kerb in ("bay", "in-lane"):
        return (kerb, "kerb and paint") if paint == kerb else (kerb, "kerb only") if not paint else ("unclear", "kerb and paint disagree")
    return (paint, "paint only") if paint else ("unclear", "no kerb line and no paint" if kerb == "unknown" else "kerb unclear and no paint")


# Column: (meaning, unit). The table has exactly these columns in this order; distances along the road are measured from
# the position used for the stop, positive ahead of the bus.
COLUMNS = {
    "stop": ("LTA bus stop code", ""), "stop_name": ("name on the pole (LTA)", ""), "road_name": ("road name (LTA DataMall)", ""),
    "osm_road": ("name of the matched OpenStreetMap road", ""), "osm_way": ("OpenStreetMap way number", ""),
    "road_class": ("OpenStreetMap road class", ""), "two_way": ("both directions share one carriageway line in OpenStreetMap", ""),
    "side": ("side of the road on which the stop stands", "compass"), "heading": ("direction of travel at the stop", "compass"),
    "heading_deg": ("direction of travel at the stop, clockwise from north", "degrees"),
    "route_cos": ("agreement of that direction with previous stop -> stop -> next stop: 1 same way, -1 opposite", ""),
    "position_from": ("position used: LTA pole or OSM stop node", ""), "position_why": ("why the OSM node was used", ""),
    "osm_gap_m": ("distance between LTA's pole and the OSM stop node", "m"), "osm_along_m": ("the same along the road, OSM ahead positive", "m"),
    "osm_same_carriageway": ("both positions lead to the same carriageway and direction", ""),
    "x": ("position used, easting SVY21", "m"), "y": ("position used, northing SVY21", "m"),
    "pole_to_kerb_m": ("position used to the left kerb, positive behind the kerb", "m"), "status": ("ok, or why the kerb could not be read", ""),
    "stop_form": ("bay, in-lane or unclear: kerb and LTA's paint read together", ""), "form_basis": ("what stop_form rests on", ""),
    "kerb_type": ("bay, in-lane, unclear or unknown, from the kerb line alone (see set_back)", ""),
    "unclear_why": ("what the kerb does where kerb_type is unclear", ""),
    "set_back_m": ("set-back of the kerb held over 12 m at the stop", "m"), "deepest_m": ("deepest set-back of the bay", "m"),
    "straight_m": ("length of the straight part of the bay", "m"), "bay_size": ("nearest LTA standard: single 18, double 32, triple 46 m", ""),
    "taper_in_m": ("length of the taper into the bay", "m"), "taper_out_m": ("length of the taper out of the bay", "m"),
    "room_m": ("length set back by at least 2.6 m, the widest legal vehicle", "m"),
    "bay_from_m": ("where the bay is 1.5 m deep, before the stop", "m"), "bay_to_m": ("where the bay is 1.5 m deep, after the stop", "m"),
    "opens_from_side_road": ("the bay starts at a side road, without a taper", ""),
    "reference": ("what the set-back was measured against", ""), "kerb_seen": ("share of the kerb found from 60 m before to 50 m after the stop", ""),
    "mouth_line": ("broken white line A across the mouth of a bay (paint, not used for kerb_type)", ""),
    "paint_check": ("does the paint agree with kerb_type", ""),
    "lanes": ("lanes in the direction of travel at the stop, bay not counted", "lanes"), "lanes_from": ("source of lanes", ""),
    "lanes_marked": ("lanes counted from LTA's lane markings", "lanes"), "osm_lanes": ("lanes in this direction in OpenStreetMap", "lanes"),
    "strip_m": ("width of those lanes together", "m"),
    "bus_lane": ("bus lane beside the stop: none, normal, full-day, or nearby (within 100 m)", ""), "bus_lane_line": ("its line at the stop: solid or broken", ""),
    "bus_lane_starts_m": ("where the bus lane starts, if within 100 m", "m"), "bus_lane_ends_m": ("where the bus lane ends, if within 100 m", "m"),
    "osm_bus_lane": ("bus lane tagged in OpenStreetMap on the matched way", ""),
    "bus_zone": ("yellow bus zone outline in the road, code S, at the stop", ""), "bus_zone_m": ("length of that outline", "m"),
    "bus_zone_from_m": ("where it starts", "m"), "bus_zone_to_m": ("where it ends", "m"),
    "bus_zone_kerb_m": ("length of a line of code S along the kerb itself, mostly the back of a bay", "m"),
    "bus_zone_other_code": ("the same outline drawn with another yellow line code (G or L)", ""), "bus_zone_other_m": ("its length", "m"),
    "give_way_box": ("yellow box of the give-way-to-buses scheme, code Y", ""), "give_way_box_from_m": ("where that box starts", "m"),
    "give_way_line": ("give-way-to-buses lines, code D1", ""),
    "signal_ahead_m": ("to the next traffic signal: its painted stop line, or OSM's signal", "m"), "signal_ahead_at": ("junction or crossing only", ""),
    "signal_ahead_seen": ("source: LTA lines, OSM or both", ""), "stop_line_ahead_m": ("to the next line painted across the bus's lanes", "m"),
    "junction_ahead_m": ("to the next junction with a public road, signalled or not (OSM)", "m"),
    "signal_behind_m": ("back to the last traffic signal: the crossing at the junction exit, or the stop line", "m"),
    "signal_behind_at": ("junction or crossing only", ""), "signal_behind_seen": ("source: LTA lines, OSM or both", ""),
    "stop_line_behind_m": ("back to the last line painted across the bus's lanes", "m"), "junction_behind_m": ("back to the last junction with a public road (OSM)", "m"),
    "crossing_m": ("to the nearest marked pedestrian crossing, negative behind", "m"), "crossing_type": ("signals, zebra or marked", ""),
    "junction_position": ("just before, just after or between signalled junctions: stop line within 75 m", ""),
    "shelter": ("yes = roof number recorded; no number; unknown = field empty", ""), "roof_no": ("BUS_ROOF_N as published", ""),
    "osm_shelter": ("shelter tag in OpenStreetMap", ""), "service_type": ("SERVICE_TY as published", ""),
    "place": ("interchange or terminal (SERVICE_TY BI, BT, BD), or street", ""),
    "lta_x": ("LTA pole, easting SVY21", "m"), "lta_y": ("LTA pole, northing SVY21", "m"),
    "development": ("used to build the rules, not in the accuracy check", "")}


_CTX = None


def _start(args):
    global _CTX
    _CTX = Context(*args)


def _one(code):
    try:
        return describe(_CTX, code)
    except Exception as e:                                   # one odd stop must not lose the other 5,204
        return {"stop": code, "status": f"error: {type(e).__name__}: {e}"}, []


def build(geo, db, osm, cache=ROOT / "data" / "processed", codes=None, workers=1):
    ctx = Context(geo, db, osm, cache); codes = list(codes) if codes is not None else list(ctx.stops.stop)
    if workers > 1:
        with mp.get_context("spawn").Pool(workers, _start, ((geo, db, osm, cache),)) as pool:
            res = pool.map(_one, codes, chunksize=40)
    else:
        global _CTX
        _CTX = ctx; res = [_one(c) for c in codes]
    t = settle([r for r, _ in res], [c for _, cl in res for c in cl])
    s = ctx.stops.set_index("stop").reindex(t.index)
    t["stop_name"], t["roof_no"], t["service_type"] = s.LOC_DESC.fillna("").to_numpy(), s.BUS_ROOF_N.fillna("").to_numpy(), s.SERVICE_TY.to_numpy()
    t["shelter"] = [shelter(v) for v in s.BUS_ROOF_N]; t["osm_shelter"] = [ctx.osm_shelter.get(c, "") for c in t.index]
    t["road_name"] = [ctx.raw_road.get(c, "") for c in t.index]; t["lta_x"], t["lta_y"] = s.geometry.x.to_numpy(), s.geometry.y.to_numpy()
    t["development"] = [is_development(c) for c in t.index]
    return finish(t), ctx


def finish(t):
    """Derived columns, fixed order, one decimal for metres."""
    t = t.reindex(columns=[c for c in t.columns if c in COLUMNS] + [c for c in COLUMNS if c not in t.columns])
    t["kerb_type"] = t.kerb_type.fillna("unknown"); t["bay_size"] = [bay_size(v) if k == "bay" else "" for v, k in zip(t.straight_m.astype(float), t.kerb_type)]
    marks_ = [(k, m, b, z == "yes" or bool(o)) for k, m, b, z, o in zip(t.kerb_type, t.mouth_line, t.give_way_box, t.bus_zone, t.bus_zone_other_code.fillna(""))]
    t["paint_check"] = [paint_check(*v) for v in marks_]; t["stop_form"], t["form_basis"] = zip(*[stop_form(*v) for v in marks_])
    t["place"] = np.where(t.service_type.isin(["BI", "BT", "BD"]), "interchange or terminal", "street")
    for c, (_, unit) in COLUMNS.items():
        if unit in ("m", "degrees"):
            t[c] = t[c].astype(float).round(1)
        elif unit == "lanes":
            t[c] = t[c].astype(float).astype("Int64")
        elif t[c].map(type).isin([bool, np.bool_]).any():
            t[c] = [("yes" if v else "no") if isinstance(v, (bool, np.bool_)) else "" for v in t[c]]
    t["route_cos"], t["kerb_seen"] = t.route_cos.astype(float).round(2), t.kerb_seen.astype(float).round(2)
    return t[list(COLUMNS)]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--geo", default=ROOT / "data/raw/lta_geo"); p.add_argument("--db", default=ROOT / "data/processed/sgbus.duckdb")
    p.add_argument("--osm", default=ROOT / "data/raw/Singapore.osm.gz"); p.add_argument("--out", default=ROOT / "outputs/stops_geo.csv")
    p.add_argument("--workers", type=int, default=1, help="each needs about 1 GB"); a = p.parse_args(argv); t0 = time.time()
    t, _ = build(a.geo, a.db, a.osm, workers=a.workers)
    t.to_csv(a.out, index=False); print(f"{len(t):,} stops in {time.time() - t0:.0f} s -> {a.out}")
    print(t.status.value_counts().to_string()); print(t.kerb_type.value_counts().to_string())


if __name__ == "__main__":
    main()
