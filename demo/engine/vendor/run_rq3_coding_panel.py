# -*- coding: utf-8 -*-
"""
run_rq3_coding_panel.py — 4분류 코딩 LLM 패널 1차 코딩과 신뢰도 산출 (6.2.3절)

배경
----
6.2.3절은 4분류 코딩(DM/IM/AO)의 신뢰성을 이질 계열 LLM 패널 3종의 1차 코딩과
인간 표적 검증으로 확보한다고 기술한다. 그러나 RQ3-a 재수행에서 실제로 수행된 것은
단일 LLM 초안(RQ3a_mapping_validated.xlsx 의 'LLM 초안 분류')에 대한 인간 전수 검증이었다.
본 스크립트는 기술된 프로토콜을 실제로 실행하여 6.2.3절의 세 지표를 채운다.

  (a) 패널 내 일치도  inter-LLM Fleiss κ
  (b) 인간–LLM 일치율  human–LLM agreement rate
  (c) 자동 합의 사례의 인간 검증 정확도

인간 라벨은 워크시트의 '최종 분류(검증)' 50건 전수를 사용한다. 프로토콜이 요구하는
표적 검증(불일치 전건 + 합의 층화 표본)보다 넓은 범위이므로, 두 값을 모두 보고한다.

한계 (결과와 함께 반드시 보고할 것)
------------------------------------
인간 라벨은 단일 LLM 초안을 본 상태에서 부여되었으므로 그 초안에 앵커링되었을 수 있다.
본 패널은 프롬프트·모델·실행이 그 초안과 독립이나, 인간 라벨 자체의 독립성은 완전하지 않다.
따라서 (b)(c)는 "패널이 인간 판정을 재현하는 정도"로 읽어야 하며 절대 정확도가 아니다.

범주에 대하여
------------
SO는 ADR 항목이 아니라 이슈 클러스터에 부여되는 범주이므로(부록 2), 항목 수준 코딩의
선택지는 DM·IM·AO 세 가지이다.

실행
----
  python run_rq3_coding_panel.py --mapping RQ3a_mapping_validated.xlsx --out rq3_panel_raw
  python run_rq3_coding_panel.py --analyze-only --out rq3_panel_raw
"""

from __future__ import annotations
import argparse, hashlib, json, re, time, urllib.request
from itertools import combinations
from pathlib import Path

import pandas as pd

OLLAMA = "http://localhost:11434"
REG_DATE = "20260906"
PANEL = {"M1": "gemma4:12b", "M2": "qwen3.5:9b", "M3": "ministral-3:14b"}
CATS = ["DM", "IM", "AO"]

CODEBOOK = """[4분류 코딩 가이드 — 부록 2]

범주 정의
- DM (Direct Match): ADR 주제가 특정 정적 분석 이슈(규칙군)와 동일한 기술 요소·품질 속성을 지시한다.
- IM (Indirect Match): 직접 대응은 없으나 상위 설계 원칙 수준에서 이슈 영역을 포괄한다(1단계 이상 추론).
- AO (ADR-Only): 정적 분석의 탐지 범위 밖에 있는 아키텍처 관심사이다.

결정 규칙
1. 동일 모듈·동일 품질 속성의 직접 대응이 있으면 DM.
2. 직접 대응은 없으나 설계 원칙으로 이슈군을 포괄하면 IM.
3. 코드 수준 신호로 환원할 수 없으면 AO.
4. 경계 사례는 보수적으로 강등한다 (DM→IM, IM→AO).

정렬 대상 정적 분석 범주 (구성 타당성 제한)
- 포함: 결합도 왜곡, 복잡도 폭발, 자원 해제 누수, 구조적 유지보수성 결함.
- 배제: 명명 규약, 서식·공백·들여쓰기, 주석 스타일, 단순 가독성 권고.
  배제 범주에만 대응하는 경우 DM·IM으로 보지 않는다."""

PROMPT = """{codebook}

=== 코딩 대상 ===
프로젝트: {proj}
ADR: {adr} — {title}
결정(요약): {decision}

후보로 검토된 정적 분석 규칙:
{rules}

위 코드북의 결정 규칙에 따라 이 ADR 항목을 DM · IM · AO 중 하나로 분류하십시오.
후보 규칙이 없다면 대응하는 이슈 클러스터가 부재한 것이므로 그 사실을 고려하십시오.

다른 설명 없이 아래 JSON 객체만 출력하십시오.
{{"분류": "DM|IM|AO", "근거": "판정 근거 한두 문장"}}
"""


def seed_for(no: int, judge: str) -> int:
    h = hashlib.sha256(f"coding|{no}|{judge}|{REG_DATE}".encode()).hexdigest()
    return int(h, 16) % (2 ** 31 - 1) + 1


def chat(model: str, prompt: str, seed: int) -> str:
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "stream": False, "think": False,
               "options": {"seed": seed, "num_ctx": 8192, "num_predict": 512, "temperature": 0.0}}
    req = urllib.request.Request(
        f"{OLLAMA}/api/chat", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=600) as r:
        return (json.loads(r.read().decode("utf-8")).get("message") or {}).get("content", "")


def parse(text: str) -> dict | None:
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        v = json.loads(t[i:j + 1])
    except json.JSONDecodeError:
        return None
    c = str(v.get("분류", "")).strip().upper()
    return {"분류": c, "근거": str(v.get("근거", ""))[:300]} if c in CATS else None


def rules_text(r) -> str:
    out = []
    for c, label in (("후보1 규칙", "후보1"), ("후보2 규칙", "후보2"), ("후보3 규칙", "후보3")):
        v = r.get(c)
        if pd.notna(v) and str(v).strip():
            extra = ""
            if label == "후보1" and pd.notna(r.get("후보1 건수/심각도")):
                extra = f" ({str(r['후보1 건수/심각도']).strip()})"
            out.append(f"- {label}: {str(v).strip()}{extra}")
    return "\n".join(out) if out else "- (대응하는 이슈 클러스터가 발견되지 않음)"


def fleiss(table: list[list[int]]) -> float:
    N = len(table)
    if not N:
        return float("nan")
    n, k = sum(table[0]), len(table[0])
    if n < 2:
        return float("nan")
    p = [sum(row[j] for row in table) / (N * n) for j in range(k)]
    Pbar = sum((sum(x * x for x in row) - n) / (n * (n - 1)) for row in table) / N
    Pe = sum(x * x for x in p)
    return float("nan") if abs(1 - Pe) < 1e-12 else (Pbar - Pe) / (1 - Pe)


def cohen(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in CATS)
    return float("nan") if abs(1 - pe) < 1e-12 else (po - pe) / (1 - pe)


def main() -> None:
    ap = argparse.ArgumentParser(description="4분류 코딩 LLM 패널")
    ap.add_argument("--mapping", default="RQ3a_mapping_validated.xlsx")
    ap.add_argument("--out", default="rq3_panel_raw")
    ap.add_argument("--judges", nargs="*", default=list(PANEL))
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--analyze-only", action="store_true")
    args = ap.parse_args()

    df = pd.read_excel(args.mapping, "ADR항목_검증")
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)

    if not args.analyze_only:
        total, done = len(df) * len(args.judges), 0
        print(f"항목 {len(df)}건 × 판정자 {len(args.judges)}명 = {total}회 호출\n")
        for judge in args.judges:
            model = PANEL[judge]
            for _, r in df.iterrows():
                done += 1
                no = int(r["No"])
                fp = out / f"{no:03d}_{judge}.json"
                if fp.exists():
                    print(f"[{done}/{total}] #{no} {judge} — 건너뜀"); continue
                prompt = PROMPT.format(codebook=CODEBOOK, proj=r["프로젝트"], adr=r["ADR"],
                                       title=str(r["제목"])[:120],
                                       decision=re.sub(r"<br\s*/?>", " ", str(r["결정(요약)"]))[:1200],
                                       rules=rules_text(r))
                seed = seed_for(no, judge)
                rec, raw = None, ""
                for att in range(1, args.retries + 1):
                    t0 = time.time(); raw = chat(model, prompt, seed); el = time.time() - t0
                    rec = parse(raw)
                    if rec: break
                    print(f"    시도 {att}: 파싱 실패 — 재시도")
                if rec is None:
                    (out / f"{no:03d}_{judge}.RAW.txt").write_text(raw, encoding="utf-8")
                    print(f"    ⚠ #{no} {judge}: 실패 — 원문 보존")
                else:
                    fp.write_text(json.dumps({"No": no, "judge": judge, "model": model,
                                              "seed": seed, **rec}, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
                    print(f"[{done}/{total}] #{no} {judge} — {rec['분류']} ({el:.0f}s)")

    # ── 분석 ──
    rows = []
    for fp in sorted(out.glob("[0-9]*_M*.json")):
        d = json.loads(fp.read_text(encoding="utf-8"))
        rows.append({"No": d["No"], "judge": d["judge"], "분류": d["분류"], "근거": d.get("근거", "")})
    if not rows:
        raise SystemExit("[중단] 패널 산출물이 없습니다.")
    P = pd.DataFrame(rows)
    wide = P.pivot(index="No", columns="judge", values="분류")
    judges = sorted(wide.columns)
    wide = wide.dropna()
    human = df.set_index("No")["최종 분류(검증)"]
    draft = df.set_index("No")["LLM 초안 분류"]
    wide["인간"] = human.reindex(wide.index)
    wide["단일초안"] = draft.reindex(wide.index)

    def major(row):
        v = [row[j] for j in judges]
        top = max(set(v), key=v.count)
        return top if v.count(top) >= 2 else None
    wide["패널다수"] = wide.apply(major, axis=1)
    wide["만장일치"] = wide.apply(lambda r: len({r[j] for j in judges}) == 1, axis=1)

    tab = [[sum(1 for j in judges if wide.loc[i, j] == c) for c in CATS] for i in wide.index]
    k_f = fleiss(tab)
    pw = {f"{a}–{b}": round(cohen(wide[a].tolist(), wide[b].tolist()), 4)
          for a, b in combinations(judges, 2)}

    auto = wide[wide["패널다수"].notna()]
    dis = wide[wide["패널다수"].isna()]
    acc_all = float((auto["패널다수"] == auto["인간"]).mean())
    unan = auto[auto["만장일치"]]
    acc_unan = float((unan["패널다수"] == unan["인간"]).mean()) if len(unan) else float("nan")
    base = float((wide["단일초안"] == wide["인간"]).mean())

    res = {"registered_at": REG_DATE, "n_items": int(len(wide)), "judges": judges,
           "models": {j: PANEL[j] for j in judges},
           "inter_llm_fleiss_kappa": round(k_f, 4),
           "pairwise_cohen_kappa": pw,
           "n_auto_agreement": int(len(auto)), "n_disagreement": int(len(dis)),
           "unanimous_rate": round(float(wide["만장일치"].mean()), 4),
           "human_llm_agreement_rate": round(acc_all, 4),
           "auto_consensus_accuracy": round(acc_unan, 4),
           "single_draft_baseline": round(base, 4),
           "panel_distribution": {j: wide[j].value_counts().to_dict() for j in judges},
           "human_distribution": wide["인간"].value_counts().to_dict()}
    (out / "rq3_panel_reliability.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    wide.reset_index().to_csv(out / "rq3_panel_wide.csv", index=False, encoding="utf-8-sig")

    print(f"\n항목 {len(wide)}건 · 판정자 {len(judges)}명")
    print(f"(a) 패널 내 일치도  Fleiss κ = {k_f:.4f}   쌍별 Cohen κ {pw}")
    print(f"    만장일치 {wide['만장일치'].mean():.1%} · 자동 합의 {len(auto)}건 · 불일치 {len(dis)}건")
    print(f"(b) 인간–LLM 일치율            = {acc_all:.4f}  (자동 합의 사례 기준)")
    print(f"(c) 자동 합의 검증 정확도(만장일치) = {acc_unan:.4f}")
    print(f"    참고: 단일 LLM 초안 일치율   = {base:.4f}  (RQ4 보고값)")
    print(f"\n저장: {out/'rq3_panel_reliability.json'} , {out/'rq3_panel_wide.csv'}")


if __name__ == "__main__":
    main()
