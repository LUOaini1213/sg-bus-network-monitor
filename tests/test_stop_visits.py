"""Site visits against the screen: src/stop_visits.py on made-up visits to made-up stops, and the committed list, which has no visit yet."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_screen as ss  # noqa: E402
import stop_visits as sv  # noqa: E402

R, CHECKS = ss.load_rules(), sv.load_checks()


def write(folder, *rows, columns=None):
    """A file as the form of the page writes it: byte order mark, CRLF, one row per visit."""
    f = folder / "visits.csv"; pd.DataFrame([{**dict.fromkeys(sv.COLUMNS, ""), "stop": "10001", "visited_on": "2026-12-28", **r} for r in rows], columns=columns or sv.COLUMNS).to_csv(f, index=False, encoding="utf-8-sig", lineterminator="\r\n"); return f


def flagged(**changes):
    """One row of the screen with all four flags."""
    r = {"stop": "10001", "no_help_out": "yes", "near_signals": "yes", "design_distance_m": 80.0, "gap_to_signals_m": 74.5, "too_short": "yes", "asks_for_buses": 2.0, "slow_no_bus_lane": "yes"}; return pd.Series({**r, **changes})


def visit(*seen, **more):
    v = {**dict.fromkeys(sv.COLUMNS, ""), "stop": "10001", "visited_on": "2026-12-28", **dict.fromkeys(sv.COUNTS), **{f"measured_{i}": None for i in range(1, 6)}, **more}
    for i, (kind, answer, measured) in enumerate(seen, 1):
        v.update({f"check_{i}": kind, f"answer_{i}": answer, f"measured_{i}": measured})
    return v


# ---------------------------------------------------------------- the rows
def test_reads_what_the_form_writes(tmp_path):
    v = sv.read_visits(write(tmp_path, {"stop": "1012", "minutes_watched": "15", "buses_came": "20", "waited_to_pull_out": "20", "check_1": "distance", "answer_1": "no", "measured_1": "76.5", "note": "a, \"b\"\nc"}), {"01012"})
    assert len(v) == 1 and v[0]["stop"] == "01012" and v[0]["minutes_watched"] == 15 and v[0]["could_not_enter"] is None and v[0]["note"] == "a, \"b\"\nc" and sv.seen(v[0]) == {"distance": ("no", 76.5)}


@pytest.mark.parametrize("row, message", [
    ({"stop": "99999"}, "no such stop"), ({"visited_on": "28/12/2026"}, "2026-12-31"), ({"visited_on": ""}, "2026-12-31"), ({"buses_came": "many"}, "buses_came is not a number"), ({"measured_3": "-2"}, "measured_3 is not a number"), ({"minutes_watched": "nan"}, "minutes_watched is not a number"),
    ({"buses_came": "5", "waited_to_pull_out": "6"}, "waited_to_pull_out is larger"), ({"buses_came": "5", "could_not_enter": "6"}, "could_not_enter is larger"), ({"answer_2": "maybe"}, "answer_2 must be one of yes, no, could not see"), ({"check_5": "weather"}, "unknown check weather")])
def test_says_what_is_wrong_and_where(tmp_path, row, message):
    with pytest.raises(ValueError, match="line 3") as e:
        sv.read_visits(write(tmp_path, {}, row), {"10001"})
    assert message in str(e.value)


def test_the_columns_have_to_be_the_known_ones(tmp_path):
    with pytest.raises(ValueError, match="needs these columns: stop, visited_on"):
        sv.read_visits(write(tmp_path, {}, columns=sv.COLUMNS[::-1]))


# ---------------------------------------------------------------- the kinds of check
def test_a_sentence_belongs_to_one_kind_of_check():
    assert sv.check_id("Count the lanes that turn right at the stop line: 2 of 4 in OpenStreetMap.", CHECKS) == "right_turn_lanes" and sv.check_id("Count the lanes that turn right at the stop line; the map does not say.", CHECKS) == "right_turn_lanes_open"
    for bad in ("Look at the sky.", "Pace the distance from here. Pace the straight part."):
        with pytest.raises(ValueError, match="kinds of check fit"):
            sv.check_id(bad, CHECKS)


def test_numbered_checks_are_taken_apart():
    assert sv.split_checks("1. Pace it: 2. 5 m or 3 m. 2. Look. At what? 3. Go.") == ["Pace it: 2. 5 m or 3 m.", "Look. At what?", "Go."] and sv.split_checks("") == []


# ---------------------------------------------------------------- the comparison
@pytest.mark.parametrize("problem, seen, street, words", [
    ("no_help_out", [("help", "no", None)], "agrees", "No box and no bus lane"), ("no_help_out", [("help", "yes", None)], "differs", "There is a give-way box"), ("no_help_out", [("help", "could not see", None)], "not told", ""), ("no_help_out", [], "not told", ""),
    ("near_signals", [("distance", "no", 79.0)], "agrees", "79 m paced, LTA asks for 80 m"), ("near_signals", [("distance", "", 80.0)], "differs", "80 m paced"), ("near_signals", [("distance", "yes", None)], "agrees", "about as in the drawing"), ("near_signals", [("distance", "no", None)], "not told", "no figure"),
    ("near_signals", [("distance", "yes", 20.0), ("junction", "no", None)], "differs", "do not control a junction"), ("near_signals", [("junction", "yes", None)], "not told", ""),
    ("too_short", [("room", "no", 29.9)], "agrees", "room for 1 bus; LTA's size table asks for room for 2"), ("too_short", [("room", "no", 30.0)], "differs", "30 m paced, room for 2 buses"), ("too_short", [("room", "yes", None)], "agrees", "about as long"), ("too_short", [("room", "no", None)], "not told", "no figure"),
    ("slow_no_bus_lane", [("bus_lane", "yes", 3.0)], "differs", "There is a bus lane"), ("slow_no_bus_lane", [("bus_lane", "no", None), ("queue", "yes", None)], "agrees", "the queue reaches"), ("slow_no_bus_lane", [("bus_lane", "no", None), ("queue", "no", None)], "differs", "did not reach"),
    ("slow_no_bus_lane", [("bus_lane", "no", None)], "not told", "nothing is known about the queue"), ("slow_no_bus_lane", [("queue", "yes", None)], "not told", "")])
def test_what_the_street_says_about_a_flag(problem, seen, street, words):
    got = sv.compare(flagged(), visit(*seen), R)[problem]; assert got[0] == street and words in got[1] and (words != "" or got[1] == "")


def test_only_flags_are_compared_and_a_line_beside_the_way_out_needs_the_answer():
    assert sv.compare(flagged(no_help_out="no", near_signals="cannot tell", too_short="our estimate only", slow_no_bus_lane="no"), visit(("help", "yes", None)), R) == {}
    assert sv.compare(flagged(gap_to_signals_m=-3.0), visit(("distance", "yes", 3.0)), R)["near_signals"] == ("agrees", "The distance is about as in the drawing, LTA asks for 80 m.")


def test_the_result_counts_visits_stops_and_flags():
    screen = pd.DataFrame([flagged(), flagged(stop="10002", no_help_out="no", near_signals="no", too_short="no")]); a, b = visit(("help", "yes", None), ("room", "yes", None), screen="old"), visit(("bus_lane", "yes", None), stop="10002", note="busy", screen="now")
    r = sv.result([b, a, visit(visited_on="2026-12-27")], screen, R, "now"); assert (r["visits"], r["stops"], r["flags_looked_at"]) == (3, 2, {"agrees": 1, "differs": 2, "not told": 6}) and [(v["stop"], v["visited_on"], v["older_screen"]) for v in r["by_visit"]] == [("10001", "2026-12-27", False), ("10001", "2026-12-28", True), ("10002", "2026-12-28", False)]
    assert r["by_visit"][2]["note"] == "busy" and r["by_visit"][1]["flags"]["no_help_out"] == {"street": "differs", "why": "There is a give-way box, a yellow box or a bus lane beside the way out."}


def test_a_run_from_file_to_file(tmp_path):
    (tmp_path / "stop_screen.csv").write_bytes((ss.OUT / "stop_screen.csv").read_bytes()); f = write(tmp_path, {"stop": "52361", "check_1": "distance", "answer_1": "yes", "measured_1": "85"}); sv.main(["--visits", str(f), "--out", str(tmp_path)])
    r = json.loads((tmp_path / "stop_visits.json").read_text(encoding="utf-8")); assert r["stops"] == 1 and r["by_visit"][0]["flags"]["near_signals"] == {"street": "differs", "why": "85 m paced, LTA asks for 80 m."} and r["by_visit"][0]["older_screen"] is False
    now = ss.sha(tmp_path / "stop_screen.csv")[:12]; f = write(tmp_path, {"stop": "52361", "screen": now}, {"stop": "52361", "screen": "0" * 12, "visited_on": "2026-12-29"}, {"stop": "52129"}); assert [v["older_screen"] for v in sv.main(["--visits", str(f), "--out", str(tmp_path)])["by_visit"]] == [False, False, True] and ss.stops_visited(f) == 2


# ---------------------------------------------------------------- the committed list
def test_the_committed_result_follows_from_the_committed_list():
    """The list may get rows one day; no visit is claimed anywhere before that."""
    t = ss.read(ss.OUT / "stop_screen.csv"); old = json.loads((ss.OUT / "stop_visits.json").read_text(encoding="utf-8")); assert old == sv.result(sv.read_visits(stops=set(t.stop)), t, R, ss.sha(ss.OUT / "stop_screen.csv")[:12])
    assert old["stops"] == json.loads((ss.OUT / "stop_screen_summary.json").read_text(encoding="utf-8"))["site_visits"] == ss.stops_visited() == 0


def test_every_check_of_the_screen_has_its_question():
    kinds = {sv.check_id(v, CHECKS) for text in ss.read(ss.OUT / "stop_screen.csv").check_on_site.dropna().unique() for v in sv.split_checks(text)}; assert kinds == set(CHECKS)
    assert all(c["question"].endswith("?") and c["problem"] in ("", *ss.PROBLEMS) for c in CHECKS.values())
