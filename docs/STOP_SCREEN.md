# Which bus stops need a look, and what would fit

`src/stop_screen.py` goes through the 5,205 bus stops in LTA's map layer. For each stop it answers four questions from public data. It then names the measures that fit, says how sure it is, and lists what to check on site.

**A flag asks for a look. It is not a finding. No stop has been visited yet.**

One row per stop, with the reasons in plain sentences: [`stop_screen.csv`](../outputs/stop_screen.csv). The numbers on this page: [`stop_screen_summary.json`](../outputs/stop_screen_summary.json), for check V5 [`stop_screen_by_eye.json`](../outputs/stop_screen_by_eye.json).

## Results

4,969 stops were judged. 236 were left out: 156 without a kerb in the drawings, 54 interchanges and terminals, 16 where most buses start or end, 9 without a public road, 1 not in the bus network.

2,790 stops have at least one flag: 1,867 have one, 765 two, 153 three and 5 all four.

| Problem | What a "yes" means | Yes | Cannot tell | Good / fair / look first | First on the list |
|---|---|---|---|---|---|
| **No help to pull out** | A bay with no give-way box, no bus lane and no yellow box: the bus must wait for a gap | 1,266 | 155 | 1,012 / 28 / 226 | 52129 Blk 29 (Jln Bahagia) |
| **Too close to signals** | Closer to the signals than LTA asks for at a new stop | 277 | 30 | 119 / 89 / 69 | 52361 Blk 1 (Lor 6 Toa Payoh) |
| **Too short for its buses** | LTA's size table asks for more room, or many buses find the stop full | 1,558 | 217 | 1,174 / 24 / 360 | 76191 Blk 401 (Tampines Ave 7) |
| **Slow traffic, no bus lane** | Morning traffic beside the stop is much slower than at night, and there is no bus lane | 775 | 890 | 431 / 267 / 77 | 44131 Blk 26 (Choa Chu Kang Rd) |

- At 135 of the 277 stops too close to signals, buses turn right in the peaks and must cross the lanes first. 120 of these are bays. Start there.
- 540 of the 1,558 short stops are strong: size table and estimate both say so. 994 rest on the estimate alone.
- Measures that fit by rule: give-way box 1,225, stop in the lane instead of the bay 888, yellow box at the bay exit 174, bus goes first at the signals 138, bus lane past the stop 757, close a gap in a bus lane 18. What speaks against each one: [`stop_screen_measures.csv`](../data/reference/stop_screen_measures.csv).
- Shown without a flag: one lane too narrow to pass a standing bus (670 stops), a shallow bay (205), a bus lane that ends just after the stop (211), a stop just after a junction with signals (295).

## Checks

They were fixed before the count and are reported as they came out.

| Check | Result | What it says |
|---|---|---|
| V1. The bus safety taskforce counted about 1,600 stops without any help (March 2025) | 1,266 if a yellow box counts as help, 1,988 if not | The taskforce lies between the two. Its report does not say whether a yellow box counts. LTA counted 340 give-way boxes and its map layer has 233, so our counts should be about 100 too high |
| V2. Bays that LTA gave a box (218) against bays without (2,299); 0.5 = no difference | Buses 0.56 (0.52 to 0.59), lanes 0.52 (0.49 to 0.55), distance to signals 0.52 (0.48 to 0.55), morning speed 0.51 (0.47 to 0.55) | LTA's boxes stand at slightly busier stops. The other three do not tell them apart |
| V3. Stops with a B-signal on a second-hand list | 10 of 31 are flagged as too close (32%, 95% interval 19 to 50%), against 7% of all stops with signals ahead | The flag points the right way but misses most of them: 11 are far enough by LTA's distance although buses turn right, at 8 no bus turns right in the peaks, 1 was left out, 1 has no signals in the data. Each miss is listed in the JSON file |
| V4. Long stops ("bus hubs") on a second-hand list | **Failed:** 2 of 35 have room for 3 buses or more, 4 if deep tapers count | Either the list is not about length, or buses use more of a stop than its straight part. "Too short" is the least sure of the four problems |
| V5. 60 random stops labelled from the drawings without knowing the answer | Bay or lane 55 of 56, give-way box 60 of 60, yellow box 27 of 27, bus lane 60 of 60, lanes 56 of 60, buses that fit 52 of 52, distance to signals 28 of 32. All four answers stay the same at 57 of 60 stops | The drawings are read well. Whether the drawings match the road was not checked. The labels come from an AI reviewer, not from a person on site |
| Site visits | None yet | |

## Limits

- The drawings are LTA's of September 2026. "No box" means not in that layer.
- Buses are scheduled, not counted. At 41 stops with live data, 94.5% of the scheduled morning-peak buses were seen. Passengers are those of August 2026.
- How often a stop is full is an estimate. Nobody has counted it.
- Traffic speeds are of general traffic. 890 stops have none that could decide the question.
- LTA's distances are for new stops. An old stop that misses them is not unsafe for that reason.
- The speed limit comes from OpenStreetMap. LTA's rule for stops in the lane speaks of the design speed.
- Some paint is missed: a yellow box drawn with a bus lane code (stop 28289), a second yellow outline further along the kerb (65199, 65191, 03129).

## Rebuild

```bash
python src/stop_screen.py          # from the three committed tables, a few seconds, no raw files
python src/stop_screen_check.py score    # check V5 again from the committed labels
```

The three tables (`stop_layout.csv`, `stop_demand.csv`, `stop_facts.csv` in `outputs/`) are shortened copies of what `src/stop_layout.py`, `src/stop_demand.py` and `src/stop_facts.py` write. Those three need LTA's map layers, the OpenStreetMap extract and the network database. `python src/stop_screen.py --tables <folder>` copies them again.

## Exact rules

All limits are in [`stop_screen_rules.csv`](../data/reference/stop_screen_rules.csv) with their source and page. The code reads them from there.

**Left out:** interchanges and terminals; stops where at least half of the morning buses start or end their trip; stops without a kerb or a public road in the drawings; stops that are not in the bus network of September 2026.

**No help to pull out.** Yes for a bay without a give-way box or its give-way lines (LTA codes Y and D1), without a bus lane at the stop, and without an ordinary yellow box (code N) beside the exit taper. Counted twice: with and without the yellow box as help.

**Too close to signals.** Distance from the end of the exit taper, or the front of the yellow outline, to the stop line of the next junction with signals.

| At that junction | Bay | Stop in the lane |
|---|---|---|
| a bus turns right, 1 / 2 / 3 lane changes | 80 / 120 / 160 m | 40 / 80 / 120 m |
| no bus turns right, T-junction with the side road on the right | 30 m | 40 m |
| no bus turns right, any other junction | 20 m | 20 m |

Lane changes are the lanes at the stop minus 1, at least 1. LTA asks for more where the turning lanes are long. Their length is not in the data, so these are lower limits: the screen can miss a stop, not flag one wrongly for this reason.

**Too short for its buses.** Two signs; one is enough, both together are called strong.

- LTA's size table (bays only): 40, 60, 80 or 100 buses an hour ask for room for 2, 3, 4 or 5 buses.
- At least 15% of the buses are estimated to find the stop full in the morning or evening peak.

**Slow traffic, no bus lane.** At least 2 lanes, no bus lane at the stop, and morning traffic at least 10 km/h slower than at night, also on the faster mornings (upper quartile).

**When a measure fits.**

| Measure | For | Condition |
|---|---|---|
| Give-way box | no help | at least 20 m of road from the start of the exit taper to the next stop line or crossing |
| Yellow box at the bay exit | no help | the next junction with signals is nearer than 80 / 120 / 160 m for 1 / 2 / 3 lane changes |
| Stop in the lane instead of the bay | no help, signals | speed limit 60 km/h or less, 2 lanes or more, no other road joins within 50 m before the stop |
| Bus goes first at the signals | signals | buses turn right |
| Move the stop | signals | always |
| Longer stop; share the services between two stops | too short | always; two services or more |
| Bus lane past the stop, or close the gap | slow traffic | a gap: a bus lane ends or starts within 100 m |

**How sure a flag is.** "Look first" when one of these facts is weak, because the flag rests on it:

- LTA's pole and OpenStreetMap's stop are more than 30 m apart, or on different roads or road sides (all four problems);
- kerb line and road paint disagree about the bay (all but slow traffic);
- the bay is less than 2.6 m deep (no help, too short);
- the exit taper reads longer than 45 m (no help, signals);
- the kind of stop is unclear, the signals are seen in one source only, or the way of some buses could not be worked out and no bus is known to turn right (signals);
- the bay is deep enough for more buses if its tapers count (too short; added after counting);
- passenger numbers jumped or fell in August 2026, or give more than 40 people per bus, and only the estimate raises the flag (too short).

"Fair" when only one of these is weak: paint with signs of both kinds of stop; a bus lane in OpenStreetMap but not in LTA's markings; a yellow box within 10 m past the taper; the front of the stop taken from the pole; lanes unknown or different in the two sources where buses turn right; some buses with an unknown way where others turn right; a shortfall under 10 m; a stop less than 2 m too short for one more bus; odd passenger numbers where the size table says the same; traffic speeds on less than 75% of the road beside the stop. Otherwise "good". The tables do not say how many speed segments lie beside a stop, so that is not used.

## Changes to the rules

**Changed before counting (25 December 2026).** The first version of the rules was checked against LTA's documents, page by page. Where they differ, the document counts.

| First version | Now | Why |
|---|---|---|
| No bus turns right: 30 m (bay) or 40 m (in the lane) at every junction | Only at T-junctions with the side road on the right; 20 m elsewhere | Civil Design Criteria, Table 10.21 |
| LTA's size table for all stops | Bays only; the count for stops in the lane is given apart | Table 2 is headed for bus bays |
| Yellow box at the bay exit "at the table's own distances" | Suggested nearer than 80 / 120 / 160 m for 1 / 2 / 3 lane changes | LTA asks for the box next to junctions with signals but gives no distance |
| Room for 4 or more buses: use the estimate for 3 | An estimate for 3 cannot raise a flag there; "cannot tell" if it is 15% or more | It is an upper limit |
| No yellow outline: room unknown | "No" where even room for one bus is enough, else "cannot tell" | Every stop has room for one bus |
| Stop in the lane: not within 50 m after two lanes join | Kept, marked as our choice | LTA asks for one length of the merging taper, which is not in the data |
| Buses that turn right in the peaks | On any day; ranked by the peaks | LTA's note says "now or later" |
| How sure: the first list | Added: pole and map on different roads, a taper over 45 m, and all "fair" facts | Weak points reported with the input tables |

**Changed after counting (25 December 2026).** Check V4 failed, so the 35 long stops were looked at in the drawings. Many bays have a short straight part and long tapers. One line was added to the "look first" list; no flag was added or removed.

| Change | Before | After |
|---|---|---|
| Too short, bays: "look first" when the length that is at least 2.6 m deep, less the 13 m of LTA's standard tapers, has room for enough buses | 1,318 good, 33 fair, 207 look first | 1,174 good, 24 fair, 360 look first |
