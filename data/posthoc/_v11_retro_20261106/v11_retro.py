# -*- coding: utf-8 -*-
"""규칙 세트 v1.1 사후 재적용(탐색 분석, 2026-11-06)
- 대상: H6 2차 재판정 표본 100건(V2 위반 표시의 무작위 표본, seed 20260710)과 RQ2 생성 풀 975건
- v1.1 변경은 본문 제5장 제3절 3항 다목이 미리 적어 둔 개선 방향만 적용한다.
  (1) 트리거 정련: R01, R03은 주어와 목적어가 같은 문장에 함께 나올 때만 적용(문서 단위 공존 → 문장 단위 공존)
      E05는 무선 통신 어휘가 결정(Decision) 본문에 나올 때만 적용
  (2) 어휘 확장: E02, E04, E06의 require에 판정자 다수가 '요건 충족'으로 본(다수결 N) 표본의 메모에 나온 표현을 추가.
      판정이 갈린 표현(같은 표현이 다수결 Y 표본에도 근거로 쓰인 것)은 제외
- hard 규칙(C01, C02)과 나머지 규칙은 바꾸지 않는다.
- 일반화 추정: 어휘 확장분은 '한 표본 제외(LOO)' 방식으로도 계산한다. 표본 i를 평가할 때는 표본 i를 뺀 나머지 다수결 N 표본의
  메모에서 근거가 확인되는 어휘만 쓴다.
"""
import json, glob, os, re, copy, sys, collections
sys.path.insert(0, os.path.dirname(__file__))
from rule_validator import load_rules, evaluate_document, _contains_any

ADD = {
 "E02": ["TPM", "하드웨어 보안 모듈", "RBAC", "역할 기반 접근 제어"],
 "E04": ["캐시", "cache", "데이터 레이크", "data lake", "블록체인", "IPFS", "분산원장", "DLT", "Ledger"],
 "E06": ["fallback", "폴백", "보조 프로토콜", "다중 클라우드", "멀티 클라우드", "멀티클라우드", "캐싱", "복제본",
         "degraded", "다중 네트워크", "오프라인 모드", "안전 모드", "safe mode", "fail-safe", "페일세이프", "mttr",
         "고가용성", "샤딩", "sharding"],
}
# 메모에서 어휘 근거를 찾을 때 쓰는 표기(대소문자 무시, 공백 무시)
def nospace(s): return re.sub(r"\s+", "", s.lower())

SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+|\n+|<br>|\|")
def sentences(text): return [s for s in SENT_SPLIT.split(text) if s and s.strip()]
def decision_text(text):
    rows = [l for l in text.split("\n") if re.search(r"결정\s*\(?\s*Decision|\*\*결정\*\*|\|\s*\*?\*?결정\*?\*?\s*\|", l)]
    return "\n".join(rows)

def eval_v11(rule, text, add_terms=None):
    rid = rule["id"]
    if rid in ("R01", "R03"):
        subj, obj, rels = rule["subject"], rule["object"], rule["allowed_relations"]
        sents = [s for s in sentences(text) if _contains_any(s, subj) and _contains_any(s, obj)]
        if not sents: return False, True
        return True, any(_contains_any(s, rels) for s in sents)
    if rid == "E05":
        dt = decision_text(text)
        if not _contains_any(dt, rule["trigger"]): return False, True
        return True, _contains_any(text, rule["require"])
    if rid in ADD:
        r2 = dict(rule); r2["require"] = list(rule["require"]) + list(add_terms if add_terms is not None else ADD[rid])
        trig = r2.get("trigger")
        if trig and not _contains_any(text, trig): return False, True
        return True, _contains_any(text, r2["require"])
    # 그 외는 v1.0 그대로
    from rule_validator import evaluate_rule
    return evaluate_rule(rule, text)

def main(pool_dir, rules_path, items_path, out_dir):
    rules = load_rules(rules_path); byid = {r["id"]: r for r in rules}
    texts = {os.path.basename(f): open(f, encoding="utf-8", errors="replace").read() for f in glob.glob(os.path.join(pool_dir, "*_ADR.md"))}
    items = json.load(open(items_path, encoding="utf-8"))
    # 다수결 N 표본 메모(N으로 판정한 판정자 메모만)
    memoN = {k: " ".join(m for j, m in zip(v["j"], v["memo"]) if j == "N") for k, v in items.items() if v["maj"] == "N"}
    memoY = {k: " ".join(m for j, m in zip(v["j"], v["memo"]) if j == "Y") for k, v in items.items() if v["maj"] == "Y"}
    support = {rid: {t: [k for k, m in memoN.items() if items[k]["rule"] == rid and nospace(t) in nospace(m)] for t in ts} for rid, ts in ADD.items()}
    res = []
    for k, v in sorted(items.items(), key=lambda x: int(x[0])):
        fn = v.get("file"); rid = v["rule"]
        if not fn or fn not in texts: res.append({"no": int(k), "rule": rid, "maj": v["maj"], "status": "파일 미확인"}); continue
        t = texts[fn]
        a10, p10 = __import__("rule_validator").evaluate_rule(byid[rid], t)
        a11, p11 = eval_v11(byid[rid], t)
        e = {"no": int(k), "rule": rid, "maj": v["maj"], "file": fn, "v10_flag": a10 and not p10, "v11_flag": a11 and not p11}
        if rid in ADD:
            loo = [tt for tt in ADD[rid] if [x for x in support[rid][tt] if x != k]]
            a, p = eval_v11(byid[rid], t, add_terms=loo); e["v11_loo_flag"] = a and not p
        else:
            e["v11_loo_flag"] = e["v11_flag"]
        # 어느 변경이 표시를 없앴는지
        if e["v10_flag"] and not e["v11_flag"]:
            e["removed_by"] = "트리거" if rid in ("R01", "R03", "E05") else "어휘"
        res.append(e)
    # 집계
    def agg(key):
        c = collections.Counter()
        for e in res:
            if "v10_flag" not in e or not e["v10_flag"]: continue
            c[(e["maj"], e[key])] += 1
        return c
    out = {}
    for key in ("v11_flag", "v11_loo_flag"):
        c = agg(key)
        fp0 = c[("N", True)] + c[("N", False)]; tp0 = c[("Y", True)] + c[("Y", False)]; u0 = c[("U", True)] + c[("U", False)]
        fp1, tp1, u1 = c[("N", True)], c[("Y", True)], c[("U", True)]
        out[key] = {"FP_before": fp0, "FP_after": fp1, "FP_removed": fp0 - fp1, "TP_before": tp0, "TP_after": tp1, "TP_lost": tp0 - tp1,
                    "undecided_before": u0, "undecided_after": u1, "flags_before": fp0 + tp0 + u0, "flags_after": fp1 + tp1 + u1,
                    "FP_rate_before": round(fp0 / (fp0 + tp0 + u0), 3), "FP_rate_after": round(fp1 / max(1, fp1 + tp1 + u1), 3),
                    "FP_rate_after_excl_U": round(fp1 / max(1, fp1 + tp1), 3)}
    out["removed_by"] = dict(collections.Counter((e["rule"], e["maj"], e.get("removed_by")) for e in res if e.get("removed_by")).items()) if False else \
        [[r, m, b, n] for (r, m, b), n in collections.Counter((e["rule"], e["maj"], e.get("removed_by")) for e in res if e.get("removed_by")).items()]
    out["unmatched"] = [e["no"] for e in res if e.get("status")]
    # 풀 전체: 출력당 위반 표시 수
    tot10 = tot11 = 0; hard10 = hard11 = 0; per_rule10 = collections.Counter(); per_rule11 = collections.Counter()
    for fn, t in texts.items():
        h10 = h11 = False
        for r in rules:
            a, p = __import__("rule_validator").evaluate_rule(r, t)
            if a and not p: tot10 += 1; per_rule10[r["id"]] += 1; h10 = h10 or r["severity"] == "hard"
            a, p = eval_v11(r, t)
            if a and not p: tot11 += 1; per_rule11[r["id"]] += 1; h11 = h11 or r["severity"] == "hard"
        hard10 += h10; hard11 += h11
    n = len(texts)
    out["pool"] = {"outputs": n, "flags_per_output_v10": round(tot10 / n, 3), "flags_per_output_v11": round(tot11 / n, 3),
                   "hard_outputs_v10": hard10, "hard_outputs_v11": hard11,
                   "per_rule_v10": dict(per_rule10), "per_rule_v11": dict(per_rule11)}
    # 실제 위반 표시 추정(표본 비율 적용)
    fr10 = out["v11_flag"]["FP_rate_before"]; fr11 = out["v11_flag"]["FP_rate_after"]; fr11l = out["v11_loo_flag"]["FP_rate_after"]
    out["true_flags_per_output"] = {"v10": round(tot10 / n * (1 - fr10), 3), "v11_insample": round(tot11 / n * (1 - fr11), 3),
                                    "v11_loo": round(tot11 / n * (1 - fr11l), 3), "seed_V1": 0.11}
    out["support"] = {rid: {t: len(v) for t, v in d.items()} for rid, d in support.items()}
    json.dump({"summary": out, "items": res}, open(os.path.join(out_dir, "v11_retro_20261106.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main(*sys.argv[1:5])
