# -*- coding: utf-8 -*-
"""
pipeline.py — 탭 0: 운영 파이프라인 7단계 실행 (그림 5-2)

  1 입력 수집 → 2 컨텍스트 구성 → 3 후보 생성 → 4 신호 계측·분기(PQADC)
  → 5 의미 검증 → 6 검토 큐 → 7 확정

실행 방식
  live : Ollama 로 실제 생성 (실험 PC, 로컬 GPU)
  pool : '후보 생성' 단계만 RQ2 생성 풀(실험 당시 출력)에서 읽고,
         나머지 단계(신호 계측·규칙 검증·PQADC 분기·검토·저장)는 실시간 계산

두 방식 모두 신호 계측은 measure_signals.py, 규칙 검증은 rule_validator.py,
분기는 control.next_action()(= replay_rq2.replay_T 와 동일 로직)을 사용한다.
"""
from __future__ import annotations

import base64
import json
import ntpath
import random
import re
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from . import calib, control, core, ollama, ontology, sysinfo
from .config import CFG, DATA_DIR, RUNS_DIR, botare_root

STAGES = {1: "입력 수집", 2: "컨텍스트 구성", 3: "후보 생성", 4: "신호 계측·분기",
          5: "의미 검증", 6: "검토 큐", 7: "확정"}
IMAGE_SLOT = ("이 요청의 `images` 필드에 base64로 첨부된 이미지가 시스템 개념도입니다. "
              "본문 텍스트에는 그림 데이터가 없으므로 첨부 이미지를 반드시 참고하세요.")


# ── RAG (rag_module 재사용) ──────────────────────────────────────────────
class RagHolder:
    def __init__(self):
        self.rag = None
        self.module = None
        self.status = "미초기화"
        self.lock = threading.Lock()

    def start(self):
        if not CFG.get("use_rag", True):
            self.status = "사용 안 함(설정)"
            return
        threading.Thread(target=self._init, daemon=True).start()

    def _init(self):
        root = botare_root()
        if not root:
            self.status = "Bot@re-view 루트 없음 → 보조 텍스트만 사용"
            return
        self.status = "초기화 중 (임베딩 모델·BM25 로드)"
        if CFG.get("hf_offline", True):
            # 심사장 오프라인 원칙: 임베딩 모델은 로컬 캐시에서만 읽는다
            import os
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        # ChromaDB 익명 사용 통계(posthog)·LangChain 추적 끄기 — 외부 연결 0건 유지
        import os as _os
        _os.environ["ANONYMIZED_TELEMETRY"] = "False"
        _os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
        _os.environ.setdefault("DO_NOT_TRACK", "1")
        try:
            code = root / "2_CODE"
            for p in (code / "core", code / "doc_pipeline", code):
                if str(p) not in sys.path:
                    sys.path.insert(0, str(p))
            import rag_module  # noqa
            chroma = root / "5_DB" / "chroma_db_hf"
            t0 = time.time()
            self.rag = rag_module.RAGSystem(str(chroma))
            self.module = rag_module
            self.status = f"준비됨 (Chroma {chroma.name}, {time.time() - t0:.0f}초)"
        except Exception as e:
            self.rag = None
            self.status = f"사용 불가: {type(e).__name__}: {e}"[:300]


RAG = RagHolder()


# ── 실행 객체 ────────────────────────────────────────────────────────────
class Run:
    def __init__(self, doc: str, mode: str, k: int, m: str):
        self.id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        self.doc, self.mode, self.k, self.m = doc, mode, k, m
        self.events: list[dict] = []
        self.cv = threading.Condition()
        self.t0 = time.time()
        self.finished = False
        self.review: dict | None = None
        self.review_event = threading.Event()
        self.cands: dict[str, dict] = {}
        self.dir = RUNS_DIR / self.id
        self.cancel = False
        self.calib: dict | None = None   # 판정에 쓴 보정 프로파일 (calib.select)

    def emit(self, typ: str, **kw):
        with self.cv:      # 번호 매김과 추가를 한 락 안에서 (GPU 샘플러 스레드와 동시에 emit 해도 i 가 겹치지 않게)
            ev = {"i": len(self.events), "t": round(time.time() - self.t0, 3), "type": typ, **kw}
            self.events.append(ev)
            self.cv.notify_all()
        return ev

    def wait_events(self, start: int, timeout: float = 15.0) -> list[dict]:
        with self.cv:
            if len(self.events) <= start and not self.finished:
                self.cv.wait(timeout)
            return self.events[start:]


RUNS: dict[str, Run] = {}
_ACTIVE = threading.Lock()


def start(doc: str, mode: str, k: int = 1, m: str | None = None, target=None, kind: str = "pipeline", **extra) -> Run:
    m = m or CFG["m_default"]
    if doc.startswith("adr:"):
        from . import adrcheck
        adrcheck.load(doc[4:])                  # 없으면 FileNotFoundError
        mode, target = "input", _execute_adr     # 생성 없는 문서 검증 경로
        extra.setdefault("basis", "raw")
        if extra["basis"] not in ("raw", "norm"):
            raise ValueError("basis")
    if doc.startswith("upload:") and mode == "pool" and target is None:
        raise ValueError("신규 업로드 문서는 실험 풀 기록이 없어 LIVE 생성만 가능합니다")
    if m not in CFG["models"]:
        raise ValueError(f"알 수 없는 계열: {m}")
    if not _ACTIVE.acquire(blocking=False):
        raise RuntimeError("다른 실행이 진행 중입니다. 끝난 뒤 다시 시작하세요.")
    run = Run(doc, mode, k, m)
    run.kind = kind
    run.extra = extra
    RUNS[run.id] = run
    fn = target or _execute

    def _go():
        try:
            fn(run)
        except Exception as e:
            run.emit("error", msg=f"{type(e).__name__}: {e}", tb=traceback.format_exc()[-2000:])
        finally:
            _ACTIVE.release()          # 'end' 를 받은 화면이 곧바로 다음 실행을 시작할 수 있게 먼저 해제
            run.emit("end")
            run.finished = True
            with run.cv:
                run.cv.notify_all()
            _save_log(run)

    threading.Thread(target=_go, daemon=True).start()
    return run


# ── 입력·컨텍스트 ────────────────────────────────────────────────────────
def _input_paths(doc: str) -> dict:
    if doc.startswith("upload:"):
        from . import intake
        return intake.input_paths(doc[len("upload:"):])
    man = core.manifest()
    root = botare_root()
    rel = man.loc[doc, "image_rel"]
    texts_rel = man.loc[doc, "texts_rel"]
    img = None
    texts = None
    if root:
        p = root.joinpath(*re.split(r"[\\/]", rel))
        img = p if p.exists() else None
        t = root.joinpath(*re.split(r"[\\/]", texts_rel))
        texts = t if t.exists() else None
    if img is None:
        b = DATA_DIR / "inputs" / f"{doc}.png"
        img = b if b.exists() else None
    return {"image": img, "texts": texts, "image_rel": rel, "folder": ntpath.basename(ntpath.dirname(rel))}


def _supplementary(doc: str, paths: dict) -> tuple[str, str]:
    if RAG.rag and paths["image"] and paths["texts"]:
        try:
            return RAG.rag.get_supplementary_text(str(paths["image"]), str(paths["texts"]))
        except Exception:
            pass
    if paths.get("upload"):
        # RAG 없이도 원 시스템 규약대로: reasoning 파일 → 없으면 해당 페이지 텍스트
        from . import intake
        j = intake.meta(doc[len("upload:"):])
        im = next((x for x in j["images"] if x["file"] == j.get("selected")), {})
        rp = Path(j.get("class_dir", "")) / "reasoning" / (Path(j["selected"]).stem + ".txt") if j.get("class_dir") else None
        if rp and rp.exists():
            raw = rp.read_text(encoding="utf-8", errors="replace")
            try:
                if RAG.module:
                    return RAG.module.compact_reasoning_for_rag_context(raw), "reasoning"
            except Exception:
                pass
            return raw, "reasoning(원문)"
        if im.get("page"):
            tp = paths["texts"] / f"{j['doc']}_{im['page']}.txt"
            if tp.exists():
                return tp.read_text(encoding="utf-8", errors="replace"), "page"
        return "", "none"
    b = DATA_DIR / "inputs" / f"{doc}.reasoning.txt"
    if b.exists():
        raw = b.read_text(encoding="utf-8", errors="replace")
        try:
            if RAG.module:
                return RAG.module.compact_reasoning_for_rag_context(raw), "reasoning"
        except Exception:
            pass
        return raw, "reasoning(번들)"
    return "", "none"


def _search_query(folder: str) -> str:
    if "1_시스템개념도" in folder or folder == "extracted_images":
        return "시스템 개념도, 아키텍처, 시스템 구조"
    if "2_시스템구성도" in folder:
        return "시스템 구성도, 컴포넌트, 시스템 구성요소"
    return "시스템 문서, 기술 문서"


def _prompt(context: str) -> str:
    if RAG.rag is not None and getattr(RAG.rag, "prompt", None) is not None:
        return RAG.rag.prompt.format(image=IMAGE_SLOT, context=context)
    tpl = (DATA_DIR / "prompts" / "adr_prompt_template.txt").read_text(encoding="utf-8")
    return tpl.replace("{image}", IMAGE_SLOT).replace("{context}", context)


# ── 생성 ────────────────────────────────────────────────────────────────
def _gen_live(run: Run, family: str, cid: str, prompt: str, img_b64: str | None, seed: int) -> str:
    tag = CFG["models"][family]
    payload = {"model": tag, "stream": True,
               "messages": [{"role": "user", "content": prompt, "images": [img_b64] if img_b64 else []}],
               "options": {"seed": seed}}
    if CFG.get("num_predict"):
        payload["options"]["num_predict"] = int(CFG["num_predict"])
    think = calib.think_for(family)          # 내부 추론 설정을 명시한다 (부록 4). None 이면 런타임 기본값
    if think is not None:
        payload["think"] = think
    run.emit("gen_start", cand=cid, family=family, model=tag, seed=seed, source="live", think=think)
    r = ollama.stream_chat(payload, on_text=lambda t, n: run.emit("token", cand=cid, text=t),
                           on_thinking=lambda n: run.emit("thinking", cand=cid, chars=n), cancel=lambda: run.cancel)
    st = r["stats"]
    run.emit("gen_end", cand=cid, chars=len(r["text"]), elapsed=round(r["elapsed"], 1), thinking_chars=r["thinking_chars"],
             first_token=round(r["first_token"] or 0, 1), tokens=st.get("eval_count"),
             tok_per_s=round(r["tok_per_s"], 1) if r["tok_per_s"] else None, source="live",
             error=r["error"], done_reason=st.get("done_reason"), prompt_tokens=st.get("prompt_eval_count"))
    _check_gen(run, cid, tag, r)
    return r["text"]


def _check_gen(run, cid: str, tag: str, r: dict) -> None:
    """생성 호출이 실패했거나 중단됐으면 실행을 끝낸다. 실패한 호출의 빈(또는 잘린) 출력을 후보로 계측하면
    품질 신호가 아닌 것이 결정 궤적·decision_log·드리프트 감시에 섞인다."""
    if r["error"]:
        raise RuntimeError(f"생성 실패 ({cid} · {tag}): {r['error']}")
    if r["cancelled"] or run.cancel:
        raise RuntimeError("사용자 중단")


def _gen_pool(run: Run, family: str, rep: int, cid: str) -> str:
    fname = f"{run.doc}_r{rep}_{family}_ADR.md"
    p = DATA_DIR / "pool" / fname
    root = botare_root()
    if not p.exists() and root:
        p2 = root / "3_RESULT" / "rq2_pool" / fname
        if p2.exists():
            p = p2
    if not p.exists():
        raise FileNotFoundError(f"풀 산출물 없음: {fname} (build_bundle.py --all-pool 로 번들을 다시 만드세요)")
    text = p.read_text(encoding="utf-8", errors="replace")
    meta = core.pool_meta()
    rec = meta.loc[fname].to_dict() if fname in meta.index else {}
    # 실제 생성 모델은 운영 태그(CFG). pool_meta 의 Gemma 라벨은 2026-11-09에 gemma4:12b 로 정정됨(정정기록_gemma태그_20261109.md)
    run.emit("gen_start", cand=cid, family=family, model=CFG["models"][family],
             recorded_label=rec.get("ollama_model"),
             seed=rec.get("seed"), source="pool", file=fname,
             recorded_elapsed=rec.get("elapsed_sec"), recorded_at=rec.get("timestamp"))
    cps = float(CFG.get("pool_stream_cps", 900))
    step = max(20, int(cps * 0.1))
    for i in range(0, len(text), step):
        if run.cancel:
            break
        run.emit("token", cand=cid, text=text[i:i + step])
        time.sleep(step / cps)
    run.emit("gen_end", cand=cid, chars=len(text), elapsed=None,
             recorded_elapsed=rec.get("elapsed_sec"), source="pool")
    if run.cancel:
        raise RuntimeError("사용자 중단")
    return text


# ── 신호·규칙 ───────────────────────────────────────────────────────────
def _rule_explain(rule: dict, text: str) -> dict:
    t = text.lower()
    hit = lambda xs: [x for x in (xs or []) if x.lower() in t]
    out = {"id": rule["id"], "type": rule["type"], "severity": rule["severity"],
           "description": rule["description"]}
    if rule["type"] in ("existence", "constraint"):
        out["trigger_hit"] = hit(rule.get("trigger"))
    if rule["type"] == "existence":
        out["require_hit"] = hit(rule.get("require"))
    if rule["type"] == "constraint":
        out["forbid_hit"] = [c for c in rule.get("forbid_all", []) if all(x.lower() in t for x in c)]
    if rule["type"] == "relation":
        out["subject_hit"] = hit(rule.get("subject"))
        out["object_hit"] = hit(rule.get("object"))
        out["relation_hit"] = hit(rule.get("allowed_relations"))
    return out


def measure(text: str, w_ref: float | None = None) -> dict:
    MS, RV = core.mod("measure_signals"), core.mod("rule_validator")
    q = MS.measure_q_components(text)
    s = MS.measure_s(text)
    rich = min(1.0, q["words"] / (w_ref or core.w_ref()))
    Q = round(0.5 * rich + 0.5 * q["five_element_ratio"], 4)
    rv = RV.evaluate_document(text, core.rules())
    applicable = []
    onto = ontology.grounding(text, core.rules())   # 근거 기록만 한다. 적용, 통과, C, hard 판정에는 쓰지 않는다
    for r in core.rules():
        a, ok = RV.evaluate_rule(r, text)
        if a:
            x = {**_rule_explain(r, text), "passed": ok}
            if r["type"] == "relation" and r["id"] in onto:
                x["onto"] = onto[r["id"]]
            applicable.append(x)
    return {"Q": Q, "S": float(s["S"]), "C": float(rv["C"]), "hard": bool(rv["hard_violation"]),
            "words": q["words"], "richness": round(rich, 4), "five_elements": q["five_elements"],
            "s_checks": {k: s[k] for k in ("h1_report", "adr_section", "adr_table", "risk_section",
                                           "risk_count_5")},
            "risk_items": s["risk_items"], "risk_field_ratio": s["risk_field_ratio"],
            "n_applicable": rv["n_applicable"], "n_valid": rv["n_valid"],
            "violations": rv["violations"], "rules_applied": applicable}


# ── 실행 본체 ────────────────────────────────────────────────────────────
def _stage(run: Run, n: int, state: str, **kw):
    run.emit("stage", n=n, name=STAGES[n], state=state, **kw)


def _gpu_sampler(run: Run, stop: threading.Event):
    peak = 0
    while not stop.wait(2.0):
        g = sysinfo.gpu()
        if g:
            peak = max(peak, g["mem_used_mb"])
            run.emit("gpu", used_mb=g["mem_used_mb"], total_mb=g["mem_total_mb"], util=g["util_pct"], peak_mb=peak)


def _execute(run: Run):
    m = run.m
    run.calib = calib.select(run.mode, m)     # 풀 재생은 논문 기준, LIVE 는 현재 실행 환경과 일치하는 프로파일
    tau = run.calib["tau"]
    run.emit("meta", run_id=run.id, doc=run.doc, mode=run.mode, k=run.k, m_default=m,
             model=CFG["models"][m], tau=tau, w_ref=run.calib["w_ref"],
             calib={k: run.calib.get(k) for k in ("name", "label", "env_match", "note")},
             think={f: calib.think_for(f) for f in CFG["models"]} if run.mode == "live" else None,
             mult={"S": CFG["mult_S"], "V": CFG["mult_V"]}, rag=RAG.status,
             scripts=core.script_info(), gpu=sysinfo.gpu(), net=sysinfo.external_connections())
    stop = threading.Event()
    threading.Thread(target=_gpu_sampler, args=(run, stop), daemon=True).start()
    try:
        _execute_inner(run, m, tau)
    finally:
        stop.set()


def _execute_inner(run: Run, m: str, tau: dict):
    # 1 입력 수집
    _stage(run, 1, "start")
    paths = _input_paths(run.doc)
    img_b64 = base64.b64encode(paths["image"].read_bytes()).decode() if paths["image"] else None
    run.emit("input", doc=run.doc, image=bool(img_b64), image_rel=paths["image_rel"],
             image_src="신규 업로드" if paths.get("upload") else ("원본" if paths["image"] and botare_root() and str(botare_root()) in str(paths["image"]) else "번들"))
    _stage(run, 1, "end")

    # 2 컨텍스트 구성
    _stage(run, 2, "start", rag=RAG.status)
    t0 = time.time()
    supp, src = _supplementary(run.doc, paths)
    retrieved = []
    if RAG.rag is not None:
        q = _search_query(paths["folder"])
        try:
            docs = RAG.rag.retriever.invoke(q)
            retrieved = [{"source": (d.metadata or {}).get("source") or (d.metadata or {}).get("file_name") or "",
                          "page": (d.metadata or {}).get("page"),
                          "preview": (d.page_content or "")[:280], "len": len(d.page_content or "")}
                         for d in docs]
            ctx_docs = "\n".join(d.page_content for d in docs)
        except Exception as e:
            ctx_docs = ""
            run.emit("info", msg=f"검색 실패: {e}")
    else:
        q = None
        ctx_docs = ""
    label = {"reasoning": "이미지 분류 근거 (reasoning)", "page": "현재 페이지 텍스트 (reasoning 파일 없음)"}.get(
        src.split("(")[0], "참고 텍스트")
    context = f"검색된 관련 문서:\n{ctx_docs}\n\n{label}:\n{supp}"
    # 구조 검색(SPARQL): 보조 텍스트에서 인식한 SAREF4AGRI 개념의 관계를 조회해 제약 섹션으로 앞에 붙인다.
    # LIVE 생성에만 넣는다. 실험 풀 재생은 실험 당시 생성물을 읽으므로(그 프롬프트에는 제약 섹션이 없었다) 넣지 않고 사유만 알린다.
    cs, cs_skip = None, None
    if run.mode == "live":
        cs = ontology.constraint_section(supp)
    elif CFG.get("structure_search", False):
        cs_skip = "실험 풀 재생에는 적용하지 않음 — 실험 당시 생성물을 읽으며 그 프롬프트에는 제약 섹션이 없었다 (LIVE 생성에만 주입)"
    if cs and cs["section"]:
        context = cs["section"] + "\n\n" + context
    ss_rec = {"setting": bool(CFG.get("structure_search", False)), "applied": bool(cs and cs["section"]),
              "n_lines": cs["n_lines"] if cs else 0, "chars": len(cs["section"]) if cs else 0,
              "entities": [c for c, _ in cs["entities"]] if cs else [], "skip": cs_skip}
    prompt = _prompt(context)
    run.emit("context", query=q, retrieved=retrieved, supp_source=src, supp_preview=supp[:600],
             supp_len=len(supp), prompt_len=len(prompt), elapsed=round(time.time() - t0, 2),
             rag=RAG.status, onto=ontology.status(),
             constraint=({"entities": cs["entities"], "n_lines": cs["n_lines"], "lines": cs.get("lines", [])[:24],
                          "len": len(cs["section"])} if cs is not None else None), constraint_skip=cs_skip)
    _stage(run, 2, "end")

    # 3·4 생성 ↔ 신호 계측·분기 (PQADC 루프)
    st = control.State(tau=tau)
    reps = [(run.k - 1 + i) % 5 + 1 for i in range(5)]
    seed_base = random.SystemRandom().randrange(1, 2**31 - 1)
    texts: dict[str, str] = {}
    gen_count = 0

    def generate(family: str, rep: int) -> dict:
        nonlocal gen_count
        cid = f"{family}·r{rep}" if run.mode == "pool" else f"{family}·{gen_count + 1}"
        _stage(run, 3, "start", cand=cid)
        if run.mode == "live":
            text = _gen_live(run, family, cid, prompt, img_b64, seed_base + gen_count)
        else:
            text = _gen_pool(run, family, rep, cid)
        gen_count += 1
        _stage(run, 3, "end", cand=cid)
        _stage(run, 4, "start", cand=cid)
        sig = measure(text, w_ref=(run.calib or {}).get("w_ref"))
        c = {"id": cid, "family": family, "rep": rep, **{k: sig[k] for k in ("Q", "S", "C", "hard")}}
        c["P"] = control.P(c)
        texts[cid] = text
        run.cands[cid] = {**c, "signals": sig}
        run.emit("signals", cand=cid, family=family, rep=rep, P=c["P"], acc=control.acc_detail(c, tau),
                 **{k: v for k, v in sig.items() if k != "rules_applied"})
        return c

    while True:
        if run.cancel:
            raise RuntimeError("사용자 중단")
        a = control.next_action(st)
        if a == "done":
            break
        if a == "generate":
            if len(st.cands) >= 1 + control.R_MAX:
                raise RuntimeError("재시도 상한 초과 — 결정 함수 오류")
            idx = len(st.cands)
            if idx > 0:
                run.emit("decision", step=st.steps[-1] if st.steps else None, action="retry")
            st.cands.append(generate(m, reps[idx]))
            continue
        if a == "ensemble":
            run.emit("decision", step=st.steps[-1], action="ensemble",
                     msg="V > τ_V → 이질 계열 앙상블 (타 계열 2회 추가 생성)")
            # 구성원 = 기본 계열의 D₁ + 타 계열 2개 (replay_T 의 others 와 동일 구성)
            members = [st.cands[0]]
            for fam in [f for f in ("gemma", "qwen", "ministral") if f != m]:
                members.append(generate(fam, run.k))
            st.members = members
    run.emit("decision", step=st.steps[-1] if st.steps else None, action="final",
             result=st.done, calls=st.done["calls"], generated=gen_count,
             steps=st.steps)
    _stage(run, 4, "end", path=st.done["path"])

    # 5 의미 검증 (채택 후보)
    _stage(run, 5, "start")
    chosen = st.done["chosen"]
    sig = run.cands[chosen]["signals"]
    run.emit("semantic", cand=chosen, C=sig["C"], hard=sig["hard"], n_applicable=sig["n_applicable"],
             n_valid=sig["n_valid"], rules=sig["rules_applied"],
             ruleset="v1.0 (13개: 존재 6·관계 3·제약 4, hard 2)")
    _stage(run, 5, "end")

    # 6 검토 큐 (human-in-the-loop)
    _stage(run, 6, "start")
    need = "검토 필요 (상향 위임)" if st.done["escalated"] else "확정 승인 대기"
    run.emit("queue", cand=chosen, status=need, path=st.done["path"], escalated=st.done["escalated"],
             candidates=[{k: v for k, v in c.items() if k != "signals"} for c in run.cands.values()])
    run.review_event.wait(timeout=1800)
    rv = run.review or {"decision": "timeout", "note": ""}
    run.emit("reviewed", **rv)
    _stage(run, 6, "end")

    # 7 확정
    _stage(run, 7, "start")
    run.dir.mkdir(parents=True, exist_ok=True)
    for cid, t in texts.items():
        (run.dir / f"candidate_{cid.replace('·', '_')}.md").write_text(t, encoding="utf-8")
    try:   # 탭 1 신규 문서 채점용: 외부 LLM 레퍼런스를 같은 입력으로 만들 수 있게 프롬프트를 남긴다
        (run.dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    except Exception:
        pass
    final_id = rv.get("pick") or chosen
    if rv["decision"] == "approve":
        (run.dir / "ADR_confirmed.md").write_text(texts[final_id], encoding="utf-8")
    log = {"run_id": run.id, "doc": run.doc, "mode": run.mode, "rotation": run.k,
           "m_default": m, "model_tags": CFG["models"], "tau": tau, "w_ref": (run.calib or {}).get("w_ref", core.w_ref()),
           "calibration": {k: (run.calib or {}).get(k) for k in ("name", "label", "env_match", "note", "env")},
           "think": {f: calib.think_for(f) for f in CFG["models"]} if run.mode == "live" else None,
           "decision": st.done, "steps": st.steps, "review": rv, "final_candidate": final_id,
           "candidates": {cid: {k: v for k, v in c.items() if k != "signals"} | {
               "violations": c["signals"]["violations"], "n_applicable": c["signals"]["n_applicable"]}
               for cid, c in run.cands.items()},
           "scripts": core.script_info(), "rag": RAG.status,
           "structure_search": ss_rec, "ontology": ontology.info(),
           "saved_at": datetime.now().isoformat(timespec="seconds")}
    (run.dir / "decision_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    run.emit("saved", dir=str(run.dir), files=sorted(p.name for p in run.dir.iterdir()),
             confirmed=rv["decision"] == "approve")
    _stage(run, 7, "end")


# ── ADR 문서 검증 (생성 없음 · 탭 1) ──────────────────────────────────────
STAGES_ADR = {1: "입력 ADR", 2: "형식 진단", 3: "후보 생성 (없음)", 4: "신호 계측·관문", 5: "의미 검증", 6: "검토 큐", 7: "검증 기록"}


def _execute_adr(run: Run):
    from . import adrcheck
    m = run.m
    tau = core.thresholds(m, CFG["mult_S"], CFG["mult_V"])
    meta, text = adrcheck.load(run.doc[4:])
    basis = run.extra.get("basis", "raw")
    run.emit("meta", run_id=run.id, doc=run.doc, mode="input", k=None, m_default=m, model="(입력 ADR — 생성 없음)",
             tau=tau, w_ref=core.w_ref(), mult={"S": CFG["mult_S"], "V": CFG["mult_V"]}, rag=None,
             scripts=core.script_info(), gpu=None, net=sysinfo.external_connections(), input=True, basis=basis,
             stage_names=STAGES_ADR)
    st_ = lambda n, state, **kw: run.emit("stage", n=n, name=STAGES_ADR[n], state=state, **kw)

    # 1 입력 ADR
    st_(1, "start")
    its = adrcheck.items(text)
    hangul = adrcheck.hangul_ratio(text)
    run.emit("adr_doc", **meta, items=its, hangul=round(hangul, 3), preview=text[:600])
    st_(1, "end")

    # 2 형식 진단 (계측기가 전제하는 템플릿과의 차이)
    st_(2, "start")
    fmt = adrcheck.detect_format(text)
    norm = adrcheck.normalize(text)
    run.emit("adr_format", **fmt, normalized=norm["changed"], moves=norm["moves"], missing=norm["missing"],
             norm_preview=norm["text"][:1500] if norm["changed"] else None)
    st_(2, "end")

    # 3 후보 생성 — 없음. 입력 본문을 후보 1건으로 보여 준다
    st_(3, "start", cand="input")
    cid = "input"
    run.emit("gen_start", cand=cid, family="input", model="입력 ADR", seed=None, source="input", file=meta.get("file"),
             origin=meta.get("origin"))
    run.emit("token", cand=cid, text=text)
    run.emit("gen_end", cand=cid, chars=len(text), elapsed=None, source="input")
    texts = {cid: text}
    if norm["changed"]:
        run.emit("gen_start", cand="norm", family="norm", model="형식 정규화본", seed=None, source="norm")
        run.emit("token", cand="norm", text=norm["text"])
        run.emit("gen_end", cand="norm", chars=len(norm["text"]), elapsed=None, source="norm")
        texts["norm"] = norm["text"]
    st_(3, "end", cand=cid, skipped=True)

    # 4 신호 계측·관문 (정의 3.5 Acc(D) — 재시도·앙상블 없음)
    st_(4, "start", cand=cid)
    sig = measure(text)
    c = {"id": cid, "family": "input", "rep": 0, **{k: sig[k] for k in ("Q", "S", "C", "hard")}}
    c["P"] = control.P(c)
    acc = control.acc_detail(c, tau)
    run.cands[cid] = {**c, "signals": sig}
    run.emit("signals", cand=cid, family="input", rep=0, P=c["P"], acc=acc, input=True,
             **{k: v for k, v in sig.items() if k != "rules_applied"})
    sig_n = acc_n = None
    if norm["changed"]:
        sig_n = measure(norm["text"])
        cn = {"id": "norm", "family": "norm", "rep": 0, **{k: sig_n[k] for k in ("Q", "S", "C", "hard")}}
        cn["P"] = control.P(cn)
        acc_n = control.acc_detail(cn, tau)
        run.cands["norm"] = {**cn, "signals": sig_n}
        run.emit("signals", cand="norm", family="norm", rep=0, P=cn["P"], acc=acc_n, input=True, norm=True,
                 **{k: v for k, v in sig_n.items() if k != "rules_applied"})
    v = adrcheck.verdict(sig, acc, tau, sig_n, acc_n, basis=basis, hangul=hangul)
    judged = "norm" if (basis == "norm" and sig_n) else cid
    steps = [{"kind": "input", "msg": "입력 ADR 1건 — 생성 후보가 아니므로 재시도·앙상블(PQADC 분기)은 적용하지 않고 수용 조건 Acc(D) 만 관문으로 판정"}]
    steps += [{"kind": "reason", "msg": f"[{r['kind']}] {r['msg']}"} for r in v["reasons"]]
    if v["format_only"]:
        steps.append({"kind": "format", "msg": "형식 정규화본은 Acc(D)=1 — 미달 원인은 템플릿 형식 미준수 (내용은 기준 충족)"})
    result = {"path": v["path"], "chosen": judged, "calls": 0, "escalated": v["path"] != "pass",
              "reason": v["label"] + (" · 판정 기준: 형식 정규화본" if judged == "norm" else " · 판정 기준: 원문(논문 계측기 그대로)")}
    run.emit("decision", step=steps[-1], action="final", result=result, calls=0, generated=0, steps=steps, verdict=v)
    st_(4, "end", path=v["path"])

    # 5 의미 검증
    st_(5, "start")
    sj = run.cands[judged]["signals"]
    run.emit("semantic", cand=judged, C=sj["C"], hard=sj["hard"], n_applicable=sj["n_applicable"],
             n_valid=sj["n_valid"], rules=sj["rules_applied"], ruleset="v1.0 (13개: 존재 6·관계 3·제약 4, hard 2)",
             notes=v["notes"])
    st_(5, "end")

    # 6 검토 큐
    st_(6, "start")
    status = {"pass": "검증 확정 승인 대기", "revise": "보완 요청 — 검토자 확인", "escalate_hard": "검토 필요 (hard 위반 · 상향 위임)"}[v["path"]]
    run.emit("queue", cand=judged, status=status, path=v["path"], escalated=v["path"] != "pass", input=True,
             verdict=v, candidates=[{k: x for k, x in cc.items() if k != "signals"} for cc in run.cands.values()])
    run.review_event.wait(timeout=1800)
    rv = run.review or {"decision": "timeout", "note": ""}
    run.emit("reviewed", **rv)
    st_(6, "end")

    # 7 검증 기록 (SQA 산출물)
    st_(7, "start")
    run.dir.mkdir(parents=True, exist_ok=True)
    (run.dir / "ADR_input.md").write_text(text, encoding="utf-8")
    if norm["changed"]:
        (run.dir / "ADR_normalized.md").write_text(norm["text"], encoding="utf-8")
    if rv["decision"] == "approve":
        (run.dir / "ADR_verified.md").write_text(text, encoding="utf-8")
    rep_md = adrcheck.report_md(meta, fmt, sig, acc, tau, v, sig_n, norm, rv, f"{CFG['models'].get(m, m)}({m})", run.id)
    (run.dir / "verification_report.md").write_text(rep_md, encoding="utf-8")
    log = {"run_id": run.id, "kind": "adrcheck", "doc": run.doc, "mode": "input", "m_default": m, "tau": tau,
           "w_ref": core.w_ref(), "input": meta, "format": fmt, "basis": basis,
           "decision": {**result, "verdict": v}, "steps": steps, "review": rv, "final_candidate": judged,
           "signals": {"raw": {k: x for k, x in sig.items() if k != "rules_applied"},
                       "norm": ({k: x for k, x in sig_n.items() if k != "rules_applied"} if sig_n else None)},
           "acc": {"raw": acc, "norm": acc_n}, "scripts": core.script_info(), "ontology": ontology.info(),
           "saved_at": datetime.now().isoformat(timespec="seconds")}
    (run.dir / "decision_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    run.emit("saved", dir=str(run.dir), files=sorted(p.name for p in run.dir.iterdir()),
             confirmed=rv["decision"] == "approve", report=rep_md)
    st_(7, "end")


def _save_log(run: Run):
    try:
        run.dir.mkdir(parents=True, exist_ok=True)
        with open(run.dir / "events.jsonl", "w", encoding="utf-8") as f:
            for e in run.events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    except Exception:
        pass


def submit_review(run_id: str, decision: str, note: str = "", pick: str | None = None, data: dict | None = None) -> None:
    run = RUNS.get(run_id)
    if not run:
        raise KeyError(run_id)
    run.review = {"decision": decision, "note": note, "pick": pick, "data": data,
                  "at": datetime.now().isoformat(timespec="seconds")}
    run.review_event.set()


def saved_runs() -> list[dict]:
    out = []
    if not RUNS_DIR.exists():
        return out
    for d in sorted(RUNS_DIR.iterdir(), reverse=True):
        lp = d / "decision_log.json"
        if d.is_dir() and lp.exists() and (d / "events.jsonl").exists():
            try:
                lg = json.loads(lp.read_text(encoding="utf-8"))
                out.append({"run_id": d.name, "doc": lg["doc"], "mode": lg["mode"], "m_default": lg.get("m_default", "qwen"),
                            "kind": lg.get("kind", "pipeline"), "online": lg.get("online"),
                            "path": lg["decision"]["path"], "review": lg["review"]["decision"],
                            "saved_at": lg["saved_at"]})
            except Exception:
                continue
    return out


def load_events(run_id: str) -> list[dict]:
    p = RUNS_DIR / run_id / "events.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
