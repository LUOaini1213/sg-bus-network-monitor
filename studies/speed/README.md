# Morning speeds: how many mornings show that a change worked?

Data: 569 island-wide snapshots of LTA's Traffic Speed Bands, 26 September to 25
December 2026, 143,787 segments each, 81.8 million readings. The matching of segments
to bus stretches is the one of `src/priority.py`.

| Question | Answer |
|---|---|
| How many mornings before and after a change, to see +2 / +3 / +5 km/h with 80 % certainty? | 13 / 7 / 4 for the median stretch, 26 / 12 / 6 for four in five |
| Does the test cry wolf? | Term mornings split at random 150 times: 4.8 % of the stretches "changed", 5 % is the design value |
| Does it find a real change? | With 5 km/h added to one half: 94 % found, 93 % expected |
| What do school holidays do, 08:00 to 09:00? | 279 of 3,193 stretches clearly faster, 58 clearly slower, no clear change on the rest |
| Can the speed 15 minutes ahead be forecast? | Error 2.98 km/h against 3.94 for "no change" and 3.06 for the usual speed at that time. A small gain; larger on holiday mornings (3.02 against 3.32) |

The final test of the forecast is fixed in [PLAN.md](PLAN.md). Map:
[speed.html](https://luoaini1213.github.io/sg-bus-network-monitor/speed.html). It also joins the
stop screen: 12 stretches have 40 buses an hour or more, 30 km/h or less at 08:00, and at one end
a stop bay with no help to pull out.

Order: `load.py git`, `load.py pc`, `cover.py`, `units.py`, `agg.py`, `stuck.py`,
`study.py`, `page_data.py`, `ml.py 15`, `ml.py 30`; `common.py` says where the files go.
`pc` is a set of 209 snapshots of 26 September to 3 October kept on one computer; `git` is the
branch `data-collect`.
