# -*- coding: utf-8 -*-
"""
livefix.py — 탭 4 라이브 코드 개선: 데모 저장소에 처방 커밋 → SonarCloud 재분석 → 결과 → 원상 복구

논문 근거 저장소(rgkim-hsu/<p>)는 건드리지 않는다. 시연 전용 저장소
rgkim-hsu/sqa-live-<p> (RQ5 기준선 커밋의 복사본, SonarCloud 별도 프로젝트) 에만 쓴다.

  준비   scripts/setup_live_repos.py  — 기준선 고정·분석 설정·config.local.json 기록
  실행   1) 기준선 상태 확인 (main 의 tree = 기준선 tree, 그 커밋의 분석 존재)
         2) 처방 대상 이슈 실시간 조회 (SonarCloud, 기준선 분석)
         3) 수정안: 검증 패치(rq5_patches) 또는 로컬 LLM 즉석 수정안 → diff
         4) 푸시 승인 후 Git Data API 로 커밋 1개 (main fast-forward)
         5) SonarCloud 분석 완료까지 대기 (project_analyses 의 revision = 커밋 SHA)
         6) 대상 이슈 상태·BLOCKER+CRITICAL 전후·신규 유입 대조
         7) 원상 복구 커밋 (tree = 기준선 tree) — 다음 시연 준비

GitHub 쓰기는 config.local.json 의 github_token (데모 저장소에만 Contents·Workflows 쓰기)을 쓴다.
SonarCloud 는 공개 프로젝트라 읽기만 하며 토큰이 필요 없다.
"""
from __future__ import annotations

import base64
import difflib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from . import ollama
from .config import CFG, DATA_DIR

OWNER = "rgkim-hsu"
GH = "https://api.github.com"
SC = "https://sonarcloud.io"
LIVE_PREFIX = "sqa-live-"


# ── 설정 ────────────────────────────────────────────────────────────────
def live_cfg(p: str) -> dict | None:
    c = (CFG.get("live_repos") or {}).get(p)
    if not c:
        from . import newproj          # 새 저장소(sqa-new-*): 시연용 사본이 곧 데모 저장소
        c = newproj.live_cfg(p) if newproj.is_new(p) else None
        if not c:
            return None
        if not c.get("baseline_tree"):
            try:
                j = newproj.load(p)
                c["baseline_tree"] = Repo(c["repo"], c["branch"]).tree_of(j["sonar"]["setup_commit"])
                j["sonar"]["baseline_tree"] = c["baseline_tree"]
                newproj.save(p, j)
            except Exception:
                pass
        return c
    c = dict(c)
    c.setdefault("repo", f"{OWNER}/{LIVE_PREFIX}{p}")
    c.setdefault("sonar_key", f"{OWNER}_{LIVE_PREFIX}{p}")
    c.setdefault("branch", "main")
    return c


def token() -> str | None:
    return CFG.get("github_token") or None


# ── HTTP ────────────────────────────────────────────────────────────────
class ApiError(RuntimeError):
    def __init__(self, status: int, url: str, body: str):
        super().__init__(f"HTTP {status} {url} — {body[:300]}")
        self.status, self.url, self.body = status, url, body


def _req(method: str, url: str, body: dict | None = None, auth: bool = True, timeout: float = 20.0):
    h = {"User-Agent": "sqa-demo", "Accept": "application/vnd.github+json" if url.startswith(GH) else "application/json"}
    if url.startswith(GH):
        h["X-GitHub-Api-Version"] = "2022-11-28"
        if auth and token():
            h["Authorization"] = f"Bearer {token()}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise ApiError(e.code, url, e.read().decode("utf-8", "replace")) from None


class Repo:
    """GitHub Git Data API 로 커밋 1개를 만들고 ref 를 옮기는 최소 클라이언트."""

    def __init__(self, full: str, branch: str = "main"):
        self.full, self.branch = full, branch

    def u(self, path: str) -> str:
        return f"{GH}/repos/{self.full}{path}"

    def info(self) -> dict:
        return _req("GET", self.u(""))

    def head(self) -> str:
        return _req("GET", self.u(f"/git/ref/heads/{self.branch}"))["object"]["sha"]

    def commit(self, sha: str) -> dict:
        return _req("GET", self.u(f"/git/commits/{sha}"))

    def tree_of(self, sha: str) -> str:
        return self.commit(sha)["tree"]["sha"]

    def has_commit(self, sha: str) -> bool:
        try:
            _req("GET", self.u(f"/commits/{sha}"))
            return True
        except ApiError as e:
            if e.status in (404, 422):
                return False
            raise

    def file(self, path: str, ref: str) -> bytes:
        r = _req("GET", self.u(f"/contents/{urllib.parse.quote(path)}?ref={ref}"))
        if r.get("encoding") == "base64":
            return base64.b64decode(r["content"])
        # 1MB 초과 파일은 blob API 로
        b = _req("GET", self.u(f"/git/blobs/{r['sha']}"))
        return base64.b64decode(b["content"])

    def create_commit(self, changes: dict[str, bytes | None], message: str, parent: str | None = None,
                      tree: str | None = None) -> str:
        """changes: {경로: 새 내용(bytes) 또는 None(삭제)}. tree 를 주면 그 tree 로 커밋(되돌림용)."""
        parent = parent or self.head()
        if tree is None and not changes:
            tree = self.tree_of(parent)                  # 변경 없는 커밋 (분석 다시 시작용)
        if tree is None:
            entries = []
            for path, content in changes.items():
                if content is None:
                    entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
                else:
                    blob = _req("POST", self.u("/git/blobs"),
                                {"content": base64.b64encode(content).decode(), "encoding": "base64"})
                    entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
            tree = _req("POST", self.u("/git/trees"), {"base_tree": self.tree_of(parent), "tree": entries})["sha"]
        c = _req("POST", self.u("/git/commits"), {"message": message, "tree": tree, "parents": [parent]})
        _req("PATCH", self.u(f"/git/refs/heads/{self.branch}"), {"sha": c["sha"], "force": False})
        return c["sha"]

    def force_ref(self, sha: str):
        _req("PATCH", self.u(f"/git/refs/heads/{self.branch}"), {"sha": sha, "force": True})

    def actions_runs(self, sha: str) -> list[dict]:
        try:
            r = _req("GET", self.u(f"/actions/runs?head_sha={sha}&per_page=10"))
            return [{"name": x.get("name"), "status": x.get("status"), "conclusion": x.get("conclusion"),
                     "html_url": x.get("html_url")} for x in r.get("workflow_runs", [])]
        except Exception:
            return []


# ── 패치 적용 (git format-patch 의 unified diff) ───────────────────────
def parse_patch(text: str) -> dict[str, list[dict]]:
    """{경로: [hunk{old_start, lines:[(tag, text)]}]} — tag 는 ' ', '-', '+'. hunk 머리의 줄 수로 범위를 정한다."""
    files: dict[str, list[dict]] = {}
    cur = None
    rows = text.split("\n")
    i = 0
    while i < len(rows):
        line = rows[i].rstrip("\r")
        m = re.match(r"^diff --git a/(\S+) b/(\S+)", line)
        if m:
            cur = m.group(2)
            files.setdefault(cur, [])
            i += 1
            continue
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
        if m and cur is not None:
            old_n = int(m.group(2)) if m.group(2) is not None else 1
            new_n = int(m.group(4)) if m.group(4) is not None else 1
            hunk = {"old_start": int(m.group(1)), "new_start": int(m.group(3)), "lines": []}
            i += 1
            o = n = 0
            while i < len(rows) and (o < old_n or n < new_n or rows[i].startswith("\\")):
                raw = rows[i]
                if raw.startswith("\\"):
                    hunk["lines"].append(("\\", ""))
                elif raw[:1] == " ":
                    hunk["lines"].append((" ", raw[1:])); o += 1; n += 1
                elif raw[:1] == "-":
                    hunk["lines"].append(("-", raw[1:])); o += 1
                elif raw[:1] == "+":
                    hunk["lines"].append(("+", raw[1:])); n += 1
                elif raw in ("", "\r"):
                    hunk["lines"].append((" ", "")); o += 1; n += 1   # 빈 문맥 줄의 공백이 잘린 경우
                else:
                    break
                i += 1
            files[cur].append(hunk)
            continue
        i += 1
    return files


def _split_keep(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _bare(s: str) -> str:
    return s.rstrip("\r\n")


def apply_hunks(content: bytes, hunks: list[dict]) -> bytes:
    """문맥 일치로 hunk 를 적용한다(줄 번호가 밀려도 문맥으로 위치를 찾는다). 줄바꿈 형식(LF/CRLF)은 원본을 따른다."""
    text = content.decode("utf-8")
    lines = _split_keep(text)
    eol = "\r\n" if "\r\n" in text else "\n"
    offset = 0
    for h in hunks:
        old = [t for tag, t in h["lines"] if tag in (" ", "-")]
        new = [t for tag, t in h["lines"] if tag in (" ", "+")]
        old_b = [_bare(x) for x in old]
        want = h["old_start"] - 1 + offset
        cands = [i for i in range(0, len(lines) - len(old) + 1)
                 if [_bare(x) for x in lines[i:i + len(old)]] == old_b]
        if not cands:
            raise ValueError(f"hunk 문맥 불일치 (원래 {h['old_start']}행 부근)")
        at = min(cands, key=lambda i: abs(i - want))
        last_had_eol = lines[at + len(old) - 1].endswith(("\n",)) if old else True
        repl = []
        for j, t in enumerate(new):
            body = _bare(t)
            end = eol
            if j == len(new) - 1 and not last_had_eol and at + len(old) == len(lines):
                end = ""
            repl.append(body + end)
        lines[at:at + len(old)] = repl
        offset += len(new) - len(old) + (at - want)
    return "".join(lines).encode("utf-8")


def patches_for(p: str) -> list[dict]:
    """data/gh/patches/<p>/*.patch → [{file, keys, subject, body, files:{경로: hunks}}] (적용 순서)."""
    from . import ghloop
    d = DATA_DIR / "gh" / "patches" / p
    out = []
    for f in sorted(d.glob("*.patch")):
        raw = f.read_bytes().decode("utf-8")
        rec = next((v for v in ghloop.patches(p).values() if v["file"] == f.name), {})
        out.append({"file": f.name, "keys": re.findall(r"AZ[0-9A-Za-z_-]{18}", rec.get("subject", "")),
                    "subject": rec.get("subject", ""), "body": rec.get("body", ""), "files": parse_patch(raw)})
    return out


def unified(path: str, a: bytes, b: bytes) -> str:
    al = [_bare(x) for x in _split_keep(a.decode("utf-8"))]
    bl = [_bare(x) for x in _split_keep(b.decode("utf-8"))]
    return "\n".join(difflib.unified_diff(al, bl, f"a/{path}", f"b/{path}", lineterm="", n=3))


def verified_change(p: str, issue_keys: list[str], read) -> dict:
    """검증 패치로 수정 파일을 만든다. read(path) → 현재 내용(bytes)."""
    allp = patches_for(p)
    sel = [x for x in allp if set(x["keys"]) & set(issue_keys)]
    files: dict[str, bytes] = {}
    orig: dict[str, bytes] = {}
    applied: list[dict] = []

    def _apply(x) -> None:
        for path, hunks in x["files"].items():
            if path not in files:
                orig[path] = read(path)
                files[path] = orig[path]
            files[path] = apply_hunks(files[path], hunks)
        applied.append(x)

    for x in sel:
        if x in applied:
            continue
        snapshot = dict(files)
        try:
            _apply(x)
        except ValueError:
            # 같은 파일을 먼저 고친 선행 패치에 기대는 경우 (예: moxer 0002 ← 0001) — 선행 패치를 순서대로 포함
            files.clear(); files.update(snapshot)
            idx = allp.index(x)
            for y in allp[:idx]:
                if y not in applied and set(y["files"]) & set(x["files"]):
                    _apply(y)
                    y["prereq"] = True
            _apply(x)
    sel = applied
    return {"source": "verified", "patches": [{"file": x["file"], "subject": x["subject"], "keys": x["keys"],
                                               "prereq": bool(x.get("prereq"))} for x in sel],
            "files": files, "orig": orig,
            "diff": "\n".join(unified(k, orig[k], files[k]) for k in files)}


# ── 로컬 LLM 즉석 수정안 ────────────────────────────────────────────────
FIX_PROMPT = """당신은 시니어 소프트웨어 엔지니어입니다. 정적 분석 이슈를 아키텍처 결정에 맞춰 최소 수정으로 해소하십시오.

[아키텍처 결정(ADR)] {decision}
[정적 분석 이슈] {rule} — {message} ({path}:{line})
[수정 원칙]
- 아래 코드 구간만 고쳐 이슈를 해소한다. 외부 동작·공개 시그니처는 바꾸지 않는다.
- 분리한 보조 함수/메서드는 같은 구간 안에 함께 둔다.
- 설명 없이, 수정된 구간 전체를 하나의 코드 블록(```)으로만 출력한다.

[코드 구간: {path} {start}~{end}행]
```
{code}
```
"""


def _ask_code(tag: str, prompt: str, path: str, emit=None, cancel=None) -> tuple[str, float]:
    """로컬 LLM 에 수정안을 받는다. 호출 실패·중단은 ValueError (수정안 생성 실패로 표시되고 푸시로 가지 않는다)."""
    payload = {"model": tag, "messages": [{"role": "user", "content": prompt}], "stream": True, "think": False,
               "options": {"seed": 20261010, "num_ctx": 16384, "num_predict": 4096, "temperature": 0.2}}
    r = ollama.stream_chat(payload, on_text=(lambda t, n: emit(chars=n, path=path)) if emit else None,
                           cancel=cancel, flush=0.5)
    if r["error"]:
        raise ValueError(f"로컬 LLM 호출 실패 ({tag} · {path}): {r['error']}")
    if r["cancelled"]:
        raise ValueError("사용자 중단")
    return r["text"], round(r["elapsed"], 1)


def _splice(lines: list[str], s: int, e: int, out: str, path: str) -> bytes:
    """LLM 출력의 코드 블록으로 s~e 행(1-기준)을 바꾼 파일 내용. 줄바꿈 형식과 파일 끝 줄바꿈 유무는 원본을 따른다."""
    m = re.findall(r"```[^\n]*\n(.*?)```", out, re.S)
    if not m:
        raise ValueError(f"LLM 출력에서 코드 블록을 찾지 못했습니다 ({path})")
    newcode = max(m, key=len).rstrip("\n").split("\n")
    while newcode and not newcode[0].strip():
        newcode.pop(0)
    while newcode and not newcode[-1].strip():
        newcode.pop()
    first = lines[s - 1] if s - 1 < len(lines) else "\n"
    eol = "\r\n" if first.endswith("\r\n") else "\n"
    repl = [x.rstrip("\r") + eol for x in newcode]
    if e >= len(lines) and lines and not lines[-1].endswith("\n") and repl:
        repl[-1] = repl[-1][:-len(eol)]          # 원래 파일 끝에 줄바꿈이 없으면 그대로 둔다
    return "".join(lines[:s - 1] + repl + lines[e:]).encode("utf-8")


def _locate(lines: list[str], h: dict) -> tuple[int, int]:
    """hunk 의 원래 블록(문맥+삭제 줄)을 현재 내용에서 찾아 1-기준 (시작, 끝)을 돌려준다."""
    old_b = [_bare(t) for tag, t in h["lines"] if tag in (" ", "-")]
    cur = [_bare(x) for x in lines]
    want = h["old_start"] - 1
    cands = [i for i in range(0, len(cur) - len(old_b) + 1) if cur[i:i + len(old_b)] == old_b]
    if cands:
        at = min(cands, key=lambda i: abs(i - want))
        return at + 1, at + len(old_b)
    return h["old_start"], min(len(lines), h["old_start"] + len(old_b) - 1)


def llm_change(p: str, patch: dict, issues: list[dict], decision: str, read, emit=None, model: str | None = None, cancel=None) -> dict:
    """검증 패치가 고친 구간(문맥으로 위치 확인)을 범위로 삼아 로컬 LLM 에 수정안을 받는다.
    patch: patches_for() 의 한 항목, issues: [{issue_key, rule, message, file, line}]."""
    files, orig, prompts, raw_out = {}, {}, [], []
    tag = model or CFG["models"]["qwen"]
    rule = ", ".join(sorted({i.get("rule", "") for i in issues}))
    message = " / ".join(sorted({i.get("message") or "" for i in issues}))
    where = ", ".join(f"{i['file'].rsplit('/', 1)[-1]}:{i['line']}" for i in issues)
    for path, hunks in patch["files"].items():
        content = read(path)
        orig[path] = content
        lines = _split_keep(content.decode("utf-8"))
        spans = [_locate(lines, h) for h in hunks]
        s, e = min(x[0] for x in spans), max(x[1] for x in spans)
        while s < e and not _bare(lines[s - 1]).strip():      # 앞뒤 빈 줄은 구간에서 뺀다 (LLM 이 지우기 쉬움)
            s += 1
        while e > s and not _bare(lines[e - 1]).strip():
            e -= 1
        code = "".join(_bare(x) + "\n" for x in lines[s - 1:e])
        prompt = FIX_PROMPT.format(decision=decision or "(채택 ADR 결정 문장 없음)", rule=rule, message=message,
                                   path=path, line=where, start=s, end=e, code=code.rstrip("\n"))
        prompts.append({"path": path, "start": s, "end": e, "chars": len(prompt)})
        out, elapsed = _ask_code(tag, prompt, path, emit, cancel)
        raw_out.append({"path": path, "text": out, "elapsed": elapsed, "start": s, "end": e})
        files[path] = _splice(lines, s, e, out, path)
    checks = {path: syntax_check(path, files[path]) for path in files}
    return {"source": "llm", "model": tag, "files": files, "orig": orig, "prompts": prompts, "raw": raw_out,
            "checks": checks, "diff": "\n".join(unified(k, orig[k], files[k]) for k in files)}


_DEF_RE = re.compile(r"^\s*(async\s+def|def|class)\s+\w", re.M)
_BLOCK_RE = re.compile(r"^\s*(?:export\s+)?(?:(?:public|private|protected|static|async|function|func|fn|const|let|var|void|int|string|bool)\b[^;{]*)?\{?\s*$")


def span_for(lines: list[str], line: int, path: str, pad: int = 12, max_len: int = 160) -> tuple[int, int]:
    """이슈 행을 감싸는 함수/블록 구간을 찾는다 (1-기준, 양 끝 포함). Python 은 들여쓰기, 그 밖은 중괄호 균형. 실패하면 ±pad 행."""
    n = len(lines)
    line = max(1, min(line or 1, n))
    bare = [_bare(x).rstrip("\n") for x in lines]
    if path.endswith(".py"):
        ind = len(bare[line - 1]) - len(bare[line - 1].lstrip())
        s = line
        for i in range(line, 0, -1):
            t = bare[i - 1]
            if t.strip() and _DEF_RE.match(t) and (len(t) - len(t.lstrip())) <= ind:
                s = i
                ind = len(t) - len(t.lstrip())
                break
        e = line
        for i in range(s + 1, n + 1):
            t = bare[i - 1]
            if t.strip() and (len(t) - len(t.lstrip())) <= ind and not t.lstrip().startswith(("#", ")", "]", "}")):
                break
            e = i
        while e > s and not bare[e - 1].strip():
            e -= 1
        if e - s + 1 <= max_len:
            return s, e
        return max(1, line - pad), min(n, line + pad)
    # 중괄호 언어: 이슈 행을 감싸는 블록을 안쪽부터 찾고, 길이 한도 안에서 바깥 블록(함수 머리)으로 넓힌다
    def enclosing(from_line: int):
        depth = 0
        for i in range(from_line, 0, -1):
            t = bare[i - 1]
            depth += t.count("}") - t.count("{")
            if depth < 0:
                return i
        return None

    def close_of(s0: int):
        depth = 0
        for i in range(s0, n + 1):
            depth += bare[i - 1].count("{") - bare[i - 1].count("}")
            if depth <= 0 and i > s0:
                return i
        return None

    best = None
    s = enclosing(line)
    while s is not None:
        e = close_of(s)
        if not e or e < line or e - s + 1 > max_len:
            break
        best = (s, e)
        if not (bare[s - 1].startswith((" ", "\t"))):      # 들여쓰기 없는 블록 머리 = 최상위 선언
            break
        s = enclosing(s - 1)
    if best:
        s, e = best
        if s > 1 and bare[s - 1].strip() == "{" and bare[s - 2].strip():
            s -= 1
        return s, e
    return max(1, line - pad), min(n, line + pad)


def llm_change_span(issues: list[dict], decision: str, read, emit=None, model: str | None = None, cancel=None) -> dict:
    """검증 패치가 없는 저장소(새 저장소): 이슈 행을 감싸는 함수/블록 구간을 범위로 삼아 로컬 LLM 에 수정안을 받는다.
    issues: 같은 파일의 [{issue_key, rule, message, file, line}] — 구간이 겹치면 합친다."""
    files, orig, prompts, raw_out = {}, {}, [], []
    tag = model or CFG["models"]["qwen"]
    by_path: dict[str, list[dict]] = {}
    for i in issues:
        by_path.setdefault(i["file"], []).append(i)
    for path, its in by_path.items():
        content = read(path)
        orig[path] = content
        lines = _split_keep(content.decode("utf-8"))
        spans = [span_for(lines, int(i.get("line") or 1), path) for i in its]
        s, e = min(x[0] for x in spans), max(x[1] for x in spans)
        while s < e and not _bare(lines[s - 1]).strip():
            s += 1
        while e > s and not _bare(lines[e - 1]).strip():
            e -= 1
        code = "".join(_bare(x) + "\n" for x in lines[s - 1:e])
        rule = ", ".join(sorted({i.get("rule", "") for i in its}))
        message = " / ".join(sorted({i.get("message") or "" for i in its}))
        where = ", ".join(f"{i['file'].rsplit('/', 1)[-1]}:{i['line']}" for i in its)
        prompt = FIX_PROMPT.format(decision=decision or "(ADR 결정 문장 없음)", rule=rule, message=message,
                                   path=path, line=where, start=s, end=e, code=code.rstrip("\n"))
        prompts.append({"path": path, "start": s, "end": e, "chars": len(prompt)})
        out, elapsed = _ask_code(tag, prompt, path, emit, cancel)
        raw_out.append({"path": path, "text": out, "elapsed": elapsed, "start": s, "end": e})
        files[path] = _splice(lines, s, e, out, path)
    checks = {path: syntax_check(path, files[path]) for path in files}
    return {"source": "llm", "model": tag, "files": files, "orig": orig, "prompts": prompts, "raw": raw_out,
            "checks": checks, "diff": "\n".join(unified(k, orig[k], files[k]) for k in files)}


def syntax_check(path: str, content: bytes) -> dict:
    text = content.decode("utf-8", "replace")
    if path.endswith(".py"):
        import ast
        try:
            ast.parse(text)
            return {"ok": True, "how": "Python ast 구문 검사 통과"}
        except SyntaxError as e:
            return {"ok": False, "how": f"Python 구문 오류 {e.lineno}행: {e.msg}"}
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = []
    s = re.sub(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`", "", text, flags=re.S)
    for ch in s:
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in pairs.values():
            if not stack or stack.pop() != ch:
                return {"ok": False, "how": "괄호 짝 불일치 (간이 검사)"}
    return {"ok": not stack, "how": "괄호 짝 검사 통과 (간이 검사 · 컴파일 아님)" if not stack else "괄호 짝 불일치 (간이 검사)"}


# ── SonarCloud (공개 읽기) ──────────────────────────────────────────────
def sc_get(path: str) -> dict:
    return _req("GET", SC + path, auth=False)


def sc_analyses(key: str) -> list[dict]:
    try:
        return sc_get(f"/api/project_analyses/search?project={key}&ps=20").get("analyses", [])
    except ApiError as e:
        if e.status == 404:
            return []
        raise


def sc_measures(key: str) -> dict:
    r = sc_get(f"/api/measures/component?component={key}&metricKeys=blocker_violations,critical_violations,violations,ncloc,cognitive_complexity")
    return {m["metric"]: int(float(m["value"])) for m in r["component"]["measures"] if "value" in m}


def sc_open_bc(key: str) -> list[dict]:
    out, page = [], 1
    while True:
        r = sc_get(f"/api/issues/search?componentKeys={key}&severities=BLOCKER,CRITICAL&resolved=false&ps=500&p={page}")
        for i in r.get("issues", []):
            out.append({"key": i["key"], "rule": i["rule"], "severity": i["severity"],
                        "file": i["component"].split(":", 1)[-1], "line": i.get("line"), "message": i.get("message")})
        if page * 500 >= r.get("total", 0):
            return out
        page += 1


def sc_issue_status(keys: list[str]) -> dict:
    if not keys:
        return {}
    r = sc_get(f"/api/issues/search?issues={','.join(keys)}&ps=100")
    return {i["key"]: {"status": i.get("status"), "resolution": i.get("resolution"), "updated": i.get("updateDate"),
                       "line": i.get("line")} for i in r.get("issues", [])}


# ── 상태 점검 ──────────────────────────────────────────────────────────
def status(p: str) -> dict:
    c = live_cfg(p)
    st = {"project": p, "configured": bool(c), "token": bool(token()), "ready": False, "steps": []}
    if not c:
        from . import newproj
        st["steps"].append({"ok": False, "what": ("시연용 사본의 SonarCloud 분석이 아직 준비되지 않음 — 새 저장소 등록 패널에서 '등록 계속'·'상태 확인'"
                                                 if newproj.is_new(p) else
                                                 "config.local.json 의 live_repos 에 이 프로젝트가 없음 (scripts/setup_live_repos.py 실행)")})
        return st
    st.update(repo=c["repo"], sonar_key=c["sonar_key"], repo_url=f"https://github.com/{c['repo']}",
              sonar_url=f"{SC}/project/overview?id={c['sonar_key']}", analysis=c.get("analysis", "auto"))
    if not token():
        st["steps"].append({"ok": False, "what": "github_token 없음 — config.local.json 에 데모 저장소 쓰기 토큰 필요"})
        return st
    r = Repo(c["repo"], c["branch"])
    try:
        info = r.info()
        push = (info.get("permissions") or {}).get("push")
        st["steps"].append({"ok": bool(push), "what": f"GitHub {c['repo']} 접근 {'· 쓰기 가능' if push else '· 쓰기 권한 없음'}"})
        head = r.head()
        tree = r.tree_of(head)
        base_tree = c.get("baseline_tree")
        st.update(head=head, at_baseline=tree == base_tree)
        st["steps"].append({"ok": tree == base_tree, "what": f"main {head[:7]} — {'기준선 상태' if tree == base_tree else '이전 시연 변경이 남아 있음 (원상 복구 필요)'}"})
    except Exception as e:
        st["steps"].append({"ok": False, "what": f"GitHub 확인 실패: {e}"[:300]})
        return st
    try:
        an = sc_analyses(c["sonar_key"])
        last = an[0] if an else None
        st["last_analysis"] = {"date": last["date"], "revision": (last.get("revision") or "")[:7]} if last else None
        analyzed = bool(last) and (last.get("revision") or "") == head
        st["analyzed_head"] = analyzed
        st["steps"].append({"ok": bool(an), "what": f"SonarCloud {c['sonar_key']} " + (f"마지막 분석 {last['date'][:16]} ({(last.get('revision') or '')[:7]})" if last else "분석 기록 없음 — SonarCloud 에서 저장소 가져오기 필요")})
        st["steps"].append({"ok": analyzed, "what": "현재 main 커밋이 분석됨" if analyzed else "현재 main 커밋의 분석 대기 중 (실행 시 완료까지 기다림)"})
    except Exception as e:
        st["steps"].append({"ok": False, "what": f"SonarCloud 확인 실패: {e}"[:300]})
        return st
    st["ready"] = all(s["ok"] for s in st["steps"][:2]) and bool(st.get("last_analysis"))
    return st


def wait_analysis(key: str, sha: str, tick=None, timeout: float | None = None, interval: float | None = None, cancel=None,
                  repo: Repo | None = None) -> dict | None:
    timeout = float(timeout or CFG.get("live_wait_sec", 1500))
    interval = float(interval or CFG.get("live_poll_sec", 12))
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cancel and cancel():
            return None
        try:
            for a in sc_analyses(key):
                if (a.get("revision") or "") == sha:
                    return a
        except Exception as e:
            if tick:
                tick(elapsed=round(time.time() - t0), note=f"조회 재시도: {e}"[:120])
        if tick:
            tick(elapsed=round(time.time() - t0), runs=repo.actions_runs(sha) if repo else [])
        time.sleep(interval)
    return None


def restore(p: str, note: str = "") -> dict:
    """main 을 기준선 tree 로 되돌리는 커밋을 만든다 (이력은 보존)."""
    c = live_cfg(p)
    if not c or not c.get("baseline_tree"):
        # 기준선 tree 를 모르면 되돌릴 대상이 없다. 그대로 진행하면 변경 없는 빈 커밋을 '원상 복구'로 보고하게 된다
        raise RuntimeError("기준선 tree 를 확인하지 못해 원상 복구를 하지 않았습니다 — 등록 상태(설정 커밋)와 GitHub 연결을 확인하세요")
    r = Repo(c["repo"], c["branch"])
    head = r.head()
    if r.tree_of(head) == c["baseline_tree"]:
        return {"changed": False, "head": head}
    sha = r.create_commit({}, f"시연 원상 복구: 기준선 tree 로 되돌림 {note}".strip(), parent=head, tree=c["baseline_tree"])
    return {"changed": True, "head": sha, "url": f"https://github.com/{c['repo']}/commit/{sha}"}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
