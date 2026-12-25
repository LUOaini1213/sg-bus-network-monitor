"""Speed of 3,378 bus links 15 and 30 minutes ahead on weekday mornings."""
import numpy as np,pandas as pd,datetime as dt,lightgbm as lgb,json,sys
from pathlib import Path
from common import speeds,times
HERE=Path(__file__).parent; V,U=speeds(); ts=times()
HOL={dt.date(2026,11,9),dt.date(2026,12,25)}; CUT=dt.date(2026,11,20); n=V.shape[1]
at={t:i for i,t in enumerate(ts)}
def near(t,tol=4):
    for d in sorted(range(-tol,tol+1),key=abs):
        if t+dt.timedelta(minutes=d) in at: return at[t+dt.timedelta(minutes=d)]
slot=lambda t: round((t.hour*60+t.minute)/15)
wk=[i for i,t in enumerate(ts) if t.weekday()<5 and t.date() not in HOL and 375<=t.hour*60+t.minute<=610]
# usual speed of a link at a quarter hour, from term mornings only; for a training morning without itself
S={}; 
for i in wk:
    if ts[i].date()<=CUT: S.setdefault(slot(ts[i]),[]).append(i)
def usual(s,day):
    ix=[i for i in S.get(s,[]) if ts[i].date()!=day]
    return V[ix].mean(0) if len(ix)>=2 else None
up=U.reset_index().merge(U[['from_stop','to_stop']].reset_index(),left_on='from_stop',right_on='to_stop',suffixes=('','_p'))[['index','index_p']].to_numpy()
import scipy.sparse as sp
A=sp.csr_matrix((np.ones(len(up)),(up[:,0],up[:,1])),shape=(n,n)); ku=np.maximum(np.asarray(A.sum(1)).ravel(),1); kd=np.maximum(np.asarray(A.sum(0)).ravel(),1)
def rows(h):
    X,y,g,last,us=[],[],[],[],[]
    for i in wk:
        t=ts[i]; j=near(t+dt.timedelta(minutes=h)); b=near(t-dt.timedelta(minutes=15))
        if j is None or b is None: continue
        d=t.date(); u0,u1=usual(slot(t),d),usual(slot(ts[j]),d)
        if u0 is None or u1 is None: continue
        dev=V[i]-u0
        X.append(np.column_stack([V[i],V[i]-V[b],dev,u1-u0,u1,(A@dev)/ku,(A.T@dev)/kd,np.full(n,np.median(dev)),np.full(n,slot(t)),U.link_km]).astype(np.float32))
        y.append(V[j]-V[i]); g+= [d.toordinal()]*n; last.append(V[i]); us.append(u1)
    return np.vstack(X),np.concatenate(y),np.array(g),np.concatenate(last),np.concatenate(us)
P=dict(objective='l1',learning_rate=.05,num_leaves=63,min_data_in_leaf=400,feature_fraction=.8,bagging_fraction=.5,bagging_freq=1,verbose=-1,seed=1,num_threads=4)
out={}
for h in (int(sys.argv[1]),):
    X,y,g,last,us=rows(h); tr=g<=CUT.toordinal(); days=np.unique(g[tr]); folds=[days[k::4] for k in range(4)]; oof=np.zeros(tr.sum())
    Xt,yt,gt=X[tr],y[tr],g[tr]; dv=X[:,2]; e=(last+y-us)[tr]; B=float((e*dv[tr]).sum()/(dv[tr]**2).sum()); print('share of the present deviation that is left',round(B,3))
    for f in folds:
        v=np.isin(gt,f); oof[v]=lgb.train(P,lgb.Dataset(Xt[~v],yt[~v]),200).predict(Xt[v])
    m=lgb.train(P,lgb.Dataset(Xt,yt),200); m.save_model(HERE/f'model_{h}.txt'); te=~tr
    def score(pred,y,last,us,g,dev):
        ab=lambda e:float(np.abs(e).mean()); blend=us+B*dev; r={'n':len(y),'mornings':len(np.unique(g)),'same_as_now':ab(y),'usual':ab(last+y-us),'blend':ab(last+y-blend),'model':ab(y-pred)}
        now,then=last,last+y; ev=(now>=20)&(then<20); c=(now>=20)   # links that drop below 20 km/h
        for nm,s in (('usual',us),('blend',blend),('model',last+pred),('same_as_now',now)):
            ix=np.where(c)[0]; k=int(ev.sum()); top=ix[np.argsort(s[ix],kind='stable')[:k]]; r['caught_'+nm]=float(ev[top].mean()) if k else None
        r['events']=int(ev.sum()); d=[ab((y-pred)[g==q])-ab((last+y-blend)[g==q]) for q in np.unique(g)]; r['mornings_better_than_blend']=int(sum(x<0 for x in d)); return r
    out[h]={'term_held_out':score(oof,yt,last[tr],us[tr],gt,dv[tr])}
    if te.any(): out[h]['holiday']=score(m.predict(X[te]),y[te],last[te],us[te],g[te],dv[te])
    print(h,json.dumps(out[h]),flush=True)
json.dump(out,open(HERE/f'ml_{sys.argv[1]}.json','w'),indent=1)
