# -*- coding: utf-8 -*-
"""
newproj.py — 탭 2 '새 저장소 등록': GitHub 주소만으로 샘플 10개와 같은 G1~G5 흐름에 태운다 (데모 실측)

등록 (register)
  1) 원 저장소 정보·README 를 GitHub API 로 받아 runs/new_projects/<이름>/ 에 저장 (G1 의 수집본 역할)
  2) 시연용 사본 rgkim-hsu/sqa-new-<repo> 를 포크 API 로 만들고 (논문 근거 저장소와 분리),
     SonarCloud 프로젝트를 만들고 (api/projects/create), CI 분석 워크플로 + sonar-project.properties 를 커밋하고
     SONAR_TOKEN 시크릿을 등록한 뒤 첫 분석이 끝날 때까지 기다린다.
     - SonarCloud 의 '자동 분석' GitHub 연결은 공개 API 가 없어 CI 분석(공식 API 만 사용)으로 대신한다.
     - 빌드가 필요한 언어(Java·C#·C++ 등)는 자동 등록하지 않고 수동 등록 안내로 멈춘다.
     - github_token(저장소 생성·Contents·Workflows·Secrets 쓰기)과 sonar_token 이 없으면 2) 를 건너뛴다.
  프로젝트 이름을 'sqa-new-<repo>' 로 두면 ghloop 의 OWNER/<p>·OWNER_<p> 규약이 그대로 맞아
  G1 수집·G5 이슈 조회가 샘플 10개와 같은 코드로 돈다.

정렬 초안 (draft_mapping) — G5
  샘플 10개는 제5장 제6절 매핑 워크시트(mapping_items.json)가 있지만 새 저장소는 없다. 원 패널 스크립트
  run_rq3_coding_panel.py 의 코드북·프롬프트·파서를 import 해, 채택 ADR 의 항목마다
   A) SonarCloud 에 실제로 열린 규칙 목록에서 후보 규칙 ≤3 개를 고르고
   B) 코드북(부록 2)으로 DM/IM/AO 를 분류한다.
  연구자가 화면에서 확정(final·rule1)해야 사전 등록 기준 판정으로 넘어간다 (원 연구와 같은 LLM 초안 → 연구자 검증).
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import traceback
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from . import core, livefix
from .config import CFG, RUNS_DIR

OWNER = livefix.OWNER
PREFIX = "sqa-new-"
NEW_DIR = RUNS_DIR / "new_projects"
SC = livefix.SC
GH = livefix.GH
BUILD_LANGS = {"Java", "C#", "C++", "C", "Kotlin", "Scala", "Objective-C", "Swift"}
SONAR_ORG = OWNER

WORKFLOW = """# 시연용 사본의 SonarCloud CI 분석 (SQA 데모가 새 저장소 등록 때 추가) — 코드 파일은 바꾸지 않는다
name: SonarCloud
on:
  push:
    branches: [{branch}]
  workflow_dispatch:
jobs:
  sonar:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: SonarSource/sonarqube-scan-action@v5
        env:
          SONAR_TOKEN: ${{{{ secrets.SONAR_TOKEN }}}}
"""
PROPS = """# SonarCloud CI 분석 범위 (SQA 데모가 새 저장소 등록 때 추가)
sonar.projectKey={key}
sonar.organization={org}
sonar.sources=.
sonar.exclusions=**/node_modules/**,**/__pycache__/**,**/*.pyc,**/venv/**,**/.venv/**,**/dist/**,**/build/**,**/vendor/**,**/*.min.js
"""


# ── 저장 ────────────────────────────────────────────────────────────────
def name_of(repo: str) -> str:
    return PREFIX + re.sub(r"[^A-Za-z0-9._-]+", "-", repo).strip("-")


def pdir(name: str) -> Path:
    return NEW_DIR / name


def load(name: str) -> dict | None:
    f = pdir(name) / "project.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def save(name: str, j: dict) -> None:
    d = pdir(name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")


def list_all() -> list[dict]:
    out = []
    if NEW_DIR.exists():
        for d in sorted(NEW_DIR.iterdir()):
            j = load(d.name)
            if j:
                out.append(j)
    return out


def names() -> list[str]:
    return [j["name"] for j in list_all()]


def is_new(p: str) -> bool:
    return p.startswith(PREFIX) and (pdir(p) / "project.json").exists()


def readme(name: str) -> bytes:
    return (pdir(name) / "README.md").read_bytes()


def sonar_token() -> str | None:
    return CFG.get("sonar_token") or None


# ── GitHub / SonarCloud 호출 ────────────────────────────────────────────
def parse_url(url: str) -> tuple[str, str]:
    u = url.strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+?)(?:\.git)?/?$", u) or \
        re.match(r"^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?$", u)
    if not m:
        raise ValueError("GitHub 저장소 주소가 아닙니다 (예: https://github.com/owner/repo)")
    return m.group(1), m.group(2)


def _sc(method: str, path: str, form: dict | None = None) -> dict:
    tok = sonar_token()
    if not tok:
        raise RuntimeError("config.local.json 에 sonar_token 이 없습니다")
    data = urllib.parse.urlencode(form).encode("utf-8") if form else None
    h = {"Authorization": "Basic " + base64.b64encode(f"{tok}:".encode()).decode(), "User-Agent": "sqa-demo"}
    if data:
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(SC + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise livefix.ApiError(e.code, SC + path, e.read().decode("utf-8", "replace")) from None


def sc_project_exists(key: str) -> bool:
    """인증된 조회. 아직 분석이 없거나 비공개인 프로젝트는 비인증 components/show 가 404/403 을 돌려주므로
    조직 프로젝트 목록(api/projects/search) 을 토큰으로 확인한다."""
    if sonar_token():
        try:
            r = _sc("GET", f"/api/projects/search?organization={SONAR_ORG}&projects={urllib.parse.quote(key)}&ps=1")
            if any(c.get("key") == key for c in r.get("components", [])):
                return True
        except livefix.ApiError as e:
            if e.status not in (403, 404):
                raise
        try:
            r = _sc("GET", f"/api/components/show?component={urllib.parse.quote(key)}")
            return bool(r.get("component"))
        except livefix.ApiError as e:
            if e.status in (403, 404):
                return False
            raise
    try:
        r = livefix.sc_get(f"/api/components/show?component={key}")
        return bool(r.get("component"))
    except livefix.ApiError as e:
        if e.status in (403, 404):
            return False
        raise


def _encrypt_secret(public_key_b64: str, value: str) -> str:
    from nacl import encoding, public   # pynacl — requirements.txt
    pk = public.PublicKey(public_key_b64.encode("utf-8"), encoding.Base64Encoder())
    return base64.b64encode(public.SealedBox(pk).encrypt(value.encode("utf-8"))).decode("utf-8")


# ── 등록 ────────────────────────────────────────────────────────────────
def register(url: str) -> dict:
    """1) 원 저장소 정보·README 저장. 포크·SonarCloud 는 setup_job 에서."""
    owner, repo = parse_url(url)
    info = livefix._req("GET", f"{GH}/repos/{owner}/{repo}", auth=bool(livefix.token()))
    name = name_of(repo)
    try:
        rd = livefix._req("GET", f"{GH}/repos/{owner}/{repo}/readme", auth=bool(livefix.token()))
        content = base64.b64decode(rd.get("content", ""))
    except livefix.ApiError as e:
        if e.status != 404:
            raise
        rd, content = {}, b""
    try:
        langs = livefix._req("GET", f"{GH}/repos/{owner}/{repo}/languages", auth=bool(livefix.token()))
    except Exception:
        langs = {}
    lang = info.get("language")
    build = lang in BUILD_LANGS or any(k in BUILD_LANGS for k in list(langs)[:2])
    j = load(name) or {}
    j.update({"name": name, "source": f"{owner}/{repo}", "source_url": info.get("html_url"),
              "default_branch": info.get("default_branch") or "main", "language": lang, "languages": langs,
              "stars": info.get("stargazers_count"), "pushed_at": info.get("pushed_at"), "size_kb": info.get("size"),
              "readme": {"path": rd.get("path"), "sha": rd.get("sha"), "size": len(content), "fetched_at": _now()},
              "build_required": build,
              "fork": f"{OWNER}/{name}", "sonar_key": f"{OWNER}_{name}",
              "added_at": j.get("added_at") or _now()})
    j.setdefault("sonar", {"status": "none"})
    j.setdefault("mapping", [])
    save(name, j)
    pdir(name).mkdir(parents=True, exist_ok=True)
    (pdir(name) / "README.md").write_bytes(content or f"# {repo}\n(README 없음)\n".encode("utf-8"))
    return j


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


JOBS: dict[str, dict] = {}


def _job(kind: str, name: str):
    jid = datetime.now().strftime("%H%M%S") + f"-{kind}"
    job = {"id": jid, "events": [], "done": False, "cancel": False, "cv": threading.Condition(), "name": name}
    JOBS[jid] = job

    def emit(typ, **kw):
        with job["cv"]:
            job["events"].append({"i": len(job["events"]), "type": typ, **kw})
            job["cv"].notify_all()
    return jid, job, emit


def poll(jid: str, start: int, timeout: float = 8.0) -> dict:
    job = JOBS[jid]
    with job["cv"]:
        if len(job["events"]) <= start and not job["done"]:
            job["cv"].wait(timeout)
        evs = job["events"][start:]
    return {"events": evs, "next": start + len(evs), "done": job["done"] and start + len(evs) >= len(job["events"])}


def setup_job(name: str, wait: bool = True) -> str:
    jid, job, emit = _job("setup", name)

    def go():
        try:
            _setup(name, emit, lambda: job["cancel"], wait)
        except Exception as e:
            emit("error", msg=f"{type(e).__name__}: {e}"[:400], tb=traceback.format_exc()[-1200:])
            j = load(name)
            if j:
                j["sonar"]["status"] = "error"
                j["sonar"]["error"] = f"{type(e).__name__}: {e}"[:300]
                save(name, j)
        finally:
            job["done"] = True
            emit("end")
    threading.Thread(target=go, daemon=True).start()
    return jid


def _setup(name: str, emit, cancel, wait: bool) -> None:
    j = load(name)
    if not j:
        raise RuntimeError("등록되지 않은 프로젝트")
    sn = j["sonar"]
    key, fork, branch = j["sonar_key"], j["fork"], j["default_branch"]
    for k in ("error", "reason"):          # 재실행('등록 계속') 때 이전 오류 문구 제거
        sn.pop(k, None)

    def st(msg, **kw):
        emit("setup_step", msg=msg, **kw)

    if j.get("build_required"):
        sn.update(status="manual", reason=f"빌드가 필요한 언어({j.get('language')}) — CI 분석 워크플로를 자동으로 만들 수 없음")
        save(name, j)
        st(f"언어 {j.get('language')}: 빌드 단계가 필요해 자동 등록을 건너뜁니다. SonarCloud 에서 '{fork}' 를 수동으로 등록하세요 (README 의 안내).", level="warn")
        return
    if not livefix.token():
        sn.update(status="manual", reason="github_token 없음")
        save(name, j)
        st("config.local.json 에 github_token 이 없어 포크·SonarCloud 등록을 건너뜁니다 (G1~G4 는 수집본으로 실행 가능).", level="warn")
        return

    # 1) 포크
    r = livefix.Repo(fork, branch)
    try:
        info = r.info()
        st(f"시연용 사본 {fork} 이미 있음 (기본 브랜치 {info.get('default_branch')})")
    except livefix.ApiError as e:
        if e.status != 404:
            raise
        st(f"포크 생성: {j['source']} → {fork} (기본 브랜치만)")
        livefix._req("POST", f"{GH}/repos/{j['source']}/forks",
                     {"name": name, "default_branch_only": True})
        t0 = time.time()
        info = None
        while time.time() - t0 < 120 and not cancel():
            try:
                info = r.info()
                r.head()
                break
            except livefix.ApiError:
                time.sleep(4)
        if not info:
            raise RuntimeError("포크가 2분 안에 준비되지 않았습니다 — 잠시 뒤 '등록 계속' 을 누르세요")
        st(f"포크 준비 완료 ({round(time.time() - t0)}초)")
    branch = info.get("default_branch") or branch
    j["default_branch"] = branch
    r.branch = branch
    sn["fork_ready"] = True
    save(name, j)

    # 2) Actions 켜기 (포크는 기본으로 꺼져 있음)
    try:
        livefix._req("PUT", f"{GH}/repos/{fork}/actions/permissions", {"enabled": True, "allowed_actions": "all"})
        st("GitHub Actions 사용 설정")
    except livefix.ApiError as e:
        st(f"Actions 설정 응답 {e.status} — 계속 진행 (이미 켜져 있을 수 있음)", level="warn")

    # 3) SonarCloud 프로젝트
    if not sonar_token():
        sn.update(status="manual", reason="sonar_token 없음")
        save(name, j)
        st("config.local.json 에 sonar_token 이 없어 SonarCloud 프로젝트를 만들지 못합니다. SonarCloud 에서 수동 등록 후 '등록 계속'.", level="warn")
        return
    if sc_project_exists(key):
        st(f"SonarCloud 프로젝트 {key} 이미 있음")
    else:
        try:
            _sc("POST", "/api/projects/create", {"organization": SONAR_ORG, "project": key, "name": name})
            st(f"SonarCloud 프로젝트 생성: {key} (조직 {SONAR_ORG})")
        except livefix.ApiError as e:
            if e.status == 400 and "already exists" in (e.body or ""):
                st(f"SonarCloud 프로젝트 {key} 이미 있음 (생성 응답으로 확인)")
            else:
                raise
    sn["project_created"] = True
    save(name, j)

    # 4) 시크릿
    pk = livefix._req("GET", f"{GH}/repos/{fork}/actions/secrets/public-key")
    livefix._req("PUT", f"{GH}/repos/{fork}/actions/secrets/SONAR_TOKEN",
                 {"encrypted_value": _encrypt_secret(pk["key"], sonar_token()), "key_id": pk["key_id"]})
    st("저장소 시크릿 SONAR_TOKEN 등록 (libsodium 봉인 암호화)")

    # 5) 워크플로·설정 커밋 (이미 커밋돼 있으면 재사용 — '등록 계속' 재실행 대비)
    head = r.head()
    try:
        r.file(".github/workflows/sonarcloud.yml", branch)
        sha = sn.get("setup_commit") or head
        st(f"분석 설정 커밋 {sha[:7]} 이미 존재 — 재커밋 생략")
        if not sn.get("baseline_tree"):
            sn["baseline_tree"] = r.tree_of(sha)
        if sn.get("status") != "ready":
            sn.update(setup_commit=sha, baseline_commit=sn.get("baseline_commit") or head, status="analyzing")
        save(name, j)
        if not wait:
            return
        _wait_first(name, j, key, sha, r, emit, cancel)
        return
    except livefix.ApiError as e:
        if e.status != 404:
            raise
    changes = {".github/workflows/sonarcloud.yml": WORKFLOW.format(branch=branch).encode("utf-8"),
               "sonar-project.properties": PROPS.format(key=key, org=SONAR_ORG).encode("utf-8")}
    sha = r.create_commit(changes, "시연용 사본 준비: SonarCloud CI 분석 설정 (코드 파일은 그대로)", parent=head)
    sn.update(setup_commit=sha, baseline_commit=head, status="analyzing", committed_at=_now())
    try:
        sn["baseline_tree"] = r.tree_of(sha)       # G6 라이브 개입 뒤 원상 복구 기준 (코드 + 분석 설정)
    except Exception:
        pass
    save(name, j)
    st(f"분석 설정 커밋 {sha[:7]} 푸시 (기준선 {head[:7]}) — Actions 가 SonarCloud 분석을 시작합니다")

    # 6) 첫 분석 대기
    if not wait:
        return
    _wait_first(name, j, key, sha, r, emit, cancel)


def _wait_first(name, j, key, sha, r, emit, cancel) -> None:
    sn = j["sonar"]

    def st(msg, **kw):
        emit("setup_step", msg=msg, **kw)

    def tick(**kw):
        emit("setup_wait", **kw)
    a = livefix.wait_analysis(key, sha, tick=tick, cancel=cancel, repo=r)
    if a:
        sn.update(status="ready", analysis_at=a.get("date"), analysis_key=a.get("key"))
        try:
            m = livefix.sc_measures(key)
            sn["measures"] = m
        except Exception:
            m = {}
        save(name, j)
        st(f"첫 분석 완료 ({a.get('date')}) · ncloc {m.get('ncloc', '?')} · BLOCKER {m.get('blocker_violations', '?')} · CRITICAL {m.get('critical_violations', '?')}", level="ok")
    else:
        sn.update(status="analyzing")
        save(name, j)
        st("분석 완료를 확인하지 못했습니다 — Actions 로그를 확인하고 잠시 뒤 '상태 확인' 을 누르세요", level="warn")


def refresh_status(name: str) -> dict:
    j = load(name)
    if not j:
        raise KeyError(name)
    sn = j["sonar"]
    key = j["sonar_key"]
    try:
        ans = livefix.sc_analyses(key)
    except Exception:
        ans = []
    if ans:
        sn.update(status="ready", analysis_at=ans[0].get("date"))
        try:
            sn["measures"] = livefix.sc_measures(key)
        except Exception:
            pass
    save(name, j)
    return j


# ── 규칙 목록 (SonarCloud 에 실제로 열린 규칙) ─────────────────────────────
def rule_catalog(key: str, limit: int = 40) -> list[dict]:
    r = livefix.sc_get(f"/api/issues/search?componentKeys={key}&resolved=false&ps=1&facets=rules,severities")
    fac = {f["property"]: f["values"] for f in r.get("facets", [])}
    rules = [{"rule": v["val"], "count": v["count"]} for v in fac.get("rules", [])][:limit]
    sev_rank = {"BLOCKER": 5, "CRITICAL": 4, "MAJOR": 3, "MINOR": 2, "INFO": 1}
    # 규칙별 최고 심각도·이름: 규칙마다 1건만 조회
    for x in rules:
        try:
            q = livefix.sc_get(f"/api/issues/search?componentKeys={key}&rules={x['rule']}&resolved=false&ps=100&facets=severities")
            sv = [v["val"] for v in next((f["values"] for f in q.get("facets", []) if f["property"] == "severities"), []) if v["count"]]
            x["severity"] = max(sv, key=lambda s: sev_rank.get(s, 0)) if sv else None
            x["message"] = (q.get("issues") or [{}])[0].get("message")
            rs = q.get("rules") or []
            x["name"] = next((rr.get("name") for rr in rs if rr.get("key") == x["rule"]), None)
        except Exception:
            x.setdefault("severity", None)
    return rules


# ── 정렬 초안 (원 run_rq3_coding_panel 의 코드북·프롬프트·파서 재사용) ──────────
_ADR_HEAD = re.compile(r"^##\s*[^\w\n]*ADR-(\d{3})\s*[:：]\s*(.*?)\s*$", re.M)


def adr_items(text: str) -> list[dict]:
    from . import ghloop
    dec = ghloop.adr_decisions(text)
    out = []
    heads = list(_ADR_HEAD.finditer(text))
    for i, m in enumerate(heads):
        n = int(m.group(1))
        d = dec.get(n, "")
        if not d:   # 결정(Decision) 표 칸이 없는 서식이면 항목 본문 앞부분으로 대신한다
            body = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
            body = re.sub(r"\|?\s*-{3,}\s*\|?", " ", body)
            d = " ".join(l.strip(" |") for l in body.splitlines() if l.strip(" |"))[:600]
        out.append({"no": n, "adr": f"ADR-{n:03d}", "title": m.group(2)[:120], "decision": d})
    return out


RULE_PROMPT = """아래는 한 소프트웨어 프로젝트의 ADR(아키텍처 결정 기록) 항목 하나와, 그 프로젝트의 정적 분석(SonarCloud)에서 실제로 열려 있는 규칙 목록이다.
ADR 결정이 다루는 기술 요소·품질 속성과 같은 영역(결합도·복잡도·자원 해제·구조적 유지보수성)을 관찰하는 규칙을 최대 3개 고르시오.
명명 규약·서식·주석 스타일·단순 가독성 규칙은 고르지 마시오. 해당하는 규칙이 없으면 빈 목록을 내시오.

ADR: {adr} — {title}
결정(요약): {decision}

규칙 목록 (키 — 이름 · 열린 이슈 수 · 최고 심각도):
{rules}

다른 설명 없이 아래 JSON 객체만 출력하시오.
{{"후보": ["규칙키1", "규칙키2"], "주제": "ADR 이 다루는 기술 주제 2~3개를 쉼표로"}}"""


def draft_mapping(name: str, adr_text: str, emit=None, cancel=None) -> list[dict]:
    """채택 ADR 항목별 후보 규칙(A) → DM/IM/AO 초안(B). 결과는 project.json 'draft' 에 저장."""
    M = core.mod("run_rq3_coding_panel")
    M.OLLAMA = CFG["ollama_url"].rstrip("/")
    model = CFG["models"]["qwen"]
    j = load(name)
    key = j["sonar_key"]
    items = adr_items(adr_text)
    if emit:
        emit("map_stage", msg=f"SonarCloud 열린 규칙 목록 조회 ({key})")
    try:
        cat = rule_catalog(key)
    except Exception as e:
        cat = []
        if emit:
            emit("map_stage", msg=f"규칙 목록을 받지 못함 ({e}) — 후보 규칙 없이 분류", level="warn")
    cat_by = {c["rule"]: c for c in cat}
    rules_txt = "\n".join(f"- {c['rule']} — {c.get('name') or ''} · {c['count']}건 · {c.get('severity') or '?'}" for c in cat) or "- (열린 이슈 없음)"
    out = []
    for i, it in enumerate(items, 1):
        if cancel and cancel():
            break
        if emit:
            emit("map_item", i=i, n=len(items), adr=it["adr"], title=it["title"], state="start")
        t0 = time.time()
        seed = M.seed_for(it["no"], "demo")
        cands, topic = [], ""
        if cat:
            raw = M.chat(model, RULE_PROMPT.format(adr=it["adr"], title=it["title"], decision=it["decision"][:1200], rules=rules_txt), seed)
            try:
                t = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
                v = json.loads(t[t.find("{"):t.rfind("}") + 1])
                cands = [c for c in (v.get("후보") or []) if c in cat_by][:3]
                topic = str(v.get("주제", ""))[:80]
            except Exception:
                cands = []
        row = {"후보1 규칙": cands[0] if cands else None,
               "후보1 건수/심각도": f"{cat_by[cands[0]]['count']} / {cat_by[cands[0]].get('severity')}" if cands else None,
               "후보2 규칙": cands[1] if len(cands) > 1 else None, "후보3 규칙": cands[2] if len(cands) > 2 else None}
        import pandas as pd
        prompt = M.PROMPT.format(codebook=M.CODEBOOK, proj=j["source"], adr=it["adr"], title=it["title"][:120],
                                 decision=re.sub(r"<br\s*/?>", " ", it["decision"])[:1200], rules=M.rules_text(pd.Series(row)))
        rec = None
        for _ in range(3):
            rec = M.parse(M.chat(model, prompt, seed))
            if rec:
                break
        d = {**it, "rules": cands, "rule1": cands[0] if cands else None,
             "rule1_count": row["후보1 건수/심각도"], "topic": topic,
             "llm_label": (rec or {}).get("분류") or "AO", "llm_reason": (rec or {}).get("근거") or "(파싱 실패 → AO)",
             "final": None, "comment": "", "elapsed": round(time.time() - t0, 1)}
        out.append(d)
        if emit:
            emit("map_item", i=i, n=len(items), state="end", **{k: v for k, v in d.items() if k != "decision"})
    j["draft"] = {"items": out, "catalog": cat, "model": model, "at": _now(), "n_adr": len(items)}
    save(name, j)
    return out


def confirm_mapping(name: str, items: list[dict], run_id: str | None = None, adr_sha: str | None = None) -> dict:
    """연구자 확정: [{no, final, rule1, comment}] → project.json mapping (ghloop.mapping 과 같은 모양)."""
    j = load(name)
    draft = {d["no"]: d for d in (j.get("draft") or {}).get("items", [])}
    mp = []
    for x in items:
        d = draft.get(int(x["no"]), {})
        fin = str(x.get("final") or d.get("llm_label") or "AO").upper()
        if fin not in ("DM", "IM", "AO"):
            fin = "AO"
        mp.append({"no": int(x["no"]), "adr": d.get("adr") or f"ADR-{int(x['no']):03d}", "title": d.get("title", ""),
                   "decision": d.get("decision", ""), "rule1": (x.get("rule1") or d.get("rule1") or None),
                   "rule1_count": d.get("rule1_count"), "rule2": (d.get("rules") or [None, None])[1] if len(d.get("rules") or []) > 1 else None,
                   "rule3": (d.get("rules") or [None, None, None])[2] if len(d.get("rules") or []) > 2 else None,
                   "llm_label": d.get("llm_label"), "llm_reason": d.get("llm_reason"),
                   "final": fin, "comment": (x.get("comment") or "")[:300]})
    j["mapping"] = mp
    j["mapping_confirmed_at"] = _now()
    j["mapping_run_id"] = run_id
    j["mapping_adr_sha"] = adr_sha
    save(name, j)
    return j


def mapping(name: str) -> list[dict]:
    j = load(name)
    return list(j.get("mapping") or []) if j else []


# ── 입력 ADR (모드 B: 합의된 ADR 이 이미 있는 프로젝트) ─────────────────────
def adr_file(name: str) -> Path:
    return pdir(name) / "ADR_input.md"


def save_adr(name: str, text: str, filename: str = "") -> dict:
    """연구자가 올린 ADR 마크다운을 저장한다. 항목 머리(## ADR-001: …)가 하나도 없으면 거부."""
    j = load(name)
    if not j:
        raise KeyError(name)
    text = text.replace("\r\n", "\n")
    items = adr_items(text)
    if not items:
        raise ValueError("ADR 항목 머리(예: '## ADR-001: 제목')를 찾지 못했습니다 — 샘플 ADR 과 같은 서식이어야 합니다")
    import hashlib
    adr_file(name).write_text(text, encoding="utf-8")
    j["adr_input"] = {"file": filename or "ADR_input.md", "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                      "size": len(text), "n_items": len(items), "items": [{"adr": i["adr"], "title": i["title"]} for i in items],
                      "at": _now()}
    save(name, j)
    return j["adr_input"]


def adr_input(name: str) -> str | None:
    f = adr_file(name)
    j = load(name) or {}
    return f.read_text(encoding="utf-8") if f.exists() and j.get("adr_input") else None


def clear_adr(name: str) -> None:
    j = load(name)
    if j:
        j.pop("adr_input", None)
        save(name, j)
    f = adr_file(name)
    if f.exists():
        f.unlink()


def live_cfg(name: str) -> dict | None:
    """새 저장소의 라이브 개입(G6·G7) 설정 — 시연용 사본 자체가 데모 저장소다 (CI 분석)."""
    j = load(name)
    if not j:
        return None
    sn = j.get("sonar", {})
    if sn.get("status") not in ("ready", "analyzing") or not sn.get("setup_commit"):
        return None
    return {"repo": j["fork"], "branch": j.get("default_branch") or "main", "sonar_key": j["sonar_key"],
            "baseline_tree": sn.get("baseline_tree"), "analysis": "ci", "new": True}


def record_run(name: str, summary: dict) -> None:
    j = load(name)
    if j:
        j["last_run"] = {**summary, "at": _now()}
        save(name, j)
