# -*- coding: utf-8 -*-
"""
sonar_measures.py — 표 6-5 Issues/KLOC 산출용 규모 지표 내보내기 (v2)

sonar_export.py 와 짝을 이루는 보조 스크립트.
프로젝트별 ncloc(분석 코드 라인 수)·files·언어 분포를 SonarCloud 에서 조회하여
severity_summary.csv 와 결합, Issues/KLOC 을 계산한다.

v2 변경점
  - metricKeys 에 존재하지 않는 키가 하나라도 섞이면 SonarCloud 가 요청 전체를
    404 로 돌려주므로, 필수 키(ncloc,files)와 선택 키를 분리 조회한다.
  - 404/400 응답 본문의 서버 메시지를 그대로 출력하여 원인을 즉시 식별한다.
  - 프로젝트 키 자체가 유효한지 components/show 로 교차 확인한다.

인증: 공개(public) 프로젝트는 토큰 없이 조회된다.
      비공개 프로젝트가 섞여 있으면 환경변수 SONAR_TOKEN 을 설정한다.
      (토큰은 환경변수에서만 읽으며 스크립트·출력에 기록하지 않는다.)

실행 (sonar_snapshot 폴더가 있는 위치에서):
  python sonar_measures.py --org rgkim-hsu --snapshot sonar_snapshot
  진단만:  python sonar_measures.py --probe

산출물:
  sonar_snapshot/measures.csv           project, ncloc, files, 언어 분포
  sonar_snapshot/table6-5_density.csv   프로젝트별 총이슈·B+C·KLOC·Issues/KLOC
"""
from __future__ import annotations
import argparse, base64, csv, json, os, sys, time
import urllib.parse, urllib.request, urllib.error
from pathlib import Path

API = "https://sonarcloud.io/api"
CORE = "ncloc,files"                 # 모든 배포판에 존재하는 필수 키
EXTRA = ["ncloc_language_distribution", "lines", "statements"]  # 있으면 좋고 없으면 건너뜀


def _get(path: str, params: dict, token: str) -> dict:
    req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(params)}")
    if token:
        req.add_header("Authorization",
                       "Basic " + base64.b64encode(f"{token}:".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code} — {body or '(본문 없음)'}") from None


def _measures(key: str, metrics: str, org: str, token: str) -> dict:
    params = {"component": key, "metricKeys": metrics}
    if org:
        params["organization"] = org
    d = _get("measures/component", params, token)
    return {m["metric"]: m.get("value", "")
            for m in d["component"].get("measures", [])}


def fetch(key: str, org: str, token: str) -> dict:
    out = {"project": key, "ncloc": "", "files": "", "langs": "", "note": ""}
    try:
        m = _measures(key, CORE, org, token)
        out["ncloc"] = m.get("ncloc", "")
        out["files"] = m.get("files", "")
    except RuntimeError as e:
        # 키 자체가 유효한지 교차 확인
        try:
            _get("components/show", {"component": key}, token)
            out["note"] = f"측정값 조회 실패(프로젝트는 존재): {e}"
        except RuntimeError as e2:
            out["note"] = f"프로젝트 키 조회 실패: {e2}"
        return out

    # 선택 키는 하나씩 시도 — 없는 키가 있어도 전체가 죽지 않게 한다
    for mk in EXTRA:
        try:
            v = _measures(key, mk, org, token).get(mk, "")
            if v and mk == "ncloc_language_distribution":
                out["langs"] = v
        except RuntimeError:
            continue
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default="rgkim-hsu")
    ap.add_argument("--snapshot", default="sonar_snapshot")
    ap.add_argument("--probe", action="store_true",
                    help="첫 프로젝트 하나만 조회하여 원인 진단 후 종료")
    args = ap.parse_args()

    snap = Path(args.snapshot)
    sev_fp = snap / "severity_summary.csv"
    if not sev_fp.exists():
        sys.exit(f"[중단] {sev_fp} 없음 — sonar_export.py 를 먼저 실행하세요.")

    token = os.environ.get("SONAR_TOKEN", "")
    if not token:
        print("알림: SONAR_TOKEN 미설정 — 공개 프로젝트만 조회됩니다.")

    with open(sev_fp, encoding="utf-8-sig") as f:
        sev = list(csv.DictReader(f))

    if args.probe:
        k = sev[0]["project"]
        print(f"진단 대상: {k}")
        for label, metrics in (("core(ncloc,files)", CORE), ("ncloc 단독", "ncloc")):
            try:
                print(f"  [{label}] {_measures(k, metrics, args.org, token)}")
            except RuntimeError as e:
                print(f"  [{label}] 실패: {e}")
        try:
            d = _get("components/show", {"component": k}, token)
            print(f"  [components/show] OK — {d['component'].get('name')}")
        except RuntimeError as e:
            print(f"  [components/show] 실패: {e}")
        return

    rows = []
    for s in sev:
        r = fetch(s["project"], args.org, token)
        rows.append(r)
        if r["ncloc"]:
            print(f"  [{r['project']}] ncloc={r['ncloc']} files={r['files']}")
        else:
            print(f"  [{r['project']}] {r['note']}")
        time.sleep(0.2)

    with open(snap / "measures.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    nc = {r["project"]: r["ncloc"] for r in rows}
    out = []
    for s in sev:
        k = s["project"]
        loc = float(nc.get(k) or 0)
        kloc = loc / 1000.0
        total = int(s["total_open"]); bc = int(s["BLOCKER"]) + int(s["CRITICAL"])
        out.append({
            "project": k.replace("rgkim-hsu_", ""),
            "ncloc": int(loc) if loc else "",
            "KLOC": round(kloc, 2) if kloc else "",
            "total_issues": total,
            "BC": bc,
            "issues_per_KLOC": round(total / kloc, 1) if kloc else "",
            "BC_per_KLOC": round(bc / kloc, 2) if kloc else "",
        })
    with open(snap / "table6-5_density.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader(); w.writerows(out)

    ok = sum(1 for r in rows if r["ncloc"])
    print(f"\n완료 ({ok}/{len(rows)} 조회 성공) → {snap/'measures.csv'} , {snap/'table6-5_density.csv'}")
    print("  table6-5_density.csv 의 issues_per_KLOC 열이 표 6-5 의 마지막 칸입니다.")


if __name__ == "__main__":
    main()
