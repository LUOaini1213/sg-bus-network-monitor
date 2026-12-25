"""The public page of the stop screen, on made-up stops: src/stop_page.py, and docs/stops.js run by Node. The committed files are tested in
test_stop_page_results.py; tests/browser_check.py uses the page in a real browser."""
import json
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_page as pg  # noqa: E402
import stop_screen as ss  # noqa: E402
import stop_visits as sv  # noqa: E402
from test_stop_screen import ADVICE, INLANE, LANES, NAN, R, RIGHT, stop  # noqa: E402

EVIL = "\"><img src=x onerror=\"hit=1\"><b>'&amp;"


def answers(**changes):
    return {**dict.fromkeys(ss.PROBLEMS, "no"), **changes}


def marks(changes, **a):
    r = stop(**changes); return [tuple(m) for m in pg.marks(r, answers(**a), R)]


# ---------------------------------------------------------------- sentences taken apart
def test_named_sentences_are_taken_apart():
    names = ["Longer stop", "Move the stop"]; assert pg.split_named("Longer stop: 20 m: too short. More. Move the stop: about 9 m back.", names) == [["Longer stop", "20 m: too short. More."], ["Move the stop", "About 9 m back."]]
    with pytest.raises(AssertionError):
        pg.split_named("Something else. Longer stop: x.", names)


def test_measures_get_their_why_and_only_what_speaks_against_them_here():
    advice = {"Longer stop": ("It needs kerb", ""), "Move the stop": ("People walk further", "")}
    row = pd.Series({"stop": "1", "measures": "Longer stop; Move the stop", "measures_why": "Longer stop: a. Move the stop: b.", "measures_against": "Longer stop: It needs kerb. Move the stop: People walk further. A list says so too."})
    assert pg.measures(row, advice) == [["Longer stop", "A.", ""], ["Move the stop", "B.", "A list says so too."]] and pg.measures(pd.Series({"stop": "1", "measures": "", "measures_why": "", "measures_against": ""}), advice) == []


# ---------------------------------------------------------------- the reason for a "no"
@pytest.mark.parametrize("problem, changes, words", [
    ("no_help_out", {}, "show a bus priority box beside"), ("no_help_out", {"give_way_box": "no", "give_way_line": "yes"}, "show a bus priority box beside"), ("no_help_out", {"bus_lane": "normal"}, "show a bus priority box and a bus lane beside"), ("no_help_out", {"give_way_box": "no", "exit_box": "yes"}, "show a yellow box beside"),
    ("no_help_out", INLANE, "stop in the traffic lane"), ("near_signals", {}, "270 m ahead; LTA asks for 20 m."), ("near_signals", {**RIGHT, **LANES}, "270 m ahead; LTA asks for 120 m."), ("near_signals", {"junction_gap_m": NAN}, "No junction with signals was found"),
    ("too_short", {}, "The straight part of the bay is 18 m long, room for 1 bus. That is enough for about 20 buses an hour by LTA's size table."), ("too_short", INLANE, "The yellow outline is 18 m long, room for 1 bus. That is enough for about 20 buses an hour by our estimate; LTA's size table is for bays only."),
    ("too_short", {"room_m": NAN}, "About 20 buses an hour stop here in the morning peak. Room for one bus is enough for that."), ("slow_no_bus_lane", {}, "8 km/h slower on a typical morning than at night (40 against 48 km/h); a flag needs 10 km/h."), ("slow_no_bus_lane", {"speed_am_kmh": 38.04}, "is 9.9 km/h slower"), ("slow_no_bus_lane", {"osm_lanes": NAN}, "is 8 km/h slower"),
    ("slow_no_bus_lane", {"speed_am_kmh": 48.0}, "not slower on a typical morning than at night (48 against 48 km/h)."), ("slow_no_bus_lane", {"speed_am_kmh": 30.0, "speed_am_q3_kmh": 50.0}, "18 km/h slower on a typical morning than at night (30 against 48 km/h), but on the faster mornings"),
    ("slow_no_bus_lane", {"bus_lane": "full-day"}, "There is a bus lane at the stop."), ("slow_no_bus_lane", {"lanes": 1.0, "osm_lanes": 1.0}, "one lane in this direction")])
def test_a_no_has_a_reason(problem, changes, words):
    r = stop(**changes); assert ss.judge(r, R, ADVICE)[problem] == "no"; said = pg.why_no(r, problem, R); assert words in said and said.endswith(".") and not re.search("nan|None", said)


# ---------------------------------------------------------------- distances for the drawing
def test_signals_mark_starts_at_the_front_and_shows_what_lta_asks_for():
    near = {"near_signals": "yes"}; assert marks({"junction_gap_m": 14.5}, **near) == [(30.0, 44.5, "15 m to the stop line", 0), (30.0, 50.0, "LTA asks for 20 m", 1)]
    assert marks({"junction_gap_m": 60.0, **RIGHT, **LANES}, **near)[1] == (30.0, 110.0, "LTA asks for 80 m", 1) and marks({"junction_gap_m": -4.0}, **near)[0] == (26.0, 30.0, "way out ends 4 m past the stop line", 0) and marks({**INLANE, "junction_gap_m": -1.5}, **near)[0][2] == "stop ends 2 m past the stop line" and marks({"junction_gap_m": 19.6}, **near)[0][2] == "just under 20 m to the stop line"
    assert marks({"junction_gap_m": 14.0, "junction_seen": "OSM"}, **near)[0][2] == "14 m to the signals in OpenStreetMap" and marks({"junction_gap_m": 14.0, "junction_seen": "OSM", "signals_by_eye": "junction"}, **near)[0][2] == "14 m to the stop line"


def test_signals_mark_where_the_answer_is_open():
    asked = lambda **c: [m[2:] for m in marks(c, near_signals="cannot tell")][1:]
    assert asked(**RIGHT, **LANES, junction_gap_m=100.0) == [("LTA asks for 80 m", 1), ("or for 120 m", 1)] and asked(junction_gap_m=60.0, turn_unknown_am_per_h=5.0) == [("LTA asks for 80 m if buses turn right", 1)]
    assert marks({"signals_by_eye": "cannot tell", "signal_gap_m": 12.0}, near_signals="cannot tell") == [(30.0, 42.0, "12 m to signals: junction or crossing?", 0)] and marks({"signals_by_eye": "cannot tell", "signal_gap_m": -2.0}, near_signals="cannot tell") == []


def test_a_way_out_that_ends_at_the_stop_line():
    for gap in (-1.4, 0.0, 1.4):
        assert marks({"junction_gap_m": gap}, near_signals="yes")[0] == (29.5, 30.5, "way out ends about at the stop line", 0) and pg.list_line(stop(junction_gap_m=gap), pd.Series({"design_distance_m": 20.0}), "near_signals", R).startswith("Way out ends about at the stop line, LTA asks for 20 m")
    assert marks({"junction_gap_m": 1.5}, near_signals="yes")[0][2] == "2 m to the stop line" and marks({**INLANE, "junction_gap_m": 0.0}, near_signals="yes")[0][2] == "stop ends about at the stop line"


def test_marks_where_a_line_was_misread_or_read_twice():
    assert marks({"junction_gap_m": -28.0}, near_signals="cannot tell") == [(2.0, 30.0, "way out ends 28 m past the stop line? Misread", 0)]
    assert [m[2:] for m in marks({"junction_gap_m": 5.0, "signal_gap_m": 30.0}, near_signals="cannot tell")] == [("5 m to the stop line", 0), ("or 30 m, read in another way", 0), ("LTA asks for 20 m", 1)]
    assert [m[2] for m in marks({**RIGHT, **LANES, "approach_lanes": 2.0, "right_lanes": 2.0, "junction_gap_m": 50.0}, near_signals="cannot tell")] == ["50 m to the stop line", "LTA asks for 20 m", "or for 80 m"]


def test_room_marks_lie_on_the_straight_part_with_as_much_more_before_as_after():
    short = {"too_short": "yes"}; assert marks({"buses_am_per_h": 45.0}, **short) == [(-8.0, 10.0, "18 m straight, room for 1 bus", 0), (-15.0, 17.0, "LTA's length for 2 buses, 32 m, place not decided", 1)] and marks({"buses_am_per_h": 65.0}, **short)[1][2] == "LTA's length for 3 buses, 46 m, place not decided"
    a, b, label, _ = marks({"buses_am_per_h": 105.0}, **short)[1]; assert label == "LTA's length for 5 buses, 88 m, place not decided" and b - a == 88 and marks({"buses_am_per_h": 85.0}, **short)[1][2] == "LTA's length for 4 buses, 74 m, place not decided"             # two bays with 10 m between them
    assert marks({**INLANE, "buses_am_per_h": 65.0, "room_m": 19.0}, too_short="our estimate only") == [(-17.0, 2.0, "19 m outline, room for 1 bus", 0)] and marks({"room_m": NAN}, too_short="cannot tell") == [] == marks({"room_m": NAN, "exit_taper_m": NAN}, too_short="cannot tell") and [m[3] for m in marks({"buses_am_per_h": 45.0}, too_short="cannot tell")] == [0, 1]
    assert [m[2] for m in marks({}, too_short="our estimate only")] == ["18 m straight, room for 1 bus"]                                        # LTA's table asks for no more here
    assert [m[2] for m in marks({"buses_am_per_h": 45.0, "room_m": 0.0}, **short)] == ["LTA's length for 2 buses, 32 m, place not decided"]


def test_the_way_out_is_marked_only_for_the_flag():
    assert marks({}, no_help_out="yes") == [(10.0, 30.0, "way out, 20 m: no box, no bus lane", 0)] and marks({"exit_taper_m": NAN}, no_help_out="yes") == [] == marks({}) == marks({}, no_help_out="cannot tell")


# ---------------------------------------------------------------- index, cards, page
class Made:
    """Index, cards and visits, built when a test first asks for them: so a bug that stops the build fails a test."""
    def __init__(self, folder):
        self.folder, self.got = folder, None

    def __getitem__(self, i):
        self.got = self.got or four_stops(self.folder); return self.got[i]


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return Made(tmp_path_factory.mktemp("page"))


def four_stops(folder):
    """Three flags at 52361, an estimate, a quiet stop with markup in its name, two that are left out."""
    rows = pd.DataFrame([stop(stop="52361", stop_name="Blk 1", road_name="Lor 6 Toa Payoh", give_way_box="no", junction_gap_m=14.0, signal_gap_m=14.0, stop_line_ahead_m=44.0, right_services=NAN, buses_am_per_h=45.0), stop(stop="52371", road_name="Lor 6 Toa Payoh", full_am_1_berth=0.3, lat=1.34, b_signal_listed="yes"),
                         stop(stop="01012", stop_name=EVIL, road_name="A & B Rd", buses_pm_per_h=41.0, buses_am_per_h=39.0, room_m=31.0), stop(stop="10009", place="interchange or terminal", stop_name="Int", buses_am_per_h=99.0), stop(stop="10008", status="no kerb line at the stop")])
    f = folder / "stop_screen.csv"; ss.tidy(ss.screen(rows, R, ADVICE)).to_csv(f, index=False)
    visits = sv.result([{**dict.fromkeys(sv.COLUMNS, ""), "stop": "52361", "visited_on": "2026-12-28", "start_time": "", **dict.fromkeys(sv.COUNTS, 3.0), **{f"measured_{i}": None for i in range(1, 6)}, "check_1": "help", "answer_1": "no", "note": EVIL, "screen": "older"}], ss.read(f), R, "abc")
    index, cards = pg.build(ss.read(f), rows, R, ADVICE, sv.load_checks(), visits, "abc"); return json.loads(pg.small(index)), json.loads(pg.small(cards)), visits


def test_the_index_holds_every_stop_with_its_flags(made):
    index, cards, _ = made; by = {v[0]: v for v in index["stops"]}; assert list(by) == ["01012", "10008", "10009", "52361", "52371"] and index["roads"][by["52361"][2]] == "Lor 6 Toa Payoh" and by["52361"][3:6] == [10380000, 130000, 45.0]
    assert by["52361"][6] == "yyyn" and [f[:3] for f in by["52361"][7]] == [[0, 1, "c"], [1, 1, "w"], [2, 1, "w"]] and by["52361"][7][1][3] == "14 m to the signals, LTA asks for 20 m; no bus turns right in the peaks" and by["52361"][7][2][3] == "Room for 1 bus, LTA asks for 2; about 45 buses an hour"
    assert by["52371"][6] == "nnen" and by["52371"][7] == [] and index["left_out"][by["10009"][6]] == "bus interchange or terminal" and index["columns"] == sv.COLUMNS and index["problems"][1][:2] == ["near_signals", "Too close to signals"] and set(index["sure"]) == {"c", "w", "d"}


def test_the_cards_hold_all_four_answers_with_a_reason(made):
    index, cards, _ = made; assert set(cards) == {"010.json", "523.json"} and set(cards["523.json"]) == {"52361", "52371"}; c = cards["523.json"]["52361"]
    assert len(c["why"]) == 4 and all(c["why"]) and c["why"][3].startswith("Traffic beside the stop is 8 km/h slower") and [m[2] for m in c["marks"]] == ["way out, 20 m: no box, no bus lane", "14 m to the stop line", "LTA asks for 20 m", "18 m straight, room for 1 bus", "LTA's length for 2 buses, 32 m, place not decided"] and "seen" not in c and c["time"].startswith("About 25 minutes, on a weekday between 07:30")
    assert [k for k, _ in c["checks"]][:3] == ["distance", "help", "room"] and [m[0] for m in c["measures"]] == ["Bus priority box", "Yellow box at the bay exit", "Longer stop", "Share the services between two stops"] and "Move the stop" in [m[0] for m in c["not"]] and c["visits"][0]["flags"]["no_help_out"]["drawing"] == "right" and c["visits"][0]["older_screen"] and "stop" not in c["visits"][0]
    e = cards["523.json"]["52371"]; assert e["sure"] == "w" and "B-signal" in e["seen"] and "One watch of 15 minutes" in e["time"] and "time" not in cards["010.json"]["01012"] and "measures" not in e and "visits" not in e and e["checks"][0][0] == "behind"


def test_the_line_in_the_list():
    line = lambda p, r, **row: pg.list_line(r, pd.Series(row), p, R); assert line("no_help_out", stop()) == "About 20 buses an hour" and line("slow_no_bus_lane", stop(speed_am_kmh=20.4)) == "20 km/h in the morning, 48 km/h at night; about 20 buses an hour"
    assert line("near_signals", stop(junction_gap_m=74.5, **RIGHT), design_distance_m=80.0) == "75 m to the signals, LTA asks for 80 m; about 12 buses an hour turn right" and line("near_signals", stop(junction_gap_m=19.7), design_distance_m=20.0).startswith("Just under 20 m to the signals, LTA asks for 20 m") and line("near_signals", stop(junction_gap_m=74.5, right_services="7"), design_distance_m=80.0).endswith("; no bus turns right in the peaks") and line("near_signals", stop(**{**INLANE, "junction_gap_m": -2.0}), design_distance_m=20.0).startswith("Stop ends 2 m past the stop line, LTA asks for 20 m")


def test_names_of_areas_lie_where_people_live(tmp_path):
    square = lambda x: {"type": "Polygon", "coordinates": [[[x, 1], [x + 1, 1], [x + 1, 2], [x, 2], [x, 1]]]}; part = lambda name, n, x: {"properties": {"PLN_AREA_N": name, "residents": n}, "geometry": square(x)}
    (tmp_path / "a").write_text(json.dumps({"features": [part("TUAS", 0, 10), part("TUAS", 0, 12), part("ANG MO KIO", 3000, 0), part("ANG MO KIO", 1000, 4), part("WESTERN ISLANDS", 5, 7), part("BEDOK", 9000, 20)]}))
    assert pg.areas(tmp_path / "a") == [["Bedok", 20.5, 1.5], ["Ang Mo Kio", 1.5, 1.5], ["Tuas", 11.5, 1.5]]


def test_no_visit_is_claimed_before_there_is_one():
    assert pg.visited({"stops": 0}) == "No stop has been visited yet." and pg.visited({"stops": 1}).startswith("One stop has been visited so far; the card says") and pg.visited({"stops": 12}).startswith("12 stops have been visited so far; the cards say")


def test_versions_change_with_the_content():
    assert pg.version("a", "b") != pg.version("a", "c") != pg.version("ac") and pg.version("a\r\n") == pg.version("a\n") and len(pg.version("")) == 10


# ---------------------------------------------------------------- docs/stops.js, run by Node
NODE = shutil.which("node")
if os.environ.get("CI") and not NODE:
    raise RuntimeError("Node is needed to test docs/stops.js")
js = pytest.mark.skipif(not NODE, reason="Node is not installed")


def run_js(expression, *data):
    """Value of a JavaScript expression with the module as P and the data as D[0], D[1] ..."""
    code = f"const P=require({json.dumps(str(ROOT / 'docs/stops.js'))});let t='';process.stdin.on('data',c=>t+=c).on('end',()=>{{const D=JSON.parse(t);process.stdout.write(JSON.stringify({expression}))}})"
    r = subprocess.run([NODE, "-e", code], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8", timeout=60); assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


class Page(HTMLParser):
    """Tags, their attributes and the text of a piece of HTML."""
    def __init__(self, text):
        super().__init__(); self.tags, self.words = [], []; self.feed(text); self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.words.append(data)

    def all(self, tag, **want):
        return [a for t, a in self.tags if t == tag and all(a.get(k.rstrip("_").replace("_", "-")) == v for k, v in want.items())]


def quiet(i, **more):
    """A stop as unpack() gives it."""
    return {"stop": f"{10000 + i}", "name": f"Blk {i}", "road": "Test Rd", "lon": 103.8, "lat": 1.3, "buses": float(i), "answers": "ynnn", "why": "", "flags": [{"problem": 0, "rank": 100 - i, "sure": "c" if i % 2 else "w", "line": f"line {i}"}], **more}


@js
def test_h_escapes_everything_it_is_given():
    out = run_js("[P.h('p', {title: D[0], hidden: false, open: true, n: 0}, D[0], [P.h('b', null, 'x'), null, false, 0]).text, P.h('input', {value: D[0]}).text]", EVIL); a, b = Page(out[0]), Page(out[1])
    assert [t for t, _ in a.tags] == ["p", "b"] and a.tags[0][1] == {"title": EVIL, "open": None, "n": "0"} and a.words == [EVIL, "x", "0"] and b.tags == [("input", {"value": EVIL})] and out[1].endswith('">')


@js
def test_the_address_opens_a_card_a_form_or_the_list():
    where = lambda h: tuple(run_js("P.where(D[0])", h).values()); assert where("#52361") == ("card", "52361") and where("#visit=52361") == ("visit", "52361") and all(where(h) == ("list", "") for h in ("", "#", "#5236", "#523611", "#visit=", "#x52361", "#visit=52361&a"))
    assert run_js("[P.fileOf('01012', 'cards', 'v1'), P.fileOf('52361', 'plans', '')]") == ["cards/010.json?v=v1", "plans/523.json"]


@js
def test_the_index_is_unpacked(made):
    s = {v["stop"]: v for v in run_js("P.unpack(D[0])", made[0])}; assert s["52361"]["road"] == "Lor 6 Toa Payoh" and (s["52361"]["lon"], s["52361"]["lat"], s["52361"]["answers"], s["52361"]["why"]) == (103.8, 1.3, "yyyn", "") and s["52361"]["flags"][1] == {"problem": 1, "rank": 1, "sure": "w", "line": made[0]["stops"][3][7][1][3]}
    assert (s["10009"]["answers"], s["10009"]["why"], s["10009"]["flags"]) == ("", "bus interchange or terminal", [])


@js
def test_a_problem_is_listed_by_rank_and_filtered():
    stops = [quiet(i) for i in (39, 40, 41, 50)] + [quiet(60, flags=[])]; chosen = lambda **o: [int(s["stop"]) - 10000 for s in run_js("P.choose(D[0], D[1])", stops, {"problem": 0, "many": 0, "clear": False, **o})]
    assert chosen() == [50, 41, 40, 39] and chosen(many=40) == [50, 41] and chosen(clear=True) == [41, 39] and chosen(many=40, clear=True) == [41] and chosen(problem=1) == []


@js
def test_search_by_code_name_or_road():
    stops = [quiet(1, stop="52361", name="Blk 1", road="Lor 6 Toa Payoh"), quiet(2, stop="52371", name="Blk 1A", road="Lor 6 Toa Payoh", flags=[]), quiet(3, stop="17171", name="Clementi Stn Exit A", road="C'wealth Ave West", flags=[]), quiet(4, stop="20109", name="Aft Clementi Fire Stn", road="C'wealth Ave West"), quiet(5, stop="80523", name="Opp X", road="Y Rd")]
    found = lambda text: [s["stop"] for s in run_js("P.find(D[0], D[1])", stops, text)]
    assert found("523") == ["52361", "52371"] and found("52371") == ["52371"] and found("  toa  PAYOH ") == ["52361", "52371"] and found("clementi stn") == ["17171", "20109"] and found("stn clem") == ["20109", "17171"] and found("c'wealth") == ["20109", "17171"] == found("C\u2019wealth-Ave") and found("commonwealth avenue") == ["20109", "17171"] == found("commonw") and found("block 1") == ["52361", "52371"] and found("clementi station") == ["17171", "20109"] and found("comm") == ["20109", "17171"] and found("com") == [] and found("station") == ["20109", "17171"] and found("payoh toa x") == [] == found(" ") and found("ayoh") == []


@js
def test_the_list_shows_25_at_a_time(made):
    show = lambda n, **o: Page(run_js("P.listHtml(D[0], D[1], D[2])", [quiet(i, flags=[{"problem": 0, "rank": i, "sure": "w", "line": f"line {i}"}]) for i in range(1, n + 1)], made[0], {"problem": 0, "many": 0, "clear": False, "found": "", "page": 0, **o}))
    p = show(1260, page=1); assert len(p.all("li")) == 25 and [a["href"] for a in p.all("a")][:2] == ["#10026", "#10027"] and "1,260 stops, most buses an hour first." in p.text and "26 to 50 of 1,260" in p.text and [b["data-page"] for b in p.all("button")] == ["0", "2"] and "line 26 Data: some doubt" in p.text
    assert "disabled" in show(60).all("button")[0] and "disabled" in show(60, page=9).all("button")[1] and "51 to 60 of 60" in show(60, page=9).text and show(25).all("button") == [] and "1 stop with more than 40 buses an hour and no known doubt in the data, most" in show(1, many=40, clear=True).text
    none = show(0, problem=2, clear=True).text; assert "No stop with no known doubt in the data." in none and "there is always a doubt" in none and "there is always a doubt" not in show(0, problem=2, clear=True, many=40).text and "1 stop matches \u201ctoa\u201d" in show(1, found="toa").text and "Try a five-digit" in show(0, found="x").text and "2 stops match" in show(2, found="toa").text
    assert "10001 Blk 1 Test Rd Flag: no help to pull out" in show(1, found="toa").text
    row = run_js("P.listHtml(D[0], D[1], D[2])", [quiet(1)], made[0], {"problem": 0, "page": 0}); assert re.sub("<[^>]+>", "", row).count("Blk 1 10001, Test Rd") == 1                         # name and code are two words for a screen reader


@js
def test_a_search_names_stops_without_a_flag_and_stops_that_are_not_judged(made):
    p = Page(run_js("P.listHtml(D[0], D[1], D[2])", [quiet(1, flags=[]), quiet(2, flags=[], why="LTA's drawings show no kerb at this stop"), quiet(3, flags=[], why="Bus interchange")], made[0], {"problem": 0, "found": "blk", "page": 0})); assert "No flag" in p.text and "Not judged: LTA's drawings show no kerb" in p.text and "Not judged: bus interchange" in p.text


def card(made, code, what="P.cardHtml(s, c, D[0])"):
    return Page(run_js(f"(() => {{ const s = P.unpack(D[0]).find(v => v.stop === D[2]), c = (D[1][D[2].slice(0, 3) + '.json'] || {{}})[D[2]] || null; return {what}; }})()", made[0], made[1], code))


@js
def test_the_card_gives_answers_reasons_measures_and_checks(made):
    p, c = card(made, "52361"), made[1]["523.json"]["52361"]; assert "52361 Blk 1 Lor 6 Toa Payoh Buses go north \u00b7 3 services \u00b7 about 45 buses an hour in the morning peak, about 18 in the evening peak \u00b7 2 lanes this way \u00b7 limit 50 km/h" in p.text
    assert "Three of four problems flagged : no help to pull out, too close to signals and too short for its buses." in p.text and [a["class"] for a in p.all("li") if a.get("class")] == ["flag", "flag", "flag", "no"] and "Slow traffic, no bus lane No flag" in p.text and "Too short for its buses Flag" in p.text
    for said in (*c["why"], c["doubts"], *(m[1] for m in c["measures"]), *(m[1] for m in c["not"]), *(v[1] for v in c["checks"]), made[0]["against"]["Longer stop"], "Data: some doubt", "Picked by rules and listed by problem, not by merit. Nobody has judged them on site.", "07:30 and 08:30. One watch of 15 minutes answers all counts. The time is our guess.", "Seen on site on 2026-12-28", "3 minutes watched, 3 buses came, 3 had to wait to pull out, 3 could not enter the stop.", "the drawing was right. No box and no bus lane was seen beside the way out. Seen: 3 of 3 buses had to wait to pull out.", "counted again since this visit"):
        assert " ".join(said.split()) in p.text, said
    assert len(p.all("a", href="#visit=52361")) == 2 and p.all("div", id="plan") and p.all("a", data_back="1") and not p.all("img") and [a["href"] for a in p.all("a") if a["href"].startswith("http")] == ["https://www.openstreetmap.org/?mlat=1.3&mlon=103.8#map=19/1.3/103.8"]


@js
def test_a_visit_shows_only_what_was_counted(made):
    p = card(made, "52371", "P.cardHtml(s, {...c, visits: [{visited_on: '2026-12-28', minutes_watched: 15, buses_came: 0, waited_to_pull_out: null, could_not_enter: null, note: '', older_screen: false, flags: {too_short: {drawing: 'wrong', why: 'W.', seen: ''}, near_signals: {drawing: 'not told', why: '', seen: 'S.'}}}]}, D[0])"); assert "15 minutes watched, 0 buses came." in p.text and "had to wait" not in p.text and "Note:" not in p.text and "counted again" not in p.text
    assert "Too close to signals: not told whether the drawing was right. Seen: S." in p.text and "Too short for its buses: the drawing was wrong. W." in p.text and p.text.count("Seen:") == 1


@js
def test_a_measure_shows_what_speaks_against_it_in_general_and_here(made):
    p = card(made, "52361", "P.cardHtml(s, {...c, measures: [['Longer stop', 'Why so.', 'And this here.']], not: [['Move the stop', 'Too near.']]}, D[0])"); assert "Longer stop Why: Why so. Against: " + made[0]["against"]["Longer stop"] + " And this here." in p.text and "open" not in p.all("details")[0]
    p = card(made, "52361", "P.cardHtml(s, {...c, measures: [], not: [['Move the stop', 'Too near.']]}, D[0])"); assert "None is suggested here." in p.text and "Move the stop: Too near." in p.text.replace(" :", ":") and "open" in p.all("details")[0]


@js
def test_the_card_of_an_estimate_a_quiet_stop_and_one_that_is_left_out(made):
    e, q, out = card(made, "52371"), card(made, "01012"), card(made, "10009"); assert "Too short for its buses Our estimate only" in e.text and "Also seen: A second-hand list names a signal for buses" in e.text and "Less sure because:" in e.text and "No flag for any of the four problems." in e.text and "Data: some doubt" in e.text and "Measures to consider" not in e.text
    assert "The screen has no question for this stop." in q.text and len(q.all("a", href="#visit=01012")) == 1 and "Not judged : bus interchange or terminal." in out.text and not out.all("div", id="plan") and " ".join(EVIL.split()) in q.text and not q.all("img") and "Data:" not in q.text


@js
def test_numbers_of_buses_in_words():
    assert run_js("D[0].map(P.about)", [None, 0.7, 0.75, 1.4, 1.5, 45.4]) == ["", "less than 1 bus an hour", "about 1 bus an hour", "about 1 bus an hour", "about 2 buses an hour", "about 45 buses an hour"]


STORE = "const m = new Map(D[0]); const store = {get length() { return m.size; }, key: i => [...m.keys()][i], getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => { if (full) throw new Error('full'); m.set(k, String(v)); }, removeItem: k => m.delete(k)}; let full = false;"


@js
def test_a_visit_is_kept_read_again_and_forgotten():
    out = run_js("(() => {" + STORE + """ const v = P.blank("52361", [["distance", "Pace."], ["help", "Look."]], "2026-12-28", "abc"); const empty = P.begun(v); v.note = "a \\"b\\""; const ok = P.keep(store, v), w = P.blank("01012", [], "2026-12-29", "abc"); P.keep(store, w);
      const again = P.kept(store, "52361"), all = P.all(store).map(x => x.stop); full = true; const no = P.keep(store, v); P.forget(store, "52361"); return {v, empty, begun: P.begun(v), ok, again, all, no, gone: P.kept(store, "52361"), bad: P.kept(store, "77777") || P.kept(store, "88888"), left: P.all(store).length, dead: [P.keep(null, v), P.kept(null, "52361"), P.all(null)]}; })()""",
                 [["other", "1"], ["stop-visit-77777", "{broken"], ["stop-visit-1", "{}"], ["stop-visit-88888", '{"stop": "1"}'], ["x-stop-visit-99999", '{"stop": "99999"}']])
    v = out["v"]; assert list(v) != [] and set(v) == set(sv.COLUMNS) and (v["check_1"], v["check_2"], v["check_3"], v["visited_on"], v["screen"]) == ("distance", "help", "", "2026-12-28", "abc") and (out["empty"] or "") == "" and out["begun"]
    assert out["ok"] and out["again"] == v and out["all"] == ["01012", "52361"] and out["no"] is False and out["gone"] is None is out["bad"] and out["left"] == 1 and out["dead"] == [False, None, []]


@js
def test_a_visit_set_aside_is_not_written_over():
    out = run_js("(() => {" + STORE + """ const v = {...P.blank("52361", [], "2026-12-28", "abc"), note: "first"}, w = {...v, start_time: "17:00", note: "second"}, x = {...v, visited_on: "2026-12-27", note: "older"}; P.keep(store, v); const did = [P.setAside(store, v), P.setAside(store, w), P.setAside(store, x)]; P.forget(store, "52361");
      const left = P.kept(store, "52361"); P.keep(store, {...P.blank("52361", [], "2026-12-29", "abc"), note: "new"}); full = true; return [did, left, P.all(store).map(q => q.note), P.setAside(store, v), P.setAside(null, v)]; })()""", [])
    assert out == [[True] * 3, None, ["older", "first", "second", "new"], False, False]


@js
def test_two_visits_on_one_day_without_a_time_are_both_kept():
    """The review entered a morning and an evening visit at 52361 and found only the second in the file."""
    out = run_js("(() => {" + STORE + """ const v = {...P.blank("52361", [], "2026-12-28", "abc")}, w = n => ({...v, note: n}); const did = ["morning", "evening", "third", "third"].map(n => P.setAside(store, w(n))); return [did, P.all(store).map(q => q.note), [...m.keys()].sort()]; })()""", [])
    assert out == [[True] * 4, ["morning", "evening", "third", "third"], ["stop-visit-52361 2026-12-28 ", "stop-visit-52361 2026-12-28  2", "stop-visit-52361 2026-12-28  3", "stop-visit-52361 2026-12-28  4"]]


@js
def test_the_start_is_filled_in_only_today_and_only_once():
    assert run_js("[P.startsNow({visited_on: '2026-12-28', start_time: ''}, '2026-12-28', '07:41'), P.startsNow({visited_on: '2026-12-28', start_time: '07:30'}, '2026-12-28', '07:41'), P.startsNow({visited_on: '2026-12-27', start_time: ''}, '2026-12-28', '07:41')]") == ["07:41", "", ""]


@js
def test_a_kept_visit_can_be_shown_without_its_card(made):
    p = Page(run_js("(() => { const s = P.unpack(D[0])[0], v = {...P.blank('01012', [['distance', 'x'], ['gone', 'y'], ['help', 'z']], '2026-12-28', 'abc'), answer_1: 'yes'}; return P.formHtml(s, P.inShort(v, D[0]), D[0], v, false); })()", made[0])); q = sv.load_checks()
    assert len(p.all("fieldset")) == 2 and f"1. {q['distance']['question']}" in p.text and f"2. {q['help']['question']}" in p.text and p.all("input", name="answer_1", value="yes")[0].get("checked", 0) is None


@js
def test_the_csv_is_what_stop_visits_reads(tmp_path):
    v = {**dict.fromkeys(sv.COLUMNS[::-1], ""), "stop": "01012", "visited_on": "2026-12-28", "buses_came": "7", "check_1": "distance", "answer_1": "could not see", "measured_1": "3.5", "note": "a,\"b\"\nc \u7ad9"}
    text = run_js("P.csv([D[0], {...D[0], stop: '52361', note: 'two' + String.fromCharCode(10) + 'lines'}, {...D[0], note: 'say \"no\"'}], D[1])", v, sv.COLUMNS); (tmp_path / "v.csv").write_text("\ufeff" + text, encoding="utf-8", newline=""); got = sv.read_visits(tmp_path / "v.csv")
    assert text.count("\r\n") == 4 and len(got) == 3 and got[0]["note"] == v["note"] and got[0]["answer_1"] == "could not see" and got[0]["measured_1"] == 3.5 and got[0]["could_not_enter"] is None and got[1]["note"] == "two\nlines" and got[2]["note"] == 'say "no"'


@js
def test_the_text_of_a_visit_and_what_does_not_fit(made):
    v = {**dict.fromkeys(sv.COLUMNS, ""), "stop": "52361", "visited_on": "2026-12-28", "start_time": "07:30", "minutes_watched": "15", "buses_came": "4", "waited_to_pull_out": "0", "answer_1": "no", "measured_1": "16", "note": "wet"}
    said = run_js("P.words(D[0], {name: 'Blk 1', road: 'Lor 6'}, [['distance', 'Pace it.'], ['help', 'Look.']], D[1])", v, made[0]).split("\n")
    assert said == ["Site check at bus stop 52361, Blk 1, Lor 6", "2026-12-28, from 07:30, 15 minutes watched", "Buses that came: 4; Had to wait to pull out: 0", "1. Pace it.", "   Is it about as long as in the drawing? no. Metres you paced: 16", "2. Look.", "   Is one of the three there? not answered", "Note: wet", ""]
    odd = lambda **c: run_js("P.odd(D[0])", {**v, **c}); assert odd() == "" and odd(waited_to_pull_out="4") == "" and "More buses waited" in odd(waited_to_pull_out="5") and "could not enter than came" in odd(could_not_enter="5") and "below 0" in odd(measured_5="-1") and "below 0" not in odd(measured_5="0") and "whole numbers" in odd(buses_came="4.5") and "whole numbers" in odd(minutes_watched="2.5") and "whole" not in odd(measured_1="4.5")


@js
def test_the_form_asks_every_check_and_shows_what_was_kept(made):
    checks = made[1]["523.json"]["52361"]["checks"]; n = len(checks); p = card(made, "52361", "P.formHtml(s, c, D[0], {...P.blank('52361', c.checks, '2026-12-28', 'abc'), answer_2: 'no', buses_came: '4', note: '<b>' + String.fromCharCode(34)}, true)")
    assert len(p.all("fieldset")) == n and len(p.all("input", type="radio")) == 3 * n and [(a["name"], a["value"]) for a in p.all("input", type="radio") if "checked" in a] == [("answer_2", "no")] and p.all("input", name="buses_came")[0]["value"] == "4" and '<b>"' in p.words and not p.all("b", x="")
    questions = sv.load_checks(); assert all(questions[k]["question"] in p.text and v in p.text for k, v in checks) and {a["name"] for a in p.all("input") if a["name"].startswith("measured")} == {f"measured_{i}" for i, (k, _) in enumerate(checks, 1) if questions[k]["measure"]}
    names = {a["name"] for a in p.all("input") + p.all("textarea") if "name" in a}; assert {"visited_on", "start_time", *sv.COUNTS, "note"} <= names <= set(sv.COLUMNS); labelled = {a["for"] for a in p.all("label") if "for" in a}; assert all(a.get("id") in labelled for a in p.all("input") + p.all("textarea") if a.get("type") != "radio" and a.get("id") != "byhand")
    assert "Kept only in this browser." in p.text and "Nothing is sent anywhere." in p.text and "no names of people" in p.text and "Download all kept visits" in p.text and p.all("button", data_new="1") and p.all("button", data_copy="visit") and p.all("button", data_download="one") and p.all("button", data_clear="1") and p.text.index("Buses that could not enter") < p.text.index("The checks") and "The time is our guess." in p.text and p.all("p", id="earlier") and "Download all" not in card(made, "52371", "P.formHtml(s, c, D[0], P.blank('52371', c.checks, '', ''), false)").text


@js
def test_the_map_projects_zooms_and_finds_the_nearest_stop():
    out = run_js("""(() => { const v = {lon: 103.8, lat: 1.35, per: 1000}, w = 600, h = 400, a = P.project(v, w, h, 103.9, 1.4), b = P.unproject(v, w, h, a[0], a[1]), all = P.whole(w, h), z = P.zoom(all, w, h, 100, 100, 4), before = P.unproject(all, w, h, 100, 100), after = P.unproject(z, w, h, 100, 100);
      const s = [{lon: 103.8, lat: 1.35, n: 1}, {lon: 103.81, lat: 1.35, n: 2}], near = (x, y, r) => (P.nearest(s, v, w, h, x, y, r) || {}).n || 0; return {a, b, out: P.zoom(z, w, h, 300, 200, 0.01), all, before, after, closest: P.zoom(all, w, h, 0, 0, 1e9).per, near: [near(302, 200, 9), near(308, 200, 9), near(330, 200, 9), near(300, 208, 9), near(300, 211, 9)],
      around: P.around(s, w, h), one: P.around([s[0]], w, h)}; })()""")
    assert out["a"] == pytest.approx([400, 150]) and out["b"] == pytest.approx([103.9, 1.4]) and out["out"] == out["all"] and out["before"] == pytest.approx(out["after"]) and out["closest"] == 60000 and out["near"] == [1, 2, 0, 1, 0]
    assert out["around"]["lon"] == pytest.approx(103.805) and out["one"]["per"] == pytest.approx(0.8 * 400 / 0.045)


@js
def test_the_first_stretch_of_road_holds_all_distances():
    f = lambda marks, wide=True: run_js("P.stretch(D[0], D[1])", marks, wide); assert f([]) == [-45, 65] and f([], False) == [-30, 50] and f([[8, 82, "", 0], [-24, 40, "", 1]]) == [-45, 97] and f([[-50, 0, "", 0], [10, 170, "", 1]], False) == [-60, 180]
