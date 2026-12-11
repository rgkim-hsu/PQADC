# -*- coding: utf-8 -*-
"""
build_bundle.py — 데모용 동결 데이터 번들(demo/data) 생성

실험 원본(Bot@re-view)에서 데모가 읽을 파일만 골라 demo/data 로 복사·요약한다.
원본은 읽기만 하고 절대 수정하지 않는다. 생성된 번들의 SHA-256 대장을
data/bundle_manifest.json 에 남긴다.

사용 (실험 PC):
    python scripts/build_bundle.py --root "D:\\Drives\\rgApexAI\\Bot@re-view"

옵션:
    --pool-docs   tab 0 '풀 재생'용으로 번들에 포함할 문서 ID (기본: 데모 문서 4건)
    --image-dir   개념도 이미지·reasoning 파일이 manifest 경로에 없을 때 찾을 폴더
    --all-pool    rq2_pool 975건 전부를 번들에 복사 (약 7MB)

탭 4(GitHub 폐쇄 루프)용으로 RQ3 샘플 10개의 README 수집본·RQ3 ADR·대장, 2026-07 B+C 이슈,
rq5_b1_pool 대장·rq5_final_long·rq5_patches·ledger_before/after 도 복사한다. 온라인 수집본(data/gh/online_snapshot.json)은
scripts/capture_online.py 가 만들며 이 스크립트는 지우거나 덮어쓰지 않는다.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import ntpath
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

DEMO_DOCS = [
    "1020190092258B1_9_1",              # 회전 1: Accept
    "1020210157846B1_8_1",              # 회전 1: Retry(1회)
    "스마트팜국제표준화기반구축_14_1",     # 회전 1: Ensemble
    "1020240144590B1_20_1",             # 회전 1: hard 위반 → Escalate
]
MODELS = ["gemma", "qwen", "ministral"]
REF_FILES = {
    "chatgpt": "ChatGPT", "claude": "Claude", "gemini": "Gemini",
    "mistral": "Mistral", "qwen3_6": "Qwen3.6",
}
MANIFEST_ROOT = r"D:\Drives\rgApexAI\Bot@re-view"   # rq2_manifest.csv 에 기록된 실험 PC 경로


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rel_from_manifest(p: str) -> str:
    """manifest 의 절대경로 → Bot@re-view 기준 상대경로 (Windows 구분자 유지)."""
    if p.lower().startswith(MANIFEST_ROOT.lower()):
        return p[len(MANIFEST_ROOT):].lstrip("\\/")
    return p


def to_local(root: Path, rel: str) -> Path:
    return root.joinpath(*re.split(r"[\\/]", rel))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="Bot@re-view 루트")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--pool-docs", nargs="*", default=DEMO_DOCS)
    ap.add_argument("--image-dir", default=None)
    ap.add_argument("--all-pool", action="store_true")
    a = ap.parse_args()

    root = Path(a.root)
    scripts = root / "2_CODE" / "scripts"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ledger: dict[str, dict] = {}

    def put(src: Path, rel: str) -> None:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        ledger[rel] = {"source": str(src), "sha256": sha(dst)}

    def put_df(df: pd.DataFrame, rel: str, note: str) -> None:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(dst, index=False, encoding="utf-8-sig")
        ledger[rel] = {"source": note, "sha256": sha(dst)}

    def put_json(obj, rel: str, note: str) -> None:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        ledger[rel] = {"source": note, "sha256": sha(dst)}

    # ── RQ2: 신호·레퍼런스 점수·문서 목록 ─────────────────────────────────
    for f in ["rq2_signals.csv", "rq2_joined.csv", "sec84_summary.csv", "sec84_per_output.csv"]:
        put(scripts / f, f"rq2/{f}")
    man = pd.read_csv(scripts / "rq2_manifest.csv", encoding="utf-8-sig")
    man["image_rel"] = man["image_path"].map(rel_from_manifest)
    man["texts_rel"] = man["texts_folder"].map(rel_from_manifest)
    put_df(man[["doc_id", "image_rel", "texts_rel"]], "rq2/rq2_manifest_rel.csv",
           "rq2_manifest.csv (경로를 Bot@re-view 기준 상대경로로 변환)")

    pm = root / "3_RESULT" / "rq2_pool" / "pool_manifest.jsonl"
    rows = [json.loads(l) for l in pm.read_text(encoding="utf-8").splitlines() if l.strip()]
    pmeta = pd.DataFrame(rows)[["file", "doc_id", "model", "ollama_model", "rep", "seed",
                                "elapsed_sec", "output_chars", "sha256", "timestamp"]]
    pmeta = pmeta.drop_duplicates("file", keep="last")
    put_df(pmeta, "rq2/pool_meta.csv", str(pm))
    put(root / "3_RESULT" / "rq2_pool" / "model_params.json", "rq2/model_params.json")

    # 풀 재생용 산출물(문서 subset 또는 전체)
    pool_dir = root / "3_RESULT" / "rq2_pool"
    if a.all_pool:
        files = sorted(pool_dir.glob("*_ADR.md"))
    else:
        files = [pool_dir / f"{d}_r{r}_{m}_ADR.md" for d in a.pool_docs for m in MODELS for r in range(1, 6)]
    n_pool = 0
    for f in files:
        if f.exists():
            put(f, f"pool/{f.name}")
            n_pool += 1
    print(f"풀 산출물 {n_pool}건 복사")

    # 개념도 이미지·reasoning (tab 0 입력 표시용)
    img_dir = Path(a.image_dir) if a.image_dir else None
    mi = man.set_index("doc_id")
    for d in a.pool_docs:
        if d not in mi.index:
            continue
        rel = mi.loc[d, "image_rel"]
        cand = [to_local(root, rel)]
        if img_dir:
            cand.append(img_dir / ntpath.basename(rel))
        src = next((c for c in cand if c.exists()), None)
        if src:
            put(src, f"inputs/{d}.png")
        rrel = ntpath.join(ntpath.dirname(ntpath.dirname(rel)), "reasoning",
                           ntpath.splitext(ntpath.basename(rel))[0] + ".txt")
        cand = [to_local(root, rrel)]
        if img_dir:
            cand.append(img_dir / (ntpath.splitext(ntpath.basename(rel))[0] + ".txt"))
        src = next((c for c in cand if c.exists()), None)
        if src:
            put(src, f"inputs/{d}.reasoning.txt")

    # ── RQ1 탭: 레퍼런스 5종 채점 (RQ2 생성 풀) ────────────────────────────
    frames = []
    for f in sorted(glob.glob(str(root / "3_RESULT" / "rq2_scores" / "similarity_*_as_reference_*.xlsx"))):
        d = pd.read_excel(f)
        frames.append(d[["document_id", "reference_model", "comparison_model", "overall_score"]])
    if frames:
        sc = pd.concat(frames)
        sc["doc_id"] = sc["document_id"].str.replace(r"_r\d+$", "", regex=True)
        sc["rep"] = sc["document_id"].str.extract(r"_r(\d+)$")[0].astype(int)
        sc["ref"] = sc["reference_model"].map(lambda r: REF_FILES.get(r, r))
        sc = sc.rename(columns={"comparison_model": "model", "overall_score": "score"})
        put_df(sc[["doc_id", "rep", "ref", "model", "score"]], "rq1/ref_scores.csv",
               "3_RESULT/rq2_scores/similarity_*_as_reference_*.xlsx (overall_score)")

    # ── RQ5 생성 풀·신호 ────────────────────────────────────────────────
    for f in ["rq5_b1_signals.csv", "rq5_b1_rule_check.csv", "rq5_arms.csv", "rq5_blind_key.csv",
              "rq5_intervention_results.csv", "rq5_target_issues_preregistered.csv",
              "rq5_baseline_commits.csv"]:
        put(scripts / f, f"rq5/{f}")
    for f in sorted((scripts / "rq5_b1_pool").glob("*_ADR.md")):
        put(f, f"rq5/pool/{f.name}")
    for f in ["components_before.csv", "components_after.csv", "qualitygate_before.csv",
              "qualitygate_after.csv", "new_issues_summary.csv", "ledger_before.json", "ledger_after.json"]:
        put(scripts / "rq5_snap" / f, f"rq5/snap/{f}")

    # ── 탭 4 GitHub 폐쇄 루프: README 수집본·생성 대장·판정·개입 패치 ──────
    put(scripts / "rq5_b1_pool" / "rq5_b1_manifest.jsonl", "rq5/pool/rq5_b1_manifest.jsonl")
    put(scripts / "rq5_final_long.csv", "rq5/rq5_final_long.csv")
    put(scripts / "rq3_inputs" / "collection_log.json", "gh/collection_log.json")
    samples = [r["project"] for r in json.loads((scripts / "rq3_inputs" / "collection_log.json").read_text(encoding="utf-8"))]
    for proj in samples:                                   # RQ3 샘플 10개: README 수집본·RQ3 ADR
        put(scripts / "rq3_inputs" / proj / "README.md", f"gh/readme/{proj}/README.md")
        f = scripts / "rq3_adrs" / f"{proj}_qwen_ADR.md"
        if f.exists():
            put(f, f"gh/rq3_adrs/{f.name}")
    put(scripts / "rq3_adrs" / "rq3_manifest.jsonl", "gh/rq3_adrs/rq3_manifest.jsonl")
    for proj in ["HomeBlaze", "Plant-Disease-Detection", "Smart-Farm-moxer"]:
        for f in sorted((scripts / "rq5_patches" / proj).glob("*.patch")):
            put(f, f"gh/patches/{proj}/{f.name}")
    # 2026-07 스냅숏의 BLOCKER·CRITICAL 이슈 (탭 4 오프라인 정렬용)
    bc = {}
    for f in sorted((scripts / "sonar_snapshot").glob("issues_rgkim-hsu_*.csv")):
        d = pd.read_csv(f, encoding="utf-8-sig")
        keep = d[d["severity"].isin(["BLOCKER", "CRITICAL"])]
        bc[f.stem.replace("issues_rgkim-hsu_", "")] = {
            "total": int(len(d)),
            "rows": [{c: (None if pd.isna(r[c]) else str(r[c])) for c in ("key", "rule", "severity", "type", "component", "line", "message")}
                     for _, r in keep.iterrows()]}
    put_json(bc, "gh/bc_issues_2026-07.json", "sonar_snapshot/issues_rgkim-hsu_*.csv (BLOCKER·CRITICAL)")
    # gh/online_snapshot.json 은 데모가 직접 만든다 (scripts/capture_online.py) — 여기서 건드리지 않음

    # ── RQ3 정렬: 매핑 워크시트·스냅숏 요약 ──────────────────────────────
    x = pd.read_excel(scripts / "RQ3a_mapping_validated.xlsx", sheet_name=0)
    items = []
    def cell(v):
        return None if pd.isna(v) else str(v)

    for _, g in x.iterrows():
        items.append({
            "no": int(g["No"]), "project": g["프로젝트"], "adr": g["ADR"], "title": cell(g["제목"]),
            "decision": cell(g["결정(요약)"]),
            "rule1": cell(g["후보1 규칙"]), "rule1_count": cell(g["후보1 건수/심각도"]),
            "rule2": cell(g["후보2 규칙"]), "rule3": cell(g["후보3 규칙"]),
            "llm_label": cell(g["LLM 초안 분류"]), "llm_reason": cell(g["LLM 초안 근거"]),
            "final": cell(g["최종 분류(검증)"]), "comment": cell(g["검증 코멘트"]),
        })
    put_json(items, "rq3/mapping_items.json", "RQ3a_mapping_validated.xlsx [ADR항목_검증]")
    put(scripts / "rq3a_results.json", "rq3/rq3a_results.json")
    for f in ["projects.csv", "measures.csv", "severity_summary.csv", "table6-5_density.csv",
              "snapshot_ledger.json"]:
        put(scripts / "sonar_snapshot" / f, f"rq3/snapshot/{f}")
    # 프로젝트별 이슈 요약 (규칙×심각도 건수, 규칙별 상위 파일·예시 메시지)
    summ = {}
    for f in sorted((scripts / "sonar_snapshot").glob("issues_rgkim-hsu_*.csv")):
        proj = f.stem.replace("issues_rgkim-hsu_", "")
        d = pd.read_csv(f, encoding="utf-8-sig")
        by_rule = {}
        for rule, g in d.groupby("rule"):
            by_rule[rule] = {
                "count": int(len(g)),
                "severity": g["severity"].value_counts().to_dict(),
                "type": g["type"].mode().iat[0] if len(g) else "",
                "message": str(g["message"].iat[0])[:200],
                "top_files": g["component"].value_counts().head(5).to_dict(),
            }
        summ[proj] = {"total": int(len(d)),
                      "severity": d["severity"].value_counts().to_dict(),
                      "rules": by_rule}
    put_json(summ, "rq3/issues_summary.json", "sonar_snapshot/issues_rgkim-hsu_*.csv (2026-07)")

    # ── 규칙·프롬프트 ─────────────────────────────────────────────────────
    put(scripts / "rules_draft.yaml", "rules/rules_v1.0.yaml")
    rag = root / "2_CODE" / "doc_pipeline" / "rag_module.py"
    if rag.exists():
        src = rag.read_text(encoding="utf-8")
        m = re.search(r'prompt_template = """\n(.*?)"""', src, re.S)
        if m:
            p = out / "prompts" / "adr_prompt_template.txt"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(m.group(1), encoding="utf-8")
            ledger["prompts/adr_prompt_template.txt"] = {"source": f"{rag} (prompt_template 리터럴)",
                                                         "sha256": sha(p)}

    (out / "bundle_manifest.json").write_text(json.dumps({
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "root": str(root), "files": ledger}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"번들 완료: {out} ({len(ledger)}개 파일)")


if __name__ == "__main__":
    main()
