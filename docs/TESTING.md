# Tests and the mutation check

`tests/mutate.py` writes each deliberate bug (mutant) into a copy of the source, runs the tests and requires at least one to fail. It first requires the unmodified full suite to pass, compiles or imports every mutated module, and counts only real test failures, so collection or environment errors are not counted as caught bugs.

## Which tests a mutant runs

The 151 mutants added for the collector (eight of them for the GitHub Actions morning and night windows, holidays, quota backoff and the quota exit, 11 for the morning loop's slots, backups and stop, 22 for the early triggers, the timeout bound and telling night runs from morning ones, and 15 for the night loop, nine of these 37 in `collect.yml` itself), the multi-morning screen, the forecasts, the safety brief, the finance model, the Bus Arrival collector and analysis (37, four in `busarrival.yml`) and the 23 October rerun (six: day folders, the rebuilt inputs and the whole-day bootstrap) run only the test files for their module. A mutant of a workflow file is tested, not compiled.

The mutants added on 6 November 2026 cover the review fixes: a gap after a bus already seen arriving breaks the headways (the fix of PR #2), the 10-minute end margin applies to each unbroken run of answers, runs split at gaps longer than the limit, the answer-gap check behind `max_answer_gap_in_headway_s` and the stop-code tie order of the priority screen. The existing `src/cloud_inputs.py` link mutant now targets `link_dir`, which falls back to a directory junction on Windows.

The 26 mutants added on 25 December 2026 cover the scheduled bus counts: the rule that a service counts only while it runs (`src/timetable.py`, 13), the link table built with it (`src/corridors.py`, 5) and the check against live buses (`src/schedule_check.py`, 8). The first one brings back the earlier rule, in which every service ran through the whole period. They run `tests/test_timetable.py`.

The mutants of the scripts that describe and screen bus stops run only the test file of their script:

| Script | Tests | Mutants | What the tests use |
|---|---|---|---|
| `src/stop_layout.py`, `src/stop_layout_check.py` | `test_stop_layout.py`, 122 | 91 | hand-made kerbs and one small made-up street with known answers |
| `src/stop_demand.py` | `test_stop_demand.py`, 75 | 49 | small schedules, passenger counts and speed tables worked out by hand, and the published table of the US capacity manual |
| `src/stop_facts.py`, `src/stop_facts_check.py` | `test_stop_facts.py`, 175 | 125 | a made-up junction of two dual carriageways with a slip road, a lane with a pedestrian crossing and a yard road; hand-made boxes; one complete run from input files to tables |
| `src/stop_paint.py` | `test_stop_paint.py`, 33 | 40 | hand-made drawings of a bay with a box or a bus lane in every place that matters |
| `src/stop_screen.py`, `src/stop_screen_check.py` | `test_stop_screen.py`, 317 | 275 | made-up stops on a two-lane road, each with one or two facts changed |

`test_stop_screen_results.py` rebuilds the committed screen from the committed tables and compares the page and the README with it. `test_stop_paint_results.py` rebuilds the second look at the drawings, and reads each drawing again in another way: no flag may say "no box" or "no bus lane" where the drawing beside it shows one. The mutants do not run these two, because a comparison of whole files would hide gaps in the tests of the rules.

None of these tests reads LTA's or OpenStreetMap's files. What the scripts answer for real stops was checked apart from the tests: by eye on drawn stops with the answer hidden (`python src/stop_layout_check.py draw`, `python src/stop_facts_check.py draw`, `python src/stop_screen_check.py draw`), and against sources that the scripts do not use.

## Drawings of the stops

| Files | Tests | Mutants | What the tests use |
|---|---|---|---|
| `src/stop_plan.py`, `src/stop_plan_check.py`, `docs/stop_plan.js` | `test_stop_plan.py`, 78 | 128, in `tests/mutate_stop_plan.py` | the made-up street of `test_stop_layout.py`, single lines with known answers, one record drawn by Node |
| `docs/plans/`, `docs/basemap.json`, `outputs/stop_plan_check.json` | `test_stop_plan_results.py`, 6 | none | the committed files against the stop tables, the size limits and the data dictionary |

`python tests/mutate_stop_plan.py` plants the bugs in the same way as `tests/mutate.py`; before it starts, it runs `test_stop_plan.py` only, not the whole suite. The first round let 11 of 118 through, among them a stop near a dead end that was put on the wrong side of the road, a side road's crossing drawn as stop lines, and holes in the drawn strip at sharp bends. Each has a test now.

The drawings themselves were compared with LTA's raw layers twice: all of them by `python src/stop_plan_check.py lines`, and 30 random ones (seed 20261228) by eye, side by side, by an AI reviewer (`python src/stop_plan_check.py draw --folder <folder>`). The first look by eye found four faults, all repaired before these files were written: one drawing on the wrong side of the road near a dead end, outlines of stops across the road shown as bus lanes, a side of a yellow box shown as a bus lane, and an outline across the road that was missing.

## The morning speeds

| Files | Tests | Mutants | What the tests use |
|---|---|---|---|
| `studies/speed/`, `docs/speed.html`, `docs/speed.js`, `docs/speed.json` | `test_speed_study.py`, 15 | none | simulated mornings against the number asked for; the published numbers against each other and against `outputs/stop_screen.csv` |

The study's steps from the raw snapshots to `docs/speed.json` were run on one computer; CI does not repeat them, because the snapshots are on the branch `data-collect` and, for 26 September to 3 October, only on that computer.

## The page of the stop screen

| Files | Tests | Mutants | What the tests use |
|---|---|---|---|
| `src/stop_page.py`, `docs/stops.js` | `test_stop_page.py`, 54 | 194 with the next row, in `tests/mutate_stop_page.py` | four made-up stops from the table to the card; the functions of the page run by Node |
| `src/stop_visits.py` | `test_stop_visits.py`, 55 | see above | made-up visits; the committed list has none |
| `docs/stops.html`, `docs/stops_index.json`, `docs/cards/`, `docs/stops.css`, `docs/stops_offline.js` | `test_stop_page_results.py`, 27 | none | the committed files made again from the committed tables, five fixed stops, sizes, links, contrast in light and dark |

`python tests/browser_check.py` uses the page in an installed Edge or Chrome as a reader does: 63 checks at 1366 and 375 pixels, among them the map, the search, keys alone, the site check form from typing to the file that `src/stop_visits.py` reads, several visits on one day, a first visit through a link at three speeds, a visit without a connection, and names with markup in them. It needs Playwright, so it is run by hand and is not part of CI. Last run: 25 December 2026, all passed. It also takes the pictures in the README.

Nobody has tried the page on a real phone, in Firefox or Safari, or with a screen reader yet.

## Test gaps the check has found

The check has found test gaps ten times, and each was closed:

- the first test set let 3 of 13 bugs through;
- the anomaly rules let 3 of 18 through;
- the tests for this round's modules let 2 of 51 through: the AM window within a morning, and the cache's link alignment. A third mutant looped forever against the paging test double, which now ends.
- the first Bus Arrival tests let 1 of 23 through: the tie rule in the list alignment. A fixture with a tie now pins it.
- the morning-loop tests let 1 of 12 through: a manual run's first pull must ignore a pull made just before it.
- the first tests of `src/stop_facts.py` let 9 of 97 through, among them a bus that turns round on the spot in a dead end and a signal mapped on the junction itself. Two later rounds let 2 and 3 more through. The test written for one of them also found a real error: a stop without a junction ahead was given the distance to the next pedestrian crossing.
- the first tests of `src/stop_screen_check.py` let 2 of its 13 through: a label "cannot tell" that is read as a number, and give-way lines without a box. One of the bugs planted in `src/stop_screen.py` could change nothing; the redundant condition behind it was removed.
- the tests for the second round of the stop screen (25 December 2026) let 9 of 215 through. Four changed only the reason given or a measure at stops where two rules meet, four a count or a sample that the made-up stops could not tell apart, and one could change nothing in the measures; that redundant condition was removed. Before that, a reviewer had planted 13 other bugs and found two gaps: the evening passengers in the check for more than 40 people per bus, and the ranking of short stops by share instead of by buses. Both now have a test and a planted bug.
- the first tests of the page of the stop screen let 19 through in three rounds. Three could change nothing and were taken out. The other 16 have a test now, among them a line for what LTA asks for at bays where its table asks for no more, a note with quotation marks in the CSV, and an older table that was not named as older.
- the tests for the third round of the stop screen (25 December 2026), with all bugs planted in the stop scripts and the page, let 13 of 853 through: four in the second look at the drawings, among them a limit that a test met only by half, three in the drawings, four in the screen and its check by eye, one in the layout and one on the page, where the name and the code of a stop ran together for a screen reader. Each has a test now. Before that, two reviewers had read the page against LTA's layers and found what no test had asked: whether the text of a card denies what its own drawing shows. `test_stop_paint_results.py` asks it now for every flag.
