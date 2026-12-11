# -*- coding: utf-8 -*-
"""
run_sec84_analysis.py — §8.4 의미 검증 효과 분석 (V0/V1/V2)

로컬 실행: RQ2 생성 풀(975 산출물)을 세 규칙 구성으로 재평가하여
  H4(hard 잔존율=0), H5(C(V2)≥C(V1)≥C(V0)), H6용 오탐 검토 표본을 산출한다.

구성:
  V0 = 의미 검증 미적용 (규칙 게이트 없이 원본 산출물의 위반을 계측만; C 기준선)
  V1 = seed 규칙만 (source=thesis: E01·E02·C01·C02)
  V2 = 하이브리드 전체 (13개: seed + draft)

입력:
  --pool-dir : 975 산출물 폴더(하위 재귀). 파일명에 doc_id·model·rep 포함 가정.
  --rules    : rules_draft.yaml (또는 v1.0 동결본)
  --joined   : rq2_joined.csv (채택 경로·게이트 정보 결합용, 선택)

출력:
  sec84_per_output.csv   : 출력별 (V0/V1/V2) 위반수·C·hard
  sec84_summary.csv      : 표 8-4 값 (구성별 평균 위반·hard 잔존·C·오탐란)
  sec84_h5_test.json     : H5 Wilcoxon 검정 결과
  sec84_fp_sample.csv    : H6용 오탐 검토 표본 100건 (전문가 판정란 공란)

주의: rule_validator.py 와 같은 폴더에서 실행하거나 PYTHONPATH 에 두어야 한다.
"""
from __future__ import annotations
import argparse, csv, json, random, re
from pathlib import Path

import rule_validator as rv  # evaluate_document(text, rules) -> dict


def find_output(pool: Path, doc_id: str, model: str, rep):
    rep = str(rep)
    for p in pool.rglob("*.md"):
        s = str(p).lower()
        if doc_id.lower() in s and model.lower() in s and any(
                r in s for r in (f"_{rep}", f"rep{rep}", f"r{rep}", f"-{rep}")):
            return p
    for p in pool.rglob("*.md"):
        s = str(p).lower()
        if doc_id.lower() in s and model.lower() in s:
            return p
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool-dir", required=True)
    ap.add_argument("--rules", default="rules_draft.yaml")
    ap.add_argument("--joined", default="rq2_joined.csv")
    ap.add_argument("--out-prefix", default="sec84")
    ap.add_argument("--fp-n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20260710)
    args = ap.parse_args()

    rules = rv.load_rules(args.rules)
    V1 = [r for r in rules if r.get("source") == "thesis"]
    V2 = rules  # 전체
    pool = Path(args.pool_dir)

    # 평가 대상 목록: joined 있으면 그 (doc,model,rep), 없으면 풀 전체
    targets = []
    try:
        import pandas as pd
        j = pd.read_csv(args.joined)
        targets = j[["doc_id", "model", "rep"]].to_dict("records")
    except Exception:
        for p in pool.rglob("*.md"):
            targets.append({"doc_id": p.stem, "model": "", "rep": ""})

    rows, fp_pool = [], []
    miss = 0
    for t in targets:
        p = find_output(pool, t["doc_id"], t.get("model", ""), t.get("rep", ""))
        if p is None:
            miss += 1
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        r1 = rv.evaluate_document(text, V1)
        r2 = rv.evaluate_document(text, V2)
        # V0: 규칙 미적용 — 위반은 V2 규칙으로 '탐지만'하고 게이트/보정 없음(기준선)
        v0_viol = len(r2["violations"])
        rows.append({
            "doc_id": t["doc_id"], "model": t.get("model", ""), "rep": t.get("rep", ""),
            "V0_violations": v0_viol,
            "V1_violations": len(r1["violations"]), "V1_C": r1["C"], "V1_hard": int(r1["hard_violation"]),
            "V2_violations": len(r2["violations"]), "V2_C": r2["C"], "V2_hard": int(r2["hard_violation"]),
        })
        for v in r2["violations"]:
            fp_pool.append({"doc_id": t["doc_id"], "model": t.get("model", ""), "rep": t.get("rep", ""),
                            "rule_id": v["id"], "severity": v["severity"], "type": v["type"],
                            "description": v["description"]})

    # 저장: per-output
    with open(f"{args.out_prefix}_per_output.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    # 요약 (표 8-4)
    import statistics as st
    def col(k): return [r[k] for r in rows]
    summary = {
        "지표": ["출력당 평균 위반 수", "hard 위반 잔존율(%)", "평균 C", "오탐률(%)"],
        "V0": [round(st.mean(col("V0_violations")), 2), "—(게이트 없음)", "—", "—"],
        "V1": [round(st.mean(col("V1_violations")), 2),
               round(100*sum(col("V1_hard"))/len(rows), 2), round(st.mean(col("V1_C")), 3), "[H6: 표본검토]"],
        "V2": [round(st.mean(col("V2_violations")), 2),
               round(100*sum(col("V2_hard"))/len(rows), 2), round(st.mean(col("V2_C")), 3), "[H6: 표본검토]"],
    }
    with open(f"{args.out_prefix}_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["지표", "V0", "V1", "V2"])
        for i in range(4):
            w.writerow([summary["지표"][i], summary["V0"][i], summary["V1"][i], summary["V2"][i]])

    # H5: C(V2) >= C(V1) Wilcoxon (V0 는 C 미정의)
    try:
        from scipy.stats import wilcoxon
        c1 = col("V1_C"); c2 = col("V2_C")
        diff = [b - a for a, b in zip(c1, c2)]
        nz = [d for d in diff if d != 0]
        stat, p = wilcoxon(c2, c1, alternative="greater") if nz else (None, 1.0)
        h5 = {"mean_C_V1": round(st.mean(c1), 4), "mean_C_V2": round(st.mean(c2), 4),
              "wilcoxon_p_C2>C1": round(float(p), 5),
              "verdict": "H5 부분(C(V2)≥C(V1)) " + ("충족" if p < 0.05 else "미충족")}
    except Exception as e:
        h5 = {"error": str(e)}
    json.dump(h5, open(f"{args.out_prefix}_h5_test.json", "w"), ensure_ascii=False, indent=1)

    # H6: 오탐 검토 표본
    rng = random.Random(args.seed)
    rng.shuffle(fp_pool)
    sample = fp_pool[:args.fp_n]
    with open(f"{args.out_prefix}_fp_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(sample[0].keys()) + ["실제_위반여부(Y/N)", "검토자", "메모"])
        w.writeheader()
        for s in sample:
            w.writerow({**s, "실제_위반여부(Y/N)": "", "검토자": "", "메모": ""})

    print(f"완료 (평가 {len(rows)}건, 미발견 {miss}건)")
    print(f"  표 8-4 값 → {args.out_prefix}_summary.csv")
    print(f"  H5 검정 → {args.out_prefix}_h5_test.json ({h5.get('verdict','')})")
    print(f"  H6 오탐 표본 {len(sample)}건 → {args.out_prefix}_fp_sample.csv (전문가 Y/N 기입 필요)")
    print(f"  H4 잔존율은 V1/V2 hard 열로 확인(설계상 0 기대)")


if __name__ == "__main__":
    main()
