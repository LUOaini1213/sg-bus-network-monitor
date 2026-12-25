"""Uses docs/stops.html in a real browser the way a reader does, and takes the pictures for the README.

    python tests/browser_check.py                                  # list of checks, exit 1 when one fails
    python tests/browser_check.py --pictures docs/screenshots      # also writes stops_map.png and stops_phone.png

Needs Playwright for Python and an installed Edge or Chrome (--channel). It is not part of pytest or of CI, where neither is certain; the logic of
the page is tested there by Node (tests/test_stop_page.py). The browser runs without a window and with an empty profile that is deleted afterwards.
"""
import argparse
import functools
import http.server
import json
import re
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import stop_screen as ss  # noqa: E402
import stop_visits as sv  # noqa: E402

DOCS, results = ROOT / "docs", []
SHOWN = "42259"                                                         # the stop of the pictures and of the form: three flags, clear data


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def check(name, ok, seen=""):
    results.append(bool(ok)); print(f"{'pass' if ok else 'FAIL'}  {name}{f' ({seen})' if seen != '' else ''}", flush=True)


@contextmanager
def browser(playwright, channel, **options):
    """A page with its own empty profile; what goes wrong in it and which files it asks for."""
    with tempfile.TemporaryDirectory(prefix="stops-", ignore_cleanup_errors=True) as profile:
        c = playwright.chromium.launch_persistent_context(profile, channel=channel, headless=True, accept_downloads=True, args=["--disable-gpu", "--no-first-run"], **options); p = c.pages[0]; p.trouble, p.asked = [], []
        p.on("console", lambda m: p.trouble.append(m.text) if m.type in ("error", "warning") else None); p.on("pageerror", lambda e: p.trouble.append(str(e))); p.on("request", lambda r: p.asked.append(r.url))
        try:
            yield p
        finally:
            c.close(); time.sleep(.5)


def text(p, what):
    return p.locator(what).first.inner_text()


def wait(p, what):
    p.wait_for_selector(what, timeout=15000)


def laptop(pw, channel, url, s, pictures):
    P = s["problems"]
    with browser(pw, channel, viewport={"width": 1366, "height": 768}, color_scheme="light") as p:
        p.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=url.rsplit("/", 1)[0]); sizes = []; p.on("response", lambda r: sizes.append((r.url, len(r.body()))) if r.ok else None)
        p.goto(url); wait(p, ".list li"); p.wait_for_timeout(500); first = sum(n for _, n in sizes); check("first load under 1.5 MB, not compressed", first < 1.5e6, f"{first / 1000:.0f} KB")
        for i, (k, v) in enumerate(P.items()):
            p.click(f'[data-problem="{i}"]'); shown = text(p, f'[data-problem="{i}"] b'); check(f"{v['problem']}: button, list and table have one count", shown == f"{v['yes']:,}" and text(p, ".list .note").startswith(f"{shown} stops"), shown)
            check(f"{v['problem']}: the first ten are those of the table", [f"{a.get_attribute('data-stop')} " + a.locator(".name b").inner_text() for a in p.locator(".list li a").all()[:10]] == [w.rsplit(" (", 1)[0] for w in v["first_ten"]])
        p.click('[data-problem="0"]'); p.check("#many"); check("filter: more than 40 buses", text(p, ".list .note").startswith(f"{P['no_help_out']['more_than_40_buses']} stops with more than 40 buses")); p.uncheck("#many")
        p.check("#clear"); check("filter: no known doubt", text(p, ".list .note").startswith(f"{P['no_help_out']['sure']['clear']:,} stops with no known doubt in the data")); p.click('[data-problem="2"]'); check("always a doubt for short stops: the page says why", "there is always a doubt" in text(p, ".list .note")); p.uncheck("#clear")
        p.click("text=Next 25"); check("25 at a time", text(p, ".pager span").startswith(f"26 to 50 of {P['too_short']['yes']}") and p.locator(".list li").count() == 25)
        p.fill("#find", "toa payoh"); p.wait_for_timeout(300); check("search by road or name", "match" in text(p, ".list h2") and all("Toa Payoh" in v for v in p.locator(".list .name").all_inner_texts()) and p.locator('.problem[aria-pressed="true"]').count() == 0, text(p, ".list h2"))
        p.fill("#find", SHOWN); p.press("#find", "Enter"); wait(p, "#plan svg"); check("a code and Enter open the card", p.url.endswith("#" + SHOWN) and text(p, "#title").startswith(SHOWN + " "))
        card = [n for u, n in sizes if "/cards/" in u or "/plans/" in u]; check("one card loads one file of text and one of drawings", len(card) == 2, f"{sum(card) / 1000:.0f} KB, not compressed")
        reach = lambda: int(re.search(r"to (\d+) m after", p.locator("#plan desc").text_content())[1]); near = reach(); p.click("text=Whole drawing"); p.wait_for_timeout(300); check("the whole drawing shows more", reach() > near, f"{near} and {reach()} m ahead")
        p.click('[data-copy="link"]'); p.wait_for_timeout(200); check("the link is copied", p.evaluate("navigator.clipboard.readText()") == p.url)
        p.fill("#find", ""); p.wait_for_timeout(300); p.click('[data-problem="1"]'); p.click(f'[data-stop="{SHOWN}"]'); wait(p, "#plan svg"); p.click("[data-back]"); check("back to the list: the row has the focus", p.evaluate("document.activeElement.dataset.stop") == SHOWN); check("a row reads as name, code, road", re.search(rf"\S {SHOWN}, ", p.locator(f'[data-stop="{SHOWN}"] .name').text_content()))
        p.goto("about:blank"); p.goto(url + "#28211"); wait(p, "#plan svg"); check("a card sent as a link opens with its problem", p.locator('.problem[aria-pressed="true"]').get_attribute("data-problem") == "3")
        box = p.locator("#map").bounding_box(); p.goto("about:blank"); p.goto(url); wait(p, ".list li"); p.focus("#map"); [p.keyboard.press("+") for _ in range(3)]; p.keyboard.press("ArrowLeft"); p.wait_for_timeout(200); check("map: keys", box["width"] > 500)
        found = p.evaluate("""() => { const c = document.getElementById('map'), r = c.getBoundingClientRect(); for (let y = 80; y < r.height - 20; y += 6) for (let x = 20; x < r.width - 20; x += 6) {
          c.dispatchEvent(new PointerEvent('pointermove', {clientX: r.left + x, clientY: r.top + y, pointerType: 'mouse'})); if (c.style.cursor === 'pointer') return [r.left + x, r.top + y, document.getElementById('tip').textContent]; } return null; }""")
        p.mouse.click(found[0], found[1]); wait(p, "#plan svg"); check("map: a click on a dot opens that stop", text(p, "#title") == found[2], found[2])
        p.goto("about:blank"); p.goto(url); wait(p, ".list li"); p.focus('.list li a'); p.keyboard.press("Enter"); wait(p, "#plan svg"); check("keys alone: Enter opens a card and its heading has the focus", p.evaluate("document.activeElement.id") == "title")
        check("only this site is asked", all(u.startswith((url.rsplit("/", 1)[0], "data:", "blob:")) for u in p.asked)); check("no errors in the console", not p.trouble, p.trouble or "")
        if pictures:
            p.set_viewport_size({"width": 1366, "height": 960}); p.goto("about:blank"); p.goto(url + "#" + SHOWN); wait(p, "#plan svg"); p.click('[data-problem="1"]'); p.click(f'[data-stop="{SHOWN}"]'); wait(p, "#plan svg"); p.evaluate("scrollTo(0, 0)"); p.wait_for_timeout(500); p.screenshot(path=str(Path(pictures) / "stops_map.png"))


def phone(pw, channel, url, pictures):
    with browser(pw, channel, viewport={"width": 375, "height": 812}, color_scheme="light", device_scale_factor=2, is_mobile=True, has_touch=True) as p:
        p.goto(url); wait(p, ".list li"); fits = lambda: p.evaluate("document.documentElement.scrollWidth") == 375; small = """() => [...document.querySelectorAll('button, .button, input, textarea, .list li a, .back a, summary')].filter(e => e.offsetParent && !e.closest('.choices, .tick')).filter(e => e.getBoundingClientRect().height < 43.5).map(e => e.outerHTML.slice(0, 60))"""
        check("phone, list: nothing sticks out", fits()); check("phone, list: buttons are at least 44 px high", not p.evaluate(small), p.evaluate(small) or "")
        p.tap(".list li a >> nth=2"); wait(p, "#plan svg"); check("phone, card: nothing sticks out, list and map are hidden", fits() and not p.locator("#map").is_visible() and not p.locator(".problems").is_visible()); check("phone, card: buttons are at least 44 px high", not p.evaluate(small), p.evaluate(small) or "")
        p.goto("about:blank"); p.goto(url + "#" + SHOWN); wait(p, "#plan svg"); p.wait_for_timeout(300); check("phone, card: the form is one tap away near the top", p.locator("text=Open the site check form").first.bounding_box()["y"] < 700)
        if pictures:
            p.screenshot(path=str(Path(pictures) / "stops_phone.png"), clip={"x": 0, "y": 0, "width": 375, "height": 1100}, full_page=True)
        p.tap("text=Open the site check form"); wait(p, "#visit"); p.evaluate("scrollTo(0, 0)"); p.tap('[data-for="buses_came"][data-step="1"]'); check("form: the start is filled in with the first entry", re.fullmatch(r"\d\d:\d\d", p.input_value("#start_time")), p.input_value("#start_time")); p.tap('[data-for="buses_came"][data-step="-1"]')
        said = lambda: p.evaluate("(() => { const r = document.getElementById('said').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight + 1; })()"); check("form: 'Saved' can be seen beside the counters", said() and "Saved" in text(p, "#said")); check("phone, form: nothing sticks out", fits()); check("phone, form: buttons are at least 44 px high", not p.evaluate(small), p.evaluate(small) or "")
        p.fill("#visited_on", "2026-12-28"); p.fill("#start_time", "07:35"); p.fill("#minutes_watched", "15"); [p.tap('[data-for="buses_came"][data-step="1"]') for _ in range(4)]; p.tap('[data-for="buses_came"][data-step="-1"]'); p.fill("#waited_to_pull_out", "5"); check("form: numbers that do not fit are pointed out", "More buses waited" in text(p, "#odd")); check("form: right under the counters", 0 < p.locator("#odd").bounding_box()["y"] - p.locator("#could_not_enter").bounding_box()["y"] < 120); p.fill("#waited_to_pull_out", "2")
        p.check('[name="answer_1"][value="no"]'); p.fill("#measured_1", "61.5"); p.check('[name="answer_4"][value="could not see"]'); note = 'Box worn, "KEEP CLEAR" gone;\nsecond line <b>é 站</b>, end'; p.fill("#note", note)
        p.locator(".look summary").tap(); wait(p, "#plan svg"); p.evaluate("scrollTo(0, 700)"); p.wait_for_timeout(200); p.reload(); wait(p, "#visit"); wait(p, "#plan svg"); p.wait_for_timeout(300); check("form: after loading again the page stands where it stood, with the drawing open", abs(p.evaluate("scrollY") - 700) < 60, p.evaluate("scrollY")); check("form: and says at the top that the entries are there", "earlier entries" in text(p, "#earlier"))
        check("form: what was typed is still there after loading again", p.input_value("#note") == note and p.input_value("#buses_came") == "3" and p.is_checked('[name="answer_1"][value="no"]'))
        with p.expect_download() as d:
            p.tap("text=Download CSV")
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / d.value.suggested_filename; d.value.save_as(f); v = sv.read_visits(f, {SHOWN}); row = v[0]
        check("form: src/stop_visits.py reads the CSV", f.name == f"stop-visit-{SHOWN}-2026-12-28.csv" and len(v) == 1 and row["note"].replace("\r\n", "\n") == note and (row["start_time"], row["minutes_watched"], row["buses_came"], row["waited_to_pull_out"], row["check_1"], row["answer_1"], row["measured_1"], row["answer_4"]) == ("07:35", 15, 3, 2, "distance", "no", 61.5, "could not see"))
        t = ss.read(ss.OUT / "stop_screen.csv").set_index("stop", drop=False); c = sv.compare(t.loc[SHOWN], row, ss.load_rules()); check("form: and compares it with the drawing", c["near_signals"][0] == "right" and c["no_help_out"][2] == "2 of 3 buses had to wait to pull out.", c["near_signals"][1])
        p.evaluate("() => { navigator.clipboard.writeText = t => { window.copied = t; return Promise.resolve(); }; }"); p.tap("text=Copy as text"); p.wait_for_timeout(200); said = p.evaluate("window.copied"); check("form: copied text has the answers", "Metres you paced: 61.5" in said and "Had to wait to pull out: 2" in said and note in said)
        p.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no')); }"); p.tap("text=Copy as text"); p.wait_for_timeout(200); check("form: where copying is not allowed the text can be copied by hand", "Metres you paced: 61.5" in p.input_value("#byhand"))
        p.goto(url + "#visit=52129"); wait(p, "#visit"); p.wait_for_function("document.getElementById('title').textContent.includes('52129')"); p.fill("#buses_came", "9"); p.goto(url + "#visit=" + SHOWN); p.wait_for_selector(f"#title:has-text('{SHOWN}')"); wait(p, "#visit")
        with p.expect_download() as d:
            p.tap("text=Download all kept visits")
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "all.csv"; d.value.save_as(f); check("form: all visits in one CSV, one row each", [r["stop"] for r in sv.read_visits(f)] == [SHOWN, "52129"])
        p.tap("text=New visit to this stop"); p.wait_for_timeout(400); check("form: a new visit to the same stop keeps the first one", p.input_value("#note") == "" and p.evaluate("localStorage.length") == 2 and "is kept" in text(p, "#said")); p.fill("#note", "second")
        p.fill("#start_time", ""); p.tap("text=New visit to this stop"); p.wait_for_timeout(400); p.fill("#note", "third"); p.fill("#start_time", ""); p.tap("text=New visit to this stop"); p.wait_for_timeout(400); p.fill("#note", "fourth")
        with p.expect_download() as d:
            p.tap("text=Download all kept visits")
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "all.csv"; d.value.save_as(f); check("form: all are in the CSV, two of one day without a time included", sorted((r["stop"], r["note"][:6]) for r in sv.read_visits(f)) == [(SHOWN, "Box wo"), (SHOWN, "fourth"), (SHOWN, "second"), (SHOWN, "third"), ("52129", "")])
        p.once("dialog", lambda q: q.accept()); p.tap("text=Empty this form"); p.wait_for_timeout(400); check("form: emptied after asking", p.input_value("#note") == "" and p.evaluate("localStorage.length") == 4)
        p.evaluate("""() => localStorage.setItem('stop-visit-28211', JSON.stringify({stop: '28211', visited_on: '2026-01-01', start_time: '', check_1: 'help', answer_1: 'yes', note: 'old checks'}))"""); p.goto(url + "#visit=28211"); p.wait_for_function("document.getElementById('title').textContent.includes('28211')")
        check("form: entries made for other checks are kept aside", "have changed" in text(p, "#said") and p.evaluate("Object.values(localStorage).some(v => v.includes('old checks'))") and p.input_value("#note") == "")
        p.goto("about:blank"); p.goto(url + "#" + SHOWN); wait(p, "#plan svg"); p.wait_for_timeout(500); p.context.set_offline(True); p.trouble.clear()
        p.reload(); wait(p, "#plan svg"); check("without a connection: a card opened before opens again", text(p, "#title").startswith(SHOWN)); p.goto(url + "#visit=" + SHOWN); wait(p, "#visit"); check("without a connection: so does its form", p.locator(".check").count() == 5)
        p.evaluate("""() => localStorage.setItem('stop-visit-99131', JSON.stringify({stop: '99131', visited_on: '2026-01-01', start_time: '', check_1: 'help', check_2: '', check_3: '', check_4: '', check_5: '', answer_1: 'yes', note: 'begun here', buses_came: '4'}))"""); p.goto(url + "#visit=99131"); wait(p, "#visit"); check("without a connection: a visit that was begun can be reached without its card", p.input_value("#note") == "begun here" and "in short" in text(p, "#earlier") and p.is_checked('[name="answer_1"][value="yes"]'))
        p.evaluate("localStorage.removeItem('stop-visit-99131')")
        p.goto(url + "#99131"); wait(p, ".warn"); check("without a connection: a card that was never opened says so", "could not be loaded" in text(p, ".warn")); p.context.set_offline(False)
        check("phone: only this site is asked", all(u.startswith((url.rsplit("/", 1)[0], "data:", "blob:", "about:")) for u in p.asked))


def slow(pw, channel, url):
    """A slow connection: the page names the new stop at once and says that it is loading."""
    with browser(pw, channel, viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True, service_workers="block") as p:
        held = []; p.context.route("**/cards/*.json*", lambda r: held.append(r)); p.goto(url); wait(p, ".list li")
        for step, stop in ((lambda: p.locator(".list li a").first.tap(), p.locator(".list li a").first.get_attribute("data-stop")), (lambda: p.goto(url + "#visit=65221"), "65221")):
            step(); p.wait_for_timeout(300); check(f"while the card of {stop} loads, its name and 'Loading' stand there", text(p, "#title").startswith(stop) and "Loading" in text(p, "#panel") and len(held) == 1); held.pop().continue_(); wait(p, ".answers li, #visit")
        check("and then it is shown", p.locator("#visit").count() == 1 and "65221" in text(p, "#title"))


def first_by_link(pw, channel, url):
    """The very first visit through the link to one card, at three speeds: the card and its drawing have to be there without a connection afterwards."""
    for wait_ms in (30, 60, 100):
        with browser(pw, channel, viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True) as p:
            net = p.context.new_cdp_session(p); net.send("Network.enable"); net.send("Network.emulateNetworkConditions", {"offline": False, "latency": wait_ms, "downloadThroughput": 6e7 / wait_ms / 8 * 10, "uploadThroughput": 1e6})
            p.goto(url + "#" + SHOWN); wait(p, "#plan svg"); p.wait_for_timeout(1500); kept = p.evaluate("caches.open('stops-page').then(c => c.keys()).then(k => k.map(r => new URL(r.url).pathname))")
            check(f"first visit by a link, {wait_ms} ms: card and drawing are kept", all(any(v.endswith(f"/{part}/{SHOWN[:3]}.json") for v in kept) for part in ("cards", "plans")), f"{len(kept)} files")


def bad_text(pw, channel, url):
    """Names and sentences with markup in them, in every file that the page reads."""
    evil = '"><img src=x onerror="window.hit=1"><script>window.hit=1</script>'
    with browser(pw, channel, viewport={"width": 1366, "height": 768}) as p:
        def index(route):
            d = route.fetch().json(); i = next(k for k, v in enumerate(d["stops"]) if v[0] == SHOWN); d["stops"][i][1] = evil; d["roads"] = [evil] * len(d["roads"]); d["left_out"] = [evil] * len(d["left_out"]); d["against"] = {k: evil for k in d["against"]}; [f.__setitem__(3, evil) for f in d["stops"][i][7]]; route.fulfill(json=d)

        def cards(route):
            spoil = lambda v: evil if isinstance(v, str) else [spoil(x) for x in v] if isinstance(v, list) else v; d = route.fetch().json(); c = d["stops"][SHOWN]; checks = c["checks"]
            c.update({k: spoil(c[k]) for k in ("why", "doubts", "marks")}, seen=evil, measures=[[m[0], evil, evil] for m in c["measures"]], checks=[[k, evil] for k, _ in checks], visits=[{"visited_on": evil, "start_time": "", "minutes_watched": 1, "buses_came": 1, "waited_to_pull_out": 1, "could_not_enter": 0, "note": evil, "older_screen": True, "flags": {"near_signals": {"drawing": "right", "why": evil, "seen": evil}}}]); c["not"] = [["Move the stop", evil]]; route.fulfill(json=d)
        p.context.route("**/stops_index.json*", index); p.context.route(f"**/cards/{SHOWN[:3]}.json*", cards)
        for where in ("", "#" + SHOWN, "#visit=" + SHOWN):
            p.goto("about:blank"); p.goto(url + where); wait(p, ".list li, #plan svg, #visit"); p.wait_for_timeout(400); check(f"markup in the data stays text{f', {where}' if where else ''}", p.evaluate("[document.images.length, document.scripts.length, window.hit === undefined]") == [0, 2, True] and (where == "" or "<img src=x" in text(p, "#title")))


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0]); a.add_argument("--channel", default="msedge", help="msedge or chrome"); a.add_argument("--pictures", help="folder for the pictures of the README"); a.add_argument("--only", choices=["laptop", "phone", "slow", "first_by_link", "bad_text"]); a = a.parse_args()
    from playwright.sync_api import sync_playwright
    s = json.loads((ss.OUT / "stop_screen_summary.json").read_text(encoding="utf-8")); server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(DOCS))); threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/stops.html"
    try:
        with sync_playwright() as pw:
            for name, run in (("laptop", lambda: laptop(pw, a.channel, url, s, a.pictures)), ("phone", lambda: phone(pw, a.channel, url, a.pictures)), ("slow", lambda: slow(pw, a.channel, url)), ("first_by_link", lambda: first_by_link(pw, a.channel, url)), ("bad_text", lambda: bad_text(pw, a.channel, url))):
                if a.only in (None, name):
                    run()
    finally:
        server.shutdown()
    print(f"{sum(results)} of {len(results)} checks pass"); return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
