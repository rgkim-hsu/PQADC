# -*- coding: utf-8 -*-
"""구조 검색과 SPARQL 근거 조회가 판정을 바꾸지 않는지 확인한다 (2026-11-23)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from engine import ontology, core


def test_grounding_does_not_change_judgment():
    if not ontology.enabled():
        pytest.skip("rdflib 또는 온톨로지 파일 없음: " + ontology.status())
    RV = core.mod("rule_validator")
    from engine import pipeline
    pool = sorted((Path(__file__).resolve().parents[1] / "data" / "pool").glob("*_ADR.md"))
    assert pool
    for f in pool[:6]:
        text = f.read_text(encoding="utf-8")
        m = pipeline.measure(text); rv = RV.evaluate_document(text, core.rules())
        assert m["C"] == float(rv["C"]) and m["hard"] == bool(rv["hard_violation"]) and m["n_applicable"] == rv["n_applicable"]
        for r in m["rules_applied"]:
            if r["type"] == "relation":
                assert "onto" in r and isinstance(r["onto"]["grounded"], bool)
            else:
                assert "onto" not in r


def test_constraint_section():
    if not ontology.enabled():
        pytest.skip(ontology.status())
    from engine.config import CFG
    old = CFG.get("structure_search")
    assert not old, "기본값은 끔이어야 한다(생성에는 온톨로지를 넣지 않는다)"
    assert ontology.constraint_section("센서와 관수 밸브로 온실의 토양 수분을 제어한다") is None
    CFG["structure_search"] = True
    try:
        cs = ontology.constraint_section("센서와 관수 밸브로 온실의 토양 수분을 제어한다")
        assert cs["n_lines"] > 0 and cs["section"].startswith("[도메인 제약: SAREF4AGRI V1.1.2")
        assert ontology.constraint_section("일반 문서")["section"] == ""
    finally:
        CFG["structure_search"] = old
