# -*- coding: utf-8 -*-
"""
rq5_diff_before_after.py (v2, 2026-10-05) — rq5_snap/ 의 before·after 를 대조해
rq5_intervention_results.csv (표 7-5·그림 7-5의 원자료) 를 만든다.

입력
  rq5_intervention_results_템플릿.csv      사전 등록 32행 (구분·기준값 고정)
  rq5_snap/issues_before_*.csv, issues_after_*.csv   (rq5_sonar_branch.py 산출)
  rq5_snap/commits_{프로젝트}.txt          개입 브랜치의 커밋별 변경 파일 (아래 git 명령의 출력 그대로)
      git log --name-only --format=@@%h%x09%s rq5/baseline..rq5/intervention > commits_HomeBlaze.txt

자동으로 채우는 열
  after, 복잡도_after                     (규칙·파일·정규화 메시지로 매칭 — issue key 는 재발급될 수 있음)
  판정                                  '미해소' / '소실(확인필요)' / '미개입' 만 기계 판정
  커밋해시, 변경파일_라인                 커밋 제목에 issue_key 가 들어 있으면 그 커밋을 찾아 채움
  신규유입_변경파일내                     그 커밋이 바꾼 파일에 새로 나타난 BLOCKER·CRITICAL 수

사람이 채우는 열 (스크립트가 덮어쓰지 않음)
  판정의 '소실(확인필요)' → diff 를 열어 '해소' 또는 '소멸' 로 확정
  ADR_근거문장                           추적표의 근거 문장 (7.4.3절)

프로젝트 단위의 변경 파일 외부 유입은 커밋에 귀속되지 않으므로 rq5_snap/new_issues_summary.csv 에 따로 남긴다.

사용:
  python rq5_diff_before_after.py
"""
from __future__ import annotations
import argparse, csv, re
from collections import Counter
from pathlib import Path

PROJ = {"HomeBlaze": "rgkim-hsu_HomeBlaze",
        "Plant-Disease-Detection": "rgkim-hsu_Plant-Disease-Detection",
        "Smart-Farm-moxer": "rgkim-hsu_Smart-Farm-moxer"}
BC = ("BLOCKER", "CRITICAL")
HUMAN = ("해소", "소멸")          # 사람이 확정한 판정은 다시 실행해도 보존


def norm_msg(m: str) -> str:
    m = re.sub(r"from \d+ to (the )?\d+", "from N to N", m or "")
    return re.sub(r"\s+", " ", m).strip()


def mkey(r: dict) -> tuple:
    return r["rule"], r["component"], norm_msg(r["message"])


def complexity(msg: str) -> str:
    m = re.search(r"Complexity from (\d+) to", msg or "")
    return m.group(1) if m else ""


def load(snap: Path, tag: str, key: str) -> list[dict]:
    fp = snap / f"issues_{tag}_{key}.csv"
    if not fp.exists():
        raise SystemExit(f"[중단] {fp} 없음 — rq5_sonar_branch.py --tag {tag} 를 먼저 실행하십시오.")
    return list(csv.DictReader(open(fp, encoding="utf-8-sig")))


def match(before: list[dict], after: list[dict]):
    """같은 (규칙·파일·정규화 메시지) 묶음 안에서 행 거리가 가까운 순으로 일대일 대응시킨다.
    한 파일에 같은 규칙 이슈가 여럿일 때(예: HueBridge.cs 107행·348행) 하나의 after 이슈가
    두 before 이슈에 동시에 대응되는 오류를 막는다. 반환: {before idx: after idx}, 새 after idx 집합"""
    def ln(r):
        try:
            return int(r["line"])
        except (TypeError, ValueError):
            return 0
    groups: dict = {}
    for i, r in enumerate(before):
        groups.setdefault(mkey(r), ([], []))[0].append(i)
    for j, r in enumerate(after):
        groups.setdefault(mkey(r), ([], []))[1].append(j)
    pair, used_a = {}, set()
    for bs, as_ in groups.values():
        cand = sorted((abs(ln(before[i]) - ln(after[j])), i, j) for i in bs for j in as_)
        for _, i, j in cand:
            if i not in pair and j not in used_a:
                pair[i] = j; used_a.add(j)
    new = {j for j in range(len(after)) if j not in used_a}
    return pair, new


def find_baseline(before: list[dict], row: dict):
    """기준선 브랜치의 이슈 키는 2026-07 스냅숏(main)과 다를 수 있으므로
    키 → (규칙·파일·행) → (규칙·파일·복잡도 원값) 순으로 찾는다."""
    for r in before:
        if r["key"] == row["issue_key"]:
            return r
    for r in before:
        if r["rule"] == row["규칙"] and r["component"] == row["파일"] and str(r["line"]) == str(row["라인"]):
            return r
    if row.get("복잡도_before"):
        c = [r for r in before if r["rule"] == row["규칙"] and r["component"] == row["파일"]
             and complexity(r["message"]) == row["복잡도_before"]]
        if len(c) == 1:
            return c[0]
    return None


def load_commits(snap: Path, proj: str) -> list[dict]:
    fp = snap / f"commits_{proj}.txt"
    if not fp.exists():
        return []
    out, cur = [], None
    for line in open(fp, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        if line.startswith("@@"):
            h, _, subj = line[2:].partition("\t")
            cur = {"hash": h.strip(), "subject": subj.strip(), "files": []}
            out.append(cur)
        elif line.strip() and cur is not None:
            cur["files"].append(line.strip())
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snap", default="rq5_snap")
    ap.add_argument("--template", default="rq5_intervention_results_템플릿.csv")
    ap.add_argument("--out", default="rq5_intervention_results.csv")
    a = ap.parse_args()
    snap = Path(a.snap)

    # 이미 사람이 확정한 판정·근거가 있으면 보존하기 위해 기존 결과를 우선 읽는다
    src = Path(a.out) if Path(a.out).exists() else Path(a.template)
    rows = list(csv.DictReader(open(src, encoding="utf-8-sig")))
    cols = list(rows[0].keys())
    print(f"입력 행 원본: {src.name} ({len(rows)}행)")

    summary = []
    for proj, key in PROJ.items():
        before, after = load(snap, "before", key), load(snap, "after", key)
        commits = load_commits(snap, proj)
        changed = {f for c in commits for f in c["files"]}
        pair, new_idx = match(before, after)
        new_bc = [after[j] for j in sorted(new_idx) if after[j]["severity"] in BC]

        for row in (x for x in rows if x["프로젝트"] == proj):
            srcrow = find_baseline(before, row)
            if srcrow is None:
                row["비고"] = (row["비고"] + " | 기준선 브랜치에서 대상 이슈를 찾지 못함 — 기준선 커밋 재확인").strip(" |")
                continue
            bi = before.index(srcrow)
            hit = [after[pair[bi]]] if bi in pair else []
            row["after"] = "1" if hit else "0"
            row["복잡도_after"] = complexity(hit[0]["message"]) if hit else ""
            if row["구분"] == "미개입":
                row["판정"] = "미개입"
                continue
            if row["판정"] not in HUMAN:
                row["판정"] = "미해소" if hit else "소실(확인필요)"
            c = next((c for c in commits if row["issue_key"] in c["subject"]), None)
            if c:
                row["커밋해시"] = c["hash"]
                row["변경파일_라인"] = row["변경파일_라인"] or "; ".join(c["files"])
                row["신규유입_변경파일내"] = str(sum(1 for r in new_bc if r["component"] in c["files"]))
                row["신규유입_변경파일외"] = "—"
            elif commits:
                row["비고"] = (row["비고"] + " | 커밋 제목에서 issue_key 를 찾지 못함").strip(" |")

        inside = sum(1 for r in new_bc if r["component"] in changed)
        summary.append({"project": proj, "commits": len(commits), "changed_files": len(changed),
                        "new_BC_total": len(new_bc), "new_BC_in_changed": inside,
                        "new_BC_outside": len(new_bc) - inside})
        print(f"  [{proj}] 커밋 {len(commits)} · 변경 파일 {len(changed)} · 신규 B+C {len(new_bc)} "
              f"(내 {inside} / 외 {len(new_bc) - inside})")
        for r in new_bc:
            where = "내" if r["component"] in changed else "외"
            print(f"       {where} {r['severity']:8s} {r['rule']:24s} {r['component']}:{r['line']}")

    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    with open(snap / "new_issues_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys())); w.writeheader(); w.writerows(summary)

    g = [r for r in rows if r["구분"] == "개입"]
    dist = Counter(r["판정"] for r in g)
    print(f"\n→ {a.out}   개입 12건 판정 분포 {dict(dist)}")
    left = dist.get("소실(확인필요)", 0)
    if left:
        print(f"  남은 확인 {left}건: diff 를 열어 판정 칸을 '해소' 또는 '소멸' 로 바꾼 뒤 저장하십시오."
              f" 이 스크립트를 다시 실행해도 사람이 확정한 판정은 보존됩니다.")
    else:
        print("  판정 확정 완료 — rq5_fill_tables.py 와 make_fig7-5.py 를 실행할 수 있습니다.")


if __name__ == "__main__":
    main()
