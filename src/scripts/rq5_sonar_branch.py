# -*- coding: utf-8 -*-
"""
rq5_sonar_branch.py (v2, 2026-10-05) — RQ5 개입 전/후 SonarCloud 스냅숏 추출 → rq5_snap/

브랜치 하나를 지정하면 대상 3개 프로젝트에 대해 아래를 rq5_snap/ 에 저장한다.

  issues_{tag}_{projectKey}.csv     미해결 이슈 전량 (표 7-5 대조의 원자료)
  files_{tag}_{projectKey}.csv      파일별 ncloc (표 7-6 Issues/KLOC 분모의 원자료)
  components_{tag}.csv              대상 컴포넌트(모듈 디렉터리)별 ncloc·미해결 이슈 수·Issues/KLOC
  qualitygate_{tag}.csv             프로젝트별 Quality Gate 상태 (표 7-6 참고 열)
  ledger_{tag}.json                 브랜치·분석 시각·파일 sha256 (부록 7 재현성 대장)

  tag  = before : main 이 rq5/baseline 을 가리킬 때  (고정 커밋 + 워크플로 트리거 1줄, 코드 변경 없음)
  tag  = after  : main 이 rq5/intervention 을 가리킬 때  (이슈당 1커밋의 최소 수정)

대상 컴포넌트는 rq5_target_issues_preregistered.csv 의 개입 대상 12건이 귀속된 파일의
모듈 디렉터리(제6장 제4절 추적 단위)이다. 디렉터리의 ncloc·이슈는 그 디렉터리에 '직접'
속한 파일만 센다(하위 디렉터리를 포함하지 않는다). backend/app 과 backend/app/adapters 가
모두 대상이므로 이중 계산을 막기 위함이다.

인증: 환경변수 SONAR_TOKEN 만 읽는다. 인자로 받지 않으며 출력·대장에 남기지 않는다.
      대상 3개 저장소는 public 이므로 토큰 없이도 조회된다.

사용 (2_CODE\\scripts 에서):
  python rq5_sonar_branch.py --branch main --tag before   (main = rq5/baseline 상태에서)
  python rq5_sonar_branch.py --branch main --tag after    (main = rq5/intervention 상태에서)

  2026-10-05: rgkim-hsu 조직(무료 플랜)은 main 외 브랜치의 분석 데이터를 API로 내주지 않으므로
  ("Organization is not allowed to access data from non main branches") before·after 모두 main 에서 측정한다.
"""
from __future__ import annotations
import argparse, base64, csv, hashlib, json, os, time
import urllib.parse, urllib.request, urllib.error
from datetime import datetime
from pathlib import Path

API = "https://sonarcloud.io/api"
ORG = "rgkim-hsu"
PROJ = {"HomeBlaze": "rgkim-hsu_HomeBlaze",
        "Plant-Disease-Detection": "rgkim-hsu_Plant-Disease-Detection",
        "Smart-Farm-moxer": "rgkim-hsu_Smart-Farm-moxer"}
PAGE = 500


def _get(path: str, params: dict) -> dict:
    tok = os.environ.get("SONAR_TOKEN", "")
    req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(params)}")
    if tok:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{tok}:".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code} — {body or '(본문 없음)'}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"연결 실패 — {e.reason} (네트워크·프록시 확인)") from None


def issues(key: str, branch: str) -> list[dict]:
    rows, p = [], 1
    while p <= 20:
        d = _get("issues/search", {"componentKeys": key, "organization": ORG, "branch": branch,
                                    "ps": PAGE, "p": p, "resolved": "false"})
        for it in d.get("issues", []):
            rows.append({
                "key": it.get("key"), "rule": it.get("rule"),
                "severity": it.get("severity", ""), "type": it.get("type"),
                "component": it.get("component", "").replace(key + ":", ""),
                "line": it.get("line", ""), "status": it.get("status", ""),
                "message": (it.get("message") or "").replace("\n", " ")[:300],
                "hash": it.get("hash", ""),
            })
        if p * PAGE >= d.get("paging", {}).get("total", 0):
            break
        p += 1; time.sleep(0.2)
    return rows


def file_ncloc(key: str, branch: str) -> list[dict]:
    rows, p = [], 1
    while p <= 20:
        d = _get("measures/component_tree", {"component": key, "branch": branch, "qualifiers": "FIL",
                                              "strategy": "all", "metricKeys": "ncloc",
                                              "ps": PAGE, "p": p})
        for c in d.get("components", []):
            v = next((m.get("value") for m in c.get("measures", []) if m["metric"] == "ncloc"), "0")
            rows.append({"path": c.get("path", ""), "ncloc": int(float(v or 0))})
        if p * PAGE >= d.get("paging", {}).get("total", 0):
            break
        p += 1; time.sleep(0.2)
    return rows


def gate(key: str, branch: str) -> str:
    try:
        return _get("qualitygates/project_status", {"projectKey": key, "branch": branch})["projectStatus"].get("status", "")
    except RuntimeError as e:
        return f"조회실패: {e}"


def branch_meta(key: str, branch: str) -> dict:
    try:
        for b in _get("project_branches/list", {"project": key}).get("branches", []):
            if b.get("name") == branch:
                return {"analysisDate": b.get("analysisDate", ""), "commit": (b.get("commit") or {}).get("sha", "")}
    except RuntimeError:
        pass
    return {}


def target_components(pre_csv: Path) -> dict[str, list[str]]:
    out: dict[str, set] = {}
    for r in csv.DictReader(open(pre_csv, encoding="utf-8-sig")):
        if r["구분"] == "개입":
            out.setdefault(r["프로젝트"], set()).add(r["파일"].rsplit("/", 1)[0])
    return {k: sorted(v) for k, v in out.items()}


def write_csv(fp: Path, rows: list[dict], fields: list[str]) -> None:
    with open(fp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", required=True)
    ap.add_argument("--tag", required=True, choices=["before", "after"])
    ap.add_argument("--out", default="rq5_snap")
    ap.add_argument("--pre", default="rq5_target_issues_preregistered.csv")
    ap.add_argument("--force", action="store_true", help="기존 같은 tag 산출물을 덮어쓴다")
    a = ap.parse_args()

    # 분석은 main 에서 before·after 를 차례로 수행하므로(무료 플랜은 비주 브랜치 데이터 조회 불가),
    # 개입 후에 실수로 --tag before 를 다시 돌리면 기준선이 사라진다. 기존 산출물이 있으면 멈춘다.
    led_fp = Path(a.out) / f"ledger_{a.tag}.json"
    if led_fp.exists() and not a.force:
        old = json.loads(led_fp.read_text(encoding="utf-8"))
        raise SystemExit(f"[중단] {led_fp} 가 이미 있습니다 (기록 시각 {old.get('exported_at')}, "
                         f"커밋 { {p: m.get('commit', '')[:7] for p, m in old.get('branch_meta', {}).items()} }). "
                         f"정말 다시 추출하려면 --force 를 붙이십시오.")

    if not os.environ.get("SONAR_TOKEN"):
        print("알림: SONAR_TOKEN 미설정 — 공개 프로젝트로 조회합니다.")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    comps = target_components(Path(a.pre))

    comp_rows, gate_rows, meta, ok = [], [], {}, 0
    for proj, key in PROJ.items():
        try:
            iss = issues(key, a.branch)
            fil = file_ncloc(key, a.branch)
        except RuntimeError as e:
            print(f"  [{proj}] 조회 실패: {e}")
            print(f"       → '{a.branch}' 브랜치가 SonarCloud에서 분석 완료되었는지 확인하십시오 (Branches 탭).")
            continue
        ok += 1
        write_csv(out / f"issues_{a.tag}_{key}.csv", iss,
                  ["key", "rule", "severity", "type", "component", "line", "status", "message", "hash"])
        write_csv(out / f"files_{a.tag}_{key}.csv", fil, ["path", "ncloc"])
        bc = sum(1 for r in iss if r["severity"] in ("BLOCKER", "CRITICAL"))
        print(f"  [{proj}] 미해결 {len(iss)}건 (B+C {bc}) · 파일 {len(fil)}개")

        for d in comps.get(proj, []):
            nc = sum(f["ncloc"] for f in fil if f["path"].rsplit("/", 1)[0] == d)
            n = sum(1 for r in iss if r["component"].rsplit("/", 1)[0] == d)
            comp_rows.append({"project": proj, "component": d, "ncloc": nc, "open_issues": n,
                              "issues_per_kloc": round(n / (nc / 1000), 2) if nc else ""})
        gate_rows.append({"project": proj, "status": gate(key, a.branch)})
        meta[proj] = branch_meta(key, a.branch)
        time.sleep(0.2)

    if comp_rows:
        write_csv(out / f"components_{a.tag}.csv", comp_rows,
                  ["project", "component", "ncloc", "open_issues", "issues_per_kloc"])
    if gate_rows:
        write_csv(out / f"qualitygate_{a.tag}.csv", gate_rows, ["project", "status"])

    led = {"exported_at": datetime.now().isoformat(timespec="seconds"), "organization": ORG,
           "branch": a.branch, "tag": a.tag, "branch_meta": meta, "files": {}}
    for fp in sorted(out.glob("*.csv")):
        if f"_{a.tag}" in fp.name:
            led["files"][fp.name] = hashlib.sha256(fp.read_bytes()).hexdigest()
    (out / f"ledger_{a.tag}.json").write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n완료 ({ok}/3 프로젝트) → {out}/   ledger_{a.tag}.json 에 분석 커밋·시각·해시 기록")
    if ok < 3:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
