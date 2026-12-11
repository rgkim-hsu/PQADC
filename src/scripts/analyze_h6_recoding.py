# -*- coding: utf-8 -*-
"""analyze_h6_recoding.py — H6 재판정 결과 취합·분석 (기준 명확화 후)"""
import argparse, glob, json
from itertools import combinations
import numpy as np, pandas as pd

def kappa(a,b):
    a,b=np.asarray(a),np.asarray(b); po=(a==b).mean()
    pe=sum((a==c).mean()*(b==c).mean() for c in ('Y','N'))
    return (po-pe)/(1-pe) if pe<1 else np.nan

def fleiss(cols):
    arr=np.array(cols).T; m=len(cols); Ps=[]
    for row in arr:
        cnt=[np.sum(row==c) for c in ('Y','N')]
        Ps.append((sum(c*c for c in cnt)-m)/(m*(m-1)))
    pj=[(arr==c).mean() for c in ('Y','N')]; Pe=sum(p*p for p in pj)
    return (np.mean(Ps)-Pe)/(1-Pe)

ap=argparse.ArgumentParser()
ap.add_argument('--dir', default='h6_recoding')
ap.add_argument('--out', default='h6_recoding_results.json')
a=ap.parse_args()

J={}
for f in sorted(glob.glob(f'{a.dir}/H6재판정_*.xlsx')):
    r=f.split('H6재판정_')[1].replace('.xlsx','')
    d=pd.read_excel(f, sheet_name='재판정')
    col=[c for c in d.columns if '판정' in c][0]
    J[r]=d[col].astype(str).str.strip().str.upper().values
    print(f'{r}: {len(d)}건, 판정 분포 {pd.Series(J[r]).value_counts().to_dict()}')

held=[k for k,v in J.items() if (v=='보류').sum()]
if held: print(f'⚠ 보류 존재: {held} — 보정 세션 처리 필요')

ks={f'{x}-{y}': round(kappa(J[x],J[y]),3) for x,y in combinations(J,2)}
fk=round(fleiss(list(J.values())),3)
M=pd.DataFrame(J); M['n_N']=(M=='N').sum(axis=1)
fp=round((M.n_N>=2).mean(),3)
ok = fk>=0.4
res={'raters':list(J),'pairwise_kappa':ks,'fleiss_kappa':fk,
     'majority_fp_rate':fp,'irr_usable':bool(ok),
     'H6_verdict': (('충족' if fp<=0.10 else '미충족')+f' (오탐률 {fp:.1%})') if ok
                   else 'IRR 부족으로 확정 불가'}
print('\n쌍별 κ:',ks,'| Fleiss κ:',fk)
print('다수결 오탐률:',f'{fp:.1%}')
print('판정:',res['H6_verdict'])
json.dump(res,open(a.out,'w'),ensure_ascii=False,indent=1)
