"""Planted bugs for the page of the stop screen: src/stop_page.py, src/stop_visits.py and docs/stops.js.

    python tests/mutate_stop_page.py

Same method as tests/mutate.py, whose code it uses: each bug is written into the source, tests/test_stop_page.py or tests/test_stop_visits.py must
then fail, and the source is restored. The unmodified two files must pass first, not the whole suite. Node must be installed.
"""
import shutil
import sys

import mutate

FILES = ["test_stop_page.py", "test_stop_visits.py"]
PG, SV, JS, SS = "stop_page.py", "stop_visits.py", "docs/stops.js", "stop_screen.py"
MUTANTS = [
    # the visits
    (SV, 'if len(found) != 1:', 'if not found:'), (SV, 'r["stop"].zfill(5)', 'r["stop"]'), (SV, 'if not 0 <= v < 1e5:', 'if not -9 <= v < 1e5:'), (SV, '        v = -1.0\n', '        v = 0.0\n'), (SV, 'if list(t.columns) != COLUMNS:', 'if set(t.columns) != set(COLUMNS):'),
    (SV, 'if stops is not None and r["stop"] not in stops:', 'if False:'), (SV, 'and r[k] > r["buses_came"]:', 'and r[k] >= r["buses_came"]:'), (SV, 'and r[k] > r["buses_came"]:', 'and False:'), (SV, 'if r[f"answer_{i}"] not in ANSWERS:', 'if False:'), (SV, 'not in ("", *checks):', 'not in ("", *checks, "weather"):'),
    (SV, 'enumerate(t.to_dict("records"), 2)', 'enumerate(t.to_dict("records"), 1)'), (SV, 'for k in ("waited_to_pull_out", "could_not_enter"):', 'for k in ("waited_to_pull_out",):'),
    (SV, '(DIFFERS, "There is a give-way box', '(AGREES, "There is a give-way box'), (SV, 'if row.no_help_out == ss.YES:', 'if True:'), (SV, 'if row.near_signals == ss.YES:', 'if row.near_signals != ss.NO:'), (SV, 'if row.too_short == ss.YES:', 'if row.too_short != ss.NO:'), (SV, 'if row.slow_no_bus_lane == ss.YES:', 'if True:'),
    (SV, 'AGREES if paced < need else DIFFERS', 'AGREES if paced <= need else DIFFERS'), (SV, 'if look("junction")[0] == "no":', 'if look("junction")[0] == "nothing":'), (SV, 'paced is not None and row.gap_to_signals_m >= 0', 'paced is not None'), (SV, 'AGREES if places < row.asks_for_buses else DIFFERS', 'AGREES if places <= row.asks_for_buses else DIFFERS'),
    (SV, 'if queue not in ("yes", "no"):', 'if False:'), (SV, 'elif lane == "no":', 'elif lane != "yes":'), (SV, 'v["screen"] not in ("", current)', 'v["screen"] != current'), (SV, 'len({v["stop"] for v in out})', 'len(out)'), (SV, 'key=lambda v: (v["stop"], v["visited_on"], v["start_time"])', 'key=lambda v: v["stop"]'),
    (SV, 'ss.sha(table)[:12]', '"x"'), (SV, r'(?:^| )[1-9]\. (?=[A-Z])', r'(?:^| )[1-9]\. '), (SS, 'read(path).stop.nunique()', 'read(path).stop.nunique() + 1'),
    # sentences and reasons
    (PG, 'assert parts[0] == "", text', 'pass'), (PG, 'ss.capital(v)] for n, v', 'v] for n, v'), (PG, 'but[m][len(general):].strip()', 'but[m]'), (PG, 'if r.stop_form == "in-lane":\n            return "Buses stop', 'if False:\n            return "Buses stop'), (PG, 'YES in (r.give_way_box, r.give_way_line)', 'r.give_way_box == YES'),
    (PG, '("a bus lane", ss.has_bus_lane(r)), ', ''), (PG, '("a yellow box", r.exit_box == YES)', '("a yellow box", False)'), (PG, 'if not ss.known(r.junction_gap_m):', 'if False:'), (PG, '[0 if ss.turns_right(r) else 1][-1]', '[1][-1]'), (PG, '[0 if ss.turns_right(r) else 1][-1]', '[0 if ss.turns_right(r) else 1][0]'),
    (PG, 'if r.stop_form != "in-lane" else " by our estimate', 'if True else " by our estimate'), (PG, "'straight part of the bay' if r.stop_form == 'bay' else 'yellow outline'", "'straight part of the bay'"), (PG, 'math.floor(10 * (r.speed_night_kmh - r.speed_am_kmh)) / 10', 'round(r.speed_night_kmh - r.speed_am_kmh, 1)'),
    (PG, 'if slower <= 0:', 'if slower < 0:'), (PG, 'if slower >= R["slow_by"] else', 'if False else'), (PG, 'if ss.has_bus_lane(r):\n        return "There is', 'if False:\n        return "There is'), (PG, 'r.lanes < R["slow_lanes"]', 'r.lanes <= R["slow_lanes"]'),
    # the drawing
    (PG, 'add(front - taper, front, f"way out', 'add(front, front + taper, f"way out'), (PG, "{'' if lane else ', no bus lane'}", ", no bus lane"), (PG, 'if answers["no_help_out"] == YES and taper:', 'if taper:'), (PG, 'need = by_right if ss.turns_right(r) else by_other', 'need = by_other'), (PG, 'if r.signals_by_eye == "cannot tell":', 'if False:'),
    (PG, 'if r.signal_gap_m > 0 else None', 'if True else None'), (PG, 'r.junction_seen == "OSM" and r.signals_by_eye != "junction"', 'r.junction_seen == "OSM"'), (PG, 'r.junction_seen == "OSM" and r.signals_by_eye != "junction"', 'False'), (PG, 'add(front + gap, front, f"{past(r)}', 'add(front, front - gap, f"{past(r)}'),
    (PG, 'add(front, front + need[0], f"LTA asks for {need[0]:.0f} m", 1)', 'add(front, front + need[0], f"LTA asks for {need[0]:.0f} m")'), (PG, 'add(front, front + need[0], f"LTA', 'add(0, need[0], f"LTA'), (PG, 'need if len(need) > 1 else by_right[-1:]', 'need'), (PG, "'or for' if i else", "'LTA asks for' if i else"),
    (PG, 'front - (taper if bay else 0.0) - r.room_m', 'front - r.room_m'), (PG, 'if r.room_m >= 1:', 'if True:'), (PG, 'if bay and want > places:', 'if want > places:'), (PG, 'if bay and want > places:', 'if bay:'), (PG, 'R[f"length_for_{want - 2}"]', 'R["length_for_2"]'), (PG, '- r.room_m) / 2', '- r.room_m) / 1'),
    (PG, 'if answers["too_short"] != NO and', 'if answers["too_short"] == YES and'), (PG, 'if answers["too_short"] != NO and', 'if answers["too_short"] != UNKNOWN and'), (PG, '!= NO and ss.known(r.room_m):', '!= NO:'), (PG, '"way out ends" if r.stop_form == "bay" else "stop ends"', '"way out ends"'), (PG, 'for kind in ("b", "f"):', 'for kind in ("b",):'), (PG, '< -40 and', '< 0 and'), (PG, '-150 < sum', '-999 < sum'), (PG, '>= 3:       #', '>= 1:       #'),
    (PG, 'list(accumulate(line[i::2]))', 'list(line[i::2])'),
    # list, index, cards, words of the page
    (PG, 'if ss.right_buses(r) > 0 else "no bus turns right in the peaks"', 'if ss.turns_right(r) else "no bus turns right in the peaks"'), (PG, 'if r.junction_gap_m >= 0 else f"', 'if True else f"'), (PG, 'w = [n if people else 1 for', 'w = [1 for'), (PG, 'key=lambda v: (-v[0], v[1])', 'key=lambda v: v[1]'), (PG, 'CATCHMENT|ISLANDS|', 'CATCHMENT|'),
    (PG, 'SURE[getattr(row, f"{p}_sure")], list_line', '"c", list_line'), (PG, 'int(getattr(row, f"{p}_rank"))', 'i + 1'), (PG, 'if answers[p] == YES]\n', 'if answers[p] != NO]\n'), (PG, 'round(row.lon * 1e5), round(row.lat * 1e5)', 'round(row.lat * 1e5), round(row.lon * 1e5)'), (PG, 'if not judged:\n            continue', 'if False:\n            continue'),
    (PG, 'or why_no(r, p, R))', 'or "")'), (PG, 'if answers["too_short"] == ESTIMATE else ""', 'if False else ""'), (PG, 'LANE_SEEN if lane and p == "no_help_out" else ""', 'LANE_SEEN if p == "no_help_out" else ""'), (PG, 'LANE_SEEN if lane and p == "no_help_out" else ""', 'LANE_SEEN if lane else ""'), (PG, '"seen": row.also_seen', '"seen": ""'), (PG, 'on_site.get(row.stop, [])', '[]'), (PG, 'if v not in ("", [], None)}', 'if v != ""}'), (PG, 'lane = answers["no_help_out"] == YES and', 'lane = False and'),
    (PG, '"No stop has been visited yet." if n == 0', '"No stop has been visited yet." if n <= 1'), (PG, 'return hashlib.sha256("\\n".join(', 'return hashlib.sha256("".join('), (PG, 't.replace("\\r\\n", "\\n") for t in texts', 't for t in texts'), (PG, 'return f"{stop[:3]}.json"', 'return f"{stop[:4]}.json"'),
    # HTML and data in the browser
    (JS, 'k instanceof Html ? k.text : escape(k)', 'k instanceof Html ? k.text : String(k)'), (JS, '\'="\' + escape(v) + \'"\'', '\'="\' + v + \'"\''), (JS, 'replace(/[&<>"\']/g', 'replace(/[&<>]/g'), (JS, 'v !== null && v !== undefined && v !== false)', 'v)'), (JS, 'v === true ? " " + k :', 'false ? " " + k :'), (JS, "k !== null && k !== undefined && k !== false && k !== \"\"", "k"),
    (JS, r'/^#(visit=)?(\d{5})$/', r'/^#(visit=)?(\d{5})/'), (JS, 'm[1] ? "visit" : "card"', '"card"'), (JS, 'stop.slice(0, 3) + ".json"', '+stop.slice(0, 3) + ".json"'), (JS, 'lon: v[3] / 1e5, lat: v[4] / 1e5', 'lon: v[4] / 1e5, lat: v[3] / 1e5'), (JS, 'index.left_out[v[6]]', 'index.left_out[0]'),
    (JS, 's.buses > o.many', 's.buses >= o.many'), (JS, 'f.sure === "c")', 'f.sure !== "d")'), (JS, 'flagOf(a, o.problem).rank - flagOf(b, o.problem).rank', 'flagOf(b, o.problem).rank - flagOf(a, o.problem).rank'), (JS, 'stops.filter(s => s.stop.startsWith(q))', 'stops.filter(s => s.stop.includes(q.slice(1)))'), (JS, 'words.every(w =>', 'words.some(w =>'), (JS, 'have.some(v => v.startsWith(w))', 'have.some(v => v.includes(w))'),
    (JS, 'whole(b) - whole(a) || ', ''), (JS, 'b.flags.length - a.flags.length || ', ''), (JS, '.replace(/[^a-z0-9]+/g, " ")', ''), (JS, 'const PAGE = 25', 'const PAGE = 24'), (JS, 'list.slice(k * PAGE, (k + 1) * PAGE), title', 'list.slice(k, k + PAGE), title'), (JS, 'Math.min(Math.max(o.page, 0), pages - 1), part', 'Math.max(o.page, 0), part'), (JS, 'disabled: k === 0', 'disabled: false'), (JS, 'disabled: k === pages - 1', 'disabled: false'),
    (JS, '(o.clear && !o.many ? ". For this', '(o.clear ? ". For this'), (JS, 's.why ? "Not judged: "', 'false ? "Not judged: "'), (JS, '.replace(/^lTA/, "LTA") : s.flags', ' : s.flags'), (JS, '(k * PAGE + part.length)', '((k + 1) * PAGE)'), (JS, 'n < 0.75 ?', 'n <= 0.75 ?'), (JS, 'n < 1.5 ?', 'n <= 1.5 ?'),
    # card and form
    (JS, 'n: ["No flag", "no"]', 'n: ["Flag", "no"]'), (JS, 'f ? f.sure : letter === "e" ? card.sure : ""', 'f ? f.sure : ""'), (JS, 'index.against[m[0]], m[2] ? " " + m[2] : ""', 'index.against[m[0]]'), (JS, 'h("p", null, card.why[i])', 'h("p", null, card.why[0])'), (JS, 'card.doubts ? h(', 'false ? h('), (JS, 'card.seen ? h(', 'false ? h('), (JS, 'open: !measures.length', 'open: true, x: 1'),
    (JS, '["No flag", "One of four', '["None", "One of four'), (JS, 'if (!card) return h("article"', 'if (false) return h("article"'), (JS, '?mlat=" + s.lat + "&mlon=" + s.lon', '?mlat=" + s.lon + "&mlon=" + s.lat'), (JS, 'agrees: "the street agrees. "', 'agrees: "the street differs. "'), (JS, 'v.older_screen ? h(', 'false ? h('), (JS, '.filter(x => x[0] !== null)', ''),
    (JS, 'checks[i - 1] ? checks[i - 1][0] : ""', 'checks[i] ? checks[i][0] : ""'), (JS, 'return v && v.stop === stop ? v : null;', 'return v;'), (JS, 'catch (e) { return false; } }\n  function kept', 'catch (e) { return true; } }\n  function kept'), (JS, 'catch (e) { return false; } }\n  /** All', 'catch (e) { return true; } }\n  /** All'), (JS, 'const begun = v => [...COUNTS, "start_time", "note"', 'const begun = v => [...COUNTS, "visited_on", "note"'), (JS, 'order(a) < order(b) ? -1 : 1', 'order(a) < order(b) ? 1 : -1'), (JS, 'v.stop + v.visited_on + v.start_time', 'v.stop + v.start_time'), (JS, '[keyOf(v.stop), v.visited_on, v.start_time].join(" ")', 'keyOf(v.stop)'), (JS, 'if (v && k.startsWith(keyOf(v.stop)))', 'if (v)'), (JS, 'k.startsWith("stop-visit-") && ', ''),
    (JS, "v.replace(/\"/g, '\"\"')", "v"), (JS, r'/[",\r\n]/.test(v)', r'/[,]/.test(v)'), (JS, 'columns.map(c => cell(', 'Object.keys(v).map(c => cell('), (JS, '.filter(c => v[c[0]] !== "")', '.filter(c => +v[c[0]])'), (JS, '|| "not answered"', '|| "no"'), (JS, 'n("waited_to_pull_out") > n("buses_came")', 'n("waited_to_pull_out") >= n("buses_came")'), (JS, 'n("could_not_enter") > n("buses_came")', 'false'), (JS, 'some(k => n(k) < 0)', 'some(k => n(k) <= 0)'),
    (JS, 'checked: v["answer_" + k] === a', 'checked: v["answer_" + i] === a'), (JS, 'q[1] ? number("measured_" + k, q[1]) : null', 'number("measured_" + k, q[1])'), (JS, 'others ? h(', 'true ? h('), (JS, 'h("label", {for: name}, label)', 'h("span", null, label)'), (JS, '"data-clear": 1', '"data-clear": true'), (JS, 'const back = h("p", {class: "back"}, h("a", {href: "#", "data-back": 1}', 'const back = h("p", {class: "back"}, h("a", {href: "#", "data-back": true}'),
    # map
    (JS, 'h / 2 - (lat - view.lat) * view.per]', 'h / 2 + (lat - view.lat) * view.per]'), (JS, 'view.lat - (y - h / 2) / view.per]', 'view.lat + (y - h / 2) / view.per]'), (JS, 'lon: lon - (x - w / 2) / per', 'lon: view.lon'), (JS, 'if (view.per <= all.per * 1.001) return all;', ''), (JS, 'LIMITS.closest)', '1e9)'), (JS, 'if (e <= d) { d = e; best = s; }', 'if (e <= d) { best = s; }'),
    (JS, 'let best = null, d = reach;', 'let best = null, d = 1e9;'), (JS, 'lon: (a + b) / 2', 'lon: a'), (JS, 'Math.max(d - c, 0.045)', 'Math.max(d - c, 0.001)'), (JS, 'b = Math.max(b, m[1] + 15);', ''), (JS, 'a = Math.min(a, m[0] - 10);', ''), (JS, 'return [Math.max(a, -60), Math.min(b, 180)];', 'return [a, b];'), (JS, 'wide ? -45 : -30', '-45'),
]

if __name__ == "__main__":
    if not shutil.which("node"):
        sys.exit("Node is not installed")
    run = mutate.pytest_result; part = [int(v) for v in sys.argv[1:3]] or [0, len(MUTANTS)]          # python tests/mutate_stop_page.py 0 40: only some of them
    mutate.MUTANTS = [(*m, FILES[1:] if m[0] in (SV, SS) else FILES[:1]) for m in MUTANTS[slice(*part)]]; mutate.pytest_result = lambda *a, files=None, **k: run(*a, files=files or FILES, **k)
    try:
        sys.exit(mutate.main())
    except mutate.HarnessError as exc:
        print(f"HARNESS ERROR: {exc}", file=sys.stderr); sys.exit(2)
