# Model vs market check on graded rows of data/price_archive.json (bets at FanDuel's price, 1 unit each).
# Shows calibration by chance band/position/edge, model+market blends and leave-one-week-out stacking. Run: python -m research.market_check
import json,numpy as np,pandas as pd
a=json.load(open('data/price_archive.json'))
R=[]
for k,v in a.items():
    if v.get('td') is None or v.get('fd') is None or v.get('mkt') is None: continue
    fd=float(v['fd']); imp=100/(fd+100) if fd>0 else -fd/(-fd+100)
    pay=fd/100 if fd>0 else 100/-fd
    op=v.get('open') or [None,None]
    R.append(dict(week=v['week'],pos=v['pos'],p=v['prob'],mkt=v['mkt'],imp=imp,pay=pay,y=int(v['td']>0),n=v.get('n'),rmin=(v.get('range') or [None])[0],opn=op[1],fd=fd))
d=pd.DataFrame(R); d['ret']=np.where(d.y==1,d.pay,-1.0)
def ll(p,y): p=np.clip(p,1e-4,1-1e-4); return -np.mean(y*np.log(p)+(1-y)*np.log(1-p))
print(len(d),'rows')
nv=d.mkt # no-vig
print('logloss model',round(ll(d.p,d.y),4),'market',round(ll(d.mkt,d.y),4))
for w in [0,.25,.5,.75,1]: print('blend w_model',w,round(ll(w*d.p+(1-w)*d.mkt,d.y),4))
print('ROI betting every player at FD (unit stakes):',round(d.ret.mean(),3))
d['edge']=d.p-d.imp; d['edgeM']=d.p-d.mkt
def show(name,m):
    s=d[m]; print(f'{name:38s} n={len(s):4d} win={s.y.mean():.3f} exp={s.p.mean():.3f} imp={s.imp.mean():.3f} ROI={s.ret.mean():+.3f}')
print('--by model chance band')
for lo,hi in [(0,.1),(.1,.2),(.2,.3),(.3,.4),(.4,1)]: show(f'p {lo}-{hi}',(d.p>=lo)&(d.p<hi))
print('--by market chance band')
for lo,hi in [(0,.1),(.1,.2),(.2,.3),(.3,.4),(.4,1)]: show(f'mkt {lo}-{hi}',(d.mkt>=lo)&(d.mkt<hi))
print('--by pos')
for p in ['QB','RB','WR','TE']: show(p,d.pos==p)
print('--model edge over FD')
for lo,hi in [(-1,-.05),(-.05,0),(0,.02),(.02,.05),(.05,1)]: show(f'edge {lo}..{hi}',(d.edge>=lo)&(d.edge<hi))
print('--model OVER the market but min-book stale')
d['stale']=d.imp<d.rmin-0.01
show('stale FD (>=1pt below every book)',d.stale); show('not stale',~d.stale)
show('stale & edge>2',d.stale&(d.edge>.02))
print('--contrarian: market over model by 2+ (fade ignored)')
show('mkt>model+2 pts, p>=.25',(d.mkt-d.p>.02)&(d.p>=.25))
show('p>=.25 all',d.p>=.25); show('mkt>=.25 all',d.mkt>=.25)
show('mkt>=.3 and pos WR/TE',(d.mkt>=.3)&d.pos.isin(['WR','TE']))
show('mkt>=.3 and RB',(d.mkt>=.3)&(d.pos=='RB'))
print('--weekly ROI, all players p>=.25:'); print(d[d.p>=.25].groupby('week').ret.agg(['size','mean']).round(3))
print('\n=== BLEND SELECTION: bet FD when blended chance beats FD price by X ===')
from sklearn.linear_model import LogisticRegression
lg=lambda x:np.log(np.clip(x,1e-4,1-1e-4)/(1-np.clip(x,1e-4,1-1e-4)))
for w in [1,.5,.25,0]:
    pb=w*d.p+(1-w)*d.mkt; e=pb-d.imp
    for th in [.01,.02,.03]:
        for cap in [1,.10]:
            m=(e>=th)&(d.p>=.2)&((d.p-d.mkt)<=cap) if False else (e>=th)&(pb>=.2)
            s=d[m]
            if len(s): print(f'w_model={w:<4} edge>={th:.2f} chance>=20%  n={len(s):3d} win={s.y.mean():.3f} blendP={pb[m].mean():.3f} imp={s.imp.mean():.3f} ROI={s.ret.mean():+.3f}')
print('\n=== leave-one-week-out logit recalibration (logit model + logit market) ===')
X=np.c_[lg(d.p),lg(d.mkt)]; pred=np.zeros(len(d))
for wk in d.week.unique():
    tr=d.week!=wk; m=LogisticRegression(C=100).fit(X[tr],d.y[tr]); pred[~tr]=m.predict_proba(X[~tr])[:,1]
    print(wk,'coef model/mkt',m.coef_.round(2),m.intercept_.round(2))
print('CV logloss stack',round(ll(pred,d.y),4),'vs market',round(ll(d.mkt,d.y),4),'model',round(ll(d.p,d.y),4))
print('by pos logloss model vs mkt:'); 
for p in ['QB','RB','WR','TE']:
    s=d.pos==p; print(p,s.sum(),round(ll(d.p[s],d.y[s]),4),round(ll(d.mkt[s],d.y[s]),4),'bias model',round(d.p[s].mean()-d.y[s].mean(),3),'mkt',round(d.mkt[s].mean()-d.y[s].mean(),3))
print('weekly logloss model vs mkt'); 
for wk in sorted(d.week.unique()): s=d.week==wk; print(wk,s.sum(),round(ll(d.p[s],d.y[s]),4),round(ll(d.mkt[s],d.y[s]),4))
