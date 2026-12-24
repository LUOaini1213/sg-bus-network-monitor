# Which bus stops need a look, and what would fit

RESULTS FOLLOW: the rules below were committed before any flagged stop was counted.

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
