"""Shared by the steps of the speed study. The working files (a few hundred MB,
not in the repository) go to the folder SPEED_STUDY_DATA, by default studies/speed/data."""
import datetime as dt
import os
import sys
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
DATA = Path(os.environ.get("SPEED_STUDY_DATA", Path(__file__).resolve().parent / "data"))
RAW = Path(os.environ.get("DATAMALL_RAW", ROOT / "data" / "raw" / "datamall"))
DB = Path(os.environ.get("SGBUS_DB", ROOT / "data" / "processed" / "sgbus.duckdb"))

HOLIDAYS = {dt.date(2026, 11, 9), dt.date(2026, 12, 25)}
TERM = (dt.date(2026, 9, 28), dt.date(2026, 11, 20))            # MOE: the year-end holidays start on 21 November
SCHOOL_HOLIDAYS = (dt.date(2026, 11, 21), dt.date(2026, 12, 31))
MIDPOINT = np.array([0, 5, 15, 25, 35, 45, 55, 65, 75], dtype=np.float32)  # km/h of speed bands 1 to 8


def minute(t):
    return t.hour * 60 + t.minute


def is_school_day(t, first, last):
    return t.weekday() < 5 and t.date() not in HOLIDAYS and first <= t.date() <= last


def times():
    return np.load(DATA / "ts.npy").astype("datetime64[m]").astype(object)


def speeds():
    """snapshots x stretches in km/h and the table of stretches, without those whose value hardly ever changes."""
    import pandas as pd
    keep = np.load(DATA / "stuck_share.npy") < 0.5
    return np.load(DATA / "V.npy")[:, keep], pd.read_parquet(DATA / "units.parquet")[keep].reset_index(drop=True)


def stuck_share(band):
    """Share of the snapshots in which each segment shows its most frequent band."""
    return np.stack([(band == k).sum(0) for k in range(9)]).max(0) / band.shape[0]


def morning_means(v, ts, window, days, need=3):
    """(dates, mornings x stretches): the mean over the quarter hours seen in the window, after taking out the
    network's usual change within the window, so that a morning that started late is not counted as faster."""
    index = [i for i, t in enumerate(ts) if is_school_day(t, *days) and window[0] <= minute(t) <= window[1]]
    quarter = np.array([round(minute(ts[i]) / 15) for i in index])
    x = v[index]
    usual = {k: np.nanmedian(x[quarter == k]) for k in np.unique(quarter)}
    x = x - np.array([usual[k] for k in quarter], np.float32)[:, None] + np.mean(list(usual.values()))
    day = np.array([ts[i].date().toordinal() for i in index])
    seen = [k for k in np.unique(day) if (day == k).sum() >= need]
    return [dt.date.fromordinal(int(k)) for k in seen], np.stack([x[day == k].mean(0) for k in seen])


BUSY = 0.8  # and as busy when it runs below 80 %
FREE = 0.9  # a road counts as quiet in an hour when traffic runs at 90 % of its night speed or more


def by_hour(v, ts, days):
    """hours 0 to 23 x stretches: the mean of the school days' own means, and how many days each hour has."""
    speed, seen = np.full((24, v.shape[1]), np.nan, np.float32), np.zeros(24, int)
    for h in range(24):
        per_day = {}
        for i, t in enumerate(ts):
            if t.hour == h and is_school_day(t, *days):
                per_day.setdefault(t.date(), []).append(i)
        if per_day:
            speed[h], seen[h] = np.mean([v[i].mean(0) for i in per_day.values()], axis=0), len(per_day)
    return speed, seen


def quiet(speed):
    """hours x stretches, true where the road is quiet. Night speed: 01:00 to 05:00, when almost nothing slows it."""
    return speed >= FREE * speed[1:5].mean(0)


def day_class(speed, first=10, last=17):
    """0: under 80 % of the night speed in every hour of the working day. 2: 90 % or more in every hour. 1: between.

    Two limits on purpose. With one limit the count hangs on it: at 80 % 436 stretches have no quiet hour, at 90 % 1,515.
    """
    share = speed[first:last] / speed[1:5].mean(0)
    return np.where((share < BUSY).all(0), 0, np.where((share >= FREE).all(0), 2, 1))


GRID = np.linspace(0.05, 8, 400)  # effect divided by the standard deviation between mornings; nothing else matters


def _table(power=0.8, alpha=0.05):
    need = np.full(GRID.shape, np.nan)
    for n in [*range(2, 41), *range(45, 201, 5)]:
        df = 2 * n - 2
        found = 1 - stats.nct.cdf(stats.t.ppf(1 - alpha / 2, df), df, GRID / np.sqrt(2 / n))
        need = np.where(np.isnan(need) & (found >= power), n, need)
    return np.where(np.isnan(need), 999, need)


_NEED = _table()


def mornings_needed(sd, gain):
    """Mornings before a change, and as many after it, to see `gain` km/h with 80 % power (two-sided t test, 5 %)."""
    return np.interp(np.clip(gain / np.maximum(sd, 1e-6), GRID[0], GRID[-1]), GRID, _NEED)


def clear(p, rate=0.05):
    """Which of many tests stand at this false discovery rate (Benjamini and Hochberg)."""
    p = np.nan_to_num(p, nan=1)
    order = np.argsort(p)
    ok = np.nonzero(p[order] <= rate * np.arange(1, len(p) + 1) / len(p))[0]
    out = np.zeros(len(p), bool)
    if len(ok):
        out[order[:ok[-1] + 1]] = True
    return out
