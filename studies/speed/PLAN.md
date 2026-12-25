# Test fixed before the data exist

Written on 26 December 2026. The two models (`model_15.txt`, `model_30.txt`; hashes
in `MODELS.sha256`) were trained on 18 term mornings from 28 September to
20 November 2026 and are not changed again.

They will be tested once, on the weekday mornings of 28 to 31 December 2026, which
the AWS collector records on a 15-minute grid from 06:30 to 10:00. A morning counts
if at least 12 of its 15 snapshots were stored.

Compared on the same readings, mean absolute error in km/h:
1. the speed now ("no change");
2. the usual speed of the link at that quarter hour in the term mornings;
3. the usual speed plus the share of today's deviation that is normally left
   (0.148 after 15 minutes, 0.095 after 30);
4. the model.

The model helps only if it is better than number 3 on at least three of the four
mornings. The result is reported whichever way it goes.

Before this test, on the same rules:

| | no change | usual | usual + deviation | model |
|---|---|---|---|---|
| 15 min, 18 term mornings, each held out | 3.94 | 3.06 | 3.05 | 2.98 |
| 15 min, 6 holiday mornings to 24 December | 3.38 | 3.32 | 3.20 | 3.02 |
| 30 min, 17 term mornings, each held out | 4.15 | 3.07 | 3.06 | 3.02 |
| 30 min, 6 holiday mornings to 24 December | 3.79 | 3.28 | 3.22 | 3.09 |

The model does not find sudden slow-downs (a stretch that drops below 20 km/h)
better than the usual speed does.

## Changed once, on the same day, before any test data existed

A first version covered all 3,378 stretches between two bus stops. On the map one of
them, Punggol Central, stood at 5 km/h at every hour of every day. Of the 143,787
segments 4,658 show the same step in at least 99 % of the 569 snapshots from 26
September to 25 December. The 185 stretches with half or more of their length on such
segments are now left out, and the models were trained again on the other 3,193.
None of the 185 is among the first 100 of `outputs/priority_screen.csv`: that ranking
compares morning with night, and a value that never moves shows no loss.
