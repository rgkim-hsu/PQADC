# -*- coding: utf-8 -*-
"""
ghloop.py — 탭 4: GitHub 저장소 → ADR 생성 → 판정 → 코드 개선 → SonarCloud 확인

제5장 제9절(RQ5) 폐쇄 루프를 한 프로젝트 단위로 끝까지 따라간다.

  G1 GitHub 수집      api.github.com 의 README(기본 브랜치)를 받아 git blob SHA 로
                      2026-07 수집본(rq3_inputs)과 같은지 확인하고 컨텍스트(앞 8,000자)를 만든다
  G2 ADR 생성         generate_rq5_b1_pool.py 의 PROMPT·seed_for 를 그대로 import 해
                      qwen3.5:9b 로 생성(LIVE) 하거나 RQ5 생성 풀 기록을 재생한다
  G3 신호 계측·분기   measure_signals·rule_validator 로 Q·S·C·hard 계측(W_ref 849),
                      RQ5 재산출 임계값으로 PQADC 결정 함수(control.next_action) 적용, D₁ = 반복 1
  G4 의미 검증        채택 ADR 의 규칙 적용 근거
  G5 정렬·처방 판정   RQ3a 매핑(IM/DM 항목 → 후보 규칙) → 사전 등록 대상 이슈, 블라인드 패널
                      P0~P3 연구자 판정(표 5-18), 개입 커밋이 인용한 ADR 결정 문장 대조 → 검토 승인
  G6 GitHub 코드 개선 개입 커밋(사전 등록 issue key·ADR 근거 포함)을 GitHub API 로 확인
  G7 SonarCloud 확인  분석 이력(기준선→개입→되돌림)과 BLOCKER+CRITICAL 추이, 이슈 현재 상태

온라인 조회는 공개 API 읽기 전용이며(인증 불필요), 실패하면 runs/online_cache.json →
data/gh/online_snapshot.json(2026-10-10 수집본) 순으로 대체하고 화면에 출처를 표시한다.

대상: RQ3 샘플 10개 프로젝트. RQ5 사전 등록 3개(HomeBlaze·PDD·moxer)는 G7까지, 나머지 7개는
정렬 대상 이슈(IM/DM 후보 규칙 ∩ BLOCKER·CRITICAL)가 없으므로 G5에서 사유와 함께 종료한다.
코드 개선은 '기록 확인'(실험 커밋·분석 이력) 또는 '라이브 실행'(livefix.py: 데모 저장소에
실제 커밋 → SonarCloud 재분석) 중 하나를 고른다.
"""
from __future__ import annotations

import base64
import difflib
import email.header
import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from functools import lru_cache

import pandas as pd

from . import calib, control, core, livefix, newproj, ollama, ontology, pipeline, sysinfo
from .config import CFG, DATA_DIR, RUNS_DIR

PROJECTS = ["HomeBlaze", "Plant-Disease-Detection", "Smart-Farm-moxer"]
OWNER = "rgkim-hsu"
GH, GHW, SC = "https://api.github.com", "https://github.com", "https://sonarcloud.io"
SONAR_METRICS = "violations,critical_violations,blocker_violations,cognitive_complexity"
STAGES = {1: "GitHub 수집", 2: "ADR 생성", 3: "신호 계측·분기", 4: "의미 검증",
          5: "정렬·처방 판정", 6: "GitHub 코드 개선", 7: "SonarCloud 확인"}
CTX_LIMIT = 8000           # generate_rq5_b1_pool.py: README[:8000]
GEN_OPTIONS = {"num_ctx": 16384, "num_predict": 4096}   # 같은 스크립트의 chat() 옵션


# ── 공개 API (읽기 전용) + 캐시 ─────────────────────────────────────────
_LOCK = threading.Lock()
CACHE = RUNS_DIR / "online_cache.json"
SNAPSHOT = DATA_DIR / "gh" / "online_snapshot.json"


def _read_json(p) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def u_repo(p): return f"{GH}/repos/{OWNER}/{p}"
def u_readme(p): return f"{GH}/repos/{OWNER}/{p}/readme"
def u_commit(p, sha): return f"{GH}/repos/{OWNER}/{p}/commits/{sha}"
def u_analyses(p): return f"{SC}/api/project_analyses/search?project={OWNER}_{p}&ps=50"
def u_history(p): return f"{SC}/api/measures/search_history?component={OWNER}_{p}&metrics={SONAR_METRICS}&ps=200"
def u_issues(p, keys): return f"{SC}/api/issues/search?issues={','.join(keys)}&ps=100"
def u_qg(p): return f"{SC}/api/qualitygates/project_status?projectKey={OWNER}_{p}"


def _http(url: str) -> tuple[int, str]:
    h = {"User-Agent": "sqa-demo"}
    if url.startswith(GH):
        h["Accept"] = "application/vnd.github+json"
        if CFG.get("github_token"):
            h["Authorization"] = f"Bearer {CFG['github_token']}"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=float(CFG.get("online_timeout_sec", 8))) as r:
        return r.status, r.read().decode("utf-8")


class Fetcher:
    """실행 1회 단위. 네트워크가 한 번 실패하면 그 실행에서는 더 기다리지 않고 기록으로 대체한다."""

    def __init__(self, online: bool):
        self.online = online
        self.down = False
        self.log: list[dict] = []

    def get(self, url: str) -> dict | None:
        rec = {"url": url}
        if self.online and not self.down:
            t0 = time.time()
            try:
                status, body = _http(url)
                data = json.loads(body)
                at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                with _LOCK:
                    c = _read_json(CACHE)
                    c[url] = {"fetched_at": at, "status": status, "body": body}
                    CACHE.parent.mkdir(parents=True, exist_ok=True)
                    CACHE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
                rec.update(source="live", fetched_at=at, ms=int(1000 * (time.time() - t0)))
                self.log.append(rec)
                return {"data": data, **rec}
            except urllib.error.HTTPError as e:
                limit = e.headers.get("X-RateLimit-Remaining") == "0" if e.headers else False
                rec["error"] = f"HTTP {e.code}" + (" (GitHub 비인증 한도 초과 — 1시간 뒤 복구, 또는 github_token 설정)" if limit else "")
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {e}"[:160]
                self.down = True
        for src, path in (("cache", CACHE), ("snapshot", SNAPSHOT)):
            c = _read_json(path).get(url)
            if c:
                rec.update(source=src, fetched_at=c["fetched_at"])
                self.log.append(rec)
                return {"data": json.loads(c["body"]), **rec}
        rec["source"] = "none"
        self.log.append(rec)
        return None


def capture_snapshot() -> dict:
    """시연 전 온라인 상태를 data/gh/online_snapshot.json 으로 고정 (scripts/capture_online.py)."""
    urls = []
    for p in PROJECTS:
        urls += [u_repo(p), u_readme(p)] + [u_commit(p, c) for c in commit_shas(p)]
        urls += [u_analyses(p), u_history(p), u_issues(p, [t["issue_key"] for t in targets(p)]), u_qg(p)]
    for p in all_projects():
        if p not in PROJECTS:
            urls += [u_repo(p), u_readme(p)] + ([u_rule_issues(p, im_rules(p))] if im_rules(p) else [])
    out, errs = {}, []
    for u in urls:
        try:
            status, body = _http(u)
            out[u] = {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": status, "body": body}
        except Exception as e:
            errs.append(f"{u} → {e}")
    if out:
        old = _read_json(SNAPSHOT)
        old.update(out)
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"saved": len(out), "errors": errs}


# ── 동결 자료 ────────────────────────────────────────────────────────────
def _csv(rel):
    return pd.read_csv(DATA_DIR / rel, encoding="utf-8-sig")


def blob_sha(b: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def universal_newlines(s: str) -> str:
    """Path.read_text() 와 같은 줄바꿈 정규화 (\\r\\n, \\r → \\n)."""
    return s.replace("\r\n", "\n").replace("\r", "\n")


@lru_cache(maxsize=None)
def collection_log() -> dict:
    p = DATA_DIR / "gh" / "collection_log.json"
    return {r["project"]: r for r in json.loads(p.read_text(encoding="utf-8"))} if p.exists() else {}


def snapshot_readme(p: str) -> bytes:
    if newproj.is_new(p):
        return newproj.readme(p)
    return (DATA_DIR / "gh" / "readme" / p / "README.md").read_bytes()


def all_projects() -> list[str]:
    """RQ3 수집 순서의 샘플 10개 (collection_log.json) + 새로 등록한 저장소(runs/new_projects)."""
    return (list(collection_log().keys()) or list(PROJECTS)) + newproj.names()


def is_new(p: str) -> bool:
    return newproj.is_new(p)


def is_rq5(p: str) -> bool:
    return p in PROJECTS


@lru_cache(maxsize=None)
def rq3_manifest() -> dict:
    """generate_rq3_adrs.py 대장 — 같은 프로젝트가 여러 줄이면 마지막(파일에 남은 생성)이 유효."""
    f = DATA_DIR / "gh" / "rq3_adrs" / "rq3_manifest.jsonl"
    out = {}
    if f.exists():
        for l in f.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                out[r["project"]] = r
    return out


def record(p: str, rep: int) -> dict | None:
    """실험 생성 기록: RQ5 3개는 RQ5 생성 풀(반복 5), 나머지는 RQ3 ADR(1회, 제5장 제6절 매핑 입력). 새 저장소는 기록 없음(LIVE 전용)."""
    if newproj.is_new(p):
        return None
    if is_rq5(p):
        f = DATA_DIR / "rq5" / "pool" / f"{p}_r{rep}_qwen_ADR.md"
        m = pool_manifest().get((p, rep))
        if not f.exists() or not m:
            return None
        return {"text": f.read_text(encoding="utf-8", errors="replace"), "seed": m["seed"], "sha": m["sha256"],
                "elapsed": m.get("elapsed_sec"), "at": m.get("timestamp"), "file": f.name, "source": "RQ5 생성 풀"}
    if rep != 1:
        return None
    f = DATA_DIR / "gh" / "rq3_adrs" / f"{p}_qwen_ADR.md"
    m = rq3_manifest().get(p)
    if not f.exists() or not m:
        return None
    return {"text": f.read_text(encoding="utf-8", errors="replace"), "seed": m["seed"], "sha": m["sha256"],
            "elapsed": m.get("elapsed_sec"), "at": m.get("timestamp"), "file": f.name, "source": "RQ3 ADR (제5장 제6절 매핑 입력)"}


def seed_of(p: str, rep: int, G) -> int:
    rec = record(p, rep)
    return int(rec["seed"]) if rec else G.seed_for(p, rep)


def sha_match(rec: dict | None, h: str) -> bool:
    return bool(rec) and bool(rec.get("sha")) and h.startswith(rec["sha"])


@lru_cache(maxsize=None)
def sample_meta() -> dict:
    return {r["project"]: r for r in core.thesis()["table_6_8"]["rows"]}


def im_rules(p: str) -> list[str]:
    return sorted({m["rule1"] for m in mapping(p) if m["final"] in ("DM", "IM") and m["rule1"] not in (None, "None")})


def u_rule_issues(p, rules): return f"{SC}/api/issues/search?componentKeys={OWNER}_{p}&rules={','.join(rules)}&resolved=false&ps=500"


@lru_cache(maxsize=None)
def bc_snapshot() -> dict:
    f = DATA_DIR / "gh" / "bc_issues_2026-07.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def derived_targets(p: str, fx) -> dict:
    """RQ5 사례가 아닌 프로젝트: IM/DM 후보 규칙 ∩ BLOCKER·CRITICAL (사전 등록 기준과 같은 절차)."""
    rules = im_rules(p)
    if newproj.is_new(p) and not mapping(p):
        return {"reason": "no_map", "rules": [], "targets": [], "ref": [], "source": None}
    if not rules:
        return {"reason": "no_im", "rules": [], "targets": [], "ref": [], "source": None}
    r = fx.get(u_rule_issues(p, rules))
    if not r and newproj.is_new(p):
        return {"reason": "no_sonar", "rules": rules, "targets": [], "ref": [], "source": None}
    if r:
        rows = [{"issue_key": i["key"], "rule": i["rule"], "severity": i["severity"], "file": i["component"].split(":", 1)[-1],
                 "line": i.get("line"), "message": i.get("message")} for i in r["data"].get("issues", [])]
        src, at = r["source"], r["fetched_at"]
    else:
        rows = [{"issue_key": i["key"], "rule": i["rule"], "severity": i["severity"], "file": i["component"].split(":", 1)[-1],
                 "line": int(float(i["line"])) if i.get("line") not in (None, "") else None, "message": i.get("message")}
                for i in bc_snapshot().get(p, {}).get("rows", []) if i["rule"] in rules]
        src, at = "snapshot_2026_07", None
    tg = sorted([x for x in rows if x["severity"] in ("BLOCKER", "CRITICAL")], key=lambda x: (x["file"], x["line"] or 0))
    by_rule = {}
    for m in mapping(p):
        if m["final"] in ("DM", "IM") and m.get("rule1") and m["rule1"] not in by_rule:
            by_rule[m["rule1"]] = m
    for i, t in enumerate(tg, 1):
        m = by_rule.get(t["rule"])
        t.update(issue_no=i, kind="대상", complexity=None,
                 adr=m["adr"] if m else None, adr_title=m.get("title") if m else None,
                 adr_basis=(m.get("decision") or "")[:600] if m else None)
    ref = [x for x in rows if x["severity"] not in ("BLOCKER", "CRITICAL")]
    return {"reason": "ok" if tg else "no_bc", "rules": rules, "targets": tg, "ref": ref, "source": src, "fetched_at": at}


@lru_cache(maxsize=None)
def pool_manifest() -> dict:
    p = DATA_DIR / "rq5" / "pool" / "rq5_b1_manifest.jsonl"
    out = {}
    if p.exists():
        for l in p.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                out[(r["project"], int(r["rep"]))] = r
    return out


@lru_cache(maxsize=None)
def w_ref_rq5() -> float:
    """RQ5 풀 단어 수 중앙값 (measure_signals.py 를 RQ5 풀에 실행했을 때의 W_ref = 849)."""
    return float(_csv("rq5/rq5_b1_signals.csv")["words"].median())


@lru_cache(maxsize=None)
def tau_rq5() -> dict:
    return core.trace_rq5(PROJECTS[0])["tau"]


@lru_cache(maxsize=None)
def _targets_all() -> pd.DataFrame:
    ir = _csv("rq5/rq5_intervention_results.csv")
    pre = _csv("rq5/rq5_target_issues_preregistered.csv")[["issue_key", "인지복잡도_원값", "미개입사유", "메시지"]]
    x = ir.merge(pre, on="issue_key", how="left")
    # build_rq5_judge_packets.target_issues(): 프로젝트별 (component, line) 정렬 → 판정지 issue_no
    x = x.sort_values(["프로젝트", "파일", "라인"]).reset_index(drop=True)
    x["issue_no"] = x.groupby("프로젝트").cumcount() + 1
    return x


def targets(p: str) -> list[dict]:
    x = _targets_all()
    x = x[x["프로젝트"] == p]
    out = []
    for r in x.itertuples(index=False):
        g = r._asdict()
        out.append({"issue_no": int(r.issue_no), "issue_key": r.issue_key, "rule": r.규칙, "severity": r.심각도,
                    "file": r.파일, "line": int(r.라인), "kind": r.구분, "verdict": r.판정,
                    "complexity": None if pd.isna(r.인지복잡도_원값) else int(r.인지복잡도_원값),
                    "before": int(r.before), "after": int(r.after),
                    "commit": None if pd.isna(r.커밋해시) else str(r.커밋해시),
                    "adr_basis": None if pd.isna(r.ADR_근거문장) else str(r.ADR_근거문장),
                    "note": None if pd.isna(r.비고) else str(r.비고),
                    "exclude_reason": None if pd.isna(r.미개입사유) else str(r.미개입사유),
                    "message": None if pd.isna(r.메시지) else str(r.메시지),
                    "new_in": g.get("신규유입_변경파일내"), "mapping_adr": r.ADR})
    return out


def commit_shas(p: str) -> list[str]:
    seen = []
    for t in targets(p):
        if t["commit"] and t["commit"] not in seen:
            seen.append(t["commit"])
    return seen


@lru_cache(maxsize=None)
def blind_key() -> pd.DataFrame:
    return _csv("rq5/rq5_blind_key.csv")


@lru_cache(maxsize=None)
def judgments() -> pd.DataFrame:
    return _csv("rq5/rq5_final_long.csv")


def item_for(p: str, rep: int) -> dict | None:
    k = blind_key()
    r = k[(k["프로젝트"] == p) & (k["rep"] == rep)]
    return None if r.empty else {"item_id": r.iloc[0]["item_id"], "arm": r.iloc[0]["팔"], "rep": int(rep)}


def item_judgments(item_id: str) -> dict:
    j = judgments()
    j = j[j["item_id"] == item_id]
    return {int(r["issue_no"]): {"P0": r["P0_최종"], "P1": r["P1_최종"], "P2": r["P2_최종"], "P3": r["P3_최종"],
                                 "unanimous": bool(r["만장일치"])} for _, r in j.iterrows()}


def arm_summary(p: str | None = None) -> list[dict]:
    j = judgments()
    if p:
        j = j[j["프로젝트"] == p]
    k = blind_key()
    out = []
    for arm in ("T", "B1-하단", "B1-전형"):
        g = j[j["팔"] == arm]
        row = {"arm": arm, "n": int(len(g)), **{d: int((g[f"{d}_최종"] == "예").sum()) for d in ("P0", "P1", "P2", "P3")}}
        if p:
            kk = k[(k["프로젝트"] == p) & (k["팔"] == arm)]
            row.update(item_id=kk.iloc[0]["item_id"], rep=int(kk.iloc[0]["rep"]))
        out.append(row)
    return out


def mapping(p: str) -> list[dict]:
    if newproj.is_new(p):      # 새 저장소는 확정할 때마다 바뀌므로 캐시하지 않는다
        return [{k: i.get(k) for k in ("no", "adr", "title", "decision", "rule1", "rule1_count", "final", "comment")}
                for i in newproj.mapping(p)]
    return _mapping_sample(p)


@lru_cache(maxsize=None)
def _mapping_sample(p: str) -> list[dict]:
    it = json.loads((DATA_DIR / "rq3" / "mapping_items.json").read_text(encoding="utf-8"))
    return [{k: i[k] for k in ("no", "adr", "title", "decision", "rule1", "rule1_count", "final", "comment")}
            for i in it if i["project"] == p]


def _mime(s: str) -> str:
    try:
        return str(email.header.make_header(email.header.decode_header(s)))
    except Exception:
        return s


@lru_cache(maxsize=None)
def patches(p: str) -> dict:
    """rq5_patches/<p>/*.patch → issue key 별 {subject, body, stat, diff}."""
    out = {}
    d = DATA_DIR / "gh" / "patches" / p
    if not d.exists():
        return out
    for f in sorted(d.glob("*.patch")):
        raw = f.read_text(encoding="utf-8", errors="replace")
        head, _, rest = raw.partition("\n\n")
        m = re.search(r"^Subject: (.*?)(?=^\S|\Z)", head + "\n", re.S | re.M)
        subj = _mime(" ".join(l.strip() for l in m.group(1).splitlines())) if m else f.name
        subj = re.sub(r"^\[PATCH[^\]]*\]\s*", "", subj)
        body, _, diff = rest.partition("\n---\n")
        stat, _, dd = diff.partition("\ndiff --git")
        rec = {"file": f.name, "subject": subj, "body": body.strip(), "stat": stat.strip(),
               "diff": ("diff --git" + dd) if dd else ""}
        for key in re.findall(r"AZ[0-9A-Za-z_-]{18}", subj):
            out[key] = rec
    return out


@lru_cache(maxsize=None)
def baseline_row(p: str) -> dict:
    b = _csv("rq5/rq5_baseline_commits.csv").set_index("project")
    return b.loc[p].to_dict() if p in b.index else {}


@lru_cache(maxsize=None)
def ledger(tag: str) -> dict:
    f = DATA_DIR / "rq5" / "snap" / f"ledger_{tag}.json"
    return json.loads(f.read_text(encoding="utf-8")).get("branch_meta", {}) if f.exists() else {}


# ── ADR 결정 문장 ────────────────────────────────────────────────────────
_DEC = re.compile(r"\|\s*\*\*결정\s*\(Decision\)\*\*\s*\|\s*(.*?)\s*\|\s*$", re.M)


def adr_decisions(text: str) -> dict[int, str]:
    out = {}
    parts = re.split(r"^##\s.*?ADR-(\d{3})", text, flags=re.M)
    for i in range(1, len(parts) - 1, 2):
        m = _DEC.search(parts[i + 1])
        if m:
            out[int(parts[i])] = m.group(1).strip()
    return out


def _norm_sent(s: str) -> str:
    """따옴표·공백·마크다운 강조(**·[ ])·말줄임표를 지운 비교용 문자열."""
    s = re.sub(r"[“”\"'`…\s\[\]*.]", "", s or "")
    return s


def basis_check(basis: str | None, text: str) -> dict | None:
    """커밋이 인용한 'Axx-ADR00n-결정-1 “…”' 문장이 채택 ADR 의 ADR-00n 결정 칸과 같은가."""
    if not basis:
        return None
    m = re.match(r"(A\d\d)-ADR(\d{3})-결정-(\d+)\s*(.*)", basis.strip())
    if not m:
        return None
    item, no, quote = m.group(1), int(m.group(2)), m.group(4)
    dec = adr_decisions(text).get(no)
    qn = _norm_sent(quote)
    if not dec:
        return {"item": item, "adr": no, "quote": quote, "decision": None, "ratio": 0.0, "contained": False, "level": "missing"}
    dn = _norm_sent(dec)
    parts = [x for x in re.split(r"…|\.\.\.", quote) if _norm_sent(x)]
    contained = all(_norm_sent(x) in dn for x in parts) if parts else False
    ratio = 1.0 if contained else difflib.SequenceMatcher(None, qn, dn).ratio()
    level = "same" if contained else ("near" if ratio >= 0.85 else "diff")
    return {"item": item, "adr": no, "quote": quote, "decision": dec, "ratio": round(ratio, 3),
            "contained": contained, "level": level}


# ── 개요 (탭 4 진입 시) ──────────────────────────────────────────────────
def overview() -> dict:
    t = core.thesis()["rq5_loop"]
    meta = sample_meta()
    out = []
    for p in all_projects():
        m = meta.get(p, {})
        row = {"project": p, "rq5": is_rq5(p), "lang": m.get("lang"), "kloc": m.get("kloc"), "issues": m.get("issues"),
               "bc_all": m.get("bc"), "IM": m.get("IM"), "AO": m.get("AO"), "im_rules": im_rules(p),
               "repo": f"{GHW}/{OWNER}/{p}", "sonar": f"{SC}/project/overview?id={OWNER}_{p}",
               "live": bool(livefix.live_cfg(p)), "record": "RQ5 생성 풀 ×5" if is_rq5(p) else "RQ3 ADR ×1"}
        if is_rq5(p):
            ts = targets(p)
            tr = core.trace_rq5(p)
            row.update(targets=len(ts), intervened=sum(x["kind"] == "개입" for x in ts),
                       resolved=sum(x["verdict"] == "해소" for x in ts), commits=len(commit_shas(p)),
                       record_path=tr["result"]["path"], record_chosen=tr["result"]["chosen"],
                       t_item=t["t_arm"][p], bc=t["project_bc"][p])
        elif newproj.is_new(p):
            j = newproj.load(p) or {}
            lr = j.get("last_run") or {}
            row.update(new=True, source=j.get("source"), source_url=j.get("source_url"), lang=j.get("language"),
                       kloc=round((j.get("sonar", {}).get("measures", {}).get("ncloc") or 0) / 1000, 1) or None,
                       bc_all=(j.get("sonar", {}).get("measures", {}).get("blocker_violations") or 0)
                              + (j.get("sonar", {}).get("measures", {}).get("critical_violations") or 0) if j.get("sonar", {}).get("measures") else None,
                       sonar=f"{SC}/project/overview?id={j.get('sonar_key')}", sonar_status=j.get("sonar", {}).get("status"),
                       sonar_reason=j.get("sonar", {}).get("reason") or j.get("sonar", {}).get("error"),
                       build_required=j.get("build_required"), mapped=bool(j.get("mapping")),
                       IM=sum(1 for m in j.get("mapping") or [] if m.get("final") in ("DM", "IM")) if j.get("mapping") else None,
                       AO=sum(1 for m in j.get("mapping") or [] if m.get("final") == "AO") if j.get("mapping") else None,
                       targets=lr.get("targets"), end_reason=lr.get("end_reason") or ("no_map" if not j.get("mapping") else "pending"),
                       last_run=lr, record="LIVE 전용 (실험 기록 없음)", added_at=j.get("added_at"),
                       adr_input=j.get("adr_input"), live_ready=bool(newproj.live_cfg(p)))
        else:
            bcs = [r for r in bc_snapshot().get(p, {}).get("rows", []) if r["rule"] in im_rules(p)]
            row.update(targets=len(bcs), end_reason="no_im" if not im_rules(p) else ("no_bc" if not bcs else "ok"))
        out.append(row)
    out.sort(key=lambda r: (not r["rq5"], bool(r.get("new"))))   # RQ5 사례 3개 → RQ3 샘플 → 새 저장소
    return {"projects": out, "tau": tau_rq5(), "w_ref": w_ref_rq5(), "model": CFG["models"]["qwen"],
            "thesis": t, "arms": arm_summary(), "token": bool(livefix.token())}


# ── 실행 ─────────────────────────────────────────────────────────────────
def start(project: str, gen_mode: str, online: bool, fix: str = "record", adr_src: str = "gen") -> pipeline.Run:
    if project not in all_projects():
        raise ValueError(f"알 수 없는 프로젝트: {project}")
    if gen_mode not in ("live", "pool"):
        raise ValueError("gen_mode")
    if fix not in ("record", "live"):
        raise ValueError("fix")
    if adr_src not in ("gen", "input"):
        raise ValueError("adr_src")
    if newproj.is_new(project):
        gen_mode = "live"                     # 새 저장소: 실험 기록이 없으므로 생성은 LIVE 만. 코드 개입(G6·G7)은 fix=live 일 때 시연용 사본에 수행
        if adr_src == "input" and not newproj.adr_input(project):
            raise ValueError("입력 ADR 이 없습니다 — 새 저장소 등록 패널에서 ADR 파일을 먼저 올리세요")
    else:
        adr_src = "gen"
    return pipeline.start(project, gen_mode, 1, "qwen", target=_execute, kind="github", online=bool(online), fix=fix, adr_src=adr_src)


def _stage(run, n, state, **kw):
    run.emit("stage", n=n, name=STAGES[n], state=state, **kw)


def _gate(run, kind: str, **payload) -> dict:
    """검토 관문. 같은 실행에서 여러 번 쓸 수 있도록 매번 초기화한다."""
    run.review = None
    run.review_event.clear()
    run.emit("queue", kind=kind, **payload)
    run.review_event.wait(timeout=1800)
    rv = run.review or {"decision": "timeout", "note": ""}
    run.emit("reviewed", kind=kind, **{k: v for k, v in rv.items() if k != "data"}, data=rv.get("data"))
    return rv


def tab2_fingerprint() -> dict:
    G = core.mod("generate_rq5_b1_pool")
    return calib.tab2_fingerprint(G.PROMPT, {"think": False, **GEN_OPTIONS}, CTX_LIMIT)


def tab2_calib(mode: str, adr_src: str = "gen") -> dict:
    """탭 2 판정 임계값과 그 출처 (calib.select_tab2). 실험 기록 재생과 모드 B(입력 ADR)는 항상 논문 기준,
    LIVE 생성은 실행 환경·생성 조건이 일치하는 탭 2 보정 프로파일(scripts/calibrate_tab2.py)이 있을 때만 그 값을 쓴다."""
    live = mode == "live" and adr_src == "gen"
    return calib.select_tab2("live" if live else "pool", tau_rq5(), w_ref_rq5(), tab2_fingerprint())


def _execute(run):
    run.calib = tab2_calib(run.mode, run.extra.get("adr_src", "gen"))
    online = run.extra.get("online", True)
    fx = Fetcher(online)
    run.fx = fx
    p = run.doc
    tau = run.calib["tau"]
    G = core.mod("generate_rq5_b1_pool")
    run.emit("meta", run_id=run.id, kind="github", doc=p, project=p, mode=run.mode, online=online,
             fix=run.extra.get("fix", "record"), rq5=is_rq5(p), new=is_new(p), adr_src=run.extra.get("adr_src", "gen"),
             m_default="qwen", model=CFG["models"]["qwen"], tau=tau, w_ref=run.calib["w_ref"],
             calib={k: run.calib.get(k) for k in ("name", "label", "env_match", "note", "reproduced")},
             scripts=core.script_info(), gpu=sysinfo.gpu(), rq5_model=G.MODEL)
    stop = threading.Event()
    threading.Thread(target=pipeline._gpu_sampler, args=(run, stop), daemon=True).start()
    try:
        _inner(run, fx, p, tau, G)
    finally:
        stop.set()
        run.emit("online_log", log=fx.log)


def _skip(run, ns, msg):
    for n in ns:
        _stage(run, n, "start")
        run.emit("info", msg=f"{STAGES[n]}: {msg}")
        _stage(run, n, "end", skipped=True)


def _inner(run, fx: Fetcher, p: str, tau: dict, G):
    rq5 = is_rq5(p)
    # ── G1 GitHub 수집 ──────────────────────────────────────────────
    _stage(run, 1, "start")
    snap = snapshot_readme(p)
    snap_sha = blob_sha(snap)
    repo = fx.get(u_repo(p))
    rd = fx.get(u_readme(p))
    src_bytes, src = snap, "snapshot_file"
    gh = None
    if rd:
        content = base64.b64decode(rd["data"].get("content", ""))
        gh = {"sha": rd["data"].get("sha"), "size": rd["data"].get("size"), "path": rd["data"].get("path"),
              "html_url": rd["data"].get("html_url"), "computed_sha": blob_sha(content),
              "source": rd["source"], "fetched_at": rd["fetched_at"], "error": next((l.get("error") for l in fx.log if l["url"] == u_readme(p) and l.get("error")), None)}
        src_bytes, src = content, rd["source"]
    text = universal_newlines(src_bytes.decode("utf-8", errors="replace"))
    ctx = text[:CTX_LIMIT]
    r = repo["data"] if repo else {}
    run.emit("gh_repo", project=p,
             repo={"full_name": r.get("full_name") or f"{OWNER}/{p}", "html_url": r.get("html_url") or f"{GHW}/{OWNER}/{p}",
                   "parent": (r.get("parent") or {}).get("full_name"), "fork": r.get("fork"),
                   "default_branch": r.get("default_branch"), "language": r.get("language"),
                   "pushed_at": r.get("pushed_at"), "source": repo["source"] if repo else "none",
                   "fetched_at": repo["fetched_at"] if repo else None},
             readme=gh, snapshot={"sha": snap_sha, "size": len(snap),
                                  "collected": f"{(newproj.load(p) or {}).get('added_at', '')[:16]} 등록 때 수집" if is_new(p) else "2026-07 (rq3_inputs)",
                                  "chars_logged": collection_log().get(p, {}).get("chars"),
                                  "branch": collection_log().get(p, {}).get("branch")},
             same_as_experiment=(gh is not None and gh["sha"] == snap_sha) or gh is None,
             context_source=src, chars=len(text), ctx_chars=len(ctx), truncated=len(text) > CTX_LIMIT,
             preview=ctx[:700])
    _stage(run, 1, "end")

    # ── G2·G3 (모드 B) 입력 ADR — 생성·통제 분기 없이 신호만 계측 ─────────────
    if run.extra.get("adr_src", "gen") == "gen":
        st, texts, gen_count = _gen_control(run, p, ctx, snap, tau, G, rq5)
    else:
        st, texts, gen_count = _adr_input(run, p, tau)
    _stage(run, 3, "end", path=st.done["path"])

    # ── G4 의미 검증 ────────────────────────────────────────────────
    _stage(run, 4, "start")
    chosen = st.done["chosen"]
    sig = run.cands[chosen]["signals"]
    run.emit("semantic", cand=chosen, C=sig["C"], hard=sig["hard"], n_applicable=sig["n_applicable"],
             n_valid=sig["n_valid"], rules=sig["rules_applied"], ruleset="v1.0 (13개: 존재 6·관계 3·제약 4, hard 2)")
    _stage(run, 4, "end")
    _align_and_fix(run, fx, p, st, texts, chosen, sig, gen_count, rq5)


def _adr_input(run, p: str, tau: dict):
    """모드 B: 연구자가 올린(합의된) ADR 을 그대로 채택 — 생성 후보 선택 규칙(Q·S·V·τ)은 적용 대상이 아니다."""
    j = newproj.load(p) or {}
    ai = j.get("adr_input") or {}
    text = newproj.adr_input(p) or ""
    cid = "input"
    _stage(run, 2, "start", cand=cid)
    items = newproj.adr_items(text)
    run.emit("adr_input", cand=cid, file=ai.get("file"), sha256=(ai.get("sha256") or "")[:16], chars=len(text),
             n_items=len(items), items=[{"adr": i["adr"], "title": i["title"]} for i in items], at=ai.get("at"),
             preview=text[:600])
    run.emit("gen_start", cand=cid, family="input", model="(입력 ADR)", seed=None, source="input", file=ai.get("file"))
    run.emit("token", cand=cid, text=text)
    run.emit("gen_end", cand=cid, chars=len(text), elapsed=None, source="input")
    _stage(run, 2, "end", cand=cid)
    _stage(run, 3, "start", cand=cid)
    sig = pipeline.measure(text, w_ref=run.calib["w_ref"])
    c = {"id": cid, "family": "input", "rep": 0, **{k: sig[k] for k in ("Q", "S", "C", "hard")}}
    c["P"] = control.P(c)
    c["sha"] = hashlib.sha256(text.encode()).hexdigest()
    run.cands[cid] = {**c, "signals": sig}
    run.emit("signals", cand=cid, family="input", rep=0, P=c["P"], acc=control.acc_detail(c, tau), input=True,
             **{k: v for k, v in sig.items() if k != "rules_applied"})
    st = control.State(tau=tau)
    st.cands = [c]
    st.steps = [{"kind": "input", "msg": "입력 ADR 1건 — 생성 후보가 아니므로 Acc(D)·재시도·앙상블 분기를 적용하지 않음 (Q·S 는 참고값, C·hard 는 G4 로)"}]
    st.done = {"path": "input", "chosen": cid, "calls": 0, "escalated": False,
               "reason": "합의된 ADR 입력 — 통제 분기 생략, 정렬·처방 판정(G5)으로"}
    run.emit("decision", step=st.steps[-1], action="final", result=st.done, calls=0, generated=0, steps=st.steps, engine_check=None)
    return st, {cid: text}, 0


def _gen_control(run, p: str, ctx: str, snap: bytes, tau: dict, G, rq5: bool):
    # ── G2·G3 생성 ↔ 신호 계측·분기 ──────────────────────────────────
    prompt = G.PROMPT.format(n=G.N_DECISIONS, name=p, context=ctx)
    exp_prompt = G.PROMPT.format(n=G.N_DECISIONS, name=p,
                                 context=universal_newlines(snap.decode("utf-8", errors="replace"))[:CTX_LIMIT])
    run.emit("gh_prompt", chars=len(prompt), sha256=hashlib.sha256(prompt.encode()).hexdigest()[:16],
             same_as_experiment=prompt == exp_prompt, n_decisions=G.N_DECISIONS,
             options={"think": False, **GEN_OPTIONS}, head=prompt[:420],
             record_source="RQ5 생성 풀 (반복 5, seed 사전 등록)" if rq5 else "RQ3 ADR (1회 생성, 대장 seed) — 재시도는 RQ5 seed 규칙")
    st = control.State(tau=tau)
    texts: dict[str, str] = {}
    gen_count = 0

    def generate(family: str, rep: int) -> dict:
        nonlocal gen_count
        cid = f"{family}·r{rep}"
        _stage(run, 2, "start", cand=cid)
        seed = seed_of(p, rep, G) if family == "qwen" else G.seed_for(p, rep)
        rec = record(p, rep) if family == "qwen" else None
        if run.mode == "live":
            text = _gen_live(run, family, cid, prompt, seed)
        else:
            text = _gen_pool(run, p, rep, cid)
        gen_count += 1
        h = hashlib.sha256(text.encode()).hexdigest()
        run.emit("gh_gen_check", cand=cid, sha256=h[:16], recorded_sha=(rec or {}).get("sha", "")[:16] or None,
                 match=sha_match(rec, h), recorded_elapsed=(rec or {}).get("elapsed"),
                 recorded_at=(rec or {}).get("at"), seed=seed, record_source=(rec or {}).get("source"))
        _stage(run, 2, "end", cand=cid)
        _stage(run, 3, "start", cand=cid)
        sig = pipeline.measure(text, w_ref=run.calib["w_ref"])
        c = {"id": cid, "family": family, "rep": rep, **{k: sig[k] for k in ("Q", "S", "C", "hard")}}
        c["P"] = control.P(c)
        c["sha"] = h
        texts[cid] = text
        run.cands[cid] = {**c, "signals": sig}
        run.emit("signals", cand=cid, family=family, rep=rep, P=c["P"], acc=control.acc_detail(c, tau),
                 **{k: v for k, v in sig.items() if k != "rules_applied"})
        _stage(run, 3, "end", cand=cid)
        return c

    while True:
        if run.cancel:
            raise RuntimeError("사용자 중단")
        a = control.next_action(st)
        if a == "done":
            break
        if a == "generate":
            idx = len(st.cands)
            if run.mode == "pool" and record(p, idx + 1) is None:
                st.steps.append({"kind": "escalate", "msg": f"재시도 기록 없음 (RQ3 ADR 은 1회 생성) → 상향 위임 · LIVE 에서는 반복 {idx + 1} 을 생성"})
                best = max(st.cands, key=control.P)
                st.done = {"path": "escalate", "chosen": best["id"], "calls": len(st.cands),
                           "escalated": True, "reason": "실험 기록에 재시도 후보 없음"}
                break
            if idx > 0:
                run.emit("decision", step=st.steps[-1] if st.steps else None, action="retry")
            st.cands.append(generate("qwen", idx + 1))      # D₁ = 반복 1, 재시도 = 반복 2·3 (부록 7)
            continue
        if a == "ensemble":
            if run.mode == "live":
                run.emit("decision", step=st.steps[-1], action="ensemble",
                         msg="V > τ_V → 이질 계열 앙상블 (Gemma·Ministral 추가 생성)")
                st.members = [st.cands[0]] + [generate(fam, 1) for fam in ("gemma", "ministral")]
            else:
                st.steps.append({"kind": "ensemble", "ok": False,
                                 "msg": "V > τ_V 이나 실험 생성 기록은 단일 계열 → Escalate"})
                best = max(st.cands, key=control.P)
                st.done = {"path": "escalate", "chosen": best["id"], "calls": 1 + control.R_MAX,
                           "escalated": True, "reason": "앙상블 구성원 없음"}
    check = None
    if run.mode == "pool" and rq5:
        ref = core.trace_rq5(p)["result"]
        check = {"path": ref["path"], "chosen": ref["chosen"], "calls": ref["calls"],
                 "match": ref["path"] == st.done["path"] and ref["chosen"] == st.done["chosen"]
                 and ref["calls"] == st.done["calls"]}
    run.emit("decision", step=st.steps[-1] if st.steps else None, action="final", result=st.done,
             calls=st.done["calls"], generated=gen_count, steps=st.steps, engine_check=check)
    return st, texts, gen_count


def _align_and_fix(run, fx: Fetcher, p: str, st, texts: dict, chosen: str, sig: dict, gen_count: int, rq5: bool):
    # ── G5 정렬·처방 판정 ───────────────────────────────────────────
    _stage(run, 5, "start")
    ctext = texts[chosen]
    chosen_rep = run.cands[chosen]["rep"]
    rec = record(p, chosen_rep) if run.cands[chosen]["family"] == "qwen" else None
    identical = sha_match(rec, run.cands[chosen]["sha"])
    decisions = adr_decisions(ctext)
    if rq5:
        item = item_for(p, chosen_rep) if identical else None
        t_item = core.thesis()["rq5_loop"]["t_arm"][p]
        judg = item_judgments(item["item_id"]) if item else {}
        t_judg = item_judgments(t_item)
        ts = targets(p)
        rows = []
        for t in ts:
            bc = basis_check(t["adr_basis"], ctext) if t["kind"] == "개입" else None
            rows.append({**t, "judged": judg.get(t["issue_no"]), "t_judged": t_judg.get(t["issue_no"]), "basis": bc})
        run.emit("gh_align", project=p, rq5=True, mapping=mapping(p), rules=im_rules(p), severities=["BLOCKER", "CRITICAL"],
                 issues=rows, chosen=chosen, chosen_rep=chosen_rep, identical=identical, item=item, t_item=t_item,
                 is_t_arm=bool(item) and item["arm"] == "T", arms=arm_summary(p), arms_all=arm_summary(),
                 decisions={str(k): v for k, v in decisions.items()},
                 counts={"targets": len(ts), "intervene": sum(t["kind"] == "개입" for t in ts)})
    else:
        if is_new(p):
            # 새 저장소: 제5장 제6절 매핑 워크시트가 없으므로 원 패널 스크립트로 초안 → 연구자 확정 관문
            nj = newproj.load(p) or {}
            cur_sha = run.cands[chosen]["sha"]
            if not mapping(p) or nj.get("mapping_adr_sha") != cur_sha:
                run.emit("info", msg=("정렬 초안: 채택 ADR 항목별 후보 규칙(SonarCloud 열린 규칙) → 코드북(부록 2) DM/IM/AO — 원 run_rq3_coding_panel.py 의 프롬프트"
                                      + (" · 이전 확정 정렬은 다른 ADR 본문(sha256 불일치)의 것이라 다시 초안을 만듭니다" if mapping(p) else "")))
                draft = newproj.draft_mapping(p, ctext, emit=lambda t, **k: run.emit(t, **k), cancel=lambda: run.cancel)
                rv = _gate(run, "mapping", cand=chosen, project=p, items=draft, catalog=(newproj.load(p).get("draft") or {}).get("catalog", []),
                           status="정렬 확정 대기 — 항목별 최종 분류(DM/IM/AO)와 후보1 규칙을 확인·수정하고 승인하면 사전 등록 기준을 판정합니다",
                           llm_ok=sysinfo.ollama().get("ok", False))
                if rv["decision"] in ("reject", "cancel"):
                    _skip(run, (5, 6, 7), "정렬 확정 반려로 건너뜀")
                    _save(run, st, texts, rv, chosen)
                    return
                newproj.confirm_mapping(p, (rv.get("data") or {}).get("mapping") or [], run_id=run.id, adr_sha=cur_sha)
                run.emit("info", msg=f"정렬 확정 저장: IM/DM {sum(1 for m in mapping(p) if m['final'] in ('DM', 'IM'))} · AO {sum(1 for m in mapping(p) if m['final'] == 'AO')}")
        dt = derived_targets(p, fx)
        rows = [{**t, "judged": None, "t_judged": None, "basis": None} for t in dt["targets"]]
        run.emit("gh_align", project=p, rq5=False, new=is_new(p), mapping=mapping(p), rules=dt["rules"], severities=["BLOCKER", "CRITICAL"],
                 issues=rows, ref_issues=dt["ref"][:40], ref_total=len(dt["ref"]), end_reason=dt["reason"],
                 source=dt["source"], fetched_at=dt.get("fetched_at"),
                 chosen=chosen, chosen_rep=chosen_rep, identical=identical,
                 record_source=(rec or {}).get("source"), decisions={str(k): v for k, v in decisions.items()},
                 counts={"targets": len(rows), "intervene": 0}, sample=sample_meta().get(p))
        item, t_item = None, None
        end_reason = dt["reason"]

    # 판정 관문: P0~P3 판정과 개입 대상·코드 개선 방식 선택
    new = is_new(p)
    live_st = livefix.status(p) if ((rq5 or new) and run.extra.get("fix") == "live") else None
    if live_st:
        run.emit("live_status", **live_st)
    has_patch = set(patches(p).keys()) if rq5 else set()
    gate_issues = [{"issue_no": t["issue_no"], "issue_key": t["issue_key"], "file": t["file"], "line": t["line"],
                    "rule": t["rule"], "severity": t["severity"], "complexity": t.get("complexity"),
                    "message": t.get("message"),
                    "prefill": t.get("judged"), "prefill_src": (item or {}).get("item_id") if t.get("judged") else None,
                    "adr_basis": t.get("adr_basis"), "adr": t.get("adr"),
                    "intervene": bool(rq5 and t.get("commit")), "has_patch": (t["issue_key"] in has_patch) or new}
                   for t in rows]
    rv = _gate(run, "judgment", cand=chosen, path=st.done["path"], escalated=st.done["escalated"], rq5=rq5, new=new,
               status=("판정·처방 승인 대기 — P0~P3 판정과 개입 대상을 확인하고 승인하면 코드 개선으로 진행" if rows and (rq5 or new) else
                       "판정 저장 대기 — P0~P3 판정을 기록하고 마칩니다 (RQ3 샘플은 코드 개입 없음)" if rows else
                       "정렬 대상 이슈 없음 — 확인하면 이 프로젝트의 루프를 여기서 마칩니다"),
               issues=gate_issues, fix=run.extra.get("fix", "record"),
               live_ready=bool(live_st and live_st.get("ready")), live_configured=bool(livefix.live_cfg(p)),
               llm_ok=sysinfo.ollama().get("ok", False))
    data = rv.get("data") or {}
    judged = data.get("judgments") or {}
    if judged:
        cnt = {k: sum(1 for v in judged.values() if (v or {}).get(k) == "예") for k in ("P0", "P1", "P2", "P3")}
        run.emit("gh_judged", n=len(judged), counts=cnt, intervene=data.get("intervene") or [])
    _stage(run, 5, "end")
    if rv["decision"] in ("reject", "cancel"):
        _skip(run, (6, 7), f"처방 {'반려' if rv['decision'] == 'reject' else '중단'}로 건너뜀")
        _save(run, st, texts, rv, chosen)
        return
    fix = data.get("fix") or run.extra.get("fix", "record")
    if new and end_reason == "ok" and fix == "live":
        _live(run, p, ctext, rows, data, None, chosen)
        newproj.record_run(p, {"run_id": run.id, "path": st.done["path"], "chosen": chosen, "end_reason": "ok",
                               "adr_src": run.extra.get("adr_src", "gen"),
                               "targets": len(rows), "rules": dt["rules"], "review": rv["decision"],
                               "C": sig["C"], "n_valid": sig["n_valid"], "n_applicable": sig["n_applicable"], "hard": sig["hard"],
                               "IM": sum(1 for m in mapping(p) if m["final"] in ("DM", "IM")), "AO": sum(1 for m in mapping(p) if m["final"] == "AO"),
                               "intervene": len(data.get("intervene") or []), "live": getattr(run, "live_summary", None)})
        _save(run, st, texts, rv, chosen)
        return
    if not rq5:
        why = {"no_im": "IM/DM 정렬 항목이 없어(전부 AO) 정적 분석 이슈로 이어지는 처방이 없음",
               "no_bc": "IM 항목의 후보 규칙에 BLOCKER·CRITICAL 이슈가 없어 사전 등록 기준(제5장 제9절 1항) 미충족",
               "no_map": "정렬이 확정되지 않아 판정할 수 없음",
               "no_sonar": "SonarCloud 분석 결과를 조회하지 못함 — 시연용 사본의 분석 등록(탭 2 새 저장소 등록 상태) 확인",
               "ok": ("사전 등록 기준 충족 — 코드 개입(G6)·재분석(G7) 은 '코드 개선: 라이브 실행' 을 고르고 개입 대상을 선택했을 때 시연용 사본에 수행"
                      if is_new(p) else "사전 등록 사례(RQ5 3개)가 아니어서 코드 개입·재분석은 수행하지 않음")}[end_reason]
        _skip(run, (6, 7), why)
        if is_new(p):
            newproj.record_run(p, {"run_id": run.id, "path": st.done["path"], "chosen": chosen, "end_reason": end_reason,
                                   "adr_src": run.extra.get("adr_src", "gen"),
                                   "targets": len(rows), "rules": dt["rules"], "review": rv["decision"],
                                   "C": sig["C"], "n_valid": sig["n_valid"], "n_applicable": sig["n_applicable"], "hard": sig["hard"],
                                   "IM": sum(1 for m in mapping(p) if m["final"] in ("DM", "IM")), "AO": sum(1 for m in mapping(p) if m["final"] == "AO")})
        _save(run, st, texts, rv, chosen)
        return

    if fix == "live":
        _live(run, p, ctext, rows, data, t_item, chosen)
        _save(run, st, texts, rv, chosen)
        return

    # ── G6 GitHub 코드 개선 (기록 확인) ─────────────────────────────
    ts = targets(p)
    _stage(run, 6, "start")
    pt = patches(p)
    commits = []
    for sha7 in commit_shas(p):
        cm = fx.get(u_commit(p, sha7))
        issues = [t for t in ts if t["commit"] == sha7]
        pat = next((pt[t["issue_key"]] for t in issues if t["issue_key"] in pt), None)
        d = cm["data"] if cm else {}
        msg = (d.get("commit") or {}).get("message", "") if d else ""
        title = msg.splitlines()[0] if msg else (pat or {}).get("subject", "")
        keys_in_title = re.findall(r"AZ[0-9A-Za-z_-]{18}", title)
        item_in_title = re.search(r"\((A\d\d)-ADR\d{3}", title)
        files = [{"filename": x.get("filename"), "additions": x.get("additions"), "deletions": x.get("deletions"),
                  "patch": (x.get("patch") or "")[:6000]} for x in d.get("files", [])] if d else []
        commits.append({
            "sha7": sha7, "sha": d.get("sha"), "html_url": d.get("html_url") or f"{GHW}/{OWNER}/{p}/commit/{sha7}",
            "title": title, "message": msg or (pat or {}).get("body", ""),
            "date": (d.get("commit") or {}).get("author", {}).get("date") if d else None,
            "author": (d.get("commit") or {}).get("author", {}).get("name") if d else None,
            "stats": d.get("stats"), "files": files, "source": cm["source"] if cm else "none",
            "fetched_at": cm["fetched_at"] if cm else None,
            "patch_stat": (pat or {}).get("stat"), "patch_diff": (pat or {}).get("diff", "")[:8000] if not files else "",
            "issues": [{"issue_no": t["issue_no"], "issue_key": t["issue_key"], "file": t["file"], "line": t["line"],
                        "complexity": t["complexity"]} for t in issues],
            "checks": {"issue_keys_in_title": all(t["issue_key"] in keys_in_title for t in issues),
                       "t_item_in_title": bool(item_in_title) and item_in_title.group(1) == t_item}})
    skipped = [{"issue_no": t["issue_no"], "issue_key": t["issue_key"], "file": t["file"], "line": t["line"],
                "note": t["note"]} for t in ts if t["kind"] == "개입" and not t["commit"]]
    run.emit("gh_commits", project=p, commits=commits, not_committed=skipped,
             branches={"baseline": core.thesis()["rq5_loop"]["baseline"][p],
                       "intervention": core.thesis()["rq5_loop"]["intervention"][p],
                       "revert": core.thesis()["rq5_loop"]["revert"][p]},
             repo_url=f"{GHW}/{OWNER}/{p}")
    _stage(run, 6, "end")

    # ── G7 SonarCloud 확인 (기록) ──────────────────────────────────
    _stage(run, 7, "start")
    run.emit("gh_sonar", **sonar_view(p, fx))
    _stage(run, 7, "end")
    _save(run, st, texts, rv, chosen)


# ── 라이브 코드 개선 (데모 저장소) ───────────────────────────────────────
def _live(run, p: str, ctext: str, rows: list[dict], data: dict, t_item: str, chosen: str):
    _stage(run, 6, "start")
    c = livefix.live_cfg(p)
    if not c or not livefix.token():
        run.emit("info", msg="라이브 실행 불가: 데모 저장소 설정(live_repos) 또는 github_token 이 없습니다 — README '라이브 준비' 참고")
        _stage(run, 6, "end", skipped=True)
        _skip(run, (7,), "라이브 준비 미완료")
        return
    key = c["sonar_key"]
    new = bool(c.get("new"))
    repo = livefix.Repo(c["repo"], c["branch"])
    sel_keys = data.get("intervene") or [t["issue_key"] for t in rows if t.get("commit")]
    sel = [t for t in rows if t["issue_key"] in sel_keys]
    if not sel:
        run.emit("info", msg="개입 대상으로 고른 이슈가 없어 코드 개선을 건너뜁니다")
        _stage(run, 6, "end", skipped=True)
        _skip(run, (7,), "개입 대상 없음")
        return
    if not c.get("baseline_tree"):
        run.emit("info", msg="라이브 실행 불가: 기준선 tree 를 확인하지 못했습니다 (되돌릴 기준이 없음) — 등록 상태(설정 커밋)와 GitHub 연결을 확인한 뒤 다시 실행하세요")
        _stage(run, 6, "end", skipped=True)
        _skip(run, (7,), "기준선 미확인")
        return
    # 1) 기준선 상태로
    head = repo.head()
    if repo.tree_of(head) != c["baseline_tree"]:
        r = livefix.restore(p, f"(실행 {run.id} 시작 전)")
        run.emit("live_restore", **r, reason="이전 시연 변경이 남아 있어 기준선으로 되돌림")
        head = r["head"]
    an = livefix.sc_analyses(key)
    base_an = an[0] if an and (an[0].get("revision") or "") == head else None
    if not base_an:
        run.emit("live_wait", phase="baseline", sha=head[:7], elapsed=0)
        base_an = livefix.wait_analysis(key, head, tick=lambda **k: run.emit("live_wait", phase="baseline", sha=head[:7], **k),
                                        cancel=lambda: run.cancel, repo=repo)
        if not base_an:
            run.emit("info", msg="기준선 분석을 기다리다 중단되었습니다 (시간 초과 또는 사용자 중단)")
            _stage(run, 6, "end")
            return
    before = {"measures": livefix.sc_measures(key), "open_bc": livefix.sc_open_bc(key), "analysis": base_an}
    # 대상 이슈를 데모 프로젝트의 이슈 키로 매핑 (규칙·파일·라인)
    mapped = []
    for t in sel:
        cand = [i for i in before["open_bc"] if i["key"] == t["issue_key"]] if new else []
        if not cand:
            cand = [i for i in before["open_bc"] if i["rule"] == t["rule"] and i["file"] == t["file"]]
        hit = min(cand, key=lambda i: abs((i["line"] or 0) - (t["line"] or 0))) if cand else None
        mapped.append({"issue_no": t["issue_no"], "issue_key": t["issue_key"], "file": t["file"], "line": t["line"],
                       "rule": t["rule"], "live_key": hit["key"] if hit else None, "live_line": hit["line"] if hit else None,
                       "recorded_verdict": t.get("verdict")})
    run.emit("live_before", new=new, head=head, analysis={"date": base_an["date"], "revision": (base_an.get("revision") or "")[:7]},
             bc=before["measures"].get("blocker_violations", 0) + before["measures"].get("critical_violations", 0),
             measures=before["measures"], targets=mapped, repo=c["repo"], sonar_key=key,
             sonar_url=f"{SC}/project/overview?id={key}", repo_url=f"{GHW}/{c['repo']}")
    # 2) 수정안
    read_cache: dict[str, bytes] = {}

    def read(path):
        if path not in read_cache:
            read_cache[path] = repo.file(path, head)
        return read_cache[path]

    patch_src = "llm" if new else (data.get("patch") or "verified")
    try:
        if new:
            # 새 저장소: 검증 패치가 없으므로 이슈 행을 감싸는 함수/블록 구간을 범위로 로컬 LLM 수정안 (파일별로 묶음)
            files, orig, checks, raws = {}, {}, {}, []
            by_file: dict[str, list[dict]] = {}
            for t in sel:
                by_file.setdefault(t["file"], []).append(t)
            for path, gi in by_file.items():
                decision = next((t.get("adr_basis") for t in gi if t.get("adr_basis")), "") or ""
                cur = lambda pth: files.get(pth) or read(pth)
                ch = livefix.llm_change_span([{"issue_key": t["issue_key"], "rule": t["rule"], "message": t.get("message"),
                                               "file": t["file"], "line": t["line"]} for t in gi], decision, cur,
                                             emit=lambda **k: run.emit("live_llm", group=path, **k), cancel=lambda: run.cancel)
                for pth, b in ch["files"].items():
                    orig.setdefault(pth, ch["orig"][pth])
                    files[pth] = b
                checks.update(ch["checks"])
                raws += ch["raw"]
            unchanged = [k for k in files if files[k] == orig[k]]
            for k in unchanged:                       # LLM 이 구간을 그대로 돌려준 파일은 커밋에서 뺀다
                files.pop(k); orig.pop(k); checks.pop(k, None)
            if not files:
                raise ValueError("로컬 LLM 수정안이 원본과 같아 바꿀 파일이 없습니다 — 다른 개입 대상을 고르거나 다시 실행하세요")
            change = {"source": "llm", "model": CFG["models"]["qwen"], "files": files, "orig": orig, "checks": checks,
                      "raw": raws, "diff": "\n".join(livefix.unified(k, orig[k], files[k]) for k in files), "patches": [],
                      "spans": [{"path": x["path"], "start": x["start"], "end": x["end"], "unchanged": x["path"] in unchanged} for x in raws]}
        elif patch_src == "llm":
            files, orig, checks, raws = {}, {}, {}, []
            groups = [x for x in livefix.patches_for(p) if set(x["keys"]) & set(sel_keys)]
            for g in groups:
                gi = [t for t in sel if t["issue_key"] in g["keys"]]
                basis = basis_check(gi[0].get("adr_basis"), ctext) if gi[0].get("adr_basis") else None
                decision = (basis or {}).get("decision") or (gi[0].get("adr_basis") or "")
                cur = lambda path: files.get(path) or read(path)
                ch = livefix.llm_change(p, g, [{"issue_key": t["issue_key"], "rule": t["rule"], "message": t.get("message"),
                                                "file": t["file"], "line": t["line"]} for t in gi], decision, cur,
                                        emit=lambda **k: run.emit("live_llm", group=g["file"], **k), cancel=lambda: run.cancel)
                for path, b in ch["files"].items():
                    orig.setdefault(path, ch["orig"][path])
                    files[path] = b
                checks.update(ch["checks"])
                raws += ch["raw"]
            change = {"source": "llm", "model": CFG["models"]["qwen"], "files": files, "orig": orig, "checks": checks,
                      "raw": raws, "diff": "\n".join(livefix.unified(k, orig[k], files[k]) for k in files), "patches": []}
        else:
            change = livefix.verified_change(p, sel_keys, read)
    except Exception as e:
        run.emit("error", msg=f"수정안 생성 실패: {type(e).__name__}: {e}")
        _stage(run, 6, "end")
        return
    keys_title = " ".join(t["issue_key"] for t in sel)
    basis_line = next((t.get("adr_basis") for t in sel if t.get("adr_basis")), "")
    judged = (data.get("judgments") or {})
    jl = [f"#{t['issue_no']} P0 {judged.get(str(t['issue_no']), {}).get('P0', '–')} · P1 {judged.get(str(t['issue_no']), {}).get('P1', '–')} · "
          f"P2 {judged.get(str(t['issue_no']), {}).get('P2', '–')} · P3 {judged.get(str(t['issue_no']), {}).get('P3', '–')}" for t in sel]
    adr_ids = sorted({t["adr"] for t in sel if t.get("adr")})
    msg = ((f"SQA 데모 코드 개입 {keys_title} ({', '.join(adr_ids) or 'ADR'} 근거)\n\n" if new else
            f"RQ5 라이브 시연 {keys_title} ({t_item} ADR 근거)\n\n")
           + f"ADR 근거: {basis_line}\n"
           f"수정안: {'실험 검증 패치 ' + ', '.join(x['file'] for x in change.get('patches', [])) if change['source'] == 'verified' else '로컬 LLM ' + change.get('model', '') + ' 즉석 생성 (연구자 승인)'}\n"
           f"판정: {' / '.join(jl)}\n"
           f"시연 실행: {run.id} · 이 저장소는 시연 전용이며 측정 후 기준선으로 되돌린다")
    stats = []
    for path in change["files"]:
        d = livefix.unified(path, change["orig"][path], change["files"][path])
        stats.append({"path": path, "add": sum(1 for l in d.splitlines() if l.startswith("+") and not l.startswith("+++")),
                      "del": sum(1 for l in d.splitlines() if l.startswith("-") and not l.startswith("---"))})
    run.emit("live_change", source=change["source"], model=change.get("model"), patches=change.get("patches", []),
             checks=change.get("checks", {}), diff=change["diff"][:60000], files=stats, message=msg, spans=change.get("spans"), new=new,
             llm_raw=[{"path": x["path"], "elapsed": x["elapsed"], "chars": len(x["text"])} for x in change.get("raw", [])])
    rv2 = _gate(run, "push", status=f"푸시 승인 대기 — {c['repo']} {c['branch']} 에 커밋 1개를 만들고 SonarCloud 재분석을 기다립니다",
                repo=c["repo"], new=new)
    if rv2["decision"] != "approve":
        run.emit("info", msg="푸시하지 않았습니다 (반려·중단·시간 초과)")
        _stage(run, 6, "end")
        _skip(run, (7,), "푸시하지 않음")
        return
    sha = repo.create_commit(change["files"], msg, parent=head)
    run.live = {"project": p, "sha": sha, "head_before": head, "targets": mapped, "before": before,
                "changed_files": list(change["files"])}
    run.emit("live_pushed", sha=sha, url=f"{GHW}/{c['repo']}/commit/{sha}", repo=c["repo"], at=livefix.now())
    _stage(run, 6, "end")

    # ── G7 SonarCloud 재분석 대기·결과 ──────────────────────────────
    _stage(run, 7, "start")
    run.emit("live_wait", phase="fix", sha=sha[:7], elapsed=0, analysis=c.get("analysis", "auto"))
    a2 = livefix.wait_analysis(key, sha, tick=lambda **k: run.emit("live_wait", phase="fix", sha=sha[:7], **k),
                               cancel=lambda: run.cancel, repo=repo)
    if not a2:
        run.emit("live_timeout", sha=sha, msg="SonarCloud 분석이 아직 끝나지 않았습니다 — 잠시 뒤 '결과 다시 확인'")
        _stage(run, 7, "end")
        return
    res = live_result(run.live, a2)
    run.live_summary = {k: res.get(k) for k in ("sha", "resolved", "n", "bc_before", "bc_after")} | {
        "new_in": len(res.get("new_in") or []), "new_out": len(res.get("new_out") or []), "at": livefix.now()}
    run.emit("live_result", **res)
    _stage(run, 7, "end")


def live_result(lv: dict, analysis: dict | None = None) -> dict:
    p = lv["project"]
    c = livefix.live_cfg(p)
    key = c["sonar_key"]
    if analysis is None:
        analysis = next((a for a in livefix.sc_analyses(key) if (a.get("revision") or "") == lv["sha"]), None)
        if not analysis:
            return {"ready": False, "sha": lv["sha"]}
    after_m = livefix.sc_measures(key)
    after_bc = livefix.sc_open_bc(key)
    status = livefix.sc_issue_status([t["live_key"] for t in lv["targets"] if t["live_key"]])
    before_keys = {i["key"] for i in lv["before"]["open_bc"]}
    new = [i for i in after_bc if i["key"] not in before_keys]
    changed = set(lv["changed_files"])
    rows = []
    for t in lv["targets"]:
        s = status.get(t["live_key"] or "", {})
        resolved = s.get("status") == "CLOSED" or (s.get("resolution") in ("FIXED", "REMOVED"))
        rows.append({**t, "status": s.get("status"), "resolution": s.get("resolution"), "updated": s.get("updated"),
                     "resolved": resolved})
    bm = lv["before"]["measures"]
    return {"ready": True, "sha": lv["sha"], "analysis": {"date": analysis["date"], "revision": (analysis.get("revision") or "")[:7]},
            "targets": rows, "resolved": sum(r["resolved"] for r in rows), "n": len(rows),
            "bc_before": bm.get("blocker_violations", 0) + bm.get("critical_violations", 0),
            "bc_after": after_m.get("blocker_violations", 0) + after_m.get("critical_violations", 0),
            "measures_before": bm, "measures_after": after_m,
            "new_in": [i for i in new if i["file"] in changed], "new_out": [i for i in new if i["file"] not in changed],
            "sonar_url": f"{SC}/project/issues?id={key}&issueStatuses=FIXED,CLOSED&resolved=true",
            "commit_url": f"{GHW}/{c['repo']}/commit/{lv['sha']}"}


def _from_snapshot(url: str) -> dict | None:
    c = _read_json(SNAPSHOT).get(url)
    return {"data": json.loads(c["body"]), "url": url, "source": "snapshot", "fetched_at": c["fetched_at"]} if c else None


def _has_exp_analyses(an: dict | None, hi: dict | None, shas) -> bool:
    """분석 목록에 기준선과 개입 분석이 모두 있고, 각 분석 시각의 이력값이 있는가."""
    if not an or not hi:
        return False
    dates = {h["date"] for m in hi["data"].get("measures", []) for h in m.get("history", []) if "value" in h}
    rows = an["data"].get("analyses", [])
    return all(any((a.get("revision") or "").startswith(s) and a["date"] in dates for a in rows) for s in shas)


def sonar_view(p: str, fx: Fetcher) -> dict:
    lp = core.thesis()["rq5_loop"]
    base_sha, iv_sha, rv_sha = lp["baseline"][p], lp["intervention"][p], lp["revert"][p]
    an = fx.get(u_analyses(p))
    hi = fx.get(u_history(p))
    # 2026-11-23: SonarCloud에 실험 시점(기준선, 개입)의 분석 기록이 남아 있지 않으면 고정 수집본으로 대체한다.
    # 값을 만들지 않고 출처만 바꾸며, 화면의 출처 표시에 snapshot으로 나타난다.
    fallback = False
    if not _has_exp_analyses(an, hi, (base_sha, iv_sha)):
        s_an, s_hi = _from_snapshot(u_analyses(p)), _from_snapshot(u_history(p))
        if _has_exp_analyses(s_an, s_hi, (base_sha, iv_sha)):
            an, hi, fallback = s_an, s_hi, True
            fx.log.append({"url": u_analyses(p), "source": "snapshot", "fetched_at": s_an["fetched_at"],
                           "note": "현재 SonarCloud 응답에 실험 시점 분석이 없어 고정 수집본으로 대체"})
    ts = targets(p)
    iss = fx.get(u_issues(p, [t["issue_key"] for t in ts]))
    qg = fx.get(u_qg(p))
    hist = {}
    if hi:
        for m in hi["data"].get("measures", []):
            for h in m.get("history", []):
                if "value" in h:
                    hist.setdefault(h["date"], {})[m["metric"]] = int(float(h["value"]))
    rows = []
    for a in (an["data"].get("analyses", []) if an else []):
        rev = a.get("revision") or ""
        lab = ("기준선 (rq5/baseline)" if rev.startswith(base_sha) else
               "개입 (rq5/intervention)" if rev.startswith(iv_sha) else
               "되돌림 (원 코드 복원)" if rev.startswith(rv_sha) else "이전 분석")
        role = ("baseline" if rev.startswith(base_sha) else "intervention" if rev.startswith(iv_sha)
                else "revert" if rev.startswith(rv_sha) else "prior")
        h = hist.get(a["date"], {})
        bc = (h.get("blocker_violations", 0) + h.get("critical_violations", 0)) if h else None
        rows.append({"date": a["date"], "revision": rev[:7], "label": lab, "role": role, **h, "bc": bc,
                     "events": [e.get("category") for e in a.get("events", [])]})
    rows.sort(key=lambda r: r["date"])
    by_role = {r["role"]: r for r in rows}
    bc_before = by_role.get("baseline", {}).get("bc")
    bc_after = by_role.get("intervention", {}).get("bc")
    tb = lp["project_bc"][p]
    status = {}
    for i in (iss["data"].get("issues", []) if iss else []):
        status[i["key"]] = {"status": i.get("status"), "resolution": i.get("resolution"),
                            "updated": i.get("updateDate"), "line": i.get("line"), "message": i.get("message")}
    issues = [{"issue_no": t["issue_no"], "issue_key": t["issue_key"], "file": t["file"], "line": t["line"],
               "kind": t["kind"], "verdict": t["verdict"], "before": t["before"], "after": t["after"],
               "complexity": t["complexity"], "commit": t["commit"], "now": status.get(t["issue_key"])}
              for t in ts]
    cb, ca = _csv("rq5/snap/components_before.csv"), _csv("rq5/snap/components_after.csv")
    gb, ga = cb[cb.project == p], ca[ca.project == p]
    comp = {"components": gb.component.tolist(),
            "before": round(gb.open_issues.sum() / (gb.ncloc.sum() / 1000), 2),
            "after": round(ga.open_issues.sum() / (ga.ncloc.sum() / 1000), 2)}
    qb = _csv("rq5/snap/qualitygate_before.csv").set_index("project").status.to_dict()
    qa = _csv("rq5/snap/qualitygate_after.csv").set_index("project").status.to_dict()
    comp.update(qg_before=qb.get(p), qg_after=qa.get(p))
    ni = _csv("rq5/snap/new_issues_summary.csv")
    ni = ni[ni.project == p].to_dict("records") if "project" in ni.columns else []
    src = {k: (v["source"], v["fetched_at"]) if v else ("none", None)
           for k, v in (("analyses", an), ("history", hi), ("issues", iss), ("qualitygate", qg))}
    ivs = [t for t in ts if t["kind"] == "개입"]
    return {"project": p, "analyses": rows, "bc_before": bc_before, "bc_after": bc_after,
            "bc_thesis": tb, "bc_match": [bc_before, bc_after] == tb,
            "issues": issues, "components": comp, "new_issues": ni,
            "qualitygate_now": (qg["data"].get("projectStatus", {}).get("status") if qg else None),
            "summary": {"targets": len(ts), "intervened": len(ivs),
                        "resolved": sum(t["verdict"] == "해소" for t in ivs)},
            "sources": src, "analyses_fallback": fallback, "dashboard": f"{SC}/project/overview?id={OWNER}_{p}",
            "issues_url": f"{SC}/project/issues?id={OWNER}_{p}&issues={','.join(t['issue_key'] for t in ivs)}&open={ivs[0]['issue_key'] if ivs else ''}"}


# ── 생성 ────────────────────────────────────────────────────────────────
def _gen_live(run, family: str, cid: str, prompt: str, seed: int) -> str:
    tag = CFG["models"][family]
    payload = {"model": tag, "messages": [{"role": "user", "content": prompt}], "stream": True,
               "options": {"seed": seed, **GEN_OPTIONS}}
    # qwen: generate_rq5_b1_pool.chat() 와 같은 조건(think=False). 앙상블 구성원(타 계열)은 탭 1 LIVE 와 같은 설정(config 의 think)
    think = False if family == "qwen" else calib.think_for(family)
    if think is not None:
        payload["think"] = think
    run.emit("gen_start", cand=cid, family=family, model=tag, seed=seed, source="live",
             options={k: v for k, v in payload.items() if k in ("think",)} | payload["options"])
    r = ollama.stream_chat(payload, on_text=lambda t, n: run.emit("token", cand=cid, text=t),
                           on_thinking=lambda n: run.emit("thinking", cand=cid, chars=n), cancel=lambda: run.cancel)
    st = r["stats"]
    run.emit("gen_end", cand=cid, chars=len(r["text"]), elapsed=round(r["elapsed"], 1), thinking_chars=r["thinking_chars"],
             first_token=round(r["first_token"] or 0, 1), tokens=st.get("eval_count"),
             tok_per_s=round(r["tok_per_s"], 1) if r["tok_per_s"] else None, source="live",
             error=r["error"], done_reason=st.get("done_reason"), prompt_tokens=st.get("prompt_eval_count"))
    pipeline._check_gen(run, cid, tag, r)
    return r["text"]


def _gen_pool(run, p: str, rep: int, cid: str) -> str:
    rec = record(p, rep)
    if not rec:
        raise FileNotFoundError(f"실험 생성 기록 없음: {p} r{rep} (build_bundle.py 를 다시 실행하세요)")
    text = rec["text"]
    run.emit("gen_start", cand=cid, family="qwen", model=CFG["models"]["qwen"], seed=rec.get("seed"),
             source="pool", file=rec["file"], record_source=rec["source"], recorded_elapsed=rec.get("elapsed"),
             recorded_at=rec.get("at"))
    cps = float(CFG.get("pool_stream_cps", 900))
    step = max(20, int(cps * 0.1))
    for i in range(0, len(text), step):
        if run.cancel:
            break
        run.emit("token", cand=cid, text=text[i:i + step])
        time.sleep(step / cps)
    run.emit("gen_end", cand=cid, chars=len(text), elapsed=None, recorded_elapsed=rec.get("elapsed"), source="pool")
    if run.cancel:
        raise RuntimeError("사용자 중단")
    return text


# ── 저장 ────────────────────────────────────────────────────────────────
def _save(run, st, texts, rv, chosen):
    run.dir.mkdir(parents=True, exist_ok=True)
    for cid, t in texts.items():
        (run.dir / f"candidate_{cid.replace('·', '_')}.md").write_text(t, encoding="utf-8")
    if rv["decision"] == "approve":
        (run.dir / "ADR_confirmed.md").write_text(texts[chosen], encoding="utf-8")
    log = {"run_id": run.id, "kind": "github", "doc": run.doc, "mode": run.mode, "online": run.extra.get("online"),
           "m_default": "qwen", "tau": st.tau, "w_ref": run.calib["w_ref"], "calibration": run.calib,
           "decision": st.done, "steps": st.steps,
           "review": rv, "final_candidate": chosen,
           "candidates": {cid: {k: v for k, v in c.items() if k != "signals"} for cid, c in run.cands.items()},
           "online_log": getattr(run, "fx", None).log if getattr(run, "fx", None) else [],
           "fix": run.extra.get("fix"), "live": getattr(run, "live", None),
           "scripts": core.script_info(), "ontology": ontology.info(),
           "saved_at": datetime.now().isoformat(timespec="seconds")}
    (run.dir / "decision_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    run.emit("saved", dir=str(run.dir), files=sorted(x.name for x in run.dir.iterdir()),
             confirmed=rv["decision"] == "approve")


# ── 탭 4 연계표: 10개 프로젝트 × G1~G7 (기록 기준, 실행 없이 계산) ─────────
STOP_WHY = {"no_im": "ADR 항목이 전부 AO — 정적 분석 규칙으로 이어지는 IM/DM 항목이 없음",
            "no_bc": "IM 항목의 후보 규칙에 BLOCKER·CRITICAL 이슈 없음 — 사전 등록 기준(제5장 제9절 1항) 미충족"}


def linkage() -> dict:
    rows = list(_link_samples()["rows"]) + [_link_new(o) for o in overview()["projects"] if o.get("new")]
    return {"rows": rows, "tau": tau_rq5()}


@lru_cache(maxsize=None)
def _link_samples() -> dict:
    tau = tau_rq5()
    t = core.thesis()["rq5_loop"]
    rows = []
    for o in overview()["projects"]:
        p, rq5 = o["project"], o["rq5"]
        if o.get("new"):
            continue
        cl = collection_log().get(p, {})
        try:
            rd = len(snapshot_readme(p))
        except Exception:
            rd = None
        g = {}
        g["G1"] = {"st": "ok" if rd else "stop", "txt": f"README {rd:,}B" if rd else "수집본 없음",
                   "tip": f"2026-07 수집본 (rq3_inputs){' · 브랜치 ' + cl['branch'] if cl.get('branch') else ''}"}
        rec1 = record(p, 1)
        g["G2"] = {"st": "ok" if rec1 else "stop",
                   "txt": "RQ5 풀 ×5" if rq5 else "RQ3 ADR ×1",
                   "tip": ("RQ5 생성 풀 (qwen3.5:9b, 반복 5, seed 사전 등록) — 처방 근거 ADR" if rq5
                           else f"RQ3 ADR (1회 생성, seed {rec1.get('seed') if rec1 else '?'}) — 제5장 제6절 정렬 분석 입력")}
        if rq5:
            tr = core.trace_rq5(p)["result"]
            path, chosen = tr["path"], tr["chosen"]
            m = re.search(r"r(\d+)", chosen)
            text = (record(p, int(m.group(1))) or {}).get("text", "") if m else ""
            why = tr.get("reason", "")
        else:
            text = (rec1 or {}).get("text", "")
            chosen = "qwen·r1"
            c = {**{k: v for k, v in pipeline.measure(text, w_ref=w_ref_rq5()).items() if k in ("Q", "S", "C", "hard")}}
            det = control.acc_detail(c, tau)
            if c["hard"]:
                path, why = "escalate_hard", "hard 규칙 위반"
            elif all(det.values()):
                path, why = "accept", "Acc(D₁)=1"
            else:
                path, why = "escalate", "Acc(D₁)=0 · 기록 재생에서는 재시도 후보가 없어 상향 위임 (RQ3 ADR 은 1회 생성 — LIVE 에서는 재시도 생성)"
        sig = pipeline.measure(text, w_ref=w_ref_rq5()) if text else None
        g["G3"] = {"st": "ok", "path": path, "txt": chosen, "norecord": (not rq5 and path == "escalate"), "tip": f"{why} · τ 는 RQ5 재산출 값"
                   + (f"\nQ {sig['Q']:.3f} · S {sig['S']:.3f} · C {sig['C']:.3f}" if sig else "")}
        g["G4"] = {"st": "ok" if sig else "stop",
                   "txt": f"C {sig['C']:.2f} ({sig['n_valid']}/{sig['n_applicable']})" if sig else "—",
                   "tip": "채택 ADR 의 규칙 v1.0 적용 근거" + (" · hard 위반" if sig and sig["hard"] else "")}
        im, ao = o.get("IM") or 0, o.get("AO") or 0
        if rq5:
            g["G5"] = {"st": "ok", "txt": f"IM {im}·AO {ao} → 정렬 이슈 {o['targets']}",
                       "tip": f"후보 규칙 {', '.join(o['im_rules'])}\n정렬 이슈 = RQ3 ADR 의 IM 규칙 ∩ BLOCKER·CRITICAL → 처방 판정(H8) 대상 전수\n"
                              f"처방 근거 = RQ5 ADR 의 T안 {o.get('t_item')} · 블라인드 판정 P0~P3 (표 5-18)"}
            g["G6"] = {"st": "ok", "txt": f"개입 {o['intervened']} (사전 등록) · 커밋 {o['commits']}",
                       "tip": f"개입 커밋 {t['intervention'][p]} (기준선 {t['baseline'][p]} · 되돌림 {t['revert'][p]})"
                              + ("\n24→11→4: (ㄱ) 교차 컴포넌트 A(D)∩B(P) 귀속 → (ㄴ) 인지 복잡도 원값 상위 4" if o['targets'] > o['intervened'] else "\n정렬 이슈 전부 개입")}
            b0, b1 = o["bc"]
            g["G7"] = {"st": "ok", "txt": f"B+C {b0}→{b1} · 해소 {o['resolved']}/{o['intervened']}",
                       "tip": "SonarCloud 분석 이력 (기준선 → 개입)"}
            end = "전 과정"
        else:
            why = o.get("end_reason")
            g["G5"] = {"st": "stop", "txt": f"IM {im}·AO {ao} → 대상 0", "tip": STOP_WHY.get(why, why)
                       + (f"\n후보 규칙 {', '.join(o['im_rules'])}" if o["im_rules"] else "")}
            g["G6"] = {"st": "na", "txt": "—", "tip": "G5 에서 종료 — 코드 개입 대상 없음"}
            g["G7"] = {"st": "na", "txt": "—", "tip": "G5 에서 종료 — 재분석 대상 없음"}
            end = "G5 종료 · " + ("AO만" if why == "no_im" else "B·C 없음")
        rows.append({"project": p, "rq5": rq5, "lang": o.get("lang"), "kloc": o.get("kloc"), "bc_all": o.get("bc_all"),
                     "t_item": o.get("t_item"), "stages": g, "end": end, "end_reason": o.get("end_reason")})
    return {"rows": rows, "tau": tau}


def _link_new(o: dict) -> dict:
    """새 저장소 행: 등록 상태와 마지막 실행 기록으로 채운다 (실험 기록 없음 · 데모 실측)."""
    j = newproj.load(o["project"]) or {}
    sn, lr = j.get("sonar", {}), j.get("last_run") or {}
    na = {"st": "na", "txt": "—", "tip": "아직 실행하지 않음"}
    g = {"G1": {"st": "ok", "txt": f"README {j.get('readme', {}).get('size', 0):,}B",
                "tip": f"원 저장소 {j.get('source')} · {j.get('added_at', '')[:16]} 등록 때 수집"},
         "G2": {"st": "ok" if lr else "na", "txt": ("입력 ADR" if lr.get("adr_src") == "input" else "LIVE 생성") if lr else ("입력 ADR 준비" if j.get("adr_input") else "LIVE 전용"),
                "tip": "합의된 ADR 파일을 입력 — 생성·통제 분기 없음" if (lr.get("adr_src") == "input" if lr else j.get("adr_input")) else "실험 기록이 없어 qwen3.5:9b 로 생성 (RQ5 프롬프트·seed 규칙)"}}
    if lr:
        g["G3"] = {"st": "ok", "path": lr.get("path"), "txt": "통제 생략" if lr.get("path") == "input" else lr.get("chosen", ""),
                   "tip": ("입력 ADR 은 생성 후보가 아니므로 Acc·재시도·앙상블 분기 대상이 아님 · " if lr.get("path") == "input" else "") + f"실행 {lr.get('run_id')} · {lr.get('at', '')[:16]}"}
        g["G4"] = {"st": "ok", "txt": (f"C {lr['C']:.2f} ({lr.get('n_valid')}/{lr.get('n_applicable')})" if lr.get("C") is not None else "✓"),
                   "tip": "채택 ADR 의 규칙 v1.0 적용" + (" · hard 위반 없음" if lr.get("hard") == 0 else "")}
        im, ao = lr.get("IM") or 0, lr.get("AO") or 0
        er = lr.get("end_reason")
        g["G5"] = {"st": "ok" if er == "ok" else "stop", "txt": f"IM {im}·AO {ao} → 정렬 이슈 {lr.get('targets', 0)}",
                   "tip": {"ok": "사전 등록 기준 충족 (IM 규칙 ∩ BLOCKER·CRITICAL)", "no_im": STOP_WHY["no_im"], "no_bc": STOP_WHY["no_bc"],
                           "no_map": "정렬 미확정", "no_sonar": "SonarCloud 분석 결과 없음"}.get(er, er or "")
                          + (f"\n후보 규칙 {', '.join(lr.get('rules') or [])}" if lr.get("rules") else "")}
        lv = lr.get("live") or {}
        if lv.get("sha"):
            g["G6"] = {"st": "ok", "txt": f"개입 {lr.get('intervene', lv.get('n', 0))} (LLM)", "tip": f"시연용 사본 커밋 {lv['sha'][:7]} · 로컬 LLM 수정안 · 연구자 승인 후 푸시"}
            g["G7"] = {"st": "ok", "txt": f"해소 {lv.get('resolved', 0)}/{lv.get('n', 0)} · B+C {lv.get('bc_before', '?')}→{lv.get('bc_after', '?')}",
                       "tip": f"SonarCloud 재분석 · 변경 파일 안 신규 B·C {lv.get('new_in', 0)} · 밖 {lv.get('new_out', 0)}"}
            end = "G7 완료 · 데모 실측"
        elif er == "ok" and lr.get("intervene"):
            g["G6"] = {"st": "stop", "txt": "푸시 안 함", "tip": "수정안 생성 또는 푸시 승인 단계에서 멈춤"}
            g["G7"] = {"st": "na", "txt": "—", "tip": "재분석 없음"}
            end = "G6 중단"
        else:
            g["G6"] = {"st": "na", "txt": "미수행" if er == "ok" else "—", "tip": "코드 개입은 '코드 개선: 라이브 실행' 을 골라 개입 대상을 선택했을 때 시연용 사본에 수행"}
            g["G7"] = {"st": "na", "txt": "—", "tip": "재분석 확인은 G6 이후"}
            end = {"ok": "G5 기준 충족 · G6 미수행", "no_im": "G5 종료 · AO만", "no_bc": "G5 종료 · B·C 없음",
                   "no_map": "G5 정렬 미확정", "no_sonar": "G5 분석 없음"}.get(er, "G5")
    else:
        g.update(G3=na, G4=na, G5=na, G6=na, G7=na)
        end = {"ready": "등록 완료 · 미실행", "analyzing": "SonarCloud 분석 중", "manual": "수동 등록 필요",
               "error": "등록 오류", "none": "SonarCloud 미등록"}.get(sn.get("status"), "미실행")
    return {"project": o["project"], "rq5": False, "new": True, "lang": j.get("language"), "kloc": o.get("kloc"),
            "bc_all": o.get("bc_all"), "t_item": None, "stages": g, "end": end, "end_reason": lr.get("end_reason"),
            "sonar_status": sn.get("status"), "source": j.get("source")}
