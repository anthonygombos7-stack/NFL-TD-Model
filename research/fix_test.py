# Tests two candidate betting rules on graded rows of data/price_archive.json (1 unit at FanDuel's price):
#  A) shrink toward the market: blend = w*model + (1-w)*market, bet when blend beats FanDuel's implied chance by th
#  B) only 20%+ chances, bet when model beats FanDuel by th
# Baseline = current Top plays rule (model >= 25%, edge >= 2 pts, model no more than 10 pts above market).
# Run: python -m research.fix_test
import json,numpy as np,pandas as pd
a=json.load(open('data/price_archive.json')); R=[]
for k,v in a.items():
    if v.get('td') is None or v.get('fd') is None or v.get('mkt') is None: continue
    fd=float(v['fd']); imp=100/(fd+100) if fd>0 else -fd/(-fd+100); pay=fd/100 if fd>0 else 100/-fd
    R.append(dict(week=v['week'],pos=v['pos'],p=v['prob'],mkt=v['mkt'],imp=imp,y=int(v['td']>0),ret=pay if v['td']>0 else -1.0))
d=pd.DataFrame(R); rng=np.random.default_rng(1)
def rep(name,m):
    s=d[m]
    if len(s)<5: print(f'{name:44s} n={len(s)}'); return
    boot=[s.ret.sample(len(s),replace=True,random_state=int(i)).mean() for i in rng.integers(0,1e6,500)]
    wk=s.groupby('week').ret.agg(['size','mean']).round(2)
    wks=' '.join(f"w{w}:{int(r['size'])}@{r['mean']:+.2f}" for w,r in wk.iterrows())
    print(f"{name:44s} n={len(s):3d} win={s.y.mean():.3f} exp={s.p.mean():.3f} ROI={s.ret.mean():+.3f} 90%CI[{np.percentile(boot,5):+.2f},{np.percentile(boot,95):+.2f}]  {wks}")
print(len(d),'graded rows, weeks',sorted(d.week.unique()))
rep('BASELINE current rule',(d.p>=.25)&(d.p-d.imp>=.02)&(d.p-d.mkt<=.10))
print('-- Fix A: shrink toward market')
for w in [.25,.5]:
    b=w*d.p+(1-w)*d.mkt
    for th in [.01,.02]:
        for mc in [0,.2,.25]: rep(f'A w={w} edge>={th} blend>={mc:.0%}',(b-d.imp>=th)&(b>=mc))
print('-- Fix B: 20%+ chances only, model vs FanDuel')
for th in [0,.01,.02,.03]:
    rep(f'B model>=20% edge>={th}',(d.p>=.2)&(d.p-d.imp>=th))
rep('B model>=20% edge>=.02 cap .10',(d.p>=.2)&(d.p-d.imp>=.02)&(d.p-d.mkt<=.10))
rep('B market>=20% & model>=20% edge>=.02',(d.p>=.2)&(d.mkt>=.2)&(d.p-d.imp>=.02))
print('-- reference: every 20%+ model player at FanDuel'); rep('all model>=20%',(d.p>=.2))
