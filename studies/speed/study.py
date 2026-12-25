"""How many mornings show whether a measure worked? Term mornings only, no measure in between."""
import json
from pathlib import Path

import numpy as np
from common import TERM, morning_means, mornings_needed, speeds, times
from scipy import stats

rng = np.random.default_rng(20261226)
V, _ = speeds()
ts, out = times(), {}
for name, window in (("0800-0900", (478, 542)), ("0900-1000", (538, 602))):
    days, y = morning_means(V, ts, window, TERM)
    n, sd = len(days), y.std(0, ddof=1)
    r = {"mornings": n, "stretches": y.shape[1], "dates": [str(d) for d in days], "sd_median": round(float(np.median(sd)), 3)}
    for gain in (2, 3, 5):
        need = mornings_needed(sd, gain)
        r[f"mornings_for_{gain}_kmh"] = {"median": round(float(np.median(need)), 1), "four_in_five": round(float(np.quantile(need, 0.8)), 1)}
    # nothing happened: split the mornings at random. Then add 5 km/h to one half
    k, alarm, found = n // 2, [], []
    for _ in range(150):
        p = rng.permutation(n)
        a, b = y[p[:k]], y[p[k:2 * k]]
        alarm.append((stats.ttest_ind(a, b).pvalue < 0.05).mean())
        found.append((stats.ttest_ind(a + 5, b).pvalue < 0.05).mean())
    expected = 1 - stats.nct.cdf(stats.t.ppf(0.975, 2 * k - 2), 2 * k - 2, 5 / (np.maximum(sd, 1e-6) * np.sqrt(2 / k)))
    r["random_split"] = {"mornings_per_half": k, "false_alarms": round(float(np.mean(alarm)), 3), "worst_split": round(float(np.max(alarm)), 3),
                         "added_5_found": round(float(np.mean(found)), 3), "added_5_expected": round(float(np.nanmean(expected)), 3)}
    out[name] = r
(Path(__file__).parent / "study.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(out, indent=1))
