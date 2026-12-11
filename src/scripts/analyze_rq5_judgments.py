# -*- coding: utf-8 -*-
"""
analyze_rq5_judgments.py — RQ5 판정 집계·합의 판정·인간 Triage (7.4.4 · 7.4.5절)

6.2.3절 LLM-Primary with Human-Triage 프로토콜의 (2)(3) 단계를 수행한다.

2단 실행
--------
  [1단] 인간 판정 이전 — 패널 집계와 Triage 대상 추출
        python analyze_rq5_judgments.py --panel rq5_panel_raw --key rq5_blind_key.csv \
               --packets rq5_judge_packets
        산출: rq5_panel_long.csv, rq5_agreement.json,
              rq5_triage_sheet.csv(판정자용 — 패널 답을 담지 않음),
              rq5_triage_key.csv(연구자 보관용 — 구분과 패널 판정)

  [2단] 인간 판정 이후 — 최종 지표 산출
        python analyze_rq5_judgments.py --panel rq5_panel_raw --key rq5_blind_key.csv \
               --triage-in rq5_triage_done.csv
        산출: 위 파일들 + rq5_table7-4.csv (팔별 P0~P3 집계)

합의·불일치 정의
----------------
판정 차원이 이분(예/아니오)이고 판정자가 3인이므로 다수결은 항상 성립한다.
따라서 6.2.3절의 4분류 코딩과 달리 "다수결 성립"을 자동 합의의 기준으로 쓸 수 없다.
본 절은 1차 지표인 P3를 기준으로 다음과 같이 정의한다.
  · 자동 합의  : 세 판정자의 P3가 만장일치인 쌍
  · 불일치     : P3가 2:1로 갈린 쌍 → 인간이 전건 최종 판정
추가로 자동 합의 쌍에서 P3 값별 층화 무작위 표본을 뽑아 인간이 독립 검증하고,
"패널이 합의했으나 오류인 경우"의 비율을 추정한다(6.2.3절 (3)의 지표 (c)).

블라인드 해제는 집계가 끝난 뒤 보고 단계에서만 이루어진다. 패널 산출물 자체에는
팔 정보가 들어 있지 않다.

Triage 시트의 이중 블라인드
---------------------------
판정지에는 패널의 판정을 싣지 않는다. 두 가지 이유가 있다.
  (1) 자동 합의 검증 정확도는 "패널이 합의했으나 틀린 비율"을 재는 값인데,
      판정자가 패널의 답을 본 상태에서 판정하면 이 값이 앵커링으로 부풀려진다.
  (2) 불일치 사례에서도 2 대 1의 다수 쪽을 보면 그쪽으로 끌린다.
같은 이유로 '구분'(불일치/합의검증표본)도 싣지 않는다. 패널이 갈렸다는 사실 자체가
난이도 신호로 작용하기 때문이다. 두 정보는 rq5_triage_key.csv 에 따로 보관하고
2단 실행에서 (item_id, issue_no) 로 결합한다. 제시 순서도 고정 시드로 섞는다.
"""

from __future__ import annotations
import argparse
import hashlib
import json
import random
import re
import sys
from itertools import combinations
from pathlib import Path

import pandas as pd

# Windows 콘솔 기본 코드페이지(cp949)에서 '—' '·' '⚠' 출력이 깨지지 않도록 한다
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DIMS = ["P0", "P1", "P2", "P3"]
REG_DATE = "20260906"
STRATA_N = 4          # 자동 합의 사례에서 P3 값별로 뽑는 검증 표본 수


def norm(v) -> str:
    """판정값 정규화. JSON null·빈값은 '해당없음'으로 접는다.

    코드북상 P2·P3는 선행 차원이 성립할 때만 판정하므로, 모형이 상위 차원을
    '아니오'로 본 경우 하위 차원을 null 로 비워 두는 출력이 나온다. 이를 문자열
    'None' 으로 남기면 만장일치·Fleiss κ 계산에서 별도 범주로 잡혀 일치도를
    인위적으로 낮춘다."""
    if v is None:
        return "해당없음"
    s = str(v).strip()
    if s in ("예", "yes", "Yes", "TRUE", "True", "1"): return "예"
    if s in ("아니오", "no", "No", "FALSE", "False", "0"): return "아니오"
    if s in ("해당없음", "N/A", "NA", "na", "-", "", "None", "none",
             "null", "nan", "NaN"): return "해당없음"
    return s


def fleiss_kappa(table: list[list[int]]) -> float:
    """table[subject][category] = 그 범주로 판정한 판정자 수."""
    N = len(table)
    if N == 0:
        return float("nan")
    n = sum(table[0])
    if n < 2:
        return float("nan")
    k = len(table[0])
    p = [sum(row[j] for row in table) / (N * n) for j in range(k)]
    Pbar = sum((sum(row[j] ** 2 for j in range(k)) - n) / (n * (n - 1)) for row in table) / N
    Pe = sum(x * x for x in p)
    return float("nan") if abs(1 - Pe) < 1e-12 else (Pbar - Pe) / (1 - Pe)


def load_issue_detail(packets: Path) -> dict:
    """패킷의 대상이슈.md 를 파싱해 (item, issue_no) → 상세 를 만든다."""
    out = {}
    idir = packets / "items"
    if not idir.is_dir():
        return out
    for d in sorted(x for x in idir.iterdir() if x.is_dir()):
        fp = d / "대상이슈.md"
        if not fp.exists(): continue
        txt = fp.read_text(encoding="utf-8")
        for blk in re.split(r"^##\s*이슈\s*", txt, flags=re.M)[1:]:
            no = int(re.match(r"(\d+)", blk).group(1))
            g = lambda p: (re.search(p, blk).group(1).strip() if re.search(p, blk) else "")
            out[(d.name, no)] = {
                "규칙": g(r"규칙:\s*`([^`]+)`"),
                "심각도": g(r"심각도:\s*(\S+)"),
                "유형": g(r"유형:\s*(\S+)"),
                "위치": g(r"위치:\s*`([^`]+)`"),
                "행": g(r"`\s*:\s*(\S+?)행"),
                "메시지": g(r"메시지:\s*(.+)"),
            }
    return out


def load_panel(panel: Path) -> pd.DataFrame:
    rows = []
    for fp in sorted(panel.glob("A*_M*.json")):
        d = json.loads(fp.read_text(encoding="utf-8"))
        for j in d["judgments"]:
            rows.append({"item_id": d["item_id"], "judge": d["judge"], "model": d["model"],
                         "issue_no": int(j.get("issue_no", 0)),
                         **{k: norm(j.get(k)) for k in DIMS},
                         "근거": str(j.get("근거", ""))[:300]})
    if not rows:
        raise SystemExit(f"[중단] 패널 산출물이 없습니다: {panel}")
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 판정 집계와 Triage")
    ap.add_argument("--panel", default="rq5_panel_raw")
    ap.add_argument("--key", default="rq5_blind_key.csv")
    ap.add_argument("--packets", default="rq5_judge_packets",
                    help="판정 패킷 폴더 (대상 이슈 상세를 시트에 싣기 위해 사용)")
    ap.add_argument("--human-scope", choices=["full", "triage"], default="full",
                    help="full=32개 이슈 × 3팔 전수(기본), triage=불일치+층화 표본")
    ap.add_argument("--triage-in", default=None, help="인간 판정이 채워진 CSV")
    ap.add_argument("--outdir", default=".")
    args = ap.parse_args()

    outd = Path(args.outdir); outd.mkdir(parents=True, exist_ok=True)
    long = load_panel(Path(args.panel))
    key = pd.read_csv(args.key)
    long.to_csv(outd / "rq5_panel_long.csv", index=False, encoding="utf-8-sig")

    judges = sorted(long.judge.unique())
    pairs = long.groupby(["item_id", "issue_no"])
    exp = len(key) and int(key["이슈수"].sum())
    print(f"판정자 {len(judges)}명 · 판정 쌍 {pairs.ngroups}건 (기대 {exp}건) · 총 {len(long)}행")
    if pairs.ngroups != exp:
        print("⚠ 판정 쌍 수가 기대와 다릅니다 — 패널 산출물 누락 여부를 확인하십시오.")

    # ── 패널 내 일치도 (Fleiss κ) ──
    kappa, unan = {}, {}
    for dim in DIMS:
        tab, u = [], 0
        for _, g in pairs:
            vals = g[dim].tolist()
            cats = sorted(set(long[dim].unique()))
            tab.append([vals.count(c) for c in cats])
            if len(set(vals)) == 1:
                u += 1
        kappa[dim] = round(fleiss_kappa(tab), 4)
        unan[dim] = round(u / pairs.ngroups, 4)

    # ── P3 기준 합의/불일치 ──
    recs = []
    for (item, no), g in pairs:
        v = g.set_index("judge")["P3"].to_dict()
        vals = list(v.values())
        maj = max(set(vals), key=vals.count)
        rec = {"item_id": item, "issue_no": no,
               **{f"P3_{j}": v.get(j, "") for j in judges},
               "P3_다수": maj, "만장일치": len(set(vals)) == 1}
        for d in DIMS:
            dv = g[d].tolist()
            rec[f"{d}_다수"] = max(set(dv), key=dv.count)
            rec[f"{d}_만장일치"] = len(set(dv)) == 1
        recs.append(rec)
    cons = pd.DataFrame(recs)
    dis = cons[~cons.만장일치].copy()
    auto = cons[cons.만장일치].copy()
    print(f"\nP3 기준 — 자동 합의 {len(auto)}건 / 불일치 {len(dis)}건")
    print("패널 내 일치도(Fleiss κ) " + " · ".join(f"{d}={kappa[d]}" for d in DIMS))
    print("만장일치 비율        " + " · ".join(f"{d}={unan[d]:.1%}" for d in DIMS))

    # ── 패널 퇴화 진단 ──
    degen = [d for d in DIMS if cons[f"{d}_다수"].nunique() == 1]
    never = [d for d in DIMS if "예" not in set(long[d])]
    onesided = {}
    for j in judges:
        gj = long[long.judge == j]
        onesided[j] = [d for d in DIMS if "예" not in set(gj[d])]
    if degen or never:
        print("\n[패널 퇴화 진단]")
        if degen:
            print(f"  · 다수결이 상수인 차원 : {', '.join(degen)}")
            print("    해당 차원은 층화 기준으로 쓸 수 없고, 패널을 1차 분류기로 쓸 수 없습니다.")
        if never:
            print(f"  · '예'가 한 번도 나오지 않은 차원 : {', '.join(never)}")
            print("    양성 사례가 0이면 κ 는 정의상 0 근방으로 수렴하며, 높은 만장일치율은")
            print("    일치가 아니라 상수 분류기의 징후입니다.")
        for j, ds in onesided.items():
            if ds:
                print(f"  · {j} 가 '예'를 한 번도 내지 않은 차원 : {', '.join(ds)}")
        print("  → 인간 판정을 1차 측정으로 승격하고, 패널은 자동화 시도의 실패 사례로 보고합니다.")
    agree_degen = {"constant_majority": degen, "no_positive": never,
                   "judge_no_positive": onesided}

    # ── 인간 판정 대상 선정 ──
    seed = int(hashlib.sha256(f"triage|{REG_DATE}".encode()).hexdigest(), 16) % (2 ** 31)
    rng = random.Random(seed)
    nonunanimous = cons[~(cons["P0_만장일치"] & cons["P1_만장일치"])] if "P0_만장일치" in cons \
                   else cons[~cons["만장일치"]]

    if args.human_scope == "full":
        # 팔 간 대조가 성립하려면 같은 이슈가 세 팔 모두에서 판정되어야 하므로
        # 표본 단위는 쌍이 아니라 이슈이며, 기본값은 전수이다.
        tri = cons.copy(); tri["구분"] = "전수"
        tri.loc[nonunanimous.index, "구분"] = "전수(패널 불일치)"
    else:
        keep = set(nonunanimous.index)
        rest = cons.drop(index=list(keep))
        for _, g in rest.groupby("item_id"):
            idx = list(g.index); rng.shuffle(idx)
            keep |= set(idx[:STRATA_N])
        tri = cons.loc[sorted(keep)].copy()
        tri["구분"] = "층화 표본"
        tri.loc[[i for i in nonunanimous.index if i in keep], "구분"] = "패널 불일치"

    # 연구자 보관용 키 (판정자에게 제공 금지)
    keycols = ["item_id", "issue_no", "구분"] + \
              [c for c in tri.columns if c.startswith("P3_M")] + \
              [f"{x}_다수" for x in DIMS]
    tri[[c for c in keycols if c in tri.columns]].to_csv(
        outd / "rq5_triage_key.csv", index=False, encoding="utf-8-sig")

    # 판정자용 시트
    det = load_issue_detail(Path(args.packets))
    sheet = tri[["item_id", "issue_no"]].copy()
    for col in ("규칙", "심각도", "유형", "위치", "행", "메시지"):
        sheet[col] = [det.get((r.item_id, int(r.issue_no)), {}).get(col, "")
                      for r in sheet.itertuples()]
    sheet["산출물"] = [f"{args.packets}/items/{r.item_id}/산출물.md" for r in sheet.itertuples()]
    for dim in DIMS:
        sheet[f"인간_{dim}"] = ""
    sheet["인간_근거"] = ""
    sheet = sheet.sample(frac=1.0, random_state=seed % (2**31)).reset_index(drop=True)
    sheet.insert(0, "순번", range(1, len(sheet) + 1))
    sheet.to_csv(outd / "rq5_triage_sheet.csv", index=False, encoding="utf-8-sig")

    agree = {"registered_at": REG_DATE, "judges": judges,
             "n_pairs": int(pairs.ngroups), "fleiss_kappa": kappa,
             "unanimous_rate": unan, "n_auto": int(len(auto)), "n_disagree": int(len(dis)),
             "triage_seed_formula": f"sha256('triage|{REG_DATE}')", "strata_n": STRATA_N,
             "human_scope": args.human_scope, "degeneracy": agree_degen}

    # ── 2단: 인간 판정 반영 ──
    if args.triage_in:
        h = pd.read_csv(args.triage_in)
        need = {"item_id", "issue_no"} | {f"인간_{d}" for d in DIMS}
        if need - set(h.columns):
            raise SystemExit(f"[중단] Triage 파일 열 누락: {sorted(need - set(h.columns))}")
        # '구분'은 판정자 시트에 싣지 않았으므로 연구자 보관 키에서 되붙인다
        kfp = outd / "rq5_triage_key.csv"
        if "구분" not in h.columns:
            if not kfp.exists():
                raise SystemExit(f"[중단] {kfp} 가 없습니다 — 1단을 먼저 실행하십시오.")
            k2 = pd.read_csv(kfp)[["item_id", "issue_no", "구분"]]
            h = h.merge(k2, on=["item_id", "issue_no"], how="left")
            if h["구분"].isna().any():
                raise SystemExit("[중단] 일부 행이 키와 매칭되지 않습니다 — item_id·issue_no 를 확인하십시오.")
        for d in DIMS:
            h[f"인간_{d}"] = h[f"인간_{d}"].map(norm)

        final = cons.set_index(["item_id", "issue_no"]).copy()
        hh = h.set_index(["item_id", "issue_no"])
        for d in DIMS:
            final[f"{d}_최종"] = final[f"{d}_다수"]
            ok = hh[f"인간_{d}"].reindex(final.index)
            final.loc[ok.notna() & (ok != ""), f"{d}_최종"] = ok[ok.notna() & (ok != "")]
        final = final.reset_index()

        # 지표 (b) 인간–LLM 일치율, (c) 자동 합의 검증 정확도
        m = h.merge(cons, on=["item_id", "issue_no"], suffixes=("", "_p"))
        rate = {}
        for d in DIMS:
            v = m[m[f"인간_{d}"] != ""]
            rate[d] = round(float((v[f"인간_{d}"] == v[f"{d}_다수"]).mean()), 4) if len(v) else None
        vs = m[(m["구분"] == "합의검증표본") & (m["인간_P3"] != "")]
        acc = round(float((vs["인간_P3"] == vs["P3_다수"]).mean()), 4) if len(vs) else None
        agree["human_llm_agreement"] = rate
        agree["auto_consensus_accuracy_P3"] = acc
        print(f"\n인간–LLM 일치율 " + " · ".join(f"{d}={rate[d]}" for d in DIMS))
        print(f"자동 합의 검증 정확도(P3) = {acc}")

        # ── 표 7-4: 팔별 집계 (여기서 블라인드 해제) ──
        f = final.merge(key[["item_id", "프로젝트", "팔"]], on="item_id")
        rows = []
        for arm, g in f.groupby("팔"):
            n = len(g)
            r = {"팔": arm, "판정 쌍": n}
            for d in DIMS:
                yes = int((g[f"{d}_최종"] == "예").sum())
                r[f"{d} 예"] = yes
                r[f"{d} 비율"] = round(100 * yes / n, 1)
            p1 = int((g["P1_최종"] == "예").sum())
            p3 = int((g["P3_최종"] == "예").sum())
            p3_in_p1 = int(((g["P1_최종"] == "예") & (g["P3_최종"] == "예")).sum())
            r["P3/전체(%)"] = round(100 * p3 / n, 1)
            r["P3/P1=예(%)"] = round(100 * p3_in_p1 / p1, 1) if p1 else None
            if p3 != p3_in_p1:
                print(f"  ⚠ {arm}: P1=아니오인데 P3=예로 판정된 쌍 {p3 - p3_in_p1}건 "
                      "— 코드북상 P3는 P1이 성립할 때만 판정합니다. 해당 행을 재확인하십시오.")
            rows.append(r)
        t = pd.DataFrame(rows)
        t.to_csv(outd / "rq5_table7-4.csv", index=False, encoding="utf-8-sig")
        final.merge(key[["item_id", "프로젝트", "팔"]], on="item_id").to_csv(
            outd / "rq5_final_long.csv", index=False, encoding="utf-8-sig")
        pd.set_option("display.width", 220)
        print("\n" + t.to_string(index=False))
        print("\n→ rq5_table7-4.csv , rq5_final_long.csv")

    (outd / "rq5_agreement.json").write_text(
        json.dumps(agree, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장: rq5_panel_long.csv , rq5_agreement.json")


if __name__ == "__main__":
    main()
