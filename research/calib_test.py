# Backtest of a model-side correction for under-rated 20%+ chances. Leave-one-season-out on data/backtest.csv
# (walk-forward predictions 2016-26; each season's correction is fit only on the OTHER seasons).
# Run: python -m research.calib_test
import numpy as np,pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
d=pd.read_csv('data/backtest.csv'); d['y']=d.anyTD; p=d.prob.clip(1e-4,1-1e-4)
lg=lambda x:np.log(x/(1-x)); sg=lambda z:1/(1+np.exp(-z))
def ll(p,y): p=np.clip(p,1e-4,1-1e-4); return -np.mean(y*np.log(p)+(1-y)*np.log(1-p))
def brier(p,y): return np.mean((p-y)**2)
print(len(d),'rows; log loss',round(ll(p,d.y),5),'Brier',round(brier(p,d.y),5))
bands=[0,.1,.2,.3,.4,.6,1]
d['band']=pd.cut(p,bands,right=False)
t=d.groupby('band',observed=True).agg(n=('y','size'),pred=('prob','mean'),act=('y','mean')); t['gap']=t.act-t.pred; print(t.round(4))
print('\nGap by season, 20-40% band and 40%+ band (actual - predicted):')
for s,g in d.groupby('season'):
    a=g[(g.prob>=.2)&(g.prob<.4)]; b=g[g.prob>=.4]
    print(s,f'20-40%: n={len(a)} gap={a.y.mean()-a.prob.mean():+.3f} | 40%+: n={len(b)} gap={b.y.mean()-b.prob.mean():+.3f}')
print('\nGap by position, 20%+ rows:')
for pos,g in d[d.prob>=.2].groupby('pos'): print(pos,len(g),f'{g.y.mean()-g.prob.mean():+.3f}')
# candidate corrections, fit on other seasons, applied to the held-out season
def fit_apply(kind,tr,te):
    ptr,pte=tr.prob.clip(1e-4,1-1e-4),te.prob.clip(1e-4,1-1e-4)
    if kind=='iso':
        m=IsotonicRegression(out_of_bounds='clip',y_min=1e-4,y_max=1-1e-4).fit(ptr,tr.y); return m.predict(pte)
    if kind=='platt':
        m=LogisticRegression(C=1e4).fit(lg(ptr).values.reshape(-1,1),tr.y); return m.predict_proba(lg(pte).values.reshape(-1,1))[:,1]
    if kind=='platt20':  # logit slope/intercept fit on 20%+ rows only, applied only to 20%+ (blended in smoothly below 20%)
        s=tr[tr.prob>=.2]; q=s.prob.clip(1e-4,1-1e-4)
        m=LogisticRegression(C=1e4).fit(lg(q).values.reshape(-1,1),s.y)
        new=m.predict_proba(lg(pte).values.reshape(-1,1))[:,1]; w=np.clip((pte-.15)/.1,0,1)  # 0 below 15%, full above 25%
        return w*new+(1-w)*pte
    if kind=='band20':  # shift in 20%+ bands by gap shrunk n/(n+300), interpolated like recalMap
        out=pte.values.copy(); cs=[];gs=[]
        for lo,hi in [(.2,.3),(.3,.4),(.4,.6),(.6,1)]:
            s=tr[(tr.prob>=lo)&(tr.prob<hi)]; n=len(s); cs.append(s.prob.mean()); gs.append((s.y.mean()-s.prob.mean())*n/(n+300))
        shift=np.interp(pte,cs,gs); shift=np.where(pte<.2,0,shift); return np.clip(pte+shift,1e-4,1-1e-4)
res={}
for kind in ['iso','platt','platt20','band20']:
    out=np.zeros(len(d))
    for s in d.season.unique():
        te=d.season==s; out[te]=fit_apply(kind,d[~te],d[te])
    d['p_'+kind]=out
    r=lambda m:(ll(d.prob[m],d.y[m]),ll(out[m],d.y[m]))
    allm=d.season>0; cur=d.season==d.season.max(); hi=d.prob>=.2
    print(f'\n{kind}: all {r(allm)[0]:.5f} -> {r(allm)[1]:.5f} | 2026 {r(cur)[0]:.5f} -> {r(cur)[1]:.5f} | 20%+ rows {r(hi)[0]:.5f} -> {r(hi)[1]:.5f} | Brier {brier(d.prob,d.y):.5f} -> {brier(out,d.y):.5f}')
    better=sum(ll(out[d.season==s],d.y[d.season==s])<ll(d.prob[d.season==s],d.y[d.season==s]) for s in d.season.unique())
    print(f'   better in {better} of {d.season.nunique()} seasons; 20-30% band predicted {out[(d.prob>=.2)&(d.prob<.3)].mean():.3f} vs actual {d.y[(d.prob>=.2)&(d.prob<.3)].mean():.3f}')
