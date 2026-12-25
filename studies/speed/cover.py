"""Joins both sets into one table, snapshots x segments."""
import numpy as np, collections, datetime as dt
from common import DATA,HOLIDAYS as H
a,b=np.load(DATA/'git.npz'),np.load(DATA/'pc.npz')
assert np.array_equal(a['ids'],b['ids'])
ts=np.concatenate([b['ts'],a['ts']]).astype('datetime64[m]').astype(object); band=np.concatenate([b['band'],a['band']]); o=np.argsort(np.array([t.timestamp() for t in ts])); ts=[ts[i] for i in o]; band=band[o]
np.save(DATA/'band.npy',band); np.save(DATA/'ts.npy',np.array(ts,dtype='datetime64[m]')); np.save(DATA/'ids.npy',a['ids'])
print(band.shape,band.size,'no reading',(band==0).mean())
d=collections.defaultdict(list)
for t in ts:
    if t.weekday()<5 and t.date() not in H and 390<=t.hour*60+t.minute<=605: d[t.date()].append(t.strftime('%H%M'))
for k,v in sorted(d.items()): print(k,k.strftime('%a'),len(v),v[0],v[-1])
