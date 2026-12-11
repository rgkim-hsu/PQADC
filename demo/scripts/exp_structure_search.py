# -*- coding: utf-8 -*-
"""exp_structure_search.py — 구조 검색(SAREF4AGRI SPARQL) 주입 유무 비교 (사후 탐색, 2026-11-22)

같은 문서, 같은 seed로 두 구성을 생성해 로컬 신호(Q, S, C)와 규칙 판정을 비교한다.
  A: 현행 프롬프트 (벡터 + BM25 검색 결과와 보조 텍스트)
  B: 현행 프롬프트 앞에 구조 검색 결과(제약 섹션)를 더한 것
제약 섹션은 data/structure_search/constraint_sections_65.json (structure_search.py가 rdflib SPARQL로 만든 것)을 쓴다.
판정 로직, 임계값, 논문 데이터는 건드리지 않는다. 결과는 runs_exp/ 아래에만 쓴다.

사용:  python scripts/exp_structure_search.py --docs 10 --reps 3 --model qwen
       python scripts/exp_structure_search.py --dry-run     (생성 없이 경로와 계측만 점검)
"""
from __future__ import annotations
import argparse, base64, csv, json, random, re, sys, time, urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine import calib, core, pipeline  # noqa: E402
from engine.config import CFG, DATA_DIR  # noqa: E402

SS = DATA_DIR / "structure_search" / "constraint_sections_65.json"
SAMPLE_SEED = 20261122


def ollama(family: str, prompt: str, img_b64: str | None, seed: int) -> tuple[str, dict]:
    tag = CFG["models"][family]
    payload = {"model": tag, "stream": False,
               "messages": [{"role": "user", "content": prompt, "images": [img_b64] if img_b64 else []}],
               "options": {"seed": seed}}
    if CFG.get("num_predict"):
        payload["options"]["num_predict"] = int(CFG["num_predict"])
    think = calib.think_for(family)
    if think is not None:
        payload["think"] = think
    req = urllib.request.Request(CFG["ollama_url"].rstrip("/") + "/api/chat",
                                 data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=CFG.get("live_timeout_sec", 600)) as r:
        obj = json.loads(r.read().decode("utf-8"))
    if obj.get("error"):
        raise RuntimeError(str(obj["error"])[:300])
    text = (obj.get("message") or {}).get("content") or ""
    return text, {"elapsed": round(time.time() - t0, 1), "tokens": obj.get("eval_count"), "prompt_tokens": obj.get("prompt_eval_count"),
                  "done_reason": obj.get("done_reason"), "model": tag, "think": think}


def build_context(doc: str) -> tuple[str, str | None, dict]:
    paths = pipeline._input_paths(doc)
    img_b64 = base64.b64encode(paths["image"].read_bytes()).decode() if paths["image"] else None
    supp, src = pipeline._supplementary(doc, paths)
    ctx_docs, q = "", None
    if pipeline.RAG.rag is not None:
        q = pipeline._search_query(paths["folder"])
        docs = pipeline.RAG.rag.retriever.invoke(q)
        ctx_docs = "\n".join(d.page_content for d in docs)
    label = {"reasoning": "이미지 분류 근거 (reasoning)", "page": "현재 페이지 텍스트 (reasoning 파일 없음)"}.get(src.split("(")[0], "참고 텍스트")
    context = f"검색된 관련 문서:\n{ctx_docs}\n\n{label}:\n{supp}"
    return context, img_b64, {"query": q, "supp_source": src, "supp_len": len(supp), "ctx_docs_len": len(ctx_docs), "image": bool(img_b64)}


def rule_flags(m: dict) -> dict:
    out = {}
    for rid in ("R01", "R02", "R03"):
        r = next((x for x in m["rules_applied"] if x.get("id") == rid), None)
        out[rid + "_applicable"] = int(r is not None); out[rid + "_passed"] = "" if r is None else int(bool(r["passed"]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=10); ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--model", default="qwen"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default=""); ap.add_argument("--seed-base", type=int, default=702000000)
    ap.add_argument("--exclude-meta", default="", help="이전 실행의 meta.json. 그 표본을 빼고 나머지 문서 전부를 돌린다 (EXCLMETA)")
    ap.add_argument("--empty-only", action="store_true", help="제약 섹션이 비는 문서만 돌린다. 이때 B 프롬프트는 A와 같다 (EMPTYONLY)")
    a = ap.parse_args()
    ss = json.loads(SS.read_text(encoding="utf-8"))
    man = core.manifest()
    cand = [d for d in man.index if ss["docs"].get(d, {}).get("section")]
    empty = [d for d in man.index if not ss["docs"].get(d, {}).get("section")]
    rng = random.Random(SAMPLE_SEED); sample = sorted(rng.sample(cand, min(a.docs, len(cand))))
    excl = []
    if a.exclude_meta:
        excl = json.loads(Path(a.exclude_meta).read_text(encoding="utf-8"))["docs"]
        sample = sorted(d for d in cand if d not in set(excl))
    if a.empty_only:
        sample = sorted(empty)
    out = Path(a.out) if a.out else ROOT / "runs_exp" / ("structure_search_" + datetime.now().strftime("%Y%m%d_%H%M"))
    (out / "outputs").mkdir(parents=True, exist_ok=True)
    print(f"대상 {len(man.index)}건 가운데 제약 섹션이 있는 문서 {len(cand)}건, 없는 문서 {len(empty)}건. 표본 {len(sample)}건 × 반복 {a.reps} × 2구성")
    if not a.dry_run:
        pipeline.RAG._init()
        print("RAG:", pipeline.RAG.status)
        if pipeline.RAG.rag is None:
            print("RAG를 쓸 수 없어 중단합니다(검색 결과 없이 비교하면 현행 구성과 달라집니다)."); sys.exit(2)
    meta = {"started": datetime.now().isoformat(timespec="seconds"), "model": a.model, "docs": sample, "reps": a.reps, "seed_base": a.seed_base,
            "sample_seed": SAMPLE_SEED, "ttl_sha256": ss.get("ttl_sha256"), "n_with_section": len(cand), "n_empty_section": len(empty),
            "rag": pipeline.RAG.status, "dry_run": a.dry_run, "ollama_url": CFG.get("ollama_url"), "num_predict": CFG.get("num_predict"),
            "model_tag": CFG["models"].get(a.model), "think": calib.think_for(a.model), "excluded_docs": excl, "exclude_meta": a.exclude_meta, "empty_only": a.empty_only}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    fields = ["doc", "arm", "rep", "seed", "elapsed", "chars", "tokens", "prompt_tokens", "done_reason", "prompt_chars", "section_chars", "n_entities",
              "Q", "S", "C", "hard", "words", "five_elements", "n_applicable", "n_valid", "violations",
              "R01_applicable", "R01_passed", "R02_applicable", "R02_passed", "R03_applicable", "R03_passed", "saref_mentions", "file"]
    csvp = out / "results.csv"; done = set()
    if csvp.exists():
        for r in csv.DictReader(open(csvp, encoding="utf-8-sig")): done.add((r["doc"], r["arm"], r["rep"]))
    fh = open(csvp, "a", newline="", encoding="utf-8-sig"); w = csv.DictWriter(fh, fieldnames=fields)
    if not done: w.writeheader()
    n = 0; total = len(sample) * a.reps * 2
    for di, doc in enumerate(sample):
        context, img, info = build_context(doc)
        sec = ss["docs"][doc]["section"]
        prompts = {"A": pipeline._prompt(context), "B": pipeline._prompt(sec + "\n\n" + context) if sec else pipeline._prompt(context)}
        (out / "outputs" / f"{doc}_prompt_B.txt").write_text(prompts["B"], encoding="utf-8")
        for rep in range(1, a.reps + 1):
            seed = a.seed_base + di * 100 + rep
            for arm in (("A", "B") if (di + rep) % 2 == 0 else ("B", "A")):   # 순서 효과를 줄이려고 번갈아 실행
                n += 1
                if (doc, arm, str(rep)) in done: continue
                if a.dry_run:
                    pf = DATA_DIR / "pool" / f"{doc}_r{rep}_{a.model}_ADR.md"
                    text = pf.read_text(encoding="utf-8") if pf.exists() else ""; st = {"elapsed": 0, "tokens": None, "prompt_tokens": None, "done_reason": "dry"}
                else:
                    try: text, st = ollama(a.model, prompts[arm], img, seed)
                    except Exception as e:
                        print(f"[{n}/{total}] {doc} {arm} r{rep} 실패: {e}"); continue
                fn = f"{doc}_{arm}_r{rep}.md"; (out / "outputs" / fn).write_text(text, encoding="utf-8")
                m = pipeline.measure(text) if text else {"Q": "", "S": "", "C": "", "hard": "", "words": "", "five_elements": "", "n_applicable": "", "n_valid": "", "violations": [], "rules_applied": []}
                row = {"doc": doc, "arm": arm, "rep": rep, "seed": seed, "elapsed": st["elapsed"], "chars": len(text), "tokens": st.get("tokens"),
                       "prompt_tokens": st.get("prompt_tokens"), "done_reason": st.get("done_reason"), "prompt_chars": len(prompts[arm]),
                       "section_chars": len(sec) if arm == "B" else 0, "n_entities": len(ss["docs"][doc]["entities"]),
                       "Q": m["Q"], "S": m["S"], "C": m["C"], "hard": int(bool(m["hard"])) if m["hard"] != "" else "", "words": m["words"],
                       "five_elements": m["five_elements"], "n_applicable": m["n_applicable"], "n_valid": m["n_valid"],
                       "violations": " ".join(str(v.get("id", v)) if isinstance(v, dict) else str(v) for v in m["violations"]),
                       "saref_mentions": len(re.findall(r"saref|SAREF|s4agri|measuresProperty|controlsProperty|isMeasuredIn|actsUpon", text)), "file": fn, **rule_flags(m)}
                w.writerow(row); fh.flush()
                print(f"[{n}/{total}] {doc} {arm} r{rep} seed={seed} {st['elapsed']}s chars={len(text)} Q={m['Q']} S={m['S']} C={m['C']} hard={row['hard']}")
    fh.close()
    print("완료:", out)


if __name__ == "__main__":
    main()
