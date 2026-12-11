# -*- coding: utf-8 -*-
"""
core.py — 동결 번들 로드와 실험 스크립트(재생·신호·규칙) 연결

실험 스크립트는 수정하지 않고 import 만 한다.
  1순위: BOTARE_ROOT/2_CODE/scripts 의 원본 (실험 PC)
  2순위: engine/vendor 의 사본 (원본과 SHA-256 동일한 복사본)
화면 상단에 어느 쪽을 쓰는지와 해시를 표시한다.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from . import control
from .config import CFG, DATA_DIR, botare_root

VENDOR = Path(__file__).resolve().parent / "vendor"
SCRIPT_NAMES = ["replay_rq2", "measure_signals", "rule_validator", "generate_rq5_b1_pool", "run_rq3_coding_panel"]
KEY = ["doc_id", "model", "rep"]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@lru_cache(maxsize=None)
def script_info() -> dict:
    info = {}
    root = botare_root()
    for n in SCRIPT_NAMES:
        vend = VENDOR / f"{n}.py"
        orig = root / "2_CODE" / "scripts" / f"{n}.py" if root else None
        use = orig if (orig and orig.exists()) else vend
        info[n] = {"path": str(use), "source": "원본(2_CODE/scripts)" if use != vend else "번들 사본(engine/vendor)",
                   "sha256": _sha(use)[:16], "same_as_vendor": _sha(use) == _sha(vend)}
    return info


@lru_cache(maxsize=None)
def mod(name: str):
    path = Path(script_info()[name]["path"])
    spec = importlib.util.spec_from_file_location(f"botare_{name}", path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


# ── 데이터 ───────────────────────────────────────────────────────────────
def _csv(rel: str) -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / rel, encoding="utf-8-sig")


@lru_cache(maxsize=None)
def thesis() -> dict:
    return json.loads((DATA_DIR / "thesis_values.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def rq2_table() -> pd.DataFrame:
    """부록 7 재생 입력: rq2_signals.csv(Q·S·C·hard, 규칙 v1.0) + rq2_joined.csv 의 q."""
    sig = _csv("rq2/rq2_signals.csv")
    q = _csv("rq2/rq2_joined.csv")[KEY + ["q"]]
    x = sig.merge(q, on=KEY, how="inner")
    x["hard_violation"] = x["hard_violation"].astype(str).str.lower().isin(["true", "1"])
    return x


@lru_cache(maxsize=None)
def manifest() -> pd.DataFrame:
    return _csv("rq2/rq2_manifest_rel.csv").set_index("doc_id")


@lru_cache(maxsize=None)
def pool_meta() -> pd.DataFrame:
    return _csv("rq2/pool_meta.csv").set_index("file")


@lru_cache(maxsize=None)
def w_ref() -> float:
    """Q 풍부도 정규화 기준: RQ2 풀 단어 수 중앙값 (measure_signals.py 와 동일 정의)."""
    return float(_csv("rq2/rq2_signals.csv")["words"].median())


@lru_cache(maxsize=None)
def rules():
    return mod("rule_validator").load_rules(str(DATA_DIR / "rules" / "rules_v1.0.yaml"))


# ── 임계값·재생 ──────────────────────────────────────────────────────────
def thresholds(model: str, ms: float, mv: float) -> dict:
    t = mod("replay_rq2").thresholds_for(rq2_table(), model, ms, mv)
    return {k: float(v) for k, v in t.items()}


@lru_cache(maxsize=256)
def replay(model: str, ms: float, mv: float) -> dict:
    R = mod("replay_rq2")
    x = rq2_table()
    res, paths = R.run_replay(x, model, ms, mv)
    out = {"model": model, "mult_S": ms, "mult_V": mv, "tau": thresholds(model, ms, mv)}
    cfgs = {}
    for c in ("B1", "B2", "T"):
        g = res[res.config == c]
        cfgs[c] = {"cv_pct": float(g.cv.median() * 100), "q_min": float(g.q_min.median()),
                   "mean_q": float(g.mean_q.median()), "calls": float(g.n_calls.mean())}
    # 풀 분포 q0.10 (표 4-3 주: 구성별 전체 출력을 합친 분포의 하위 10%)
    pooled = _pooled_outcomes(model, ms, mv)
    for c in cfgs:
        cfgs[c]["q10"] = float(np.quantile(pooled[c], 0.10))
    out["configs"] = cfgs
    vc = paths.path.value_counts().to_dict()
    n = len(paths)
    groups = {"accept": vc.get("accept", 0),
              "retry1": vc.get("retry1", 0), "retry2": vc.get("retry2", 0),
              "ensemble": vc.get("ensemble", 0),
              "escalate": vc.get("escalate", 0) + vc.get("escalate_hard", 0),
              "escalate_hard": vc.get("escalate_hard", 0)}
    groups["retry"] = groups["retry1"] + groups["retry2"]
    out["paths"] = {k: int(v) for k, v in groups.items()}
    out["paths_pct"] = {k: 100 * v / n for k, v in groups.items()}
    out["n"] = n
    out["total_calls"] = int(paths.calls.sum())
    out["per_doc"] = res.pivot(index="doc_id", columns="config", values="cv").mul(100).round(3).reset_index().to_dict("records")
    out["per_doc_qmin"] = res.pivot(index="doc_id", columns="config", values="q_min").round(4).reset_index().to_dict("records")
    out["path_rows"] = paths[["doc_id", "rotation", "path", "calls"]].to_dict("records")
    return out


@lru_cache(maxsize=256)
def _pooled_outcomes(model: str, ms: float, mv: float) -> dict:
    R = mod("replay_rq2")
    x = rq2_table()
    tau = R.thresholds_for(x, model, ms, mv)
    by = {(d, m): g.set_index("rep", drop=False) for (d, m), g in x.groupby(["doc_id", "model"])}
    out = {"B1": [], "B2": [], "T": []}
    for d in sorted(x.doc_id.unique()):
        cell = x[(x.doc_id == d) & (x.model == model)]
        for k in range(1, 6):
            o = {m: by[(d, m)].loc[k] for m in R.MODELS}
            out["B1"].append(float(o[model].q))
            out["B2"].append(float(np.mean([o[m].q for m in R.MODELS])))
            out["T"].append(float(R.replay_T(cell, o, k, tau)["q"]))
    return out


GRID = [0.8, 1.0, 1.2]


def grid(model: str, lam: float) -> dict:
    """τ_S·τ_V ±20% 9격자: 비용(평균 호출)·품질손실·목적함수 J, 구성 순위 안정성."""
    pts = []
    ranks = []
    for ms in GRID:
        for mv in GRID:
            r = replay(model, ms, mv)
            c = r["configs"]
            res_T = pd.DataFrame(r["per_doc_qmin"]).set_index("doc_id")
            loss = float((res_T["B2"] - res_T["T"]).mean())     # 문서별 q_min 의 B2 대비 저하 평균
            pts.append({"mult_S": ms, "mult_V": mv, "cost": c["T"]["calls"], "loss": loss,
                        "J": c["T"]["calls"] + lam * loss, "cv_T": c["T"]["cv_pct"],
                        "qmin_T": c["T"]["q_min"], "tau_S": r["tau"]["tau_S"], "tau_V": r["tau"]["tau_V"]})
            order_cv = sorted(["B1", "B2", "T"], key=lambda k: c[k]["cv_pct"])
            order_q = sorted(["B1", "B2", "T"], key=lambda k: -c[k]["q_min"])
            ranks.append((tuple(order_cv), tuple(order_q)))
    best = min(pts, key=lambda p: p["J"])
    stable = len(set(ranks)) == 1
    base = pd.DataFrame(replay(model, 1.0, 1.0)["per_doc_qmin"]).set_index("doc_id")
    refs = {"B1": {"cost": 1.0, "loss": float((base["B2"] - base["B1"]).mean())},
            "B2": {"cost": 3.0, "loss": 0.0}}
    return {"model": model, "lambda": lam, "points": pts, "refs": refs,
            "loss_def": "문서별 q_min 의 B2(전수 앙상블) 대비 저하 평균",
            "argmin": {"mult_S": best["mult_S"], "mult_V": best["mult_V"]},
            "rank_stable": stable, "rank": {"cv": list(ranks[0][0]), "q_min": list(ranks[0][1])}}


# ── 결정 궤적 ────────────────────────────────────────────────────────────
def _cand(row, label_model: str | None = None) -> dict:
    return {"id": f"{row.model}·r{int(row.rep)}" if label_model is None else f"{label_model}·r{int(row.rep)}",
            "model": row.model, "rep": int(row.rep), "Q": float(row.Q), "S": float(row.S),
            "C": float(row.C), "hard": bool(row.hard_violation),
            "q": float(row.q) if hasattr(row, "q") else None, "P": 0.5 * float(row.Q) + 0.5 * float(row.S)}


def trace_rq2(doc: str, k: int, model: str, ms: float, mv: float) -> dict:
    x = rq2_table()
    tau = thresholds(model, ms, mv)
    cell = x[(x.doc_id == doc) & (x.model == model)].set_index("rep", drop=False)
    order_reps = [(k - 1 + i) % 5 + 1 for i in range(5)]
    order = [_cand(cell.loc[r]) for r in order_reps]
    members = [_cand(x[(x.doc_id == doc) & (x.model == m) & (x.rep == k)].iloc[0])
               for m in mod("replay_rq2").MODELS]
    st = control.run_trace(order, members, tau)
    q = _result_q(st, order, members)
    # 원 엔진과의 일치 확인 (화면에 표시)
    R = mod("replay_rq2")
    by = {m: x[(x.doc_id == doc) & (x.model == m)].set_index("rep", drop=False).loc[k] for m in R.MODELS}
    ref = R.replay_T(x[(x.doc_id == doc) & (x.model == model)], by, k, R.thresholds_for(x, model, ms, mv))
    return {"pool": "rq2", "doc": doc, "k": k, "model": model, "tau": tau,
            "order": order, "members": members if st.members is not None else None,
            "steps": st.steps, "result": {**st.done, "q": q}, "n_cands": len(st.cands),
            "engine_check": {"path": ref["path"], "calls": ref["calls"], "q": float(ref["q"]),
                             "match": ref["path"] == st.done["path"] and ref["calls"] == st.done["calls"]
                             and abs(float(ref["q"]) - q) < 1e-12}}


def _result_q(st: control.State, order: list, members: list | None) -> float:
    d = st.done
    if d["path"] == "ensemble":
        return float(np.mean([m["q"] for m in members]))
    ids = {c["id"]: c for c in order}
    return float(ids[d["chosen"]]["q"])


@lru_cache(maxsize=None)
def rq5_signals() -> pd.DataFrame:
    s = _csv("rq5/rq5_b1_signals.csv")
    s["hard_violation"] = s["hard_violation"].astype(str).str.lower().isin(["true", "1"])
    rc = _csv("rq5/rq5_b1_rule_check.csv")
    rc["rep"] = rc["file"].str.extract(r"_r(\d+)_")[0].astype(int)
    rc["doc_id"] = rc["file"].str.replace(r"_r\d+_qwen_ADR\.md$", "", regex=True)
    return s.merge(rc[["doc_id", "rep", "n_applicable", "n_valid", "violated_ids"]], on=["doc_id", "rep"], how="left")


def trace_rq5(project: str) -> dict:
    """RQ5 생성 풀: 부록 7 — 임계값 재산출, D1 = rep 1 고정의 PQADC 재생."""
    s = rq5_signals()
    tau = {k: float(v) for k, v in mod("replay_rq2").thresholds_for(s, "qwen", 1.0, 1.0).items()}
    cell = s[s.doc_id == project].set_index("rep", drop=False)
    order = []
    for r in range(1, 6):
        c = _cand(cell.loc[r])
        c["n_applicable"] = int(cell.loc[r, "n_applicable"])
        c["violated"] = "" if pd.isna(cell.loc[r, "violated_ids"]) else str(cell.loc[r, "violated_ids"])
        order.append(c)
    st = control.run_trace(order, None, tau)
    return {"pool": "rq5", "doc": project, "k": 1, "model": "qwen", "tau": tau, "order": order,
            "members": None, "steps": st.steps, "result": st.done, "n_cands": len(st.cands)}


# ── RQ1 (평가 의존성) ────────────────────────────────────────────────────
@lru_cache(maxsize=None)
def rq1_scores() -> pd.DataFrame:
    return _csv("rq1/ref_scores.csv")


def rq1_doc(doc: str) -> dict:
    d = rq1_scores()
    d = d[d.doc_id == doc]
    mean = d.groupby(["ref", "model"]).score.mean().unstack()
    ranks = {ref: list(mean.loc[ref].sort_values(ascending=False).index) for ref in mean.index}
    points = d[["ref", "model", "rep", "score"]].to_dict("records")
    return {"doc": doc, "mean": {ref: mean.loc[ref].round(4).to_dict() for ref in mean.index},
            "ranks": ranks, "points": points,
            "n_rank_orders": len({tuple(v) for v in ranks.values()})}
