"""units x snapshots: length-weighted speed of every bus link (as in priority.link_speed)."""
import numpy as np,pandas as pd, scipy.sparse as sp
from common import DATA,MIDPOINT as mid
m=pd.read_parquet(DATA/'match.parquet'); L=pd.read_parquet(DATA/'links.parquet')
L=L[L.match_ratio>=.5].reset_index(drop=True); L['u']=np.arange(len(L)); m=m.merge(L[['from_stop','to_stop','u']],on=['from_stop','to_stop'])
ids=np.load(DATA/'ids.npy'); band=np.load(DATA/'band.npy',mmap_mode='r'); pos=pd.Series(np.arange(len(ids)),index=ids)
m['i']=pos.reindex(m.LinkID).to_numpy(); m=m[m.i.notna()]; m['i']=m.i.astype(int)
W=sp.csr_matrix((m.seg_m,(m.u,m.i)),shape=(len(L),len(ids)))
V=np.empty((len(band),len(L)),np.float32); km=L.link_km.to_numpy()*1000
for k in range(len(band)):
    b=np.asarray(band[k]); ok=(b>0).astype(np.float32); den=W@ok; num=W@(mid[b]*ok)
    V[k]=np.where(den>=.5*km,num/np.maximum(den,1e-9),np.nan)
np.save(DATA/'V.npy',V); L.to_parquet(DATA/'units.parquet'); print(V.shape,np.isnan(V).mean(),np.nanmean(V),len(np.unique(m.i)))
