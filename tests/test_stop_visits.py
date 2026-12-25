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
    ({"buses_came": "2.5"}, "buses_came must be a whole number, not 2.5"), ({"buses_came": "5", "waited_to_pull_out": "6"}, "waited_to_pull_out is larger"), ({"buses_came": "5", "could_not_enter": "6"}, "could_not_enter is larger"), ({"answer_2": "maybe"}, "answer_2 must be one of yes, no, could not see"), ({"check_5": "weather"}, "unknown check weather")])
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
@pytest.mark.parametrize("problem, seen, drawing, words", [
    ("no_help_out", [("help", "no", None)], "right", "No box and no bus lane"), ("no_help_out", [("help", "yes", None)], "wrong", "There is a bus priority box"), ("no_help_out", [("help", "could not see", None)], "not told", ""), ("no_help_out", [], "not told", ""),
    ("near_signals", [("distance", "no", 71.9)], "right", "72 m paced, LTA asks for 80 m."), ("near_signals", [("distance", "", 88.1)], "wrong", "88 m paced"), ("near_signals", [("distance", "no", 72.0)], "not told", "72 m paced, LTA asks for 80 m: too near to it to tell"), ("near_signals", [("distance", "no", 88.0)], "not told", "too near"),
    ("near_signals", [("distance", "yes", None)], "not told", "about as in the drawing, but that is too near to the 80 m"), ("near_signals", [("distance", "no", None)], "not told", "no figure"),
    ("near_signals", [("distance", "yes", 20.0), ("junction", "no", None)], "wrong", "do not control a junction"), ("near_signals", [("junction", "yes", None)], "not told", ""),
    ("too_short", [("room", "no", 26.9)], "right", "27 m paced, room for 1 bus; LTA's size table asks for room for 2"), ("too_short", [("room", "no", 33.1)], "wrong", "33 m paced, room for 2 buses"), ("too_short", [("room", "no", 30.0)], "not told", "too near to the length for 2 buses"), ("too_short", [("room", "no", 27.0)], "not told", "too near"),
    ("too_short", [("room", "yes", None)], "right", "about as long"), ("too_short", [("room", "no", None)], "not told", "no figure"),
    ("slow_no_bus_lane", [("bus_lane", "yes", 3.0)], "wrong", "There is a bus lane"), ("slow_no_bus_lane", [("bus_lane", "no", None)], "right", "No bus lane was seen"), ("slow_no_bus_lane", [("queue", "yes", None)], "not told", "")])
def test_was_the_drawing_right(problem, seen, drawing, words):
    got = sv.compare(flagged(), visit(*seen), R)[problem]; assert got[0] == drawing and words in got[1] and (words != "" or got[1] == "")


@pytest.mark.parametrize("problem, seen, counts, words", [
    ("no_help_out", [], {"buses_came": 24.0, "waited_to_pull_out": 0.0}, "0 of 24 buses had to wait to pull out."), ("no_help_out", [("pull_out", "yes", 40.0)], {"buses_came": 24.0, "waited_to_pull_out": 3.0}, "3 of 24 buses had to wait to pull out."), ("no_help_out", [("pull_out", "yes", 40.0)], {"buses_came": 24.0}, "A bus had to wait for a gap."),
    ("no_help_out", [("pull_out", "no", None)], {"waited_to_pull_out": 0.0}, "No bus had to wait for a gap."), ("no_help_out", [], {"buses_came": 0.0, "waited_to_pull_out": 0.0}, ""), ("near_signals", [("right_turns", "yes", None)], {}, "The buses that turn right reached their lane before the stop line."), ("near_signals", [("right_turns", "no", None)], {}, "Buses that turn right did not reach"),
    ("near_signals", [], {}, ""), ("too_short", [], {"buses_came": 24.0, "could_not_enter": 2.0}, "2 of 24 buses could not enter the stop."), ("too_short", [("buses_at_once", "yes", 2.0)], {}, "A bus waited behind the bay."), ("too_short", [("buses_at_once", "no", 2.0)], {}, "No bus waited behind the bay."),
    ("slow_no_bus_lane", [("queue", "yes", None)], {}, "The queue reached the stop."), ("slow_no_bus_lane", [("queue", "no", None)], {}, "The queue did not reach the stop."), ("slow_no_bus_lane", [("queue", "could not see", None)], {}, "")])
def test_what_was_seen_of_the_problem_stands_apart(problem, seen, counts, words):
    got = sv.compare(flagged(), visit(*seen, **counts), R)[problem]; assert (got[2].startswith(words) if words else got[2] == "") and got[0] == "not told"


def test_only_flags_are_compared_and_a_line_beside_the_way_out_needs_the_answer():
    assert sv.compare(flagged(no_help_out="no", near_signals="cannot tell", too_short="our estimate only", slow_no_bus_lane="no"), visit(("help", "yes", None)), R) == {}
    assert sv.compare(flagged(gap_to_signals_m=-3.0), visit(("distance", "yes", 3.0)), R)["near_signals"][:2] == ("right", "The distance is about as in the drawing, LTA asks for 80 m.")


def test_the_result_counts_visits_stops_and_flags():
    screen = pd.DataFrame([flagged(), flagged(stop="10002", no_help_out="no", near_signals="no", too_short="no")]); a, b = visit(("help", "yes", None), ("room", "yes", None), screen="old"), visit(("bus_lane", "yes", None), stop="10002", note="busy", screen="now")
    r = sv.result([b, a, visit(visited_on="2026-12-27")], screen, R, "now"); assert (r["visits"], r["stops"], r["drawing_at_the_flags"]) == (3, 2, {"right": 1, "wrong": 2, "not told": 6}) and [(v["stop"], v["visited_on"], v["older_screen"]) for v in r["by_visit"]] == [("10001", "2026-12-27", False), ("10001", "2026-12-28", True), ("10002", "2026-12-28", False)]
    assert r["by_visit"][2]["note"] == "busy" and r["by_visit"][1]["flags"]["no_help_out"] == {"drawing": "wrong", "why": "There is a bus priority box, a yellow box or a bus lane beside the way out.", "seen": ""}


def test_a_run_from_file_to_file(tmp_path):
    (tmp_path / "stop_screen.csv").write_bytes((ss.OUT / "stop_screen.csv").read_bytes()); f = write(tmp_path, {"stop": "42259", "check_1": "distance", "answer_1": "yes", "measured_1": "95", "buses_came": "11", "waited_to_pull_out": "4"}); sv.main(["--visits", str(f), "--out", str(tmp_path)])
    r = json.loads((tmp_path / "stop_visits.json").read_text(encoding="utf-8")); assert r["stops"] == 1 and r["by_visit"][0]["flags"]["near_signals"] == {"drawing": "wrong", "why": "95 m paced, LTA asks for 80 m.", "seen": ""} and r["by_visit"][0]["flags"]["no_help_out"] == {"drawing": "not told", "why": "", "seen": "4 of 11 buses had to wait to pull out."} and r["by_visit"][0]["older_screen"] is False
    now = ss.sha(tmp_path / "stop_screen.csv")[:12]; f = write(tmp_path, {"stop": "52361", "screen": now}, {"stop": "52361", "screen": "0" * 12, "visited_on": "2026-12-29"}, {"stop": "52129"}); assert [v["older_screen"] for v in sv.main(["--visits", str(f), "--out", str(tmp_path)])["by_visit"]] == [False, False, True] and ss.stops_visited(f) == 2


# ---------------------------------------------------------------- the committed list
def test_the_committed_result_follows_from_the_committed_list():
    """The list may get rows one day; no visit is claimed anywhere before that."""
    t = ss.read(ss.OUT / "stop_screen.csv"); old = json.loads((ss.OUT / "stop_visits.json").read_text(encoding="utf-8")); assert old == sv.result(sv.read_visits(stops=set(t.stop)), t, R, ss.sha(ss.OUT / "stop_screen.csv")[:12])
    assert old["stops"] == json.loads((ss.OUT / "stop_screen_summary.json").read_text(encoding="utf-8"))["site_visits"] == ss.stops_visited() == 0


def test_every_check_of_the_screen_has_its_question():
    kinds = {sv.check_id(v, CHECKS) for text in ss.read(ss.OUT / "stop_screen.csv").check_on_site.dropna().unique() for v in sv.split_checks(text)}; assert kinds == set(CHECKS)
    assert all(c["question"].endswith("?") and c["problem"] in ("", *ss.PROBLEMS) for c in CHECKS.values())
