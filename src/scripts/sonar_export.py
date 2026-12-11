# -*- coding: utf-8 -*-
"""
sonar_export.py — RQ3-a 재작업용 SonarCloud 이슈 스냅숏 내보내기

실행 위치: 선생님 로컬 PC (sonarcloud.io 접근 필요)
인증: 환경변수 SONAR_TOKEN (스크립트·출력에 토큰을 절대 기록하지 않음)
      SonarCloud > My Account > Security 에서 토큰 발급 후:
        set SONAR_TOKEN=발급토큰   (cmd)
        $env:SONAR_TOKEN="발급토큰"  (PowerShell)

산출물 (--out 폴더):
  projects.csv               조직 내 프로젝트 목록
  issues_{projectKey}.csv    프로젝트별 전체 이슈 (심각도·유형·규칙·파일·메시지)
  severity_summary.csv       프로젝트별 심각도 집계  ← 표 8-6 분모
  snapshot_ledger.json       파일별 sha256 + 조회 시각  ← 재현성 대장

사용:
  python sonar_export.py --org rgkim-hsu --out sonar_snapshot
  (특정 프로젝트만: --projects key1 key2 ...)
"""

from __future__ import annotations
import argparse
import base64
import csv
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
 
API = "https://sonarcloud.io/api"
PAGE_SIZE = 500
MAX_PAGES = 20  # API 상한(10,000건) 보호

SEVERITIES = ["BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"]


def _get(path: str, params: dict, token: str) -> dict:
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{API}/{path}?{qs}")
    if token:
        auth = base64.b64encode(f"{token}:".encode()).decode()
        req.add_header("Authorization", f"Basic {auth}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def list_projects(org: str, token: str) -> list[dict]:
    out, p = [], 1
    while True:
        d = _get("projects/search", {"organization": org, "ps": 100, "p": p}, token)
        out += d.get("components", [])
        if p * 100 >= d.get("paging", {}).get("total", 0):
            break
        p += 1
    return out


def export_issues(org: str, key: str, token: str, out_dir: Path) -> dict:
    """프로젝트 이슈 전체를 CSV 로 저장하고 심각도 집계를 반환."""
    rows, p = [], 1
    sev_count = {s: 0 for s in SEVERITIES}
    while p <= MAX_PAGES:
        d = _get("issues/search", {
            "componentKeys": key, "organization": org,
            "ps": PAGE_SIZE, "p": p, "resolved": "false",
            "additionalFields": "rules",
        }, token)
        issues = d.get("issues", [])
        for it in issues:
            sev = it.get("severity", "")
            if sev in sev_count:
                sev_count[sev] += 1
            rows.append({
                "key": it.get("key"), "rule": it.get("rule"),
                "severity": sev, "type": it.get("type"),
                "component": it.get("component", "").replace(key + ":", ""),
                "line": it.get("line", ""),
                "message": (it.get("message") or "").replace("\n", " ")[:300],
                "tags": ";".join(it.get("tags", [])),
            })
        total = d.get("paging", {}).get("total", 0)
        if p * PAGE_SIZE >= total:
            break
        p += 1
        time.sleep(0.2)

    fp = out_dir / f"issues_{key.replace(':','_').replace('/','_')}.csv"
    with open(fp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else
                           ["key","rule","severity","type","component","line","message","tags"])
        w.writeheader(); w.writerows(rows)
    return {"project": key, "total_open": len(rows), **sev_count, "file": fp.name}


def main() -> None:
    ap = argparse.ArgumentParser(description="SonarCloud 이슈 스냅숏 내보내기")
    ap.add_argument("--org", default="rgkim-hsu")
    ap.add_argument("--out", default="sonar_snapshot")
    ap.add_argument("--projects", nargs="*", default=None,
                    help="프로젝트 키 지정 (생략 시 조직 전체)")
    args = ap.parse_args()

    token = os.environ.get("SONAR_TOKEN", "")
    if not token:
        print("주의: SONAR_TOKEN 미설정 — 공개 프로젝트만 조회됩니다.")

    out_dir = Path(args.out); out_dir.mkdir(parents=True, exist_ok=True)

    if args.projects:
        keys = args.projects
    else:
        projs = list_projects(args.org, token)
        with open(out_dir / "projects.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["key", "name", "visibility"])
            w.writeheader()
            for pr in projs:
                w.writerow({k: pr.get(k, "") for k in ("key", "name", "visibility")})
        keys = [pr["key"] for pr in projs]
        print(f"조직 {args.org}: 프로젝트 {len(keys)}개 발견")

    summary = []
    for k in keys:
        try:
            s = export_issues(args.org, k, token, out_dir)
            summary.append(s)
            print(f"  [{k}] open {s['total_open']}건 "
                  f"(B {s['BLOCKER']} / C {s['CRITICAL']} / M {s['MAJOR']} / m {s['MINOR']})")
        except Exception as e:
            print(f"  [{k}] 실패: {e}")

    with open(out_dir / "severity_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["project", "total_open", *SEVERITIES, "file"])
        w.writeheader(); w.writerows(summary)

    ledger = {"exported_at": datetime.now().isoformat(timespec="seconds"),
              "organization": args.org, "files": {}}
    for fp in sorted(out_dir.glob("*.csv")):
        ledger["files"][fp.name] = hashlib.sha256(fp.read_bytes()).hexdigest()
    (out_dir / "snapshot_ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n완료 → {out_dir}")
    print("  severity_summary.csv : 표 8-6 분모 원천")
    print("  issues_*.csv         : 매핑 대상 이슈 목록")
    print("  snapshot_ledger.json : 해시 대장 (재현성 — 이 파일들과 함께 보존)")


if __name__ == "__main__":
    main()
