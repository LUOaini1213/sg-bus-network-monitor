# Which bus stops need a look, and what to consider

`src/stop_screen.py` goes through the 5,205 bus stops in LTA's map layer. For each stop it answers four questions from public data. It then lists measures to consider with what speaks against each one, and at most five things to check on site.

**A flag asks for a look. It is not a finding. No stop has been visited yet.**

A "yes" is given only when the kinder reading of the data says so too. Where two readings or two sources disagree and that decides the answer, it is "cannot tell". The scale drawing of each stop counts as a second reading: where it shows a box or a bus lane that the tables missed, there is no "yes".

**On a map:** [`stops.html`](https://luoaini1213.github.io/sg-bus-network-monitor/stops.html) shows the stops with a card and a scale drawing for each one, and a form for a site check ([below](#the-page-and-site-visits)).

One row per stop, with the reasons in plain sentences: [`stop_screen.csv`](../outputs/stop_screen.csv). The numbers on this page: [`stop_screen_summary.json`](../outputs/stop_screen_summary.json), for checks V5 and V6 [`stop_screen_by_eye.json`](../outputs/stop_screen_by_eye.json) and [`stop_screen_by_eye_2.json`](../outputs/stop_screen_by_eye_2.json).

## Results

4,969 stops were judged. 236 were left out: 156 without a kerb in the drawings, 54 interchanges and terminals, 16 where most buses start or end, 9 without a public road, 1 not in the bus network.

2,188 stops have at least one flag: 1,742 have one, 397 two, 49 three and 0 all four.

| Problem | What a "yes" means | Yes | Of these with more than 40 buses an hour | Cannot tell | Data: clear / some doubt / check first | First on the list |
|---|---|---|---|---|---|---|
| **No help to pull out** | A bay with no bus priority box, yellow box or bus lane in LTA's drawings: a bus may have to wait for a gap | 1,215 | 165 | 206 | 997 / 2 / 216 | 52129 Blk 29 (Jln Bahagia) |
| **Too close to signals** | Closer to the signals than LTA asks for at a new stop | 232 | 65 | 174 | 89 / 81 / 62 | 78191 Aft Blk 182 (Pasir Ris St 11) |
| **Too short for its buses** | LTA's size table asks for more room than the bay has | 488 | 488 | 293 | 0 / 381 / 107 | 76191 Blk 401 (Tampines Ave 7) |
| **Slow traffic, no bus lane** | Morning traffic beside the stop is much slower than at night, and there is no bus lane | 748 | 209 | 947 | 421 / 252 / 75 | 44131 Blk 26 (Choa Chu Kang Rd) |

The "data" column rates how clear the data are. It does not say whether the problem is real. The count of 40 buses uses the figure in the table, which is rounded to 0.1.

- **Where to start:** the stops with more than 40 buses an hour, and the 100 of the 232 stops too close to signals where buses turn right in the peaks. 91 of these are bays.
- **Our estimate only:** at 994 more stops (561 bays, 433 stops in the lane) LTA's size table is satisfied or does not apply, but we estimate that at least 15% of the buses find the stop full. That is no flag. The number depends on the time a bus is assumed to need: 354 stops with all times at the low end of their range, 2,012 at the high end.
- **Pedestrian crossings:** at 352 stops a crossing with signals lies beside the way out or less than 20 m after it. LTA says that a stop shall not lie right before one unless the signals can hang on an arm over the road. The rule gives no distance and the data do not show such arms, so this is a fact in the row, not a flag.
- **Shown without a flag:** one lane under 6.5 m, so that cars cannot pass a standing bus without crossing the centre line (524 stops) or at all (146); a shallow bay (205); a bus lane that ends just after the stop (214); a stop just after a junction with signals (295).

## Measures to consider

The rules pick them; nobody has judged them on site. Stops with fewer than 10 buses an hour in the busier peak get none. Each row says why a measure is named, what speaks against it, and which usual measure was left out and why.

| Measure | Stops | Named where | What speaks against it |
|---|---|---|---|
| Bus priority box | 697 | no help; speed limit 60 km/h or less; the box ends before the next stop line or crossing | It clears one lane only, and some drivers ignore it (Bus Safety Taskforce report, March 2025) |
| Yellow box at the bay exit | 123 | no help; the next junction with signals is nearer than 80 / 120 / 160 m for 1 / 2 / 3 lane changes; the box ends before the next line | It keeps the space free but gives the bus no right of way |
| Stop in the lane instead of the bay | 616 | no help or signals; speed limit 60 km/h or less, 2 lanes or more, no other road joins within 50 m before the stop; far enough from the signals by LTA's distance; not from 40 buses an hour on 2 lanes | Traffic behind the bus has to wait or change lane. At stations LTA's rule about high-roof shelters comes first |
| Bus goes first at the signals | 89 | signals; buses turn right | It takes green time from other traffic |
| Move the stop | 129 | signals; at least 10 m are missing | LTA avoids moving stops, and some people would walk further |
| Longer stop | 488 | too short; always named | It needs kerb length, and often moving trees, drains or cables |
| Share the services between two stops | 488 | too short; two services or more | People must know which stop to use |
| Bus lane past the stop | 345 | slow traffic; 30 buses an hour or more | It takes a lane from other traffic |
| Close the gap in the bus lane | 8 | the same, where a bus lane ends or starts within 100 m | There may be a reason for the gap |

- **The order of the measures** on a card follows the problems, not their merit.
- **Close the gap in the bus lane:** the drawings of all 8 stops were looked at. None shows bus lane paint beside the stop.
- **Bus priority box and speed:** LTA's drawings show a box at 1 of 506 bays with a speed limit above 60 km/h, and at 215 of 1,988 with a lower one.
- **Bus lane and buses:** LTA gives no minimum. Nine in ten stops that have a bus lane have 31 or more buses an hour.

## Checks

V1 to V5 were fixed before the first count, V6 before its stops were drawn. All are reported as they came out.

| Check | Result | What it says |
|---|---|---|
| V1. The bus safety taskforce counted about 1,600 stops without any help (March 2025) | 1,215 if a yellow box counts as help, 1,963 if not | The taskforce's figure lies between our two counts. Its report does not say whether a yellow box counts. LTA counted 340 bus priority boxes and its map layer has 233, so our counts should be about 100 too high |
| V2. Bays that LTA gave a box (218) against bays without (2,299); 0.5 = no difference | Buses 0.56 (0.52 to 0.59), lanes 0.52 (0.49 to 0.55), distance to signals 0.52 (0.48 to 0.55), morning speed 0.51 (0.47 to 0.55), speed limit 0.47 (0.45 to 0.50) | LTA's boxes stand at slightly busier stops and almost never above 60 km/h. The other things do not tell them apart. The speed limit was added after the reviews |
| V3. Stops with a signal for buses (B-signal) on a second-hand list | Flagged 9 of 31 (29%, 95% interval 16 to 47%), more than the 6% elsewhere. But no bus turns right in the peaks at 9 of these 9, and the screen names a B-signal at 0 of the 31 | It does not find the places LTA chose. Each miss is listed in the JSON file |
| V4. Long stops ("bus hubs") on a second-hand list | **Failed:** 2 of 35 have room for 3 buses or more, 4 if deep tapers count | The source says these stops were lengthened for up to three buses. So our reading of the room is probably too low at many stops, and no "too short" answer is rated "clear". The flags at stops on the list are rated lowest, and their cards name the list |
| V5. 60 stops, half of them flagged, read again from numbered drawings without codes or answers | Bay or lane 55 of 56; bus priority box 60 of 60 (only 1 has one); yellow box 27 of 27 (12 have one); bus lane 60 of 60 (only 3 have one); lanes 56 of 60; buses that fit 52 of 52 (only 4 have room for two or more); distance to signals 29 of 32. All four answers stay the same at 57 of 60 stops | A second reading of the same drawings gave nearly the same facts. (Distance to signals was 28 of 32 at first: a right reading more than 170 m ahead had been counted as wrong.) The reader was the same AI agent that wrote the screen. For boxes, bus lanes and long stops the sample says very little; V6 was made for them. Where the stop is and which way the bus runs were taken from the table |
| V6. 60 more stops, 12 each with a bus priority box, a yellow box, a bus lane, room for two or more buses, or a distance near a limit. Read by another AI agent | Bay or lane 56 of 57; bus priority box 60 of 60 (14 have one); yellow box 47 of 47 (28 have one); bus lane 60 of 60 (21 have one); lanes 55 of 60; buses that fit 49 of 53 (13 have room for two or more); distance to signals 37 of 44. All four answers stay the same at 50 of 60 stops. Of 32 "yes" answers 30 stay "yes", and 1 new one appears. Where the reader wrote "none" for the stop line, our distance was kept; taken at its word, "none" gives 49 of 60 stops and 28 of 32 "yes" answers | Where the table shows a box or a bus lane, the reader saw it too. The check says little about paint that the table missed: only 3 of the 60 stops were flagged for no help. Two reviews then found such stops (see "Changes to the rules"). Room and distance are read less well. At all 4 stops where another number of buses fits, the reader saw less room than the table. V4 points the other way, so the room can be wrong in both directions. No rule was changed because of this check |
| Site visits | None yet | |

## Limits

- The drawings are LTA's of September 2026. "No box" means not in that layer. Nobody has compared the drawings with the street.
- Distances along the road are read from drawings and can be off by 10 m, so the sentences give whole metres.
- Buses are scheduled, not counted. At 41 stops with live data, 94.5% of the scheduled morning-peak buses were seen. Passengers are those of August 2026.
- Evening traffic is not covered: a stop that is slow only in the evening is not on the slow-traffic list. Traffic speeds are of general traffic. 914 stops have none that could decide the question.
- Not known: traffic volume and left-turning traffic beside the stop. So nobody can say from this table how long buses wait to pull out.
- Not known: temporary stops and road or MRT works. Check LTA's notices before a visit. LTA calls stop 17171 at Clementi temporary.
- Jurong Gateway Road: LTA announced a full-day bus lane in 2020. The drawings of September 2026 show none at stop 28211.
- How often a stop is full is an estimate. Nobody has counted it.
- LTA's distances are for new stops. An old stop that misses them is not unsafe for that reason.
- The speed limit and the lanes that turn right come from OpenStreetMap. LTA's rule for stops in the lane speaks of the design speed.
- Some junctions with signals are not recognised. At 49 stops the two tables disagreed closer than LTA's distance for buses that go straight on. They were looked at one by one in the drawings: 4 junctions, 35 pedestrian crossings only, 10 that cannot be told. The list is [`stop_junctions_by_eye.csv`](../data/reference/stop_junctions_by_eye.csv). Such signals further away were not looked at.
- On a road with a median the lines of the other side can be read as this side's, so the distance to a crossing can be off by 10 m or more (58269).
- Some paint may still be missed, where neither reading takes it for a box or a bus lane. A second yellow outline further along the kerb is not read (65199, 65191, 03129).
- The second look can also see too much. At 23 bays the answer became "cannot tell" for this reason; at 15221 the box seems to lie on the other side of the road.
- A "no" is checked less strictly than a "yes". At 15121, 51079, 62119 and 08031 the table has a bus lane beside the stop that the drawing does not show. At 62119 the "no" for slow traffic and for no help rests on it, at 51079 the "no" for slow traffic. LTA's box or yellow box was found again by the second look at 213 of 217 and 860 of 860 bays, the bus lane at 502 of 514 stops.

## The page and site visits

`src/stop_page.py` makes `docs/stops.html` with its data from the committed tables. `docs/stops.js` shows them; `docs/stop_plan.js` draws the plans. `stops.html#52361` opens the card of a stop, `stops.html#visit=52361` its form. The page asks no other site for anything.

The page adds three things that are not in the table: a reason for each "no", from the same facts; the distances in the drawing with LTA's figure beside them; a question for each check on site ([`stop_visit_checks.csv`](../data/reference/stop_visit_checks.csv)). In the drawing, LTA's length for a bay is drawn with as much more before the stop as after it. Where a longer stop could lie is not known, and the label says so. From 4 buses on it is the length of two bays with the 10 m between them.

**A visit** takes 5 to 30 minutes by our own guess; nobody has tried it. One watch of 15 minutes answers all counts, and each other check gets 3 minutes. The card says when to go: between 07:30 and 08:30, the hour that the tables of buses, passengers and traffic speeds have in common, or between 17:00 and 19:00 where the estimate or the buses point to the evening. All counts of a stop belong to one peak.

**The form** asks for the date, the start (filled in with the first entry), the minutes watched, how many buses came, how many had to wait to pull out and how many could not enter the stop. Then it asks the checks of that stop: yes, no or could not see, with one number where it matters. It stays in the browser of that phone and is sent nowhere. "Copy as text" and "Download CSV" take it out. "New visit to this stop" starts an empty form and keeps every earlier one; "Download all kept visits" gives all of them in one file.

**One row per visit**, UTF-8, in these columns:

| Column | Meaning |
|---|---|
| `stop`, `visited_on`, `start_time` | stop code, date as 2026-12-31, time as 07:30 |
| `minutes_watched`, `buses_came`, `waited_to_pull_out`, `could_not_enter` | whole numbers; empty when not counted |
| `check_1` to `check_5` | kind of check, a word from `stop_visit_checks.csv` |
| `answer_1` to `answer_5` | `yes`, `no`, `could not see`, or empty |
| `measured_1` to `measured_5` | metres, seconds, lanes or buses, as the question says |
| `note` | free text, no names of people |
| `screen` | start of the SHA-256 of the table that the form was made from |

Add such rows to [`stop_visits.csv`](../data/reference/stop_visits.csv), which has none yet. `python src/stop_visits.py` checks them, compares them with the drawings and writes [`stop_visits.json`](../outputs/stop_visits.json). After `python src/stop_page.py` the card shows what was seen, the note included.

Only flags are compared, and two things are kept apart: was the drawing right, and what was seen of the problem. A right drawing does not mean that there is a problem. The rules were fixed on 25 December 2026 and changed once on that day, before the first visit: at first both were one answer, "the street agrees".

| Flag | The drawing was right | The drawing was wrong | Else "not told" | Seen of the problem |
|---|---|---|---|---|
| No help to pull out | no box and no bus lane seen beside the way out | one of them is there | | how many of the buses had to wait to pull out |
| Too close to signals | the paced distance is shorter than LTA's | it is not, or the signals do not control a junction | paced within 10% of LTA's distance. Without a figure, "about as in the drawing" counts, unless the drawing is within 10% as well | did the buses that turn right reach their lane |
| Too short for its buses | the paced straight part has room for fewer buses than LTA's table asks for | it has room for as many | paced within 10% of the length that decides. Without a figure, "about as in the drawing" counts | how many buses could not enter |
| Slow traffic, no bus lane | no bus lane seen | a bus lane is there | | did the queue reach the stop |

## Rebuild

```bash
python src/stop_paint.py          # second look at the committed drawings, a few seconds; only after the drawings or the tables have changed
python src/stop_screen.py         # from the committed tables, a few seconds, no raw files
python src/stop_visits.py         # drawings against street, from the list of visits
python src/stop_page.py           # docs/stops.html, its index and its cards
python src/stop_screen_check.py score             # check V5 again from the committed labels
python src/stop_screen_check.py open --second --folder <pictures and labels> --key-folder <key>    # check V6: joins the final labels to the key
python src/stop_screen_check.py score --second    # and compares them; it prints the line for this page
```

The three tables (`stop_layout.csv`, `stop_demand.csv`, `stop_facts.csv` in `outputs/`) are shortened copies of what `src/stop_layout.py`, `src/stop_demand.py` and `src/stop_facts.py` write. Those three need LTA's map layers, the OpenStreetMap extract and the network database. `python src/stop_screen.py --tables <folder>` copies them again.

## Exact rules

All limits are in [`stop_screen_rules.csv`](../data/reference/stop_screen_rules.csv) with their source and page. The code reads them from there.

**Left out:** interchanges and terminals; stops where at least half of the morning buses start or end their trip; stops without a kerb or a public road in the drawings; stops that are not in the bus network of September 2026.

**No help to pull out.** Yes for a bay without a bus priority box or its give-way lines (LTA codes Y and D1), without a bus lane at the stop, and without an ordinary yellow box (code N) beside the exit taper. Counted twice: with and without the yellow box as help. "Cannot tell" where the scale drawing shows a box or bus lane paint there that the tables do not count, where OpenStreetMap maps a bus lane on the road, where a yellow box may belong to a side road or starts less than 10 m past the way out, or where it is not clear whether the stop is a bay.

**The second look at the drawing** (`src/stop_paint.py`) uses wider limits than the tables: a bus priority box, a yellow box or bus lane paint from the start of the way out to 10 m after its end, and bus lane paint from 15 m before the stop to 3 m after it. At least 3 m of it must lie along the road there, on this side of the road and at most 11.1 m from the edge of the lanes. This side ends at the first kerb or centre line, which is taken to run on across an opening, and where the lanes that the table counted end.

**Too close to signals.** Distance from the end of the exit taper, or the front of the yellow outline, to the stop line of the next junction with signals.

| At that junction | Bay | Stop in the lane |
|---|---|---|
| a bus turns right, 1 / 2 / 3 lane changes | 80 / 120 / 160 m | 40 / 80 / 120 m |
| no bus turns right, T-junction with the side road on the right | 30 m | 40 m |
| no bus turns right, any other junction | 20 m | 20 m |

Lane changes are counted in two ways: the lanes at the stop less the lanes that turn right at the junction, at least 1; and the lanes at the junction less those that turn right. Yes only when the stop is too close by both counts; by one only, "cannot tell". Where every lane at the junction turns right the second count is 0, and then the distance for buses that do not turn right holds as well: 7 stops are "cannot tell" for that reason. Where OpenStreetMap does not show the turn lanes, one is assumed and the row says so. The same holds where it is not clear whether the stop is a bay. LTA asks for more where the turning lanes are long. Their length is not in the data, so the screen can miss a stop for this reason.

"Cannot tell" also:

- at 29 stops where the way of some buses at the junction is not known, no bus is known to turn right, and the stop would be too close if one did;
- at 14 stops where the way out was read as ending more than 5 m past the stop line. A bay does not end inside a junction, so the bay or the line was misread;
- at 1 stop where a second reading puts the stop line 10 to 40 m further on, which would be enough;
- at 10 stops with signals that may belong to a junction or only to a crossing.

**Too short for its buses.** Bays only: LTA's size table asks for room for 2, 3, 4 or 5 buses from 40, 60, 80 or 100 buses an hour. Yes when the straight part has less. "Cannot tell" when the bay would have enough room if buses also stand on its tapers: the length that is at least 2.6 m deep, less the 13 m of LTA's standard tapers. Ranked by the buses an hour above what the table allows.

"Our estimate only": the table does not ask for more, or the stop is in the lane, and at least 15% of the buses are estimated to find the stop full in the morning or evening peak. From 50% on, most buses would find it full. Buses use these stops every day, so the row says that more buses probably fit than the drawing suggests. Shares in the sentences are rounded to 5%.

**Slow traffic, no bus lane.** At least 2 lanes, no bus lane at the stop, and morning traffic at least 10 km/h slower than at night on a typical morning, and still slower than at night on the faster mornings (upper quartile), by any amount. "Cannot tell" where OpenStreetMap maps a bus lane, where the drawing shows bus lane paint beside the stop that the tables do not count, or where LTA's paint and OpenStreetMap differ on whether there are 2 lanes.

**How clear the data are.** "Check the data first" when one of these facts is weak, because the flag rests on it:

- LTA's pole and OpenStreetMap's stop are more than 30 m apart, or on different roads or road sides (all four problems);
- a notice by LTA bears on the stop (17171, and the stops in Jurong Gateway Road);
- the bay is less than 2.6 m deep (no help, too short);
- the exit taper reads longer than 45 m (no help, signals);
- the kind of stop is unclear, the signals are seen in one source only, or the way of some buses could not be worked out and no bus is known to turn right (signals);
- LTA's paint and OpenStreetMap show different numbers of lanes, and with the other number the stop would not surely be too close (signals);
- most buses would find the stop full by our estimate (too short);
- the stop is on the second-hand list of long stops (too short);
- the way out was read as ending more than 5 m past the stop line of a junction (no help, too short);
- morning traffic is more than 10 km/h faster than the speed limit, so the speeds may belong to another road (slow traffic);
- passenger numbers jumped or fell in August 2026, or give more than 40 people per bus, and only the estimate rests on them (our estimate only).

"Some doubt" when none of these is weak but one or more of the following are: paint with signs of both kinds of stop; the front of the stop taken from the pole; turn lanes not in OpenStreetMap, or lanes unknown or different in the two sources where buses turn right; some buses with an unknown way where others turn right; a junction found by eye; a second reading of the stop line that is too near as well; a shortfall under 10 m; a stop less than 2 m too short for one more bus; traffic speeds on less than 75% of the road beside the stop. Every "too short" answer has at least this level, because check V4 failed. Otherwise "clear".

## Changes to the rules

Every change was fixed and committed before the stops were counted again. No limit was changed to make a check look better.

**Third round (25 December 2026).** Two more reviews by AI agents looked at the page and at LTA's raw layers. They found stops where the text denied paint that the drawing beside it showed.

| Rule | Second count | Now | Why |
|---|---|---|---|
| No help, slow traffic: "cannot tell" where the drawing shows a box or a bus lane that the tables do not count | 1,238 yes and 756 yes | 1,215 yes and 748 yes | 16 of the 23 bays were named by the reviews, among them number 3 of the list |
| A bus lane line that touches a stop outline, and a guide line between two pieces of bus lane, are read as a bus lane | 13 gaps to close | 8 gaps to close | At 83101, 05069, 60159 and four more stops the lane runs past the stop |
| Signals: "cannot tell" where every lane turns right, where the way out was read as ending inside the junction, or where two readings of the stop line give two answers | 254 yes, 152 cannot tell | 232 yes, 174 cannot tell | The buses may not need to change lanes; the distance is not known |
| "Too short" rated lowest from an estimate of 50% on (was 85%), and at stops on the list of long stops | 67 of 488 | 107 of 488 | An estimate that most buses find a stop full says more about the estimate |
| Stops with at least one flag | 2,215 | 2,188 | All of the above |

The first version of the second look found 42 bays. In 20 of the drawings the box lay on the other side of the road, mostly seen through an opening in the median. So "this side of the road" was defined more exactly, before the count above. The level "one weak fact" is now called "some doubt", because it was also given for two weak facts.

**Second round (25 December 2026).** Two reviews by other AI agents found answers that were stronger than the data, and check V4 had failed.

| Rule | First count | Second count | Why |
|---|---|---|---|
| No help: "cannot tell" where OpenStreetMap maps a bus lane or a yellow box starts just past the way out | 1,266 yes | 1,238 yes | There may be help |
| Signals: lane changes counted with the lanes that turn right, in two ways | 135 yes where buses turn right in the peaks | 108 yes | Two or more lanes often turn right |
| Signals: 49 stops looked at by eye, unclear kinds of stop judged by both distances | 277 yes, 30 cannot tell in all | 254 yes, 152 cannot tell in all | Some junctions had been missed |
| Too short: yes only by LTA's size table | 1,558 yes, 994 of them by our estimate alone | 488 yes; 994 "our estimate only"; 76 cannot tell because buses may also stand on the tapers | The estimate swings with the times assumed, and LTA's table was satisfied at many of these bays |
| Slow traffic: "cannot tell" where the two sources differ on the lanes or on a bus lane | 775 yes | 756 yes | One source says there is no problem |
| How sure: new names, and "too short" never at the best level | 1,174 of 1,558 "good" | 0 of 488 "clear" | "Good" read as "the problem is real" |
| Measures: limits for speed, buses, lanes and distance; none below 10 buses an hour | bus priority box 1,225, stop in the lane 888, bus lane 757, move the stop 277 | 712, 628, 346, 145 | They had been named where they do not fit |
| Stops with at least one flag | 2,790 | 2,215 | All of the above |

**Changed before the first count (25 December 2026).** The first version of the rules was checked against LTA's documents, page by page. Where they differ, the document counts.

| First version | Then | Why |
|---|---|---|
| No bus turns right: 30 m (bay) or 40 m (in the lane) at every junction | Only at T-junctions with the side road on the right; 20 m elsewhere | Civil Design Criteria, Table 10.21 |
| LTA's size table for all stops | Bays only; the count for stops in the lane is given apart | Table 2 is headed for bus bays |
| Yellow box at the bay exit "at the table's own distances" | Named nearer than 80 / 120 / 160 m for 1 / 2 / 3 lane changes | LTA asks for the box next to junctions with signals but gives no distance |
| Room for 4 or more buses: use the estimate for 3 | An estimate for 3 cannot say "full" there; "cannot tell" if it is 15% or more | It is an upper limit |
| No yellow outline: room unknown | "No" where even room for one bus is enough, else "cannot tell" | Every stop has room for one bus |
| Stop in the lane: not within 50 m after two lanes join | Kept, marked as our choice | LTA asks for one length of the merging taper, which is not in the data |
| Buses that turn right in the peaks | On any day; ranked by the peaks | LTA's note says "now or later" |
