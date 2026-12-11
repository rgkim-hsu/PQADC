# -*- coding: utf-8 -*-
"""규칙 세트 v1.1 사후 재적용 — 판정 단위 보정판(탐색 분석, 2026-11-06)
v1.1a(본문 다목의 개선 방향을 문서 단위로 그대로 적용)는 오탐과 진양성을 비슷한 비율로 함께 없애 오탐률이 바뀌지 않았다.
원인은 확장 어휘가 문서의 다른 곳(트리거와 무관한 단락)에 있어도 요건 충족으로 처리되는 데 있다.
v1.1b는 판정 단위를 트리거 문맥으로 좁힌다.
 - 존재 규칙(E02, E04, E06): v1.0 요건 어휘가 문서 어디에든 있으면 통과(v1.0과 같음). 없으면, 트리거가 나온 모든 단락(### 소제목 단위)에
   v1.0 또는 확장 어휘가 있을 때만 통과. → v1.0보다 표시가 늘지 않는다.
 - 관계 규칙(R01, R03): 주어와 목적어가 같은 문장에 함께 나올 때만 적용(통과 기준은 v1.0과 같음). → 표시가 늘지 않는다.
 - E05: 결정 본문 한정은 진양성 12건 중 12건을 없애 채택하지 않음(v1.0 유지).
 - 확장 어휘의 선택 절차 P: 후보 어휘 가운데 (a) 학습 표본의 다수결 N(요건 충족) 메모에 근거가 있고 (b) 학습 표본의 다수결 Y(실제 위반) 산출물의
   트리거 단락에 나타나지 않는 어휘만 쓴다. 일반화 추정은 표본 하나씩 빼고 P를 다시 적용하는 LOO로 계산한다.
"""
import json, glob, os, re, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rule_validator import load_rules, evaluate_rule, _contains_any
from v11_retro import ADD, nospace

def units(text):
    parts = re.split(r"\n(?=#{2,4}\s)", text)
    return [p for p in parts if p.strip()]
SENT = re.compile(r"(?<=[.!?。])\s+|\n+|<br>|\|")
def sentences(text): return [s for s in SENT.split(text) if s and s.strip()]
def trig_units(rule, text): return [u for u in units(text) if _contains_any(u, rule.get("trigger", []))]

def eval_b(rule, text, terms=None):
    rid = rule["id"]
    if rid in ("R01", "R03"):
        subj, obj = rule["subject"], rule["object"]
        if not any(_contains_any(s, subj) and _contains_any(s, obj) for s in sentences(text)): return False, True
        return True, _contains_any(text, rule["allowed_relations"])
    if rid in ADD:
        trig = rule.get("trigger")
        if trig and not _contains_any(text, trig): return False, True
        if _contains_any(text, rule["require"]): return True, True
        ext = list(rule["require"]) + list(ADD[rid] if terms is None else terms)
        tu = trig_units(rule, text)
        return True, bool(tu) and all(_contains_any(u, ext) for u in tu)
    return evaluate_rule(rule, text)

def select_terms(rid, train, items, texts, byid):
    memoN = {k: " ".join(m for j, m in zip(items[k]["j"], items[k]["memo"]) if j == "N") for k in train if items[k]["maj"] == "N" and items[k]["rule"] == rid}
    tpu = [" ".join(trig_units(byid[rid], texts[items[k]["file"]])) for k in train if items[k]["maj"] == "Y" and items[k]["rule"] == rid and items[k].get("file") in texts]
    out = []
    for t in ADD[rid]:
        if not any(nospace(t) in nospace(m) for m in memoN.values()): continue
        if any(t.lower() in u.lower() for u in tpu): continue
        out.append(t)
    return out

def main(pool_dir, rules_path, items_path, out_dir):
    rules = load_rules(rules_path); byid = {r["id"]: r for r in rules}
    texts = {os.path.basename(f): open(f, encoding="utf-8", errors="replace").read() for f in glob.glob(os.path.join(pool_dir, "*_ADR.md"))}
    items = json.load(open(items_path, encoding="utf-8"))
    keys = [k for k in items if items[k].get("file") in texts]
    full_terms = {rid: select_terms(rid, keys, items, texts, byid) for rid in ADD}
    res = []
    for k in sorted(items, key=int):
        v = items[k]; rid = v["rule"]
        if v.get("file") not in texts: res.append({"no": int(k), "rule": rid, "maj": v["maj"], "status": "파일 미확인"}); continue
        t = texts[v["file"]]
        a0, p0 = evaluate_rule(byid[rid], t)
        a1, p1 = eval_b(byid[rid], t, full_terms.get(rid))
        if rid in ADD:
            loo = select_terms(rid, [x for x in keys if x != k], items, texts, byid)
            a2, p2 = eval_b(byid[rid], t, loo)
        else: a2, p2 = a1, p1
        res.append({"no": int(k), "rule": rid, "maj": v["maj"], "v10": a0 and not p0, "v11b": a1 and not p1, "v11b_loo": a2 and not p2})
    out = {"terms_selected_full": full_terms}
    for key in ("v11b", "v11b_loo"):
        c = collections.Counter((e["maj"], e[key]) for e in res if e.get("v10"))
        fp0 = c[("N", True)] + c[("N", False)]; tp0 = c[("Y", True)] + c[("Y", False)]; u0 = c[("U", True)] + c[("U", False)]
        fp1, tp1, u1 = c[("N", True)], c[("Y", True)], c[("U", True)]
        out[key] = {"FP": [fp0, fp1], "TP": [tp0, tp1], "U": [u0, u1], "flags": [fp0 + tp0 + u0, fp1 + tp1 + u1],
                    "FP_rate": [round(fp0 / (fp0 + tp0 + u0), 3), round(fp1 / max(1, fp1 + tp1 + u1), 3)],
                    "by_rule_removed": [[r, m, n] for (r, m), n in collections.Counter((e["rule"], e["maj"]) for e in res if e.get("v10") and not e[key]).items()]}
    out["unmatched"] = [e["no"] for e in res if e.get("status")]
    tot0 = tot1 = 0; h0 = h1 = 0; pr0 = collections.Counter(); pr1 = collections.Counter()
    for fn, t in texts.items():
        hh0 = hh1 = False
        for r in rules:
            a, p = evaluate_rule(r, t)
            if a and not p: tot0 += 1; pr0[r["id"]] += 1; hh0 |= r["severity"] == "hard"
            a, p = eval_b(r, t, full_terms.get(r["id"]))
            if a and not p: tot1 += 1; pr1[r["id"]] += 1; hh1 |= r["severity"] == "hard"
        h0 += hh0; h1 += hh1
    n = len(texts)
    out["pool"] = {"outputs": n, "flags_per_output": [round(tot0 / n, 3), round(tot1 / n, 3)], "hard_outputs": [h0, h1],
                   "per_rule": {r: [pr0[r], pr1[r]] for r in sorted(set(pr0) | set(pr1))}}
    # 실제 위반 표시(표본 오탐률 적용) 추정
    f0 = out["v11b"]["FP_rate"][0]; f1 = out["v11b"]["FP_rate"][1]; fl = out["v11b_loo"]["FP_rate"][1]
    out["true_flags_per_output"] = {"v10": round(tot0 / n * (1 - f0), 3), "v11b_insample": round(tot1 / n * (1 - f1), 3), "v11b_loo": round(tot1 / n * (1 - fl), 3), "seed_V1": 0.11}
    json.dump({"summary": out, "items": res}, open(os.path.join(out_dir, "v11b_retro_20261106.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main(*sys.argv[1:5])
