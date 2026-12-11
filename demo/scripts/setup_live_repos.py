# -*- coding: utf-8 -*-
"""
setup_live_repos.py — 탭 4 '라이브 실행'용 시연 전용 저장소 준비 (논문 근거 저장소는 건드리지 않음)

전제 (한 번만, 사람이 하는 일)
  1) GitHub 웹 가져오기로 저장소 3개 생성 (Public) — 오른쪽 위 ＋ → Import repository
       https://github.com/new/import
         원본 URL                                         새 저장소 이름
         https://github.com/rgkim-hsu/HomeBlaze.git        sqa-live-HomeBlaze
         https://github.com/rgkim-hsu/Plant-Disease-Detection.git  sqa-live-Plant-Disease-Detection
         https://github.com/rgkim-hsu/Smart-Farm-moxer.git sqa-live-Smart-Farm-moxer
  2) fine-grained 토큰: 위 3개 저장소만, Contents·Workflows = Read and write
     → config.local.json 에 "github_token": "<토큰>"

이 스크립트가 하는 일 (프로젝트마다)
  - 저장소 접근·쓰기 권한 확인, RQ5 기준선 커밋(rq5_baseline_commits.csv) 존재 확인
  - main 을 기준선 커밋으로 맞춤 (가져오기 직후의 main 은 되돌림 커밋이므로)
  - 분석 설정 커밋 1개: moxer·PDD 는 SonarCloud 자동 분석용(CI 워크플로 제거, PDD 는 기존
    sonar-project.properties 의 범위를 .sonarcloud.properties 로 옮김), HomeBlaze 는 CI 분석 유지
    (프로젝트 키만 rgkim-hsu_sqa-live-HomeBlaze 로). 코드 파일은 한 줄도 바꾸지 않는다.
  - config.local.json 의 live_repos 에 기준선 tree·커밋 기록

이후 (사람이 하는 일)
  3) SonarCloud → Analyze new project → 위 3개 선택
       moxer·PDD: Automatic Analysis (기본값)
       HomeBlaze: 'With GitHub Actions' → 안내된 SONAR_TOKEN 을 저장소 Secrets 에 등록 후
                  python scripts/setup_live_repos.py --kick HomeBlaze   (분석 시작용 빈 커밋)
  4) 데모 탭 4 → 코드 개선 '라이브 실행' → 준비 상태가 모두 ✓ 인지 확인

    python scripts/setup_live_repos.py                 # 3개 모두
    python scripts/setup_live_repos.py Smart-Farm-moxer
    python scripts/setup_live_repos.py --kick HomeBlaze
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from engine import livefix  # noqa: E402
from engine.config import CFG, DATA_DIR, DEMO_DIR  # noqa: E402

PROJECTS = ["HomeBlaze", "Plant-Disease-Detection", "Smart-Farm-moxer"]
ANALYSIS = {"HomeBlaze": "ci", "Plant-Disease-Detection": "auto", "Smart-Farm-moxer": "auto"}
PDD_PROPS = """# SonarCloud 자동 분석 범위 — 원 저장소 sonar-project.properties 와 같은 범위 (시연 저장소 준비 시 추가)
sonar.sources=.
sonar.exclusions=**/node_modules/**,**/__pycache__/**,**/*.pyc,**/venv/**,**/.venv/**,**/dist/**,**/build/**,**/datasets/**,**/*.ipynb
sonar.python.version=3.9,3.10,3.11
"""


def baseline_sha(p: str) -> str:
    b = pd.read_csv(DATA_DIR / "rq5" / "rq5_baseline_commits.csv", encoding="utf-8-sig").set_index("project")
    return b.loc[p, "rq5/baseline 커밋(=기준선 분석 커밋)"]


def save_cfg(p: str, entry: dict) -> None:
    f = DEMO_DIR / "config.local.json"
    cfg = json.loads(f.read_text(encoding="utf-8-sig")) if f.exists() else {}
    cfg.setdefault("live_repos", {})[p] = entry
    f.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    CFG.setdefault("live_repos", {})[p] = entry


def setup(p: str) -> bool:
    name = f"{livefix.OWNER}/{livefix.LIVE_PREFIX}{p}"
    print(f"\n== {p} → {name}")
    r = livefix.Repo(name, "main")
    try:
        info = r.info()
    except livefix.ApiError as e:
        if e.status == 404:
            print(f"   저장소가 없습니다. https://github.com/new/import 에서 원본 https://github.com/rgkim-hsu/{p}.git 를"
                  f" '{livefix.LIVE_PREFIX}{p}' (Public) 로 가져온 뒤 다시 실행하세요.")
        else:
            print(f"   접근 실패: {e}")
        return False
    if not (info.get("permissions") or {}).get("push"):
        print("   쓰기 권한이 없습니다 — 토큰의 저장소 범위·Contents 쓰기 권한을 확인하세요.")
        return False
    base = baseline_sha(p)
    if not r.has_commit(base):
        print(f"   기준선 커밋 {base[:7]} 이 저장소에 없습니다 — 가져오기가 끝났는지 확인하세요.")
        return False
    r.force_ref(base)
    print(f"   main → 기준선 {base[:7]}")
    changes: dict[str, bytes | None] = {}
    wf = ".github/workflows/sonarcloud.yml"
    def exists(path: str) -> bool:
        try:
            r.file(path, base)
            return True
        except livefix.ApiError as e:
            if e.status == 404:
                return False
            raise

    if ANALYSIS[p] == "auto":
        if exists(wf):
            changes[wf] = None          # 자동 분석과 CI 분석은 함께 쓸 수 없다 (SonarCloud 안내)
        if p == "Plant-Disease-Detection":
            changes[".sonarcloud.properties"] = PDD_PROPS.encode("utf-8")
    else:
        y = r.file(wf, base).decode("utf-8")
        y2 = y.replace(f'/k:"rgkim-hsu_{p}"', f'/k:"rgkim-hsu_{livefix.LIVE_PREFIX}{p}"')
        y2 = y2.replace("branches: [main, master, 'rq5/**']", "branches: [main]")
        if y2 == y:
            print("   경고: 워크플로의 프로젝트 키를 찾지 못했습니다 — 수동 확인 필요")
        changes[wf] = y2.encode("utf-8")
    sha = r.create_commit(changes, f"시연 저장소 준비: SonarCloud {'자동 분석' if ANALYSIS[p] == 'auto' else 'CI 분석'} 설정 "
                                   f"(코드는 RQ5 기준선 {base[:7]} 그대로)", parent=base)
    tree = r.tree_of(sha)
    save_cfg(p, {"repo": name, "sonar_key": f"{livefix.OWNER}_{livefix.LIVE_PREFIX}{p}", "branch": "main",
                 "baseline_commit": sha, "baseline_tree": tree, "source_baseline": base, "analysis": ANALYSIS[p]})
    print(f"   분석 설정 커밋 {sha[:7]} · 기준선 tree {tree[:7]} → config.local.json 기록")
    print(f"   다음: SonarCloud 에서 '{livefix.LIVE_PREFIX}{p}' 가져오기 "
          f"({'Automatic Analysis' if ANALYSIS[p] == 'auto' else 'With GitHub Actions + SONAR_TOKEN 시크릿'})")
    return True


def kick(p: str) -> None:
    c = livefix.live_cfg(p)
    r = livefix.Repo(c["repo"], c["branch"])
    head = r.head()
    sha = r.create_commit({}, "시연 저장소: 분석 시작 (코드 변경 없음)", parent=head, tree=r.tree_of(head))
    print(f"{p}: 빈 커밋 {sha[:7]} 푸시 — SonarCloud 분석이 시작됩니다")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("projects", nargs="*", default=PROJECTS)
    ap.add_argument("--kick", action="store_true", help="코드 변경 없는 커밋으로 분석만 다시 시작")
    a = ap.parse_args()
    if not livefix.token():
        print("config.local.json 에 github_token 이 없습니다 (스크립트 머리말의 2번 참고).")
        return 1
    bad = [p for p in a.projects if p not in PROJECTS]
    if bad:
        print("RQ5 사례 프로젝트만 가능합니다:", ", ".join(bad))
        return 1
    if a.kick:
        for p in a.projects:
            kick(p)
        return 0
    ok = [setup(p) for p in a.projects]
    print("\n완료" if all(ok) else "\n일부 프로젝트는 위 안내대로 조치 후 다시 실행하세요.")
    print("SonarCloud 가져오기: https://sonarcloud.io/projects/create")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
