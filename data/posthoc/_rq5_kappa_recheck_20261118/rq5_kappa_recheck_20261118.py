# -*- coding: utf-8 -*-
"""RQ5 패널 1차 판정의 Fleiss kappa 재계산 (2026-11-18)
입력: rq5_panel_raw/A??_M?.json (패킷별 판정 원자료)
원 집계(analyze_rq5_judgments.py)는 96쌍 모두를 판정자 3명으로 놓고 계산하였다.
A07 패킷의 M2 판정 4건은 회수되지 않았으므로(A07_M2.RAW.txt) 그 4쌍은 판정자가 2명이다.
이 스크립트는 세 판정이 모두 있는 92쌍으로 Fleiss kappa를 다시 계산한다.
사용: python rq5_kappa_recheck_20261118.py <rq5_panel_raw 폴더>
"""
import sys, json, glob, os, collections

DIMS = ["P0", "P1", "P2", "P3"]


def norm(v):
    return "해당없음" if v is None or str(v).strip() in ("", "None", "none", "N/A", "NA", "-") else str(v).strip()


def fleiss(tab):
    N = len(tab); n = sum(tab[0]); k = len(tab[0])
    assert all(sum(r) == n for r in tab), "쌍마다 판정자 수가 같아야 한다"
    p = [sum(r[j] for r in tab) / (N * n) for j in range(k)]
    Pbar = sum((sum(x * x for x in r) - n) / (n * (n - 1)) for r in tab) / N
    Pe = sum(x * x for x in p)
    return (Pbar - Pe) / (1 - Pe)


def fleiss_as_original(tab):  # 원 집계와 같은 방식: 첫 행의 판정자 수를 모든 행에 적용
    N = len(tab); n = sum(tab[0]); k = len(tab[0])
    p = [sum(r[j] for r in tab) / (N * n) for j in range(k)]
    Pbar = sum((sum(x * x for x in r) - n) / (n * (n - 1)) for r in tab) / N
    Pe = sum(x * x for x in p)
    return (Pbar - Pe) / (1 - Pe)


def main(folder):
    pairs = collections.defaultdict(dict)
    for f in sorted(glob.glob(os.path.join(folder, "A??_M?.json"))):
        d = json.load(open(f, encoding="utf-8"))
        for j in d["judgments"]:
            pairs[(d["item_id"], int(j["issue_no"]))][d["judge"]] = {k: norm(j.get(k)) for k in DIMS}
    full = {k: v for k, v in pairs.items() if len(v) == 3}
    out = {"n_pairs": len(pairs), "n_complete_pairs": len(full), "n_judgments": sum(len(v) for v in pairs.values()),
           "incomplete_pairs": sorted([list(k) + [sorted(v)] for k, v in pairs.items() if len(v) < 3])}
    for dim in DIMS:
        cats = sorted({x[dim] for v in pairs.values() for x in v.values()})
        tab_all = [[[x[dim] for x in v.values()].count(c) for c in cats] for _, v in sorted(pairs.items())]
        tab_full = [[[x[dim] for x in v.values()].count(c) for c in cats] for _, v in sorted(full.items())]
        out[dim] = {"kappa_92_complete_pairs": round(fleiss(tab_full), 4),
                    "kappa_original_method_96": round(fleiss_as_original(tab_all), 4),
                    "unanimous_96": round(sum(len({x[dim] for x in v.values()}) == 1 for v in pairs.values()) / len(pairs), 4),
                    "unanimous_92": round(sum(len({x[dim] for x in v.values()}) == 1 for v in full.values()) / len(full), 4),
                    "yes_count": sum(x[dim] == "예" for v in pairs.values() for x in v.values())}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    json.dump(out, open("rq5_kappa_recheck_20261118.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
