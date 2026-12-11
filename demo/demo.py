# -*- coding: utf-8 -*-
"""
demo.py — 의사결정 통제형 SQA 데모 (학위 심사 시연용)

실행:  python demo.py            → http://127.0.0.1:8765 (브라우저 자동 열림)
       python demo.py --no-browser --port 8765

로컬 단일 프로세스. LLM 은 127.0.0.1 의 Ollama.
외부 호출은 탭 4의 '온라인 확인'(GitHub·SonarCloud 공개 API 읽기 전용)뿐이며 끌 수 있다.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import threading
import time
import webbrowser
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import os
# 오프라인 원칙: 라이브러리 사용 통계·추적 전송 끄기 (import 전에 설정)
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

from engine import adrcheck, alignment, core, ghloop, intake, livefix, newproj, pipeline, sysinfo
from engine import config as engine_config
from engine.config import CFG, DATA_DIR, DEMO_DIR, botare_root

app = FastAPI(title="Decision-Controlled SQA Demo")
STATIC = DEMO_DIR / "static"
BOOT = {"t0": time.time(), "warm": "시작 전"}


def clean(o):
    """numpy·NaN 을 JSON 안전 값으로."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def J(o):
    return JSONResponse(clean(o))


def _snap(v: float) -> float:
    return round(round(float(v) / 0.05) * 0.05, 2)


# ── 상태 ────────────────────────────────────────────────────────────────
@app.get("/api/status")
def status():
    return J({"host": sysinfo.host(), "gpu": sysinfo.gpu(), "ollama": sysinfo.ollama(),
              "net": sysinfo.external_connections(), "rag": pipeline.RAG.status,
              "botare_root": str(botare_root()) if botare_root() else None,
              "scripts": core.script_info(), "warm": BOOT["warm"], "config_error": engine_config.CONFIG_ERROR,
              "config": {k: CFG[k] for k in ("m_default", "mult_S", "mult_V", "models")}})


@app.get("/api/thesis")
def thesis():
    return J(core.thesis())


# ── 탭 1 ────────────────────────────────────────────────────────────────
@app.get("/api/rq1/docs")
def rq1_docs():
    d = core.rq1_scores()
    out = []
    for doc in sorted(d.doc_id.unique()):
        r = core.rq1_doc(doc)
        out.append({"doc": doc, "n_rank_orders": r["n_rank_orders"]})
    return J(out)


@app.get("/api/rq1")
def rq1(doc: str):
    return J(core.rq1_doc(doc))


# ── 탭 2 ────────────────────────────────────────────────────────────────
@app.get("/api/replay")
def replay(model: str = "qwen", ms: float = 0.8, mv: float = 1.2):
    r = core.replay(model, _snap(ms), _snap(mv))
    return J({k: v for k, v in r.items() if k not in ("per_doc_qmin",)})


@app.get("/api/grid")
def grid(model: str = "qwen", lam: float = 20):
    return J(core.grid(model, lam))


@app.get("/api/docs")
def docs(model: str = ""):
    x = core.rq2_table()
    pr = core.replay(model or CFG["m_default"], CFG["mult_S"], CFG["mult_V"])["path_rows"]
    first = {(r["doc_id"], r["rotation"]): r["path"] for r in pr}
    pool_docs = {p.name.rsplit("_r", 1)[0] for p in (DATA_DIR / "pool").glob("*_ADR.md")}
    out = []
    for d in sorted(x.doc_id.unique()):
        out.append({"doc": d, "paths": [first.get((d, k)) for k in range(1, 6)],
                    "in_bundle": d in pool_docs,
                    "has_image": (DATA_DIR / "inputs" / f"{d}.png").exists()})
    return J(out)


@app.get("/api/trace/runs")
def trace_runs():
    """탭 2 결정 궤적: 탭 0 LIVE 실행 기록 (신규 PDF 포함)."""
    out = []
    for r in pipeline.saved_runs():
        if r.get("kind", "pipeline") != "pipeline" or r.get("mode") != "live":
            continue
        out.append({"run_id": r["run_id"], "doc": r["doc"], "saved_at": r["saved_at"], "path": r["path"],
                    "m_default": r.get("m_default"), "upload": str(r["doc"]).startswith("upload:")})
    return J(out)


def _trace_run(run_id: str) -> dict:
    """탭 0 실행의 decision_log 를 RQ2·RQ5 궤적과 같은 모양으로 (같은 control.run 이 기록한 steps 그대로)."""
    f = pipeline.RUNS_DIR / Path(run_id).name / "decision_log.json"
    if not f.exists():
        raise HTTPException(404, "실행 기록 없음")
    lg = json.loads(f.read_text(encoding="utf-8"))
    order = []
    for cid, c in (lg.get("candidates") or {}).items():
        v = c.get("violations") or []
        ids = [str(x.get("id") or x.get("rule_id") or x) if isinstance(x, dict) else str(x) for x in v]
        order.append({"id": cid, "family": c.get("family"), "Q": c.get("Q"), "S": c.get("S"), "C": c.get("C"),
                      "hard": bool(c.get("hard")), "P": c.get("P"), "q": None,
                      "n_applicable": c.get("n_applicable"), "violated": ";".join(ids)})
    d = lg["decision"]
    return {"pool": "run", "doc": lg["doc"], "run_id": Path(run_id).name, "k": lg.get("rotation"), "model": lg.get("m_default"),
            "tau": lg["tau"], "order": order, "members": None, "steps": lg.get("steps", []),
            "result": {**d, "q": None}, "n_cands": len(order), "saved_at": lg.get("saved_at"),
            "review": (lg.get("review") or {}).get("decision"), "final": lg.get("final_candidate")}


@app.get("/api/trace")
def trace(pool: str = "rq2", doc: str = "", k: int = 1, model: str = "qwen", ms: float = 0.8, mv: float = 1.2):
    if pool == "run":
        return J(_trace_run(doc))
    if pool == "rq5":
        return J(core.trace_rq5(doc or "Smart-Farm-moxer"))
    return J(core.trace_rq2(doc, int(k), model, _snap(ms), _snap(mv)))


# ── 탭 3 ────────────────────────────────────────────────────────────────
@app.get("/api/alignment")
def align():
    return J(alignment.overview())


@app.get("/api/chain")
def chain(no: int):
    return J(alignment.chain(no))


@app.get("/api/closedloop")
def closedloop():
    return J({**alignment.closed_loop(), "arms": ghloop.arm_summary(), "t_arm": core.thesis()["rq5_loop"]["t_arm"]})


@app.get("/api/diagnostics")
def diagnostics():
    return J(alignment.diagnostics())


# ── 탭 0: 파이프라인 실행 ───────────────────────────────────────────────
class StartReq(BaseModel):
    doc: str
    mode: str = "pool"     # live | pool
    k: int = 1
    m_default: str = "qwen"   # qwen | gemma | ministral
    basis: str = "raw"        # ADR 문서 검증: raw(원문 그대로 판정) | norm(형식 정규화본으로 판정)


class ReviewReq(BaseModel):
    decision: str          # approve | reject
    note: str = ""
    pick: str | None = None
    data: dict | None = None   # 탭 4 판정 관문: P0~P3 판정·개입 대상·코드 개선 방식


@app.post("/api/run")
def run_start(req: StartReq):
    if req.mode not in ("live", "pool", "input"):
        raise HTTPException(400, "mode")
    try:
        if req.doc.startswith("adr:"):
            r = pipeline.start(req.doc, "input", 1, req.m_default, basis=req.basis)
        else:
            if req.mode == "input":
                raise HTTPException(400, "입력 ADR 이 아닌 문서는 LIVE 또는 실험 풀 재생으로 실행합니다")
            r = pipeline.start(req.doc, req.mode, req.k, req.m_default)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": r.id}


# 탭 1: ADR 문서 검증 — 이미 만들어진 ADR(어떤 LLM·사람이든)을 생성 없이 관문으로 판정
class AdrUploadReq(BaseModel):
    text: str
    filename: str = ""
    origin: str = ""      # 생성 모델·작성자 (선택, 기록용)


@app.post("/api/adrcheck/upload")
def adrcheck_upload(req: AdrUploadReq):
    try:
        return J(adrcheck.save(req.text, req.filename, req.origin))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/adrcheck/list")
def adrcheck_list():
    return J(adrcheck.list_all())


@app.get("/api/run/{rid}/events")
async def run_events(rid: str, start: int = 0):
    run = pipeline.RUNS.get(rid)
    if not run:
        raise HTTPException(404)

    async def gen():
        i = start
        while True:
            evs = await asyncio.to_thread(run.wait_events, i, 10.0)
            for e in evs:
                yield f"data: {json.dumps(clean(e), ensure_ascii=False)}\n\n"
            i += len(evs)
            if run.finished and i >= len(run.events):
                break
            if not evs:
                yield ": keepalive\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/run/{rid}/review")
def run_review(rid: str, req: ReviewReq):
    try:
        pipeline.submit_review(rid, req.decision, req.note, req.pick, req.data)
    except KeyError:
        raise HTTPException(404)
    return {"ok": True}


@app.post("/api/run/{rid}/cancel")
def run_cancel(rid: str):
    run = pipeline.RUNS.get(rid)
    if run:
        run.cancel = True
        pipeline.submit_review(rid, "cancel", "사용자 중단")
    return {"ok": True}


@app.get("/api/runs")
def runs(kind: str = "pipeline"):
    kinds = {"pipeline": ("pipeline", "adrcheck")}.get(kind, (kind,))      # 탭 1 목록에는 ADR 문서 검증 기록도 함께
    return J([r for r in pipeline.saved_runs() if kind == "all" or r["kind"] in kinds])


# ── 탭 4: GitHub 폐쇄 루프 ──────────────────────────────────────────────
class GhReq(BaseModel):
    project: str
    mode: str = "pool"       # live | pool  (ADR 생성 방식)
    online: bool = True      # GitHub·SonarCloud 공개 API 조회
    fix: str = "record"      # record | live  (코드 개선: 실험 기록 확인 / 데모 저장소 라이브)
    adr_src: str = "gen"     # gen | input  (새 저장소: README 로 생성 / 합의된 ADR 파일 입력 — 모드 B)


# 탭 2: 새 저장소 등록 (G1~G5 · 데모 실측)
class NewRepoReq(BaseModel):
    url: str
    setup: bool = True
    wait: bool = True


@app.get("/api/gh/new")
def gh_new_list():
    return J({"projects": newproj.list_all(), "github_token": bool(livefix.token()), "sonar_token": bool(newproj.sonar_token()),
              "owner": newproj.OWNER, "prefix": newproj.PREFIX})


@app.post("/api/gh/new")
def gh_new_add(req: NewRepoReq):
    try:
        j = newproj.register(req.url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except livefix.ApiError as e:
        raise HTTPException(502, f"GitHub 조회 실패: {e}")
    except Exception as e:
        raise HTTPException(500, f"{type(e).__name__}: {e}")
    jid = newproj.setup_job(j["name"], wait=req.wait) if req.setup else None
    return J({"project": j, "job_id": jid})


class NewNameReq(BaseModel):
    name: str
    wait: bool = True


@app.post("/api/gh/new/setup")
def gh_new_setup(req: NewNameReq):
    if not newproj.is_new(req.name):
        raise HTTPException(404, "등록되지 않은 프로젝트")
    return {"job_id": newproj.setup_job(req.name, wait=req.wait)}


@app.post("/api/gh/new/refresh")
def gh_new_refresh(req: NewNameReq):
    try:
        return J(newproj.refresh_status(req.name))
    except KeyError:
        raise HTTPException(404, "등록되지 않은 프로젝트")


@app.get("/api/gh/new/job/{jid}/poll")
async def gh_new_poll(jid: str, start: int = 0):
    if jid not in newproj.JOBS:
        raise HTTPException(404, "작업이 없습니다")
    return J(clean(await asyncio.to_thread(newproj.poll, jid, start, 8.0)))


@app.post("/api/gh/new/job/{jid}/cancel")
def gh_new_cancel(jid: str):
    if jid in newproj.JOBS:
        newproj.JOBS[jid]["cancel"] = True
    return {"ok": True}


class NewAdrReq(BaseModel):
    name: str
    text: str
    filename: str = ""


@app.post("/api/gh/new/adr")
def gh_new_adr(req: NewAdrReq):
    """모드 B 입력: 합의된 ADR 마크다운을 새 저장소에 붙인다 (서식: '## ADR-001: 제목' + 결정(Decision) 표/본문)."""
    if not newproj.is_new(req.name):
        raise HTTPException(404, "등록되지 않은 프로젝트")
    if len(req.text) > 400_000:
        raise HTTPException(400, "ADR 파일이 너무 큽니다 (400KB 초과)")
    try:
        return J(newproj.save_adr(req.name, req.text, req.filename))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/gh/new/adr/clear")
def gh_new_adr_clear(req: NewNameReq):
    if not newproj.is_new(req.name):
        raise HTTPException(404, "등록되지 않은 프로젝트")
    newproj.clear_adr(req.name)
    return {"ok": True}


@app.get("/api/gh/linkage")
def gh_linkage():
    return J(ghloop.linkage())


@app.get("/api/gh/overview")
def gh_overview():
    return J(ghloop.overview())


@app.post("/api/gh/run")
def gh_run(req: GhReq):
    try:
        r = ghloop.start(req.project, req.mode, req.online, req.fix, req.adr_src)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": r.id}


class LiveReq(BaseModel):
    project: str


@app.get("/api/gh/live/status")
def gh_live_status(project: str):
    try:
        return J(livefix.status(project))
    except Exception as e:
        return J({"project": project, "ready": False, "steps": [{"ok": False, "what": f"{type(e).__name__}: {e}"[:300]}]})


@app.post("/api/gh/live/restore")
def gh_live_restore(req: LiveReq):
    if not livefix.live_cfg(req.project) or not livefix.token():
        raise HTTPException(400, "데모 저장소 설정 또는 github_token 없음")
    try:
        return J(livefix.restore(req.project, "(화면에서 요청)"))
    except Exception as e:
        raise HTTPException(500, f"{type(e).__name__}: {e}")


@app.get("/api/gh/live/result")
def gh_live_result(run_id: str):
    run = pipeline.RUNS.get(run_id)
    lv = getattr(run, "live", None) if run else None
    if lv is None:
        f = pipeline.RUNS_DIR / run_id / "decision_log.json"
        if f.exists():
            lv = json.loads(f.read_text(encoding="utf-8")).get("live")
    if not lv:
        raise HTTPException(404, "라이브 푸시 기록 없음")
    try:
        return J(ghloop.live_result(lv))
    except Exception as e:
        raise HTTPException(500, f"{type(e).__name__}: {e}")


@app.post("/api/gh/capture")
def gh_capture():
    return J(ghloop.capture_snapshot())


@app.get("/api/runs/{rid}")
def run_saved(rid: str):
    try:
        return J(pipeline.load_events(rid))
    except FileNotFoundError:
        raise HTTPException(404)


# ── 탭 0: 새 PDF 입력 (원 시스템 2_CODE 입력 파이프라인) ────────────────
@app.get("/api/intake/status")
def intake_status():
    try:
        st = intake.classify_status()
        return J({"available": True, **st, "code": str(botare_root() / "2_CODE") if botare_root() else None,
                  "uploads": intake.list_uploads()})
    except Exception as e:
        return J({"available": False, "error": f"{type(e).__name__}: {e}", "uploads": intake.list_uploads()})


@app.post("/api/intake/upload")
async def intake_upload(file: UploadFile = File(...), classify: bool = Form(True), scanned: bool = Form(False)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "PDF 파일만 받습니다")
    data = await file.read()
    if len(data) > 60 * 1024 * 1024:
        raise HTTPException(413, "60MB 이하 PDF만 받습니다")
    try:
        jid = intake.start_job(data, file.filename, classify, scanned)
    except Exception as e:
        raise HTTPException(500, f"{type(e).__name__}: {e}")
    return {"job_id": jid}


@app.get("/api/intake/job/{jid}/events")
async def intake_events(jid: str, start: int = 0):
    if jid not in intake.JOBS:
        raise HTTPException(404)

    async def gen():
        i = start
        while True:
            evs = await asyncio.to_thread(intake.wait_events, jid, i, 10.0)
            for e in evs:
                yield f"data: {json.dumps(clean(e), ensure_ascii=False)}\n\n"
            i += len(evs)
            if intake.JOBS[jid]["done"] and i >= len(intake.JOBS[jid]["events"]):
                break
            if not evs:
                yield ": keepalive\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/intake/job/{jid}/poll")
async def intake_poll(jid: str, start: int = 0):
    """롱폴링 (UI 기본 경로). SSE 연결이 끊겨도 start 위치부터 이어받는다."""
    if jid not in intake.JOBS:
        raise HTTPException(404, "작업이 없습니다 (서버를 다시 시작했다면 문서 목록에서 결과를 확인하세요)")
    return J(clean(await asyncio.to_thread(intake.poll, jid, start, 8.0)))


@app.get("/api/intake/jobs")
def intake_jobs():
    return J(intake.active_jobs())


@app.post("/api/intake/job/{jid}/cancel")
def intake_cancel(jid: str):
    if jid in intake.JOBS:
        intake.JOBS[jid]["cancel"] = True
    return {"ok": True}


class SelectReq(BaseModel):
    doc: str
    file: str


@app.post("/api/intake/select")
def intake_select(req: SelectReq):
    try:
        return J(intake.select(req.doc, req.file))
    except KeyError:
        raise HTTPException(404)


@app.get("/api/intake/doc")
def intake_doc(doc: str):
    try:
        return J(intake.meta(doc))
    except FileNotFoundError:
        raise HTTPException(404)


@app.get("/api/intake/image")
def intake_image(doc: str, file: str):
    p = intake.doc_dir(doc) / "extracted_images" / Path(file).name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/api/input-image")
def input_image(doc: str):
    p = pipeline._input_paths(doc)["image"]
    if not p:
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/")
def index():
    """index.html 은 캐시하지 않고, app.js·app.css·flow.js·flow.css 에는 파일 수정 시각을 붙여 업데이트 후 옛 파일이 섞이지 않게 한다."""
    from fastapi.responses import HTMLResponse
    h = (STATIC / "index.html").read_text(encoding="utf-8")
    for f in ("app.js", "app.css", "flow.js", "flow.css"):
        v = int((STATIC / f).stat().st_mtime)
        h = h.replace(f'/static/{f}"', f'/static/{f}?v={v}"')
    return HTMLResponse(h, headers={"Cache-Control": "no-store"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _warm():
    """첫 화면 반응을 위해 τ* 재생·9격자를 미리 계산하고 RAG 를 띄운다."""
    try:
        BOOT["warm"] = "재생 엔진 예열 중"
        core.replay(CFG["m_default"], CFG["mult_S"], CFG["mult_V"])
        core.grid(CFG["m_default"], 20)
        BOOT["warm"] = "완료"
    except Exception as e:
        BOOT["warm"] = f"오류: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=CFG["port"])
    ap.add_argument("--host", default=CFG["host"])
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-rag", action="store_true")
    a = ap.parse_args()
    if a.no_rag:
        CFG["use_rag"] = False
    threading.Thread(target=_warm, daemon=True).start()
    pipeline.RAG.start()
    url = f"http://{a.host}:{a.port}"
    print(f"\n  의사결정 통제형 SQA 데모  →  {url}\n")
    if CFG.get("open_browser", True) and not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    import uvicorn
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
