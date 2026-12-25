"""Planted bugs for the drawings of the stops: src/stop_plan.py, src/stop_plan_check.py and docs/stop_plan.js.

    python tests/mutate_stop_plan.py

Same method as tests/mutate.py, whose code it uses: each bug is written into the source, tests/test_stop_plan.py must then fail, and the
source is restored. Here the unmodified test file must pass first, not the whole suite. Node must be installed, or the bugs in the
drawing function would go unseen.
"""
import shutil
import sys

import mutate

FILES = ["test_stop_plan.py"]
PY, CK, JS = "stop_plan.py", "stop_plan_check.py", "docs/stop_plan.js"
MUTANTS = [
    # numbers of a record, turning
    (PY, "np.r_[q[:1], np.diff(q, axis=0)].ravel()]\n\n\ndef large", "np.r_[np.zeros((1, 2)), np.diff(q, axis=0)].ravel()]\n\n\ndef large"),
    (PY, "return None if len(q) < 2 else [int(v)", "return None if len(q) < 3 else [int(v)"),
    (PY, "left = np.array([-along[1], along[0]])", "left = np.array([along[1], -along[0]])"),
    (PY, "along = np.array([np.sin(h), np.cos(h)])", "along = np.array([np.cos(h), np.sin(h)])"),
    (PY, "np.stack([-h[..., 1], h[..., 0]], -1) * d", "np.stack([h[..., 1], -h[..., 0]], -1) * d"),
    # the strip and the lines cut to it
    (PY, "BEFORE, AFTER = 60.0, 180.0", "BEFORE, AFTER = 60.0, 150.0"),
    (PY, "LEFT, RIGHT = 10.0, 28.0", "LEFT, RIGHT = 28.0, 10.0"),
    (PY, "min(after, last + BEYOND)", "min(after, last)"),
    (PY, "p, q = points_at(frame, s, kerb_d + LEFT)", "p, q = points_at(frame, s, LEFT)"),
    (PY, "np.stack([q[:-1], q[1:], p[1:]], 1)]", "np.stack([q[:-1], p[1:], p[1:]], 1)]"),
    (PY, "np.where(out.h @ way > 0, 0.0, 1e3)", "0.0"),
    (PY, "if away[j] > 2.0:", "if False:"),
    (PY, "np.argsort((xy - far) @ (other - far), kind=\"stable\")", "np.arange(len(xy))"),
    (PY, 'if code not in ("A4", "A8") or', "if"),
    (PY, "return list(shapely.simplify(cut[shapely.length(cut) >= SHORT], FINE))", "return list(shapely.simplify(cut, FINE))"),
    (PY, "return list(shapely.simplify(cut[shapely.length(cut) >= SHORT], FINE))", "return list(shapely.simplify(cut[shapely.length(cut) >= SHORT], 1.0))"),
    (PY, "cut = cut[np.unique(shapely.to_wkb(shapely.normalize(cut)), return_index=True)[1]]; ", ""),
    (PY, "cut = shapely.get_parts(shapely.line_merge(shapely.multilinestrings(cut)))\n    return", "return"),
    # what a line is
    (PY, "np.ptp(d) >= 2.4 and np.ptp(s) <= 0.6 * np.ptp(d)", "np.ptp(d) >= 2.4"),
    (PY, "np.ptp(d) >= 2.4 and np.ptp(s) <= 0.6 * np.ptp(d)", "np.ptp(s) <= 0.6 * np.ptp(d)"),
    (PY, "new = sf.with_solid_crossings([(s, c) for s, c, _ in found])", "new = [(s, c) for s, c, _ in found]"),
    (PY, "<= PARALLEL and gap[0]", "<= 180 and gap[0]"),
    (PY, "CROSSING_WIDE = 15.0, (2.0, 6.0)", "CROSSING_WIDE = 15.0, (2.0, 8.0)"),
    (PY, 'or done.get(i) == "x" or c[i] in ("A4", "A8")', 'or done.get(i) == "x"'),
    (PY, "; own.update(on_other_roads(g, code, own))", ""),
    (PY, 'elif c == "J" and shapely.length(g[i]) > STOP_LINE:', 'elif c == "J" and shapely.length(g[i]) > 10 * STOP_LINE:'),
    (PY, "elif n in outline:", "elif n in outline and c == 'S':"),
    (PY, "np.percentile(off, 90) <= BAND_OFF)", "np.percentile(off, 90) <= 4 * BAND_OFF)"),
    (PY, '(c in ("S", "L") and short or', '(c in ("S", "L") or'),
    (PY, '(c in ("S", "L") and short or', '(c in ("S", "L", "G") and short or'),
    (PY, "elif long >= 5 and np.percentile(shapely.distance(points, kerb), 90) <= BAND_OFF and", "elif long >= 5 and"),
    (PY, "elif long >= 5 and np", "elif np"),
    (PY, "np.median(shapely.distance(points, red)) <= RED_BESIDE", "np.median(shapely.distance(points, red)) <= 3 * RED_BESIDE"),
    (PY, 'out[i] = "f" ', 'out[i] = "b" '),
    (PY, "max(shapely.distance(points[[0, -1]], box), default=9)", "min(shapely.distance(points[[0, -1]], box), default=9)"),
    (PY, 'out[yellow[~cross][outlines(g[yellow[~cross]], kerb)]] = "s"', 'out[yellow[~cross][outlines(g[yellow[~cross]], kerb) & (code[yellow[~cross]] == "L")]] = "s"'),
    (PY, 'out[yellow[cross]] = "n"', 'pass'),
    (PY, "short = shapely.length(geoms) <= BAND\n", "short = shapely.length(geoms) <= 99 * BAND\n"),
    (PY, "np.flatnonzero(short[:i] & (group[:i] == group[i]))", "np.flatnonzero(short[:i])"),
    (PY, "if shapely.crosses(geoms[i], geoms[j]) and all(", "if all("),
    (PY, "MIDDLE = 0.25 ", "MIDDLE = 0.5 "),
    (PY, "- 0.5) <= MIDDLE for k in (i, j)):", "- 0.5) <= MIDDLE for k in (i,)):"),
    (PY, "out |= shapely.within(geoms, shapely.buffer(shapely.convex_hull(shapely.multilinestrings([geoms[i], geoms[j]])), TOUCH))", "out[[i, j]] = True"),
    (PY, "square >= 1.2 and", "True and"),
    (PY, "and off.min() <= BAND_OFF and", "and"),
    (PY, "OUTLINE_OFF[0] <= np.percentile(off, 80)", "0 <= np.percentile(off, 80)"),
    (PY, "if not 8 <= long.sum() <= BAND:", "if not 8 <= long.sum() <= 9 * BAND:"),
    (PY, "group[group == group[i]] = group[j]", "pass"),
    (PY, 'out[(out != "") & (mark.level[number] != level)] = "o"', 'out[mark.level[number] != level] = "o"'),
    (PY, 'out[(out != "") & (mark.level[number] != level)] = "o"', "pass"),
    (PY, '"b": ("bus lane, yellow line", ("L", "A1", "A3"))', '"b": ("bus lane, yellow line", ("L", "A1"))'),
    # bay, bus, stop
    (PY, "np.r_[np.maximum(k, e)[ok], e[ok][::-1]]", "np.r_[np.maximum(k, e)[ok], k[ok][::-1]]"),
    (PY, 'if row.stop_form != "bay" or fact.front_m != fact.front_m', 'if fact.front_m != fact.front_m'),
    (PY, 'edge = sl.left_edge(site) if site.sb["kerb_type"] == "bay" else sl.mouth_line(ctx, site)', "edge = sl.left_edge(site)"),
    (PY, "front = float(min(b, max(0.0, a + BUS)))", "front = float(max(0.0, a + BUS))"),
    (PY, "front = float(min(b, max(0.0, a + BUS)))", "front = float(min(b, 0.0))"),
    (PY, "d[under].min() - 0.3", "d[under].max() - 0.3"),
    (PY, "d[under].min() - 0.3", "d[under].min() + 0.3"),
    (PY, "under = (s >= -BUS) & (s <= 0)", "under = (s >= -1) & (s <= 0)"),
    (PY, "np.clip(lean, -LEAN, LEAN)", "lean"),
    (PY, "if beside.sum() >= 6:", "if False:"),
    (PY, "np.degrees(np.arctan2(way[1], way[0]))", "90 + np.degrees(np.arctan2(way[1], way[0]))"),
    (PY, 'elif row.stop_form == "unclear" and near:', "elif near:"),
    (PY, 'elif row.stop_form == "unclear" and near:', "elif False:"),
    (PY, "near = sl.nearest_box(site.boxes, 10)", "near = sl.nearest_box(site.boxes, 40)"),
    (PY, "BUS = 18.0", "BUS = 12.0"),
    (PY, "return s, d if fits else kerb + 1.0, fits", "return s, d, fits"),
    (PY, "POLE_FITS = (0.0, 6.0)", "POLE_FITS = (0.0, 60.0)"),
    (PY, "POLE_FITS = (0.0, 6.0)", "POLE_FITS = (-9.0, 6.0)"),
    (CK, "in ((-12, -0.5), (0.8, 12))", "in ((0.8, 12), (-12, -0.5))"),
    (PY, 'if row.position_from == "OSM" or not fits:', "if not fits:"),
    (PY, 'or turned > 0.06:', "or False:"),
    (PY, "> 0.06 or turned", "> 60 or turned"),
    # the steps
    (PY, 'pt = node[r.stop] if r.position_from == "OSM" else lta[r.stop]; b, f, way', 'pt = lta[r.stop] * 0; b, f, way'),
    (PY, "wrong += [r.stop] if way != int(r.osm_way) else []", "wrong += []"),
    (PY, "range(0, total, part)", "range(0, total - part, part)"),
    (PY, "row = src[hit]", "row = hit"),
    (PY, "src = np.flatnonzero(there)[src]", "src = src * 0"),
    (PY, 'if old.name not in groups:', "if False:"),
    (PY, 'return f"{stop[:3]}.json"', 'return f"{stop[:2]}.json"'),
    (PY, '(layout.status == "ok") & (layout.place == "street")', '(layout.status == "ok")'),
    # base map
    (PY, ">= SMALL_ISLAND]", ">= 0]"),
    (PY, "shapely.buffer(np.asarray(areas), 5.0)", "shapely.buffer(np.asarray(areas), 0.5)"),
    (PY, 'groups.setdefault(c, []).append(g)', 'groups.setdefault(1, []).append(g)'),
    (PY, "BRIDGE = 400.0", "BRIDGE = 9000.0"),
    # the check itself
    (CK, "n + xy[:, 0] * np.cos(a) + xy[:, 1] * np.sin(a)", "n + xy[:, 0] * np.cos(a) - xy[:, 1] * np.sin(a)"),
    (CK, "NEAR, EDGE = 0.25, 0.5", "NEAR, EDGE = 2.5, 0.5"),
    (CK, "code, raw = code[once], raw[once]", "pass"),
    (CK, "lost += gone.sum()", "lost += 0"),
    (CK, "shapely.difference(here, near(fits))", 'shapely.difference(here, near("".join(kind)))'),
    (CK, "return [total, lost, shapely.length(drawn), shapely.length(extra)], per", "return [total, lost, shapely.length(drawn), 0.0], per"),
    (CK, "gone, m = gone[~parking], m[~parking]", "pass"),
    # the drawing
    (JS, "x += numbers[i]; y += numbers[i + 1];", "x = numbers[i]; y = numbers[i + 1];"),
    (JS, "uy * t + ux * (d || 0)]", "uy * t - ux * (d || 0)]"),
    (JS, "i < p.length - 2 && s[i + 1] < where", "i < p.length - 2 && s[i] < where - 1e9"),
    (JS, "Y = y => pad + (high - y) * scale", "Y = y => pad + (y - box[1]) * scale"),
    (JS, "BUS_LONG = 18, BUS_WIDE = 2.55", "BUS_LONG = 12, BUS_WIDE = 2.55"),
    (JS, "y - uy * s - ux * w]", "y - uy * s + ux * w]"),
    (JS, "m = bar(scale), long = m * scale", "m = bar(scale), long = 100"),
    (JS, "from: Math.max(x.from, a), to: Math.min(x.to, b)", "from: Math.max(0, a), to: Math.min(x.to, b)"),
    (JS, "(12 + i * ROW) / scale", "12 / scale"),
    (JS, "turn > 0 ? [p, q, r] : [p, r, q]", "[p, q, r]"),
    (JS, "BOX_WIDE = 3,", "BOX_WIDE = 1,"),
    (JS, "on = front - record.bus[0]", "on = 0"),
    (JS, "if (bend < 0 && left > 0) {", "if (left > 0) {"),
    (JS, "if (bend > 0 && right < 0) {", "if (false) {"),
    (JS, "if (right < 0) add(c, r, v); else {", "add(c, r, v); if (false) {"),
    (JS, "if (!fits) y += 20;", ""),
    (JS, "+ 76 < W", "+ 60 < W"),
    (JS, "end(r.to, r.x.to <= b)", "end(r.to, true)"),
    (JS, "const past = r.x.to > b ?", "const past = r.x.to > 1e9 ?"),
    (JS, 'kind = r.x.asked ? " asked" : ""', 'kind = ""'),
    (JS, "a = Math.max(a, way.first); b = Math.min(b, way.last);", ""),
    (JS, "b = Math.max(b, x.from + 18, x.to + 18);", ""),
    (JS, "a = number(options.from) ? options.from : a;", ""),
    (JS, 'replace(/[&<>"\']/g', "replace(/[&>\"']/g"),
    (JS, 'escape(text(record, options)) + "</desc>', 'text(record, options) + "</desc>'),
    (JS, "Math.min(p[0], q[0]) < box[2]", "true"),
    (JS, "if (options.bus === false || !record.bus) return [];", "if (!record.bus) return [];"),
    (JS, "if (Array.isArray(options.bus)) return options.bus.filter(number);", ""),
    (JS, '(theme ? "" : "@media', '(theme !== "x" ? "" : "@media'),
    (JS, 'theme === "dark" ? DARK : LIGHT', 'theme === "dark" ? LIGHT : LIGHT'),
    (JS, 'w: "#6c7a86", c: "#6c7a86"', 'w: "#a6b1ba", c: "#6c7a86"'),
    (JS, "nx = Math.cos(h), ny = -Math.sin(h)", "nx = Math.cos(h), ny = Math.sin(h)"),
    (JS, "if (record.bay) out.push(\"The stop is a bay", "if (true) out.push(\"The stop is a bay"),
    (JS, "if (options.key !== false) {", "if (true) {"),
    (JS, "String(stop).slice(0, 3)", "String(+stop).slice(0, 3)"),
    (JS, "Math.max(240, options.width || 720)", "Math.max(240, 720)"),
]

if __name__ == "__main__":
    if not shutil.which("node"):
        sys.exit("Node is not installed")
    run = mutate.pytest_result
    mutate.MUTANTS = [(*m, FILES) for m in MUTANTS]; mutate.pytest_result = lambda *a, files=None, **k: run(*a, files=files or FILES, **k)
    try:
        sys.exit(mutate.main())
    except mutate.HarnessError as exc:
        print(f"HARNESS ERROR: {exc}", file=sys.stderr); sys.exit(2)
