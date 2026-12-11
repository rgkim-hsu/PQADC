# -*- coding: utf-8 -*-
"""
rule_validator.py — 경량 규칙 기반 의미 검증 엔진 (§6.3 구현)

설계 원칙
---------
- 엔진과 규칙의 분리: 규칙은 YAML 파일(연구 내용물, 부록 수록 대상)로
  외부화하고, 엔진은 규칙 유형별 매칭만 수행한다. §6.4(LLM 보조 규칙
  생성 + 인간 검수)의 절차와 정합.
- §6.3 명세 그대로: 세 규칙 유형(existence/relation/constraint),
  (패턴, 심각도, 설명) 3요소, hard 위반 = 즉시 기각 사유,
  soft 위반 = C 감점. OWL 추론기 불사용 — 어휘 패턴 + 온톨로지 어휘 조회.
- C = N_valid / N_applicable  (해당 문서에 적용 가능한 규칙 중 통과 비율.
  적용 가능 규칙이 없으면 C=1.0, hard_violation=False)

규칙 스키마 (YAML)
------------------
rules:
  - id: E01
    type: existence            # existence | relation | constraint
    severity: soft             # hard | soft
    description: "..."
    trigger: ["센서", "데이터 수집"]     # 이 패턴이 있으면 규칙 적용(OR)
    require: ["MQTT", "CoAP", "HTTP", "프로토콜"]   # existence: 하나라도 있어야 통과(OR)
    forbid_all: [["엣지 단독", "클라우드 전용"]]     # constraint: 조합이 모두 있으면 위반
    subject: [...]; relation: [...]; object: [...]  # relation: SAREF 어휘 조회

relation 규칙의 어휘 조회: subject·object 어휘가 문서에 공존할 때,
allowed_relations(SAREF4AGRI 관계 어휘) 중 하나가 함께 언급되는지 확인.
(온톨로지 스냅숏: ETSI TS 103 410-6 V1.1.2 — §6.2.2 버전 고정과 일치)
"""

from __future__ import annotations
import argparse
import glob
import json
import os
import re
import sys

try:
    import yaml
except ImportError:
    yaml = None


# ── 규칙 로드 ────────────────────────────────────────────────────────────────

def load_rules(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        if path.endswith((".yml", ".yaml")):
            if yaml is None:
                sys.exit("[중단] PyYAML 미설치 — pip install pyyaml 또는 JSON 규칙 사용")
            data = yaml.safe_load(f)
        else:
            data = json.load(f)
    rules = data.get("rules", [])
    for r in rules:
        for k in ("id", "type", "severity", "description"):
            if k not in r:
                sys.exit(f"[중단] 규칙 필수 필드 누락: {r} (필드 {k})")
        if r["type"] not in ("existence", "relation", "constraint"):
            sys.exit(f"[중단] 알 수 없는 규칙 유형: {r['id']} → {r['type']}")
        if r["severity"] not in ("hard", "soft"):
            sys.exit(f"[중단] 알 수 없는 심각도: {r['id']} → {r['severity']}")
    return rules


# ── 매칭 유틸 (어휘 패턴; 대소문자 무시) ─────────────────────────────────────

def _contains_any(text: str, patterns: list[str]) -> bool:
    t = text.lower()
    return any(p.lower() in t for p in patterns)


def _contains_all(text: str, patterns: list[str]) -> bool:
    t = text.lower()
    return all(p.lower() in t for p in patterns)


# ── 규칙 평가 ────────────────────────────────────────────────────────────────

def evaluate_rule(rule: dict, text: str) -> tuple[bool, bool]:
    """
    반환: (applicable, passed)
      applicable=False 면 이 문서에는 해당 규칙이 적용되지 않음(분모 제외).
    """
    rtype = rule["type"]

    if rtype == "existence":
        # trigger 가 있으면 조건부 적용, 없으면 전 문서 적용
        trig = rule.get("trigger")
        if trig and not _contains_any(text, trig):
            return False, True
        return True, _contains_any(text, rule.get("require", []))

    if rtype == "constraint":
        trig = rule.get("trigger")
        if trig and not _contains_any(text, trig):
            return False, True
        # forbid_all: 금지 조합 목록 — 어느 한 조합이라도 전부 공존하면 위반
        for combo in rule.get("forbid_all", []):
            if _contains_all(text, combo):
                return True, False
        return True, True

    if rtype == "relation":
        # subject 와 object 어휘가 공존할 때 적용.
        # allowed_relations(SAREF4AGRI 관계 어휘 또는 한국어 대응 표현) 중
        # 하나가 함께 언급되어야 통과.
        subj = rule.get("subject", [])
        obj = rule.get("object", [])
        if not (_contains_any(text, subj) and _contains_any(text, obj)):
            return False, True
        rels = rule.get("allowed_relations", [])
        return True, _contains_any(text, rels)

    return False, True


def evaluate_document(text: str, rules: list[dict]) -> dict:
    """
    문서 하나에 전체 규칙 적용.
    반환: C(=N_valid/N_applicable), hard_violation, 위반 목록, 적용/통과 수
    """
    n_app = n_valid = 0
    violations = []
    hard_violation = False
    for r in rules:
        applicable, passed = evaluate_rule(r, text)
        if not applicable:
            continue
        n_app += 1
        if passed:
            n_valid += 1
        else:
            violations.append({"id": r["id"], "severity": r["severity"],
                               "type": r["type"], "description": r["description"]})
            if r["severity"] == "hard":
                hard_violation = True
    c = (n_valid / n_app) if n_app > 0 else 1.0
    return {"C": round(c, 4), "hard_violation": hard_violation,
            "n_applicable": n_app, "n_valid": n_valid, "violations": violations}


# ── CLI: md 폴더 일괄 평가 ───────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="§6.3 규칙 기반 의미 검증 (C 신호)")
    ap.add_argument("-i", "--input-dir", required=True, help="*.md 폴더")
    ap.add_argument("-r", "--rules", required=True, help="규칙 YAML/JSON")
    ap.add_argument("-o", "--output", default="rule_check.csv")
    args = ap.parse_args()

    rules = load_rules(args.rules)
    print(f"규칙 {len(rules)}개 로드 "
          f"(hard {sum(1 for r in rules if r['severity']=='hard')} / "
          f"soft {sum(1 for r in rules if r['severity']=='soft')})")

    import csv
    files = sorted(glob.glob(os.path.join(args.input_dir, "*.md")))
    print(f"평가 대상: {len(files)}개 md")
    with open(args.output, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "C", "hard_violation", "n_applicable", "n_valid", "violated_ids"])
        for fp in files:
            text = open(fp, encoding="utf-8", errors="replace").read()
            res = evaluate_document(text, rules)
            w.writerow([os.path.basename(fp), res["C"], res["hard_violation"],
                        res["n_applicable"], res["n_valid"],
                        ";".join(v["id"] for v in res["violations"])])
    print(f"저장: {args.output}")


# ── 자기검증 ─────────────────────────────────────────────────────────────────

def _self_test() -> None:
    rules = [
        {"id": "E01", "type": "existence", "severity": "soft",
         "description": "센서 데이터 수집 결정에는 전송 프로토콜 명시",
         "trigger": ["센서", "데이터 수집"], "require": ["mqtt", "coap", "프로토콜"]},
        {"id": "R01", "type": "relation", "severity": "soft",
         "description": "센서-속성 관계는 SAREF 관계 어휘로 표현",
         "subject": ["센서", "sensor"], "object": ["온도", "습도"],
         "allowed_relations": ["측정", "measuresproperty", "계측"]},
        {"id": "C01", "type": "constraint", "severity": "hard",
         "description": "실시간 제어 루프에 배치 처리 전제 금지",
         "trigger": ["실시간 제어"], "forbid_all": [["실시간 제어", "배치 처리"]]},
    ]
    ok_doc = "온도 센서 데이터 수집은 MQTT 프로토콜로 전송하며, 센서가 온도를 측정한다. 실시간 제어 루프는 스트림 처리로 구성한다."
    bad_doc = "센서 데이터 수집 방식을 정의한다. 센서와 온도 항목을 다룬다. 실시간 제어는 배치 처리 주기에 맞춘다."
    na_doc = "블록체인 기반 유통 이력 관리 결정."

    r1 = evaluate_document(ok_doc, rules)
    r2 = evaluate_document(bad_doc, rules)
    r3 = evaluate_document(na_doc, rules)
    print("정상 문서:", r1)
    print("위반 문서:", r2)
    print("규칙 비적용 문서:", r3)
    assert r1["C"] == 1.0 and not r1["hard_violation"]
    assert r2["C"] < 1.0 and r2["hard_violation"], r2      # E01·R01 미충족 + C01 hard 위반
    assert r3["C"] == 1.0 and r3["n_applicable"] == 0
    print("[자기검증 통과] 존재/관계/제약 + hard/soft + 적용가능성 분모 모두 정상")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        _self_test()
    else:
        main()
