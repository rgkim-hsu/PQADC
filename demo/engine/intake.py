# -*- coding: utf-8 -*-
"""
intake.py — 탭 0 '새 PDF 입력': 원 시스템(2_CODE)의 입력 파이프라인을 그대로 import 해 실행

  ① PDF → 이미지   doc_pipeline/pdf_image_extractor.extract_images_from_pdf   (내장 이미지)
                   doc_pipeline/pdf_image_extractor_scanned.extract_images_from_pdf (스캔 PDF, 윤곽 검출)
  ② PDF → 텍스트   doc_pipeline/pdf_text_extractor.extract_text_from_pdf     ({stem}_{page}.txt)
  ③ 개념도 분류    classification/classify_image_vlm (ConvNeXt 4_MODELS/convnext_best.pth + 비전 LLM)
                   classification/classify_helpers.save_reasoning_file      (분류 근거 → reasoning/*.txt)
  ④ 이후           기존 탭 0 파이프라인 (rag_module.RAGSystem 검색 → 생성 → PQADC → 검토)

산출물은 원 시스템(ui/app.py)과 같은 구조로 runs/uploads/<문서>/ 에 남긴다:
  <문서>.pdf, extracted_images/*.png, extracted_texts/<문서>_<p>.txt,
  classified_images/<모델>/{1_시스템개념도,2_시스템구성도,3_기타,filtered_out}/, reasoning/<이미지>.txt
원 코드는 수정하지 않는다. ConvNeXt 가중치나 비전 모델이 없으면 분류를 건너뛰고 사용자가 이미지를 고른다.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from .config import CFG, RUNS_DIR, botare_root

UPLOADS = RUNS_DIR / "uploads"
CLASS_MODEL = "ministral-3:14b"          # classify_image_vlm 의 기본값 (실험과 동일)
_mods: dict = {}


def _code() -> Path | None:
    r = botare_root()
    return r / "2_CODE" if r else None


def mods() -> dict:
    """원 시스템 모듈을 한 번만 import (core·doc_pipeline·classification 경로 추가)."""
    if _mods:
        return _mods
    code = _code()
    if not code:
        raise RuntimeError("Bot@re-view 루트가 없어 입력 파이프라인(2_CODE)을 쓸 수 없습니다")
    for d in ("core", "doc_pipeline", "classification"):
        p = str(code / d)
        if p not in sys.path:
            sys.path.insert(0, p)
    import importlib
    for n in ("pdf_image_extractor", "pdf_text_extractor"):
        _mods[n] = importlib.import_module(n)
    for n in ("pdf_image_extractor_scanned", "classify_image_vlm", "classify_helpers", "config_constants"):
        try:
            _mods[n] = importlib.import_module(n)
        except Exception as e:             # 선택 모듈: 없으면 해당 기능만 끈다
            _mods[n] = None
            _mods.setdefault("_errors", {})[n] = f"{type(e).__name__}: {e}"[:200]
    return _mods


def safe_name(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r"[^\w\-가-힣.]+", "_", stem).strip("._") or "doc"
    return stem[:80]


def doc_dir(doc: str) -> Path:
    return UPLOADS / doc


def list_uploads() -> list[dict]:
    out = []
    if not UPLOADS.exists():
        return out
    for d in sorted(UPLOADS.iterdir()):
        m = d / "intake.json"
        if d.is_dir() and m.exists():
            try:
                j = json.loads(m.read_text(encoding="utf-8"))
                out.append({"doc": d.name, "pages": j.get("pages"), "images": len(j.get("images", [])),
                            "classified": j.get("classified", False), "selected": j.get("selected"),
                            "concept": [i["file"] for i in j.get("images", []) if i.get("cls") == "concept"],
                            "at": j.get("at")})
            except Exception:
                continue
    return out


_META_LOCK = threading.RLock()   # 분류 스레드와 '개념도 선택' 요청이 intake.json 을 동시에 쓰지 않도록


def meta(doc: str) -> dict:
    with _META_LOCK:
        return json.loads((doc_dir(doc) / "intake.json").read_text(encoding="utf-8"))


def _save_meta(doc: str, j: dict, keep_selected: bool = False) -> None:
    """keep_selected=True: 디스크에 이미 있는 사용자 선택을 덮어쓰지 않는다 (분류 도중 선택한 경우)."""
    with _META_LOCK:
        f = doc_dir(doc) / "intake.json"
        if keep_selected and f.exists():
            try:
                cur = json.loads(f.read_text(encoding="utf-8")).get("selected")
                if cur:
                    j["selected"] = cur
            except Exception:
                pass
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)


# ── ①② 추출 ────────────────────────────────────────────────────────────
def ingest(pdf_bytes: bytes, filename: str, emit=None, scanned: bool = False) -> dict:
    M = mods()
    doc = safe_name(filename)
    d = doc_dir(doc)
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    pdf = d / f"{doc}.pdf"
    pdf.write_bytes(pdf_bytes)
    t0 = time.time()
    # ① 이미지: 원 코드는 <pdf_dir>/<stem>_images 에 저장 → extracted_images 로 이름만 맞춘다 (app.py 와 동일)
    if scanned and M.get("pdf_image_extractor_scanned"):
        # 원 함수는 image_paths 만 돌려주고 파일명은 {stem}_{page}_{idx}.png (output_dir 은 인자로 받음)
        out_dir = str(d / "extracted_images")
        paths = M["pdf_image_extractor_scanned"].extract_images_from_pdf(str(pdf), out_dir)
        how = "pdf_image_extractor_scanned (페이지 렌더링 + 윤곽 검출)"
    else:
        out_dir, paths = M["pdf_image_extractor"].extract_images_from_pdf(str(pdf))
        how = "pdf_image_extractor (내장 이미지 추출)"
    img_dir = d / "extracted_images"
    if Path(out_dir) != img_dir:
        if img_dir.exists():
            shutil.rmtree(img_dir)
        Path(out_dir).rename(img_dir)
    # ② 텍스트
    txt_dir, tpaths = M["pdf_text_extractor"].extract_text_from_pdf(str(pdf), output_dir=str(d / "extracted_texts"))
    images = []
    for p in sorted(img_dir.glob("*.png"), key=lambda x: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", x.name)]):
        try:
            from PIL import Image
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            w = h = None
        # 페이지 번호: 일반 추출 {page}_{idx} · 스캔 추출 {stem}_{page}_{idx}
        m = re.search(r"(\d+)_(\d+)$", p.stem)
        images.append({"file": p.name, "page": int(m.group(1)) if m else None, "w": w, "h": h, "cls": None})
    j = {"doc": doc, "pdf": pdf.name, "pages": len(tpaths), "images": images, "extract_how": how,
         "elapsed": round(time.time() - t0, 1), "classified": False, "selected": None,
         "at": datetime.now().isoformat(timespec="seconds"), "source": "2_CODE/doc_pipeline (원 시스템 코드 import)"}
    _save_meta(doc, j)
    return j


# ── ③ 분류 ──────────────────────────────────────────────────────────────
_CONVNEXT = {"model": None, "tried": False, "error": None}


def _convnext():
    if not _CONVNEXT["tried"]:
        _CONVNEXT["tried"] = True
        try:
            _CONVNEXT["model"] = mods()["classify_image_vlm"].load_convnext_model()
            if _CONVNEXT["model"] is None:
                _CONVNEXT["error"] = "4_MODELS/convnext_best.pth 를 찾지 못함"
        except Exception as e:
            _CONVNEXT["error"] = f"{type(e).__name__}: {e}"[:200]
    return _CONVNEXT["model"]


def classify_status() -> dict:
    M = mods()
    return {"available": bool(M.get("classify_image_vlm")), "convnext": _convnext() is not None,
            "convnext_error": _CONVNEXT["error"], "vision_model": CLASS_MODEL,
            "errors": M.get("_errors", {})}


def classify(doc: str, emit=None, cancel=None) -> dict:
    """원 시스템의 process_single_image_vision 을 이미지마다 호출하고 app.py 와 같은 폴더 구조로 복사·근거 저장."""
    M = mods()
    V, H, C = M["classify_image_vlm"], M["classify_helpers"], M["config_constants"]
    j = meta(doc)
    d = doc_dir(doc)
    img_dir = d / "extracted_images"
    model = _convnext()
    cls_root = d / "classified_images" / re.sub(r"[^\w.-]+", "_", CLASS_MODEL)
    for f in C.CLASS_FOLDERS:
        (cls_root / f).mkdir(parents=True, exist_ok=True)
    reasoning = cls_root / C.REASONING_FOLDER
    n = len(j["images"])
    j["classifying"] = True
    j["progress"] = {"i": 0, "n": n}
    _save_meta(doc, j, keep_selected=True)
    for i, im in enumerate(j["images"], 1):
        if cancel and cancel():
            break
        p = img_dir / im["file"]
        t0 = time.time()
        if emit:
            emit("intake_cls", i=i, n=n, file=im["file"], state="start")
        try:
            ok, why = V.is_diagram_image(str(p))
        except Exception as e:
            ok, why = True, f"필터 오류 무시: {e}"
        if not ok:
            final = C.FILTERED_FOLDER
            res = None
            im.update(cls="filtered", final=final, why=why, conf=None, llm=None)
        else:
            res = None
            try:
                res = V.process_single_image_vision(str(p), model, model_name=CLASS_MODEL)
            except Exception as e:
                im["error"] = f"{type(e).__name__}: {e}"[:200]
            if res:
                final = res["final_classification"]
                dr, lr = res.get("diagram_result") or {}, res.get("llm_result") or {}
                im.update(final=final, conf=round(float(dr.get("confidence", 0) or 0), 4),
                          diagram=dr.get("predicted_class"),
                          llm={"classification": lr.get("classification"), "confidence": lr.get("confidence"),
                               "reasoning": (lr.get("reasoning") or "")[:1200], "key_indicators": lr.get("key_indicators")},
                          cls={"1_시스템개념도": "concept", "2_시스템구성도": "config"}.get(final, "other"))
                H.save_reasoning_file(p, final, reasoning, dr, lr)
            else:
                final = C.OTHER_FOLDER
                im.update(final=final, cls="other", conf=None, llm=None)
        try:
            shutil.copy2(p, cls_root / final / p.name)
        except Exception:
            pass
        im["elapsed"] = round(time.time() - t0, 1)
        j["progress"] = {"i": i, "n": n}
        if emit:
            emit("intake_cls", i=i, n=n, file=im["file"], state="end", cls=im.get("cls"), final=im.get("final"),
                 conf=im.get("conf"), llm=im.get("llm"), elapsed=im["elapsed"], why=im.get("why"), error=im.get("error"))
        _save_meta(doc, j, keep_selected=True)
    j["classifying"] = False
    j["classified"] = True
    j["class_model"] = CLASS_MODEL
    j["convnext"] = model is not None
    j["class_dir"] = str(cls_root)
    concept = [im["file"] for im in j["images"] if im.get("cls") == "concept"]
    with _META_LOCK:
        try:
            j["selected"] = meta(doc).get("selected") or j.get("selected")
        except Exception:
            pass
        j["auto_selected"] = False
        if concept and not j.get("selected"):
            j["selected"] = concept[0]
            j["auto_selected"] = True
        _save_meta(doc, j)
    return j


def select(doc: str, file: str) -> dict:
    with _META_LOCK:
        j = meta(doc)
        if file not in [im["file"] for im in j["images"]]:
            raise KeyError(file)
        j["selected"] = file
        _save_meta(doc, j)
    return j


def input_paths(doc: str) -> dict:
    """pipeline._input_paths 와 같은 형태. 선택 이미지는 분류 폴더의 사본(reasoning 경로 규약)을 우선한다."""
    j = meta(doc)
    d = doc_dir(doc)
    sel = j.get("selected")
    if not sel:
        raise RuntimeError("개념도 이미지를 먼저 선택하세요")
    img = d / "extracted_images" / sel
    folder = "extracted_images"
    im = next((x for x in j["images"] if x["file"] == sel), {})
    if j.get("class_dir") and im.get("final"):
        c = Path(j["class_dir"]) / im["final"] / sel
        if c.exists():
            img, folder = c, im["final"]
    return {"image": img, "texts": d / "extracted_texts", "image_rel": f"runs/uploads/{doc}/{folder}/{sel}",
            "folder": folder, "upload": True}


# ── 백그라운드 작업 (업로드 → 추출 → 분류) ────────────────────────────────
JOBS: dict[str, dict] = {}


def start_job(pdf_bytes: bytes, filename: str, do_classify: bool, scanned: bool = False) -> str:
    jid = datetime.now().strftime("%H%M%S") + "-" + safe_name(filename)[:20]
    job = {"id": jid, "events": [], "done": False, "cancel": False, "doc": None, "cv": threading.Condition()}
    JOBS[jid] = job

    def emit(typ, **kw):
        with job["cv"]:
            job["events"].append({"i": len(job["events"]), "type": typ, **kw})
            job["cv"].notify_all()

    def go():
        try:
            emit("intake_stage", n=1, state="start", msg="PDF 저장 · 이미지·텍스트 추출 (원 시스템 doc_pipeline)")
            j = ingest(pdf_bytes, filename, emit, scanned)
            job["doc"] = j["doc"]
            job["n_images"] = len(j["images"])
            emit("intake_extracted", doc=j["doc"], pages=j["pages"], images=j["images"], how=j["extract_how"], elapsed=j["elapsed"])
            emit("intake_stage", n=1, state="end")
            if do_classify and j["images"]:
                st = classify_status()
                emit("intake_stage", n=2, state="start", msg=f"개념도 분류 (ConvNeXt {'✓' if st['convnext'] else '✗ ' + str(st['convnext_error'])} + 비전 LLM {CLASS_MODEL})")
                j = classify(j["doc"], emit, cancel=lambda: job["cancel"])
                emit("intake_classified", doc=j["doc"], images=j["images"], selected=j.get("selected"), auto=j.get("auto_selected"), convnext=j.get("convnext"))
                emit("intake_stage", n=2, state="end")
            else:
                emit("intake_stage", n=2, state="end", skipped=True)
        except Exception as e:
            emit("error", msg=f"{type(e).__name__}: {e}", tb=traceback.format_exc()[-1500:])
            if job.get("doc"):
                try:
                    with _META_LOCK:
                        m = meta(job["doc"])
                        m["classifying"] = False
                        _save_meta(job["doc"], m)
                except Exception:
                    pass
        finally:
            job["done"] = True
            emit("end")
            with job["cv"]:
                job["cv"].notify_all()

    threading.Thread(target=go, daemon=True).start()
    return jid


def poll(jid: str, start: int, timeout: float = 8.0) -> dict:
    """SSE 대신 쓰는 롱폴링: 새 이벤트가 생기거나 timeout 이 지나면 돌려준다 (연결이 끊겨도 이어받기 가능)."""
    job = JOBS[jid]
    evs = wait_events(jid, start, timeout)
    return {"events": evs, "next": start + len(evs), "done": job["done"] and start + len(evs) >= len(job["events"]),
            "doc": job.get("doc")}


def active_jobs() -> list[dict]:
    return [{"id": k, "doc": v.get("doc"), "done": v["done"], "n_events": len(v["events"])}
            for k, v in JOBS.items() if not v["done"]]


def wait_events(jid: str, start: int, timeout: float = 15.0) -> list[dict]:
    job = JOBS[jid]
    with job["cv"]:
        if len(job["events"]) <= start and not job["done"]:
            job["cv"].wait(timeout)
        return job["events"][start:]
