# -*- coding: utf-8 -*-
"""탭4 HomeBlaze B+C 대조 실패 원인 확인(읽기 전용). runs\\online_cache.json과 data\\gh\\online_snapshot.json을 비교한다.
사용: python check_online_cache_20261123.py [설치 폴더]   (기본: %USERPROFILE%\\SQA_demo)"""
import json, os, sys
root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser("~"), "SQA_demo")
SC = "https://sonarcloud.io"; P = "rgkim-hsu_HomeBlaze"
M = "bugs,vulnerabilities,code_smells,blocker_violations,critical_violations,major_violations,minor_violations,ncloc"
ua = f"{SC}/api/project_analyses/search?project={P}&ps=50"
ROLE = {"243493d": "기준선", "30c4385": "개입", "b6ed908": "되돌림"}
def load(p):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception as e: print("  읽기 실패:", p, type(e).__name__); return {}
for name, path in (("cache", os.path.join(root, "runs", "online_cache.json")), ("snapshot", os.path.join(root, "data", "gh", "online_snapshot.json"))):
    print("==", name, path, "있음" if os.path.exists(path) else "없음")
    c = load(path) if os.path.exists(path) else {}
    a = c.get(ua)
    if not a: print("  분석 목록 항목 없음"); continue
    uh = [u for u in c if u.startswith(f"{SC}/api/measures/search_history?component={P}&")]
    print("  분석 목록 수집 시각:", a["fetched_at"], "| 상태", a.get("status"), "| 이력 URL", len(uh), "개", [c[u]["fetched_at"] for u in uh])
    hist = {}
    for u in uh:
        for m in json.loads(c[u]["body"]).get("measures", []):
            for h in m.get("history", []):
                if "value" in h: hist.setdefault(h["date"], {})[m["metric"]] = int(float(h["value"]))
    rows = json.loads(a["body"]).get("analyses", [])
    print("  분석", len(rows), "건")
    for x in sorted(rows, key=lambda r: r["date"]):
        rev = (x.get("revision") or "")[:7]; h = hist.get(x["date"])
        bc = (h.get("blocker_violations", 0) + h.get("critical_violations", 0)) if h else None
        print("   ", x["date"], rev, ROLE.get(rev, "그 밖"), "| B+C", bc, "| 이력값", "있음" if h else "없음")
