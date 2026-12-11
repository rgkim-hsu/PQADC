# -*- coding: utf-8 -*-
"""
select_rq5_b1.py — RQ5 대조군 B1 표본 확정 (7.4.2절 사전 등록 규칙)

배경: 왜 q(D) 최소 규칙을 쓸 수 없는가
--------------------------------------
7.4.2절 초안은 최악 사례를 "운영 프록시 q(D)가 최소인 1건"으로 정의하였으나,
실측 확인 결과 4.6절·부록 8이 q(D)로 표기한 값은 expert_sampling_key.csv 기준
rq2_joined.csv 의 레퍼런스 기반 Overall Score 와 완전히 동일하다(최대 오차 0.0).
즉 q(D)는 레퍼런스 없이는 산출되지 않는 양이며, RQ5 대상인 GitHub 프로젝트 ADR에는
정답 레퍼런스가 존재하지 않으므로 이 규칙은 실행 불가능하다.
대체 지표로 운영 프록시(0.5·Q + 0.5·S)를 쓰는 것도 부적절하다. RQ2 풀 975건에서
S는 81.5%, 복합 프록시는 35.4%가 상한 1.0에 포화되어 최소값이 다수 동점이며,
레퍼런스 q 와의 순위 상관도 ρ=+0.037로 사실상 무관하기 때문이다.

대체 규칙 (본 스크립트가 구현)
------------------------------
최악 사례를 "통제가 기각했을 후보"로 재정의한다. PQADC 가 실제로 채택 판정에
사용하는 순서를 그대로 적용한다.
  1순위: hard 규칙 위반 (있으면 즉시 escalate 대상 — 4.3절)
  2순위: 의미 정합 C 최소 (Accept 관문 C ≥ τ_C 를 가장 크게 미달)
  3순위: 품질 대리 Q 최소
  4순위: rep 번호 최소 (완전 동점 시 결정론적 파기)
이 규칙은 H8("통제가 오도 처방을 줄인다")의 대조를 기제적으로 예리하게 만든다.
T는 통제가 채택한 산출물, B1(최악)은 통제가 기각했을 산출물이므로, 오도 처방이
통제가 막았을 지점에 집중되는지를 직접 확인하게 된다.

전형 사례는 최악 사례를 제외한 나머지 반복분 가운데 고정 시드 무작위 1건이다.
초안은 반복분 전체에서 뽑도록 하였으나, 그 경우 전형과 최악이 같은 반복분으로
겹칠 수 있고(실제로 HomeBlaze에서 발생) 그러면 하단 대조의 두 표본이 하나로
합쳐져 설계가 무효가 된다. 최악을 제외한 집합에서 뽑으면 모든 프로젝트에서
표본이 반드시 둘로 분리되고, 추첨 분포도 프로젝트마다 동일하게 유지된다.
이 규칙 개정은 처방 판정 착수 이전에 이루어졌으며 규칙 자체가 결과와 무관하다.

실행
----
  python select_rq5_b1.py -s rq5_b1_signals.csv -o rq5_b1_selection.csv
"""

from __future__ import annotations
import argparse
import hashlib
import json
import random
from pathlib import Path

import pandas as pd

REG_DATE = "20260906"


def typical_rep(project: str, reps: list[int], exclude: int) -> int:
    """최악 사례를 제외한 반복분 가운데 고정 시드 무작위 1건."""
    seed = int(hashlib.sha256(f"typical|{project}|{REG_DATE}".encode()).hexdigest(), 16) % (2 ** 31)
    pool = sorted(set(reps) - {exclude})
    if not pool:
        raise SystemExit(f"[중단] {project}: 최악 사례를 제외하면 후보가 없습니다(반복 1건).")
    return random.Random(seed).choice(pool)


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 대조군 B1 표본 확정")
    ap.add_argument("-s", "--signals", default="rq5_b1_signals.csv",
                    help="measure_signals.py 산출 (doc_id=프로젝트명, rep, Q, S, C, hard_violation)")
    ap.add_argument("-o", "--output", default="rq5_b1_selection.csv")
    args = ap.parse_args()

    df = pd.read_csv(args.signals)
    need = {"doc_id", "rep", "Q", "S", "C", "hard_violation"}
    miss = need - set(df.columns)
    if miss:
        raise SystemExit(f"[중단] 열 누락: {sorted(miss)} — rule_validator 결합 여부를 확인하세요.")
    df["hard_violation"] = df["hard_violation"].fillna(False).astype(bool)
    df["C"] = df["C"].fillna(1.0)
    df["P"] = 0.5 * df["Q"] + 0.5 * df["S"]

    rows, ledger = [], []
    for proj, g in df.groupby("doc_id"):
        g = g.sort_values("rep")
        # 최악: hard 위반 우선 → C 최소 → Q 최소 → rep 최소
        w = g.sort_values(["hard_violation", "C", "Q", "rep"],
                          ascending=[False, True, True, True]).iloc[0]
        t_rep = typical_rep(str(proj), g["rep"].tolist(), int(w.rep))
        t = g[g.rep == t_rep].iloc[0]
        tie = int(((g.hard_violation == w.hard_violation) & (g.C == w.C) & (g.Q == w.Q)).sum())

        for label, r in (("전형", t), ("최악", w)):
            rows.append({
                "프로젝트": proj, "표본": label, "rep": int(r.rep),
                "파일": f"{proj}_r{int(r.rep)}_qwen_ADR.md",
                "Q": round(float(r.Q), 4), "S": round(float(r.S), 4),
                "C": round(float(r.C), 4), "P": round(float(r.P), 4),
                "hard_violation": bool(r.hard_violation),
            })
        ledger.append({
            "project": str(proj),
            "reps_observed": g["rep"].tolist(),
            "typical": {"rep": int(t.rep), "rule": "최악 제외 후 고정 시드 무작위",
                        "pool": sorted(set(g["rep"].tolist()) - {int(w.rep)}),
                        "seed_formula": f"sha256('typical|{proj}|{REG_DATE}')"},
            "worst": {"rep": int(w.rep),
                      "rule": "hard 위반 > C 최소 > Q 최소 > rep 최소",
                      "hard_violation": bool(w.hard_violation),
                      "C": float(w.C), "Q": float(w.Q),
                      "tie_count": tie},
            "signals": g[["rep", "Q", "S", "C", "P", "hard_violation"]]
                        .round(4).to_dict("records"),
        })

    out = pd.DataFrame(rows)
    out.to_csv(args.output, index=False, encoding="utf-8-sig")
    Path(args.output).with_suffix(".json").write_text(
        json.dumps({"registered_at": REG_DATE,
                    "worst_rule": "hard_violation desc, C asc, Q asc, rep asc",
                    "typical_rule": "seeded random choice over reps excluding worst",
                    "note": "q(D) 최소 규칙은 레퍼런스 부재로 실행 불가하여 대체됨 (7.4.2절)",
                    "selection": ledger}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    pd.set_option("display.width", 200)
    print(out.to_string(index=False))
    print()
    for L in ledger:
        note = ""
        if L["worst"]["tie_count"] > 1:
            note = f"  ⚠ 최악 기준 동점 {L['worst']['tie_count']}건 — rep 최소로 결정"
        print(f"{L['project']}: 전형 r{L['typical']['rep']} / 최악 r{L['worst']['rep']}{note}")
    for c in ("Q", "S", "C"):
        if df[c].nunique() == 1:
            print(f"⚠ 신호 {c}가 전 산출물에서 상수({df[c].iloc[0]})입니다 — "
                  f"선택 규칙에 기여하지 못하며 그 사유를 본문에 기재해야 합니다.")
    print(f"\n저장: {args.output} , {Path(args.output).with_suffix('.json').name}")
    print("이 두 파일이 B1 표본의 사전 등록 증빙입니다. 판정 패킷 생성 전에 고정하십시오.")


if __name__ == "__main__":
    main()
