"""The committed page (docs/stops.html with its index, cards, script and style) follows from the committed tables and keeps to its limits. The rules
behind it are tested in test_stop_page.py; the planted bugs do not run this file."""
import gzip
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import dashboard  # noqa: E402
import stop_page as pg  # noqa: E402
import stop_screen as ss  # noqa: E402
import stop_visits as sv  # noqa: E402
from test_stop_page import Page, js, run_js  # noqa: E402

DOCS, OUT = ROOT / "docs", ROOT / "outputs"


def text(name):
    return (DOCS / name).read_text(encoding="utf-8")


def j(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def index():
    return j(DOCS / "stops_index.json")


@pytest.fixture(scope="module")
def cards():
    return {s: c for f in (DOCS / "cards").glob("*.json") for s, c in j(f)["stops"].items()}


@pytest.fixture(scope="module")
def table():
    return ss.read(OUT / "stop_screen.csv").fillna("").set_index("stop", drop=False)


def test_the_committed_page_follows_from_the_committed_tables(tmp_path):
    pg.main(["--docs", str(tmp_path)]); same = lambda name: (tmp_path / name).read_text(encoding="utf-8") == text(name)
    new, old = ({f.name for f in (folder / "cards").iterdir()} for folder in (tmp_path, DOCS)); assert new == old and all(same(f"cards/{f}") for f in new) and same("stops_index.json") and same("stops.html"), "run python src/stop_page.py"


# ---------------------------------------------------------------- numbers and answers
def test_counts_on_the_page_are_those_of_the_table(index, table):
    s = j(OUT / "stop_screen_summary.json"); page = Page(text("stops.html")); buttons = re.findall(r'data-problem="(\d)"[^>]*><b>([\d,]+)</b> <span>([^<]+)<', text("stops.html"))
    assert buttons == [(str(i), f"{(table[p] == 'yes').sum():,}", ss.capital(title)) for i, (p, title) in enumerate(ss.PROBLEMS.items())] and [int(b[1].replace(",", "")) for b in buttons] == [v["yes"] for v in s["problems"].values()]
    assert [sum(f[0] == i for v in index["stops"] for f in v[7]) for i in range(4)] == [int(b[1].replace(",", "")) for b in buttons] and f"{(table.left_out == '').sum():,} street bus stops" in page.text and len(index["stops"]) == len(table)
    e = [j(OUT / f"stop_screen_by_eye{k}.json")["stops_with_all_answers_unchanged"] for k in ("", "_2")]; assert f"AI agents read {e[0]['of'] + e[1]['of']} of the drawings again by eye, without seeing the answers; at {e[0]['yes'] + e[1]['yes']} all four" in page.text


def test_every_stop_has_the_answers_ranks_and_reasons_of_the_table(index, cards, table):
    letters = {"yes": "y", "no": "n", "cannot tell": "u", "our estimate only": "e"}; assert set(cards) == set(table.stop[table.left_out == ""])
    for v in index["stops"]:
        row = table.loc[v[0]]
        if row.left_out:
            assert index["left_out"][v[6]] == row.left_out and v[7] == []; continue
        assert v[6] == "".join(letters[row[p]] for p in ss.PROBLEMS) and [(f[0], f[1], index["sure"][f[2]][0]) for f in v[7]] == [(i, int(row[f"{p}_rank"]), row[f"{p}_sure"]) for i, p in enumerate(ss.PROBLEMS) if row[p] == "yes"]
        c = cards[v[0]]; assert len(c["why"]) == 4 and all(c["why"][i] == row[f"{p}_why"] if row[f"{p}_why"] else c["why"][i].endswith(".") for i, p in enumerate(ss.PROBLEMS)) and " ".join(f"{i}. {t}" for i, (_, t) in enumerate(c.get("checks", []), 1)) == row.check_on_site and c.get("time", "") == row.visit
        assert "; ".join(m[0] for m in c.get("measures", [])) == row.measures and not re.search(r"\bnan\b|None|undefined", json.dumps(c))


@pytest.mark.parametrize("stop, letters, words, marks", [
    ("42259", "yyyu", "66 m before the stop line", ["way out, 34 m: no box, no bus lane", "66 m to the stop line", "LTA asks for 80 m", "19 m straight, room for 1 bus", "LTA's length for 2 buses, 32 m, place not decided"]), ("28289", "uyyn", "The drawing shows a yellow box beside the way out", ["98 m to the stop line", "LTA asks for 120 m", "17 m straight, room for 1 bus", "LTA's length for 4 buses, 74 m, place not decided"]),
    ("52361", "nuyn", "may not need to change lanes", ["75 m to the stop line", "LTA asks for 20 m", "or for 80 m", "20 m straight, room for 1 bus", "LTA's length for 4 buses, 74 m, place not decided"]), ("52129", "ynyn", "About 96 buses an hour", ["way out, 28 m: no box, no bus lane", "11 m straight, room for 1 bus", "LTA's length for 4 buses, 74 m, place not decided"]),
    ("17171", "nnun", "The room for buses is not known", []), ("58141", "nynn", "The way out of the bay ends 2 m before", ["2 m to the stop line", "LTA asks for 30 m"]), ("76191", "nuyu", "115 m before the stop line", ["115 m to the stop line", "LTA asks for 80 m", "or for 120 m", "25 m straight, room for 1 bus", "LTA's length for 5 buses, 88 m, place not decided"])])
def test_fixed_stops_show_the_right_card(index, cards, stop, letters, words, marks):
    v = next(v for v in index["stops"] if v[0] == stop); c = cards[stop]; assert v[6] == letters and any(words in w for w in c["why"]) and [m[2] for m in c.get("marks", [])] == marks


@js
def test_the_cards_of_these_stops_are_drawn_from_the_committed_files(index, cards):
    for stop in ("42259", "28289", "52361", "52129", "17171", "58141", "76191", "61039"):
        p = Page(run_js("P.cardHtml(P.unpack({...D[0], stops: D[0].stops.filter(v => v[0] === D[2])})[0], D[1], D[0])", index, cards[stop], stop)); c = cards[stop]; n = sum(a.get("class") == "flag" for a in p.all("li")); assert f"{stop} " in p.text and all(" ".join(w.split()) in p.text for w in c["why"])
        assert n == sum(v == "y" for v in next(v for v in index["stops"] if v[0] == stop)[6]) and p.text.count("Data:") == n and len(p.all("div", id="plan")) == 1


def test_numbers_beside_the_drawing_are_those_of_the_sentences(cards, table):
    """What the drawing says about a flag stands in the reason as well."""
    for s, c in cards.items():
        why = c["why"][1]
        for a, b, label, asked in c.get("marks", []):
            assert b > a and len(label) <= 53, (s, label)
            if table.near_signals[s] == "yes" and (m := re.match(r"([\d.]+) m to the|(?:way out|stop) ends ([\d.]+) m past", label)):
                assert f" {m[1] or m[2]} m {'before' if m[1] else 'past'} the stop line" in why, (s, label, why)
            if m := re.match(r"LTA's length for (\d) buses, (\d+) m", label):
                assert asked and b - a == pytest.approx(float(m[2]), abs=.11) and int(m[1]) == table.asks_for_buses[s], (s, label)
            if table.near_signals[s] == "yes" and re.fullmatch(r"LTA asks for \d+ m", label):
                assert asked and f"at least {label.split()[-2]} m" in why and b - a == pytest.approx(float(label.split()[-2]), abs=.11), (s, label)
            if m := re.match(r"([\d.]+) m (?:straight|outline), room for (\d)", label):
                assert (table.too_short_why[s] == "" or "cannot be said how often" in table.too_short_why[s] or f"{m[1]} m long, room for {m[2]}" in c["why"][2]) and int(m[2]) == table.fits_buses[s], (s, label)


def test_no_sentence_of_a_card_denies_another(cards):
    """The first answer and the label in the drawing say "no box" together or not at all."""
    for s, c in cards.items():
        said = "no yellow box beside the way out" in c["why"][0]; label = any("no box, no bus lane" in m[2] for m in c.get("marks", [])); assert not label or said, s
        assert not ("did not count" in c["why"][0] and (said or any(m[0].endswith(("box", "bay exit")) for m in c.get("measures", [])) or any(k == "help" for k, _ in c.get("checks", [])))), s
        assert not ("did not count" in c["why"][3] and any(k == "bus_lane" for k, _ in c.get("checks", []))), s


# ---------------------------------------------------------------- limits of the page
def test_size_of_the_first_load_and_of_one_card():
    first = [text(f) for f in ("stops.html", "stops.css", "stops.js", "stop_plan.js", "stops_index.json", "basemap.json")]; assert sum(len(t.encode("utf-8")) for t in first) < 1.5e6
    packed = lambda f: len(gzip.compress(f.read_bytes(), 6)); assert max(packed(f) + packed(DOCS / "plans" / f.name) for f in (DOCS / "cards").glob("*.json")) < 60e3 and all((DOCS / "plans" / f.name).exists() for f in (DOCS / "cards").glob("*.json"))      # as the server sends them


def test_nothing_comes_from_another_site_and_every_link_has_an_end():
    page = Page(text("stops.html")); here = [v.split("?")[0] for t, a in page.tags for k, v in a.items() if k in ("src", "href") and t in ("script", "link", "img", "iframe", "source")]; assert here == ["data:,", "stops.css", "stop_plan.js", "stops.js"] and all((DOCS / f).exists() for f in here[1:])
    for a in page.all("a"):
        assert a["href"].startswith(("https://github.com/LUOaini1213/sg-bus-network-monitor/blob/main/", "https://datamall.lta.gov.sg/", "https://www.openstreetmap.org/")) or a["href"] == "#panel" or (DOCS / a["href"]).exists(), a
        if "/blob/main/" in a["href"]:
            assert (ROOT / a["href"].split("/blob/main/")[1]).exists(), a
    assert "url(" not in text("stops.css") and "@import" not in text("stops.css") and {u for f in ("stops.js", "stops_offline.js", "stops.css") for u in re.findall(r"https?://[^\"'\s]+", text(f))} == {"https://www.openstreetmap.org/?mlat="}
    body = page.all("body")[0]; assert body["data-index"].split("?")[0] == "stops_index.json" and body["data-map"].split("?")[0] == "basemap.json" and {"map", "panel", "find", "many", "clear", "in", "out", "all", "tools", "filters", "means", "tip", "hint"} <= {a["id"] for _, a in page.tags if "id" in a}


def test_the_worker_keeps_the_files_of_the_page_and_no_others():
    mine = re.compile(re.search(r"MINE = /(.+?)/;", text("stops_offline.js"))[1].replace(r"\/", "/")); assert all(mine.search("/sg-bus-network-monitor/" + f) for f in ("stops.html", "stops.css", "stops.js", "stop_plan.js", "stops_index.json", "basemap.json", "cards/523.json", "plans/010.json")) and not any(mine.search("/x/" + f) for f in ("index.html", "", "cards/about.json", "STOP_SCREEN.md", "stops_offline.js"))


def colours():
    """The names of the style file for light and for dark."""
    css = text("stops.css"); read = lambda part: dict(re.findall(r"--(\w+): (#[0-9a-f]{6})", part)); light, dark = css.split("@media (prefers-color-scheme: dark)")[:2]; light, dark = read(light), read(dark.split("\n}\n")[0]); assert set(light) == set(dark); return {"light": light, "dark": dark}


def contrast(a, b):
    def light(c):
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]; return sum(w * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for w, x in zip((0.2126, 0.7152, 0.0722), v))
    x, y = sorted((light(a), light(b)), reverse=True); return (x + 0.05) / (y + 0.05)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_letters_and_controls_have_contrast(scheme):
    c = colours()[scheme]
    for front, back in (("ink", "paper"), ("ink", "page"), ("ink", "tint"), ("ink", "caution"), ("soft", "paper"), ("soft", "page"), ("soft", "tint"), ("soft", "caution"), ("link", "paper"), ("link", "page"), ("link", "tint"), ("flag", "flagtint"), ("onmain", "main"), ("warn", "paper"), ("place", "land"), ("paper", "ink")):
        assert contrast(c[front], c[back]) >= 4.5, (front, back)
    for front, back in (("edge", "paper"), ("edge", "page"), ("main", "page"), ("main", "paper"), ("now", "land"), ("now", "sea"), ("cautionedge", "caution")):
        assert contrast(c[front], c[back]) >= 3, (front, back)
    assert contrast(c["rest"], c["land"]) >= 3 and contrast(c["rest"], c["sea"]) >= 3 and contrast(c["now"], c["rest"]) >= 1.5


def test_lines_of_the_drawing_have_contrast():
    js = text("stop_plan.js"); read = lambda name: dict(re.findall(r'(\w+): "(#[0-9a-f]{6})"', js.split(f"const {name} = {{")[1].split("};")[0]))
    for c in (read("LIGHT"), read("DARK")):
        assert len(c) > 20 and all(contrast(c[k], c["ground"]) >= 3 for k in c if k not in ("ground", "bay", "halo", "buslabel", "ink", "soft")) and contrast(c["soft"], c["halo"]) >= 4.5 and contrast(c["buslabel"], c["bus"]) >= 4.5


def test_every_colour_that_the_script_reads_is_in_the_style():
    used = set(re.findall(r'[^\w.]c\("(\w+)"\)', text("stops.js"))) | {"road1", "road2"}; assert {"sea", "land", "now", "rest"} <= used <= set(colours()["light"]) and set(re.findall(r"var\(--(\w+)\)", text("stops.css"))) <= set(colours()["light"])


def test_no_visit_is_claimed():
    n = j(OUT / "stop_visits.json")["stops"]; assert ("No stop has been visited yet." in text("stops.html")) == (n == 0) and pg.visited({"stops": n}) in text("stops.html").replace("&#x27;", "'")


def test_the_dates_on_the_page_are_those_of_the_inputs():
    s = j(OUT / "stop_screen_summary.json"); d = pg.dates(s); said = " ".join(v.get("data") or "" for v in s["inputs"].values()); assert all(d[k] in said for k in d); page = Page(text("stops.html")).text
    assert f"Drawings of {d['drawings']}, other data of August to December 2026." in page and f"Traffic speeds: {d['mornings']} weekday mornings, {d['speeds']}. OpenStreetMap: {d['map']}." in page and d["speeds"].endswith("December 2026") and d["passengers"] == "August 2026"


# ---------------------------------------------------------------- ways to the page, and what is written about it
def test_the_dashboard_has_one_link_to_the_page_near_its_top():
    page, link = text("index.html"), dashboard.stop_link(); judged = f"{j(OUT / 'stop_screen_summary.json')['judged']:,}"; assert page.count("stops.html") == 1 == link.count('href="stops.html"') and link in page and judged in link and page.index(link) < page.index("<nav") and "{stop_link}" in dashboard.PAGE


def test_the_readme_shows_the_page():
    readme = (ROOT / "README.md").read_text(encoding="utf-8"); part = readme.split("### Which bus stops need a look\n")[1].split("\n### ")[0]; assert "https://luoaini1213.github.io/sg-bus-network-monitor/stops.html" in part
    for name in ("stops_map.png", "stops_phone.png"):
        f = DOCS / "screenshots" / name; assert f"docs/screenshots/{name}" in part and f.read_bytes()[:4] == b"\x89PNG" and f.stat().st_size < 600e3


def test_the_written_format_of_a_visit_is_the_real_one(index):
    doc = (DOCS / "STOP_SCREEN.md").read_text(encoding="utf-8").split("## The page and site visits")[1].split("\n## ")[0]; rows = [r.split("|")[1] for r in doc.splitlines() if r.startswith("| `")]; named = [c for r in rows for c in re.findall(r"`(\w+)`", r)]
    assert [c for c in sv.COLUMNS if not re.search(r"_[2-4]$", c)] == sorted(named, key=sv.COLUMNS.index) and index["columns"] == sv.COLUMNS and (ss.REF / "stop_visits.csv").read_text(encoding="utf-8").splitlines()[0] == ",".join(sv.COLUMNS)
    data = (DOCS / "DATA_DICTIONARY.md").read_text(encoding="utf-8").split("### `docs/stops_index.json`")[1].split("\n### ")[0]; assert all(f"`{k}`" in data for k in index if k != "made_by")


def test_the_number_of_planted_bugs_is_the_stated_one():
    import mutate_stop_page
    assert f"| {len(mutate_stop_page.MUTANTS)} with the next row, in `tests/mutate_stop_page.py`" in (DOCS / "TESTING.md").read_text(encoding="utf-8")


def test_every_field_of_a_card_is_described(cards):
    data = (DOCS / "DATA_DICTIONARY.md").read_text(encoding="utf-8").split("### `docs/stops_index.json`")[1].split("\n### ")[0]; assert all(f"`{k}`" in data for c in cards.values() for k in c)
