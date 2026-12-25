"""The public page of the stop screen: docs/stops.html, docs/stops_index.json and docs/cards/, from the committed tables.

    python src/stop_page.py          # a few seconds, no raw files

Every number and sentence comes from outputs/ and data/reference/. What the page adds to the screen:
  - for a "no", which has no reason in stop_screen.csv, one sentence from the same facts (why_no);
  - for the scale drawing, the distances that a flag is about, with LTA's figure beside them (marks);
  - for the site check form, a question for each check (data/reference/stop_visit_checks.csv).
docs/stops.js shows it; docs/stop_plan.js draws the plans that src/stop_plan.py wrote. docs/DATA_DICTIONARY.md gives the format of the files.
"""
import argparse
import hashlib
import html
import json
import math
import re
from collections import defaultdict
from itertools import accumulate
from pathlib import Path
from string import Template

import pandas as pd
import shapely

import stop_screen as ss
import stop_visits as sv

DOCS, OUT = ss.ROOT / "docs", ss.OUT
YES, NO, UNKNOWN, OUTSIDE, ESTIMATE = ss.YES, ss.NO, ss.UNKNOWN, ss.OUTSIDE, ss.ESTIMATE
LETTER = {YES: "y", NO: "n", UNKNOWN: "u", ESTIMATE: "e", OUTSIDE: "-"}
SURE = {ss.CLEAR: "c", ss.WEAK: "w", ss.CHECK: "d"}
REPO = "https://github.com/LUOaini1213/sg-bus-network-monitor"
# What a "yes" means, for a reader who has seen nothing else.
MEANS = {"no_help_out": "The stop is a bay. LTA's drawings show no give-way box, no yellow box and no bus lane there, so a bus may have to wait for a gap before it can pull out.",
         "near_signals": "After the stop, the next traffic signals at a junction are closer than LTA asks for at a new stop.",
         "too_short": "LTA's size table asks for room for more buses than the straight part of the bay has.",
         "slow_no_bus_lane": "Morning traffic beside the stop is much slower than at night, and there is no bus lane."}
ORDER = {"no_help_out": "most buses an hour first", "near_signals": "most right-turning buses first", "too_short": "most buses above the limit of LTA's table first", "slow_no_bus_lane": "most bus time lost per kilometre first"}
SURE_MEANS = {ss.CLEAR: "we found no weak fact behind the flag", ss.WEAK: "one fact behind the flag is uncertain", ss.CHECK: "the flag rests on a fact that may be wrong"}


# ------------------------------------------------------------------------------------------- sentences of the table, taken apart
def split_named(text, names):
    """"Longer stop: why. Move the stop: why." -> [["Longer stop", "why."], ...]. ``names``: what may stand before a colon."""
    parts = re.split(rf"(?:^| )({'|'.join(map(re.escape, names))}): ", text); assert parts[0] == "", text
    return [[n, ss.capital(v)] for n, v in zip(parts[1::2], parts[2::2])]


def measures(row, advice):
    """[[name, why, what speaks against it here]]; the general point against each measure is in the index."""
    names = [m for m in row.measures.split("; ") if m]; why = dict(split_named(row.measures_why, names)) if names else {}; but = dict(split_named(row.measures_against, names)) if names else {}
    out = []
    for m in names:
        general = f"{advice[m][0]}."; assert but[m].startswith(general), (row.stop, m); out.append([m, why[m], but[m][len(general):].strip()])
    return out


# ------------------------------------------------------------------------------------------- the reason for a "no"
def why_no(r, problem, R):
    """One or two sentences from the facts that decide a "no". ``r``: the joined input row of the stop."""
    n = ss.buses(ss.busier(r)[0])
    if problem == "no_help_out":
        if r.stop_form == "in-lane":
            return "Buses stop in the traffic lane here, so they need not pull out of a bay."
        help_ = [w for w, on in (("a give-way box", YES in (r.give_way_box, r.give_way_line)), ("a bus lane", ss.has_bus_lane(r)), ("a yellow box", r.exit_box == YES)) if on]
        return f"LTA's drawings show {' and '.join(help_)} beside the way out of the bay."
    if problem == "near_signals":
        if not ss.known(r.junction_gap_m):
            return "No junction with signals was found within 600 m after the stop."
        need = ss.design_distances(r, R)[0 if ss.turns_right(r) else 1][-1]
        return f"The next junction with signals is {ss.number(r.junction_gap_m)} m ahead; LTA asks for {need:.0f} m."
    if problem == "too_short":
        places = ss.fits(r.room_m, R)
        if not ss.known(places):
            return f"{ss.stops_here(r)} Room for one bus is enough for that."
        have = f"The {'straight part of the bay' if r.stop_form == 'bay' else 'yellow outline'} is {ss.number(r.room_m)} m long, room for {ss.some(places, 'bus')}."
        return f"{have} That is enough for {n}" + (" by LTA's size table." if r.stop_form != "in-lane" else " by our estimate; LTA's size table is for bays only.")
    if ss.has_bus_lane(r):
        return "There is a bus lane at the stop."
    if ss.known(r.lanes) and r.lanes < R["slow_lanes"] and not (ss.known(r.osm_lanes) and r.osm_lanes >= R["slow_lanes"]):
        return "The road has one lane in this direction, so there is no room for a bus lane."
    slower = math.floor(10 * (r.speed_night_kmh - r.speed_am_kmh)) / 10; speeds = f"({ss.number(r.speed_am_kmh)} against {ss.number(r.speed_night_kmh)} km/h)"
    if slower <= 0:
        return f"Traffic beside the stop is not slower on a typical morning than at night {speeds}."
    return f"Traffic beside the stop is {ss.number(slower)} km/h slower on a typical morning than at night {speeds}" + (", but on the faster mornings it is as fast as at night." if slower >= R["slow_by"] else f"; a flag needs {R['slow_by']:.0f} km/h.")


# ------------------------------------------------------------------------------------------- distances for the drawing
def past(r):
    return "way out ends" if r.stop_form == "bay" else "stop ends"


def lane_paint(plan, a, b):
    """Does the drawing show at least 3 m of bus lane paint from a to b, 4 to 15 m from the kerb of the stop: beside the first lanes, not on the kerb
    and not across the road? The tables look for a bus lane at the stop itself, so one that starts beside the way out is not counted as help there.
    ``plan``: the record in docs/plans/."""
    for kind in ("b", "f"):
        for line in (plan or {}).get("lines", {}).get(kind, []):
            x, y = (list(accumulate(line[i::2])) for i in (0, 1))
            if -150 < sum(y) / len(y) < -40 and min(max(x) / 10, b) - max(min(x) / 10, a) >= 3:       # tenths of a metre; the kerb of the stop is at 0
                return True
    return False


LANE_SEEN = " But the drawing shows bus lane paint beside the way out, which the screen did not count as help: look at this first."


def marks(r, answers, R, lane=False):
    """[[from, to, label, 1 for what LTA asks for]]: metres along the road from the stop, for the flags of one stop. ``lane``: see lane_paint."""
    out = []; front = r.front_m; add = lambda a, b, label, asked=0: out.append([round(float(a), 1), round(float(b), 1), label, asked]); taper = r.exit_taper_m if ss.known(r.exit_taper_m) else None
    if answers["no_help_out"] == YES and taper:
        add(front - taper, front, f"way out, {ss.number(taper)} m: no box{'' if lane else ', no bus lane'}")
    if answers["near_signals"] in (YES, UNKNOWN):
        by_right, by_other = ss.design_distances(r, R); need = by_right if ss.turns_right(r) else by_other
        if r.signals_by_eye == "cannot tell":
            add(front, front + r.signal_gap_m, f"{ss.number(r.signal_gap_m)} m to signals: junction or crossing?") if r.signal_gap_m > 0 else None
        else:
            gap = r.junction_gap_m; line = "the signals in OpenStreetMap" if r.junction_seen == "OSM" and r.signals_by_eye != "junction" else "the stop line"      # LTA draws none there
            if gap > 0:
                add(front, front + gap, f"{ss.number(gap)} m to {line}")
            else:
                add(front + gap, front, f"{past(r)} {ss.number(-gap)} m past {line}")
            if answers["near_signals"] == YES:
                add(front, front + need[0], f"LTA asks for {need[0]:.0f} m", 1)
            else:
                for i, v in enumerate(need if len(need) > 1 else by_right[-1:]):
                    add(front, front + v, f"{'or for' if i else 'LTA asks for'} {v:.0f} m{'' if len(need) > 1 else ' if buses turn right'}", 1)
    if answers["too_short"] != NO and ss.known(r.room_m):
        places, want = ss.fits(r.room_m, R), ss.asked(ss.busier(r)[0], R); bay = r.stop_form == "bay"; start = front - (taper if bay else 0.0) - r.room_m
        if r.room_m >= 1:                                               # some bays only narrow and widen again
            add(start, start + r.room_m, f"{ss.number(r.room_m)} m {'straight' if bay else 'outline'}, room for {ss.some(places, 'bus')}")
        if bay and want > places:
            two = [R["length_for_2"], R[f"length_for_{want - 2}"]] if want > 3 else []              # from 4 buses on LTA asks for two bays, the first for 2 buses
            more = ((sum(two) or R[f"length_for_{want}"]) - r.room_m) / 2                          # as much more before as after: the figure says nothing about the place
            add(start - more, start + r.room_m + more, f"LTA asks for 2 bays, {two[0]:.0f} m + {two[1]:.0f} m" if two else f"LTA asks for {R[f'length_for_{want}']:.0f} m, for {want} buses", 1)
    return out


# ------------------------------------------------------------------------------------------- one line in the list
def list_line(r, row, problem, R):
    """The figures that put a stop on the list of one problem."""
    n, _ = ss.busier(r); many = ss.buses(n)
    if problem == "no_help_out":
        return ss.capital(many)
    if problem == "near_signals":
        gap = f"{ss.number(r.junction_gap_m)} m to the signals" if r.junction_gap_m >= 0 else f"{ss.capital(past(r))} {ss.number(-r.junction_gap_m)} m past the stop line"
        turn = f"{ss.buses(ss.right_buses(r))} turn right" if ss.right_buses(r) > 0 else "no bus turns right in the peaks"
        return f"{gap}, LTA asks for {row.design_distance_m:.0f} m; {turn}"
    if problem == "too_short":
        return f"Room for {ss.some(ss.fits(r.room_m, R), 'bus')}, LTA asks for {row.asks_for_buses:.0f}; {many}"
    return f"{ss.number(r.speed_am_kmh)} km/h in the morning, {ss.number(r.speed_night_kmh)} km/h at night; {many}"


# ------------------------------------------------------------------------------------------- the files
def areas(path=OUT / "coverage_subzone.geojson"):
    """[[name, lon, lat]] of the planning areas, the one with most residents first: names for the map, each where most of its residents live."""
    here = defaultdict(list)
    for f in json.loads(Path(path).read_text(encoding="utf-8"))["features"]:
        p = f["properties"]; c = shapely.geometry.shape(f["geometry"]).centroid; here[p["PLN_AREA_N"]].append((p["residents"], c.x, c.y))
    out = []
    for name, v in here.items():
        if re.search("CATCHMENT|ISLANDS|MARINA EAST|STRAITS VIEW", name):
            continue
        people = sum(n for n, _, _ in v); w = [n if people else 1 for n, _, _ in v]
        out.append((people, name.title(), round(sum(a * x for a, (_, x, _) in zip(w, v)) / sum(w), 4), round(sum(a * y for a, (_, _, y) in zip(w, v)) / sum(w), 4)))
    return [list(v[1:]) for v in sorted(out, key=lambda v: (-v[0], v[1]))]


def file_of(stop):
    """Same rule as for the drawings: 52361 is in 523.json."""
    return f"{stop[:3]}.json"


def dates(summary):
    """The dates of the data, from the words in stop_screen_summary.json."""
    one = lambda name, pattern: re.search(pattern, summary["inputs"][name]["data"])[1]
    return {"drawings": one("stop_layout.csv", r"bus stops of (\w+ \d{4})"), "network": one("stop_demand.csv", r"network of (\d+ \w+ \d{4})"), "passengers": one("stop_demand.csv", r"passengers of (\w+ \d{4})"),
            "speeds": one("stop_demand.csv", r"weekday mornings, (.+)$"), "mornings": one("stop_demand.csv", r"speeds of (\d+) weekday mornings"), "map": one("stop_layout.csv", r"OpenStreetMap extract of (.+)$")}


def build(t, joined, R, advice, checks, visits, current, plans):
    """-> (index, {file: cards}). ``t``: stop_screen.csv; ``joined``: its input rows; ``visits``: outputs/stop_visits.json; ``plans``: {stop: drawing}."""
    t = t.astype(object).where(t.notna(), ""); by = joined.set_index("stop", drop=False); reasons = sorted(set(t.left_out) - {""}); roads = sorted(set(t.road_name)); road = {v: i for i, v in enumerate(roads)}
    on_site = defaultdict(list); [on_site[v["stop"]].append({k: v[k] for k in v if k != "stop"}) for v in visits["by_visit"]]
    stops, cards = [], defaultdict(dict); names = [*advice, "All measures"]
    for row in t.itertuples(index=False):
        r = by.loc[row.stop]; answers = {p: getattr(row, p) for p in ss.PROBLEMS}; judged = row.left_out == ""
        flags = [[i, int(getattr(row, f"{p}_rank")), SURE[getattr(row, f"{p}_sure")], list_line(r, row, p, R)] for i, p in enumerate(ss.PROBLEMS) if answers[p] == YES]
        stops.append([row.stop, row.stop_name, road[row.road_name], round(row.lon * 1e5), round(row.lat * 1e5), row.buses_per_h if row.buses_per_h != "" else None,
                      "".join(LETTER[a] for a in answers.values()) if judged else reasons.index(row.left_out), flags])
        if not judged:
            continue
        todo = sv.split_checks(row.check_on_site); lane = answers["no_help_out"] == YES and ss.known(r.exit_taper_m) and lane_paint(plans.get(row.stop), r.front_m - r.exit_taper_m, r.front_m)
        card = {"why": [(getattr(row, f"{p}_why") or why_no(r, p, R)) + (LANE_SEEN if lane and p == "no_help_out" else "") for p in ss.PROBLEMS], "head": row.heading, "kind": row.stop_kind, "services": int(row.services), "am": row.buses_am_per_h, "pm": row.buses_pm_per_h,
                "lanes": None if row.lanes == "" else int(row.lanes), "limit": None if row.speed_limit_kmh == "" else int(row.speed_limit_kmh), "marks": marks(r, answers, R, lane),
                "sure": SURE[row.too_short_sure] if answers["too_short"] == ESTIMATE else "", "doubts": row.why_not_sure, "seen": row.also_seen, "measures": measures(row, advice),
                "not": split_named(row.not_suggested, names) if row.not_suggested else [], "checks": [[sv.check_id(v, checks), v] for v in todo], "visits": on_site.get(row.stop, [])}
        cards[file_of(row.stop)][row.stop] = {k: v for k, v in card.items() if v not in ("", [], None)}
    index = {"made_by": "python src/stop_page.py", "screen": current, "columns": sv.COLUMNS, "problems": [[p, ss.capital(title), MEANS[p], ORDER[p]] for p, title in ss.PROBLEMS.items()], "start_with": R["start_with"],
             "sure": {SURE[k]: [k, v] for k, v in SURE_MEANS.items()}, "against": {m: f"{v[0]}." for m, v in advice.items()}, "checks": {k: [c["question"], c["measure"]] for k, c in checks.items()},
             "left_out": reasons, "areas": areas(), "roads": roads, "stops": stops}
    return index, dict(cards)


def read_plans(folder=DOCS / "plans"):
    return {stop: r for f in sorted(folder.glob("[0-9][0-9][0-9].json")) for stop, r in json.loads(f.read_text(encoding="utf-8"))["stops"].items()}


def small(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def version(*texts):
    """Ten characters that change when one of the texts does: a reader who comes back never gets an old file with a new page."""
    return hashlib.sha256("\n".join(t.replace("\r\n", "\n") for t in texts).encode("utf-8")).hexdigest()[:10]


def words(k):
    return {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five"}.get(k, str(k))


def visited(visits):
    n = visits["stops"]
    return "No stop has been visited yet." if n == 0 else f"{words(n)} stop{'s have' if n > 1 else ' has'} been visited so far; the {'cards say' if n > 1 else 'card says'} what was seen."


PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="description" content="$judged street bus stops in Singapore, checked one by one with public data for four problems. A flag asks for a look; it is not a finding.">
<title>Which bus stops need a look? Singapore Bus Network Monitor</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="stops.css?v=$css">
</head>
<body data-view="list" data-index="stops_index.json?v=$index" data-map="basemap.json?v=$map" data-cards="$cards" data-plans="$plans">
<a class="skip" href="#panel">Skip to the list of stops</a>
<header class="top">
<p class="where"><a href="index.html">Singapore Bus Network Monitor</a></p>
<h1>Which bus stops need a look?</h1>
<p class="lead">$judged street bus stops in Singapore, checked one by one for four possible problems.</p>
</header>
<p class="caution"><b>From maps and timetables. A flag asks for a look. $visited</b> <span>Drawings of $drawings, other data of $others.</span></p>
<main>
<section class="problems" aria-label="Choose a problem">
$buttons
</section>
<p class="means" id="means">$first</p>
<form class="tools" id="tools" role="search" aria-label="Find and filter stops">
<div class="find"><label for="find">Stop code, name or road</label><input id="find" type="search" autocomplete="off" spellcheck="false" placeholder="52361 or Toa Payoh"></div>
<fieldset id="filters"><legend>Show only</legend>
<label class="tick"><input type="checkbox" id="many"> <span>more than $many buses an hour</span></label>
<label class="tick"><input type="checkbox" id="clear"> <span>clear data</span></label></fieldset>
</form>
<div class="work">
<section class="map" aria-label="Map">
<div class="frame"><canvas id="map" tabindex="0" role="application" aria-label="Map of Singapore with the stops of the list. Arrow keys move it, plus and minus zoom. The list holds the same stops."></canvas>
<div class="zoom"><button type="button" id="in" aria-label="Zoom in">+</button><button type="button" id="out" aria-label="Zoom out">&minus;</button><button type="button" id="all">Whole island</button></div>
<p class="tip" id="tip" hidden></p><p class="hint" id="hint" hidden></p></div>
<p class="legend"><span><i class="dot now"></i>stops in the list below or beside</span><span><i class="dot rest"></i>the other stops found</span><span><i class="dot open"></i>the open stop</span></p>
<p class="credit">Coast: URA Master Plan 2019. Roads: &copy; OpenStreetMap contributors.</p>
</section>
<section class="panel" id="panel" tabindex="-1" aria-label="Stops">
<noscript><p>The list, the map and the cards need JavaScript. The full table is <a href="$repo/blob/main/outputs/stop_screen.csv">stop_screen.csv</a>.</p></noscript>
<p class="wait">Loading the stops</p>
</section>
</div>
<section class="about">
<details><summary>How to read this page</summary>
<ul>$meanings</ul>
<p>The answer is &ldquo;flag&rdquo; only when the kinder reading of the data says so too. Where two sources disagree and that decides it, the answer is &ldquo;cannot tell&rdquo;. &ldquo;Our estimate only&rdquo; is no flag: LTA's table is satisfied or does not apply, but we estimate that many buses find the stop full.</p>
<p>&ldquo;Data&rdquo; rates how clear the data are, not whether the problem is real: $sure.</p></details>
<details><summary>What this page cannot tell</summary>
<ul>
<li>Nobody has compared the drawings with the street. $visited</li>
<li>Buses are scheduled, not counted. How long buses wait to pull out is not known, and how often a stop is full is an estimate.</li>
<li>Evening traffic, temporary stops and road works are not covered. Check LTA's notices before a visit.</li>
<li>LTA's distances are for new stops. An old stop that misses them is not unsafe for that reason.</li>
<li>The room for buses is the weakest reading: only $hub of $hubs stops on a list of long stops came out as long.</li>
<li>AI agents read $eyes of the drawings again by eye, without seeing the answers; at $same all four answers stayed the same.</li>
</ul></details>
<p>Drawings: LTA, $drawings. Timetables: $network. Passengers: $passengers. Traffic speeds: $mornings. OpenStreetMap: $osm.</p>
<p><a href="$repo/blob/main/docs/STOP_SCREEN.md">Rules, checks and limits in full</a> &middot; <a href="$repo/blob/main/outputs/stop_screen.csv">Table of all stops (CSV)</a></p>
</section>
</main>
<footer>
<p>Contains information from LTA DataMall (bus stops, routes, services, passengers, speeds, Kerb Line and Lane Marking) and from URA, made available under the <a href="https://datamall.lta.gov.sg/content/datamall/en/SingaporeOpenDataLicence.html">Singapore Open Data Licence 1.0</a>. Roads, turns, speed limits: &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>, Open Database License. A personal project; LTA and URA have not checked or endorsed it.</p>
</footer>
<script src="stop_plan.js?v=$plan"></script>
<script src="stops.js?v=$js"></script>
</body>
</html>
""")


def page(s, eyes, visits, R, versions):
    """docs/stops.html. ``s``: stop_screen_summary.json; ``eyes``: the two checks by eye."""
    P, d = s["problems"], dates(s); n = lambda v: f"{v:,}"; e = html.escape
    button = lambda i, p: (f'<button type="button" class="problem" data-problem="{i}" aria-pressed="{str(i == 0).lower()}"><b>{n(P[p]["yes"])}</b> <span>{e(ss.capital(P[p]["problem"]))}</span></button>')
    same = [v["stops_with_all_answers_unchanged"] for v in eyes]; v4 = s["checks"]["V4 long stops (second-hand list)"]
    return PAGE.substitute(versions, judged=n(s["judged"]), visited=e(visited(visits)), drawings=d["drawings"], passengers=d["passengers"], others=f"{d['passengers'].split()[0]} to {' '.join(d['speeds'].split()[-2:])}", mornings=f"{d['mornings']} weekday mornings, {d['speeds']}", network=d["network"], osm=d["map"], first=e(MEANS["no_help_out"]), many=f"{R['start_with']:.0f}",
                           buttons="\n".join(button(i, p) for i, p in enumerate(ss.PROBLEMS)), meanings="".join(f"<li><b>{e(ss.capital(P[p]['problem']))}.</b> {e(MEANS[p])}</li>" for p in ss.PROBLEMS),
                           sure="; ".join(f"<b>{k}</b>: {v}" for k, v in SURE_MEANS.items()), hub=v4["room_for_3_or_more"], hubs=v4["listed"], eyes=sum(v["of"] for v in same), same=sum(v["yes"] for v in same), repo=REPO)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0]); p.add_argument("--docs", default=DOCS, help="where the page goes"); a = p.parse_args(argv); docs = Path(a.docs); (docs / "cards").mkdir(parents=True, exist_ok=True)
    R = ss.load_rules(); load = lambda name: json.loads((OUT / name).read_text(encoding="utf-8")); t = ss.read(OUT / "stop_screen.csv"); summary, visits = load("stop_screen_summary.json"), load("stop_visits.json")
    if summary["result_sha256"] != ss.sha(OUT / "stop_screen.csv"):
        raise SystemExit("stop_screen_summary.json belongs to another stop_screen.csv: run src/stop_screen.py first")
    index, cards = build(t, ss.join_tables(), R, ss.load_measures(), sv.load_checks(), visits, summary["result_sha256"][:12], read_plans()); index = small(index); files = {f: small({"stops": v}) for f, v in sorted(cards.items())}
    for f in (docs / "cards").glob("*.json"):
        if f.name not in files:
            f.unlink()
    for f, text in files.items():
        (docs / "cards" / f).write_text(text, encoding="utf-8", newline="\n")
    (docs / "stops_index.json").write_text(index, encoding="utf-8", newline="\n"); own = lambda name: (DOCS / name).read_text(encoding="utf-8")
    v = {"css": version(own("stops.css")), "js": version(own("stops.js")), "plan": version(own("stop_plan.js")), "index": version(index), "map": version(own("basemap.json")), "cards": version(*files.values()), "plans": version(own("plans/about.json"))}
    (docs / "stops.html").write_text(page(summary, [load("stop_screen_by_eye.json"), load("stop_screen_by_eye_2.json")], visits, R, v), encoding="utf-8", newline="\n")
    print(f"{docs / 'stops.html'}; index {len(index.encode()) / 1000:.0f} KB; {len(files)} card files, {sum(len(x.encode()) for x in files.values()) / 1e6:.1f} MB, the largest {max(len(x.encode()) for x in files.values()) / 1000:.0f} KB")


if __name__ == "__main__":
    main()
