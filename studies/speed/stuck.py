"""Segments whose speed band hardly ever changes, and how much of each stretch they are."""
import numpy as np
import pandas as pd
from common import DATA, stuck_share

band, ids = np.load(DATA / "band.npy"), np.load(DATA / "ids.npy")
stuck = pd.Series(stuck_share(band) >= 0.99, index=ids)
units = pd.read_parquet(DATA / "units.parquet")
m = pd.read_parquet(DATA / "match.parquet").merge(units[["from_stop", "to_stop", "u"]], on=["from_stop", "to_stop"])
m["stuck_m"] = m.seg_m * stuck.reindex(m.LinkID).to_numpy()
by = m.groupby("u")[["stuck_m", "seg_m"]].sum()
share = (by.stuck_m / by.seg_m).reindex(units.u, fill_value=0).to_numpy()
np.save(DATA / "stuck_share.npy", share)
print(int(stuck.sum()), "of", len(stuck), "segments;", int((share >= 0.5).sum()), "of", len(share), "stretches have half or more of their length on them")
