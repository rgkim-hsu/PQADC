# -*- coding: utf-8 -*-
"""탭 3: ADR–정적 분석 정렬(제5장 제4~8절), 폐쇄 루프 before/after(제5장 제9절), 신호 진단."""
from __future__ import annotations

import json
from functools import lru_cache

import pandas as pd

from . import core
from .config import DATA_DIR


def _csv(rel):
    return pd.read_csv(DATA_DIR / rel, encoding="utf-8-sig")


@lru_cache(maxsize=None)
def items() -> list[dict]:
    return json.loads((DATA_DIR / "rq3" / "mapping_items.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def issues() -> dict:
    return json.loads((DATA_DIR / "rq3" / "issues_summary.json").read_text(encoding="utf-8"))


def overview() -> dict:
    it = items()
    counts = pd.Series([i["final"] for i in it]).value_counts().to_dict()
    res = json.loads((DATA_DIR / "rq3" / "rq3a_results.json").read_text(encoding="utf-8"))
    t = core.thesis()
    projects = []
    for row in t["table_6_8"]["rows"]:
        p = row["project"]
        its = [i for i in it if i["project"] == p]
        projects.append({**row, "items": [{"no": i["no"], "adr": i["adr"], "title": i["title"],
                                           "final": i["final"]} for i in its]})
    return {"counts": {"DM": counts.get("DM", 0), "IM": counts.get("IM", 0), "AO": counts.get("AO", 0),
                       "SO": res["SO"]},
            "precision": res["precision"], "gap": res["gap"], "coverage": res["coverage"],
            "projects": projects, "thesis": {k: t[k] for k in ("table_6_6", "table_6_7")}}


def chain(no: int) -> dict:
    it = next(i for i in items() if i["no"] == no)
    proj = issues().get(it["project"], {"rules": {}, "total": 0, "severity": {}})
    rules = []
    for key in ("rule1", "rule2", "rule3"):
        r = it.get(key)
        if r:
            info = proj["rules"].get(r, {})
            rules.append({"rank": key[-1], "rule": r, **info})
    t69 = [r for r in core.thesis()["table_6_9"]["rows"]
           if r["project"] == it["project"] and r["adr"] == it["adr"]]
    return {"item": it, "rules": rules, "project_total": proj.get("total"),
            "project_severity": proj.get("severity"), "component": t69[0] if t69 else None}


def closed_loop() -> dict:
    ir = _csv("rq5/rq5_intervention_results.csv")
    keep = ["프로젝트", "issue_key", "심각도", "파일", "라인", "구분", "복잡도_before", "복잡도_after",
            "before", "after", "판정", "신규유입_변경파일내", "신규유입_변경파일외", "커밋해시",
            "ADR_근거문장", "ADR"]
    rows = ir[[c for c in keep if c in ir.columns]].fillna("").astype(str).to_dict("records")
    iv = ir[ir["구분"] == "개입"]
    cb, ca = _csv("rq5/snap/components_before.csv"), _csv("rq5/snap/components_after.csv")
    comp = []
    for p, g in cb.groupby("project", sort=False):
        a = ca[ca.project == p]
        kb = g.ncloc.sum() / 1000
        ka = a.ncloc.sum() / 1000
        comp.append({"project": p, "components": g.component.tolist(),
                     "before": round(g.open_issues.sum() / kb, 2), "after": round(a.open_issues.sum() / ka, 2)})
    qb = _csv("rq5/snap/qualitygate_before.csv").set_index("project").status.to_dict()
    qa = _csv("rq5/snap/qualitygate_after.csv").set_index("project").status.to_dict()
    for c in comp:
        c["qg_before"], c["qg_after"] = qb.get(c["project"]), qa.get(c["project"])
    ni = _csv("rq5/snap/new_issues_summary.csv").to_dict("records")
    return {"rows": rows,
            "summary": {"judged": int(len(ir)), "intervened": int(len(iv)),
                        "resolved": int((iv["판정"] == "해소").sum()),
                        "not_intervened": int((ir["구분"] == "미개입").sum())},
            "components": comp, "new_issues": ni, "thesis": core.thesis()["table_7_5"],
            "thesis_7_6": core.thesis()["table_7_6"]}


def diagnostics() -> dict:
    x = core.rq2_table()
    s5 = core.rq5_signals()
    t = core.thesis()
    sat = {k: round(100 * float((x[k] >= 1.0).mean()), 1) for k in ("S", "Q")}
    P = 0.5 * x["Q"] + 0.5 * x["S"]
    sat["P"] = round(100 * float((P >= 1.0).mean()), 1)
    return {
        "S_rq5_unique": sorted(s5["S"].unique().tolist()),
        "C_rq5_denominators": sorted(s5["n_applicable"].dropna().astype(int).unique().tolist()),
        "saturation_pct": sat,
        "limits": t["limits"],
        "alignment": {"precision": t["table_6_6"]["precision_pct"], "gap": t["table_6_6"]["gap_pct"]},
    }
