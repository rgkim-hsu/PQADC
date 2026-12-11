import sys, json, numpy as np, pandas as pd
sys.path.insert(0,'/root/a5/demo/SQA_demo/engine/vendor')
import replay_rq2 as R
from scipy.stats import wilcoxon, spearmanr
joined=pd.read_csv('data/rq2_joined_v1.csv')
m='qwen'; tau=R.thresholds_for(joined,m,0.8,1.2)
docs=sorted(joined.doc_id.unique())
by={(d,mm):g.set_index('rep',drop=False) for (d,mm),g in joined.groupby(['doc_id','model'])}
def replay_T_w(cell, others, k, tau, wq, ws, v_on_w=False):
    order=[(k-1+i)%5+1 for i in range(5)]
    rows={int(r.rep):r for r in cell.itertuples()}
    Pv={rep:0.5*r.Q+0.5*r.S for rep,r in rows.items()}      # V 계측용(설계 고정)
    Ps={rep:wq*r.Q+ws*r.S for rep,r in rows.items()}        # 선택용 s(D)
    if v_on_w: Pv=Ps
    d1=rows[order[0]]
    if bool(d1.hard_violation): return {"path":"escalate_hard","q":d1.q,"calls":1,"chosen":order[0]}
    if d1.Q>=tau["tau_Q"] and d1.S>=tau["tau_S"] and d1.C>=tau["tau_C"]: return {"path":"accept","q":d1.q,"calls":1,"chosen":order[0]}
    cands=[d1]; V=0.0
    for r in range(1,R.R_MAX+1):
        cands.append(rows[order[r]]); V=R.cv_of([Pv[int(c.rep)] for c in cands])
        best=max(cands,key=lambda c:Ps[int(c.rep)])
        if V<=tau["tau_V"] and best.Q>=tau["tau_Q"]: return {"path":f"retry{r}","q":best.q,"calls":1+r,"chosen":int(best.rep)}
    if V>tau["tau_V"]:
        members=list(others.values())
        if all(not bool(x.hard_violation) for x in members):
            return {"path":"ensemble","q":float(np.mean([x.q for x in members])),"calls":5,"chosen":None}
    best=max(cands,key=lambda c:Ps[int(c.rep)])
    return {"path":"escalate","q":best.q,"calls":3,"chosen":int(best.rep)}
def run(wq,ws,v_on_w=False):
    rows=[]; paths=[]
    for d in docs:
        cell=joined[(joined.doc_id==d)&(joined.model==m)]
        out={"B1":[],"B2":[],"T":[]}; calls=[]
        for k in range(1,6):
            o={mm:by[(d,mm)].loc[k] for mm in R.MODELS}
            out["B1"].append(float(o[m].q)); out["B2"].append(float(np.mean([o[mm].q for mm in R.MODELS])))
            t=replay_T_w(cell,o,k,tau,wq,ws,v_on_w); out["T"].append(t["q"]); calls.append(t["calls"]); paths.append({"doc":d,"k":k,**t})
        for cfg in out:
            v=out[cfg]; rows.append({"doc_id":d,"config":cfg,"cv":R.cv_of(v),"q_min":min(v),"mean_q":np.mean(v)})
    res=pd.DataFrame(rows); P=pd.DataFrame(paths)
    g=lambda c,col:res[res.config==c][col]
    summ={c:{"cv_med":float(g(c,'cv').median()*100),"qmin_med":float(g(c,'q_min').median()),"mean":float(g(c,'mean_q').mean())} for c in ("B1","B2","T")}
    summ["T"]["calls"]=float(P.calls.mean()); summ["paths"]=P.path.value_counts().to_dict()
    cvB1=g('B1','cv').values; cvT=g('T','cv').values; qB1=g('B1','q_min').values; qT=g('T','q_min').values
    summ["H1_p"]=float(wilcoxon(cvB1,cvT,alternative='greater').pvalue); summ["H2_p"]=float(wilcoxon(qT,qB1,alternative='greater').pvalue)
    return summ,res,P
base,res0,P0=run(0.5,0.5)
print("baseline",json.dumps(base,ensure_ascii=False,indent=0))
results={"(0.5,0.5)":base}
for wq,ws in ((0.3,0.7),(0.7,0.3),(0.0,1.0),(1.0,0.0)):
    s,res,P=run(wq,ws); results[f"({wq},{ws})"]=s
    diff=(P.chosen!=P0.chosen).sum(); dq=(P.q!=P0.q).sum()
    s["changed_choice"]=int(diff); s["changed_q"]=int(dq)
    print(f"w=({wq},{ws}) cvT={s['T']['cv_med']:.2f} qminT={s['T']['qmin_med']:.4f} calls={s['T']['calls']:.2f} paths={s['paths']} changed={diff}/{len(P)}")
# variant: V also on weighted P
for wq,ws in ((0.3,0.7),(0.7,0.3)):
    s,res,P=run(wq,ws,True); print(f"[V도 가중] w=({wq},{ws}) cvT={s['T']['cv_med']:.2f} qminT={s['T']['qmin_med']:.4f} calls={s['T']['calls']:.2f} paths={s['paths']} changed={(P.chosen!=P0.chosen).sum()}")
    results[f"V_on_w({wq},{ws})"]=s
json.dump(results,open('w_sens_results.json','w'),ensure_ascii=False,indent=1)

# 기록용 상세: 조건별 문서 단위 CV·q_min 변화 수, 입력 해시
import hashlib
h={f:hashlib.sha256(open(f,'rb').read()).hexdigest()[:16] for f in ('data/rq2_signals.csv','data/rq2_joined.csv')}
detail={"inputs_sha256_16":h,"tau":{k:float(v) for k,v in tau.items()},"mult":"tau_S x0.8, tau_V x1.2 (논문 τ* 작동점)"}
for wq,ws in ((0.3,0.7),(0.7,0.3),(1.0,0.0),(0.0,1.0)):
    s,res,P=run(wq,ws)
    docs_cv_changed=int((res0[res0.config=='T'].cv.values!=res[res.config=='T'].cv.values).sum())
    docs_qmin_changed=int((res0[res0.config=='T'].q_min.values!=res[res.config=='T'].q_min.values).sum())
    rank=sorted(['B1','B2','T'],key=lambda c:s[c]['cv_med'])
    detail[f"({wq},{ws})"]={"cv_med_T":round(s['T']['cv_med'],3),"qmin_med_T":round(s['T']['qmin_med'],4),"calls":round(s['T']['calls'],3),"paths":s['paths'],"changed_choice":int((P.chosen!=P0.chosen).sum()),"docs_cv_changed":docs_cv_changed,"docs_qmin_changed":docs_qmin_changed,"rank_cv":rank,"H1_p":s['H1_p'],"H2_p":s['H2_p']}
json.dump(detail,open('w_sens_detail.json','w'),ensure_ascii=False,indent=1)
print(json.dumps(detail,ensure_ascii=False,indent=1))
