# -*- coding: utf-8 -*-
"""
논문 수치 자동 대조 테스트 — 시연 전날·당일 아침 실행

    python tests/test_thesis_numbers.py        (pytest 없이도 실행)

데모 화면이 보여 주는 값이 논문 표(3-2·4-3·4-6·5-7·5-9·5-16·5-17·5-18; data/thesis_values.json 내부 키는 호환성을 위해 이전 장 번호 유지)와 같은지,
그리고 화면용 결정 궤적(control.py)이 원 재생 엔진(replay_rq2.replay_T)과
325회 전부에서 같은 결정을 내리는지 확인한다. 하나라도 실패하면 시연하지 않는다.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import json  # noqa: E402
from engine import alignment, control, core, ghloop, pipeline  # noqa: E402
from engine.config import CFG  # noqa: E402
from engine.config import DATA_DIR  # noqa: E402

T = core.thesis()
RESULTS: list[tuple[str, bool, str, str]] = []
_CAT = ["대조"]   # 현재 실행 중인 묶음의 구분: "대조"(논문 본문·실험 기록 대조) / "기능"(시연 전용 기능 점검)


def check(name: str, ok: bool, detail: str = ""):
    RESULTS.append((name, bool(ok), detail, _CAT[0]))


def approx(a, b, nd):
    return round(float(a), nd) == round(float(b), nd)


def test_table_4_6():
    t = T["table_4_6"]
    r = core.replay("qwen", 0.8, 1.2)
    c = r["configs"]
    for k in ("B1", "B2", "T"):
        check(f"표4-3 평균Overall {k}", approx(c[k]["mean_q"], t["mean_q"][k], 4), f"{c[k]['mean_q']:.4f}")
        check(f"표4-3 CV {k}", approx(c[k]["cv_pct"], t["cv_pct"][k], 2), f"{c[k]['cv_pct']:.2f}")
        check(f"표4-3 q_min {k}", approx(c[k]["q_min"], t["q_min"][k], 4), f"{c[k]['q_min']:.4f}")
        check(f"표4-3 q0.10 {k}", approx(c[k]["q10"], t["q10"][k], 3), f"{c[k]['q10']:.3f}")
        check(f"표4-3 호출 {k}", approx(c[k]["calls"], t["calls"][k], 2), f"{c[k]['calls']:.2f}")
    p = r["paths"]
    for k in ("accept", "retry1", "retry2", "ensemble", "escalate"):
        check(f"경로 {k} 건수", p[k] == t["path_counts"][k], str(p[k]))
    pct = r["paths_pct"]
    check("발동률 Retry 26.8%", approx(pct["retry"], 26.8, 1), f"{pct['retry']:.2f}")
    check("발동률 Ensemble 7.7%", approx(pct["ensemble"], 7.7, 1), f"{pct['ensemble']:.2f}")
    check("발동률 Escalate 0.92%", approx(pct["escalate"], 0.92, 2), f"{pct['escalate']:.2f}")
    check("총 호출 530", r["total_calls"] == t["total_calls"], str(r["total_calls"]))
    for m, v in t["tau_star"].items():
        tau = core.thresholds(m, 0.8, 1.2)
        check(f"τ*_S {m}", approx(tau["tau_S"], v["tau_S"], 3), f"{tau['tau_S']:.3f}")
        check(f"τ*_V {m}", approx(tau["tau_V"], v["tau_V"], 3), f"{tau['tau_V']:.3f}")
    g = core.replay("gemma", 0.8, 1.2)["configs"]["T"]["calls"]
    check("Gemma 평균 호출 1.54", approx(g, t["gemma_calls"], 2), f"{g:.2f}")


def test_grid():
    for lam in (10, 20, 50):
        g = core.grid("qwen", lam)
        check(f"9격자 최소점 λ={lam}", g["argmin"] == {"mult_S": 0.8, "mult_V": 1.2}, str(g["argmin"]))
    g = core.grid("qwen", 20)
    check("9격자 구성 순위 불변(ρ=1.00)", g["rank_stable"], str(g["rank"]))


def test_trace_equals_engine():
    """control.py 단계판이 replay_T 와 325회 전부 같은 결정을 내리는가."""
    x = core.rq2_table()
    for m in ("qwen", "gemma", "ministral"):
        bad = 0
        for d in sorted(x.doc_id.unique()):
            for k in range(1, 6):
                tr = core.trace_rq2(d, k, m, 0.8, 1.2)
                bad += 0 if tr["engine_check"]["match"] else 1
        check(f"결정 궤적 = replay_T ({m}, 325회)", bad == 0, f"불일치 {bad}")


def test_rq5():
    t = T["rq5_thresholds"]
    tr = core.trace_rq5("Smart-Farm-moxer")
    for k in ("tau_Q", "tau_S", "tau_C", "tau_V"):
        check(f"RQ5 {k}", approx(tr["tau"][k], t[k], 4), f"{tr['tau'][k]:.4f}")
    paths = [core.trace_rq5(p)["result"]["path"] for p in ("HomeBlaze", "Plant-Disease-Detection", "Smart-Farm-moxer")]
    check("RQ5 경로 Accept 2·Retry 1", sorted(paths) == ["accept", "accept", "retry1"], str(paths))
    arms = pd.read_csv(DATA_DIR / "rq5" / "rq5_arms.csv", encoding="utf-8-sig")
    tarm = arms[arms["팔"] == "T"].set_index("프로젝트")["rep"].to_dict()
    for p, rep in tarm.items():
        ch = core.trace_rq5(p)["result"]["chosen"]
        check(f"RQ5 T팔 {p}=r{rep}", ch == f"qwen·r{rep}", ch)


def test_signals_recompute():
    """번들의 풀 산출물에서 Q·S·C·hard 를 다시 계측하면 rq2_signals.csv 와 같은가."""
    sig = core.rq2_table().set_index(["doc_id", "model", "rep"])
    bad, n = 0, 0
    for f in sorted((DATA_DIR / "pool").glob("*_ADR.md")):
        stem = f.name[:-len("_ADR.md")]
        doc, rest = stem.rsplit("_r", 1)
        rep, model = rest.split("_", 1)
        s = pipeline.measure(f.read_text(encoding="utf-8", errors="replace"))
        ref = sig.loc[(doc, model, int(rep))]
        ok = (abs(s["Q"] - ref.Q) < 1e-4 and abs(s["S"] - ref.S) < 1e-4
              and abs(s["C"] - ref.C) < 1e-4 and s["hard"] == bool(ref.hard_violation))
        bad += 0 if ok else 1
        n += 1
    check(f"신호 재계측 = rq2_signals ({n}건)", bad == 0 and n > 0, f"불일치 {bad}")


def test_semantic_5_4():
    s = pd.read_csv(DATA_DIR / "rq2" / "sec84_summary.csv", encoding="utf-8-sig").set_index("지표")
    v = s.loc["출력당 평균 위반 수"]
    for k in ("V0", "V1", "V2"):
        check(f"표4-6 출력당 위반 {k}", approx(float(v[k]), T["table_5_4"]["violations_per_output"][k], 2), str(v[k]))


def test_alignment():
    o = alignment.overview()
    t = T["table_6_6"]
    for k in ("DM", "IM", "AO", "SO"):
        check(f"표5-7 {k}", o["counts"][k] == t[k], str(o["counts"][k]))
    check("정밀도 18.0%", o["precision"] == t["precision_pct"], str(o["precision"]))
    check("아키텍처 격차 82.0%", o["gap"] == t["gap_pct"], str(o["gap"]))
    dens = pd.read_csv(DATA_DIR / "rq3" / "snapshot" / "table6-5_density.csv", encoding="utf-8-sig").set_index("project")
    for row in T["table_6_8"]["rows"]:
        d = dens.loc[row["project"]]
        check(f"표5-9 {row['project']} 이슈", int(d.total_issues) == row["issues"], str(d.total_issues))
        check(f"표5-9 {row['project']} B+C", int(d.BC) == row["bc"], str(d.BC))


def test_closed_loop():
    cl = alignment.closed_loop()
    t = T["table_7_5"]
    s = cl["summary"]
    check("표5-16 판정 대상 32", s["judged"] == t["judged"], str(s["judged"]))
    check("표5-16 개입 12", s["intervened"] == t["intervened"], str(s["intervened"]))
    check("표5-16 해소 11", s["resolved"] == t["resolved"], str(s["resolved"]))
    check("신규 B+C 유입 0", all(r["new_BC_total"] == 0 for r in cl["new_issues"]), "")
    th = {r["project"]: r for r in T["table_7_6"]["rows"]}
    for c in cl["components"]:
        r = th[c["project"]]
        check(f"표5-17 {c['project']} 전", approx(c["before"], r["before"], 2), str(c["before"]))
        check(f"표5-17 {c['project']} 후", approx(c["after"], r["after"], 2), str(c["after"]))
        check(f"표5-17 {c['project']} QG", (c["qg_before"], c["qg_after"]) == (r["qg_before"], r["qg_after"]),
              f"{c['qg_before']}→{c['qg_after']}")


def test_diagnostics():
    d = alignment.diagnostics()
    lim = T["limits"]
    check("S 포화 81.5%", d["saturation_pct"]["S"] == lim["S_saturation_pct"], str(d["saturation_pct"]["S"]))
    check("Q 포화 44.7%", d["saturation_pct"]["Q"] == lim["Q_saturation_pct"], str(d["saturation_pct"]["Q"]))
    check("P 포화 35.4%", d["saturation_pct"]["P"] == lim["P_saturation_pct"], str(d["saturation_pct"]["P"]))
    check("RQ5 S 고유값 1개(0.5)", d["S_rq5_unique"] == [0.5], str(d["S_rq5_unique"]))


def _run_gh(project: str) -> dict:
    """탭 4 실행(실험 기록 재생·오프라인)을 끝까지 돌리고 주요 이벤트를 모은다. 검토는 자동 승인."""
    import time as _t
    old = CFG.get("pool_stream_cps")
    CFG["pool_stream_cps"] = 10 ** 7
    try:
        while pipeline._ACTIVE.locked():
            _t.sleep(0.05)
        run = ghloop.start(project, "pool", False)
        got, i = {}, 0
        while not run.finished:
            for e in run.wait_events(i, 2.0):
                i += 1
                if e["type"] == "queue":
                    pipeline.submit_review(run.id, "approve", "자동 테스트")
                if e["type"] in ("gh_repo", "gh_prompt", "gh_align", "gh_commits", "gh_sonar", "error"):
                    got[e["type"]] = e
                if e["type"] == "decision" and e.get("action") == "final":
                    got["final"] = e
                if e["type"] == "gh_gen_check":
                    got.setdefault("checks", []).append(e)
        while pipeline._ACTIVE.locked():
            _t.sleep(0.05)
        return got
    finally:
        CFG["pool_stream_cps"] = old


def test_github_loop():
    """탭 4: README → ADR(T팔) → 판정 → 커밋 → SonarCloud 가 논문 기록과 같은가 (네트워크 없이)."""
    t = T["rq5_loop"]
    arms = {a["arm"]: a for a in ghloop.arm_summary()}
    for arm, v in t["table_7_7"].items():
        check(f"표5-18 {arm} P0~P3", all(arms[arm][k] == v[k] for k in ("P0", "P1", "P2", "P3")),
              str({k: arms[arm][k] for k in ("P0", "P1", "P2", "P3")}))
    resolved = intervened = 0
    for p in ghloop.PROJECTS:
        g = _run_gh(p)
        if "error" in g:
            check(f"탭4 {p} 실행", False, g["error"]["msg"])
            continue
        check(f"탭4 {p} README = 실험 입력(blob SHA)", g["gh_repo"]["same_as_experiment"], "")
        check(f"탭4 {p} 프롬프트 = 실험 프롬프트", g["gh_prompt"]["same_as_experiment"], "")
        check(f"탭4 {p} 생성 기록 sha256 = 대장", all(c["match"] for c in g["checks"]), "")
        fin = g["final"]
        check(f"탭4 {p} PQADC = RQ5 결정 궤적", fin["engine_check"]["match"], str(fin["result"]))
        al = g["gh_align"]
        check(f"탭4 {p} 채택 ADR = T팔 {t['t_arm'][p]}", al["is_t_arm"] and al["item"]["item_id"] == t["t_arm"][p], str(al["item"]))
        check(f"탭4 {p} 판정 {al['counts']['targets']}건 전부 연결", all(x["judged"] for x in al["issues"]), "")
        check(f"탭4 {p} 개입 근거 문장 = 채택 ADR 결정", all(x["basis"]["level"] in ("same", "near") for x in al["issues"] if x["basis"]), "")
        cm = g["gh_commits"]
        check(f"탭4 {p} 커밋 제목 issue key·T팔 인용", all(c["checks"]["issue_keys_in_title"] and c["checks"]["t_item_in_title"] for c in cm["commits"]), "")
        sv = g["gh_sonar"]
        check(f"탭4 {p} B+C {t['project_bc'][p][0]}→{t['project_bc'][p][1]}", sv["bc_match"], f"{sv['bc_before']}→{sv['bc_after']}")
        resolved += sv["summary"]["resolved"]
        intervened += sv["summary"]["intervened"]
    check("탭4 개입 12 · 해소 11 (표 5-16)", (intervened, resolved) == (T["table_7_5"]["intervened"], T["table_7_5"]["resolved"]),
          f"{intervened}·{resolved}")


def test_tab4_samples_and_patches():
    """탭 4: RQ3 샘플 7개의 종료 사유, 검증 패치가 실험 커밋 결과 파일을 그대로 재현하는가."""
    import base64
    import json as _json
    from engine import livefix
    ov = {p["project"]: p for p in ghloop.overview()["projects"] if not p.get("new")}   # 새 저장소(데모 실측)는 논문 대조 밖
    check("탭4 샘플 10개", len(ov) == 10, str(len(ov)))
    for p, why in {"smartsilo": "no_bc", "Smart-Greenhouse-Monitoring-System": "no_bc", "Farmbot-Web-App": "no_im"}.items():
        check(f"탭4 {p} 종료 사유 {why}", ov[p].get("end_reason") == why, str(ov[p].get("end_reason")))
    for p in ov:
        if not ov[p]["rq5"]:
            rec = ghloop.record(p, 1)
            import hashlib
            check(f"탭4 {p} RQ3 ADR = 대장 sha", bool(rec) and hashlib.sha256(rec["text"].encode()).hexdigest().startswith(rec["sha"]), "")
    fx = _json.loads((Path(__file__).parent / "fixtures" / "patch_files.json").read_text(encoding="utf-8"))
    for p in ("Smart-Farm-moxer", "Plant-Disease-Detection"):
        base = lambda path, p=p: base64.b64decode(fx[f"{p}|base|{path}"])
        keys = [k for x in livefix.patches_for(p) for k in x["keys"]]
        ch = livefix.verified_change(p, keys, base)
        same = all(ch["files"][k] == base64.b64decode(fx[f"{p}|after|{k}"]) for k in ch["files"])
        check(f"탭4 {p} 검증 패치 = 실험 개입 커밋 결과(바이트)", same, "")


def test_intake_module():
    """탭 0 새 PDF 입력: 원 시스템 2_CODE 입력 모듈 import 가능 여부 (실험 PC) — 없으면 건너뜀."""
    from engine import intake
    from engine.config import botare_root
    if not botare_root() or not (botare_root() / "2_CODE" / "doc_pipeline" / "pdf_image_extractor.py").exists():
        check("탭0 새 PDF 입력 (2_CODE 없음 → 건너뜀)", True, "")
        return
    try:
        st = intake.classify_status()
    except ModuleNotFoundError as e:
        # 이 환경에 PyMuPDF·torch 등이 없음 (실험 환경 arch 복제본에는 있음) — 수치 대조와 무관하므로 경고만
        check(f"탭0 새 PDF 입력 (이 환경에 {e.name} 없음 → 건너뜀, 실험 PC에서 확인)", True, "")
        return
    except Exception as e:
        check("탭0 2_CODE 입력 모듈 import", False, f"{type(e).__name__}: {e}")
        return
    check("탭0 2_CODE 입력 모듈 import", st["available"] and not st["errors"].get("classify_image_vlm"), str(st.get("errors")))
    check("탭0 ConvNeXt 가중치(4_MODELS/convnext_best.pth)", st["convnext"], str(st.get("convnext_error")))


def test_tab4_linkage():
    """탭 4 연계표: 10개 중 G7 까지 3개 · AO만 5 · B·C 없음 2, 개입·해소 합이 표 5-16 와 같다."""
    from engine import ghloop
    rows = [r for r in ghloop.linkage()["rows"] if not r.get("new")]
    full = [r for r in rows if r["stages"]["G7"]["st"] == "ok"]
    t = core.thesis()["table_7_5"]
    iv = sum(int(r["stages"]["G6"]["txt"].split()[1]) for r in full)
    rs = sum(int(r["stages"]["G7"]["txt"].split("해소 ")[1].split("/")[0]) for r in full)
    check("탭4 연계표 도달 (전 과정 3 · AO만 5 · B·C 없음 2)",
          len(rows) == 10 and len(full) == 3 and sum(r["end_reason"] == "no_im" for r in rows) == 5
          and sum(r["end_reason"] == "no_bc" for r in rows) == 2, f"{len(full)}")
    check("탭4 연계표 개입·해소 합 = 표 5-16", iv == t["intervened"] and rs == t["resolved"], f"{iv}/{rs}")


def test_newproj():
    """탭 2 새 저장소 등록: 주소 파싱·이름 규약·ADR 항목 파싱·원 패널 스크립트(코드북) import — 네트워크 없이 확인."""
    from engine import newproj
    ok = newproj.parse_url("https://github.com/Owner/Repo.git") == ("Owner", "Repo") and newproj.parse_url("owner/repo") == ("owner", "repo")
    check("탭2 새 저장소 주소 파싱·이름 규약", ok and newproj.name_of("My Repo") == "sqa-new-My-Repo", "")
    t = (DATA_DIR / "rq5" / "pool" / "Smart-Farm-moxer_r1_qwen_ADR.md").read_text(encoding="utf-8")
    it = newproj.adr_items(t)
    check("탭2 ADR 항목 파싱 (RQ5 풀 ADR 5항목·결정 문장)", len(it) == 5 and all(x["decision"] for x in it), f"{len(it)}")
    M = core.mod("run_rq3_coding_panel")
    check("탭2 정렬 초안: 원 run_rq3_coding_panel 코드북·프롬프트·파서 import",
          "DM (Direct Match)" in M.CODEBOOK and M.parse('{"분류": "IM", "근거": "x"}') == {"분류": "IM", "근거": "x"}, "")


def test_mode_b():
    """탭 2 모드 B (입력 ADR → 적정성 검증): 입력 ADR 저장·파싱, 통제 생략 경로, 수정 구간 탐색, 새 저장소 라이브 설정 — 네트워크 없이."""
    import shutil, tempfile
    from engine import newproj, livefix, ghloop, control
    name = "sqa-new-__test_mode_b"
    try:
        shutil.rmtree(newproj.pdir(name), ignore_errors=True)
        newproj.save(name, {"name": name, "fork": f"rgkim-hsu/{name}", "sonar_key": f"rgkim-hsu_{name}", "default_branch": "main",
                            "sonar": {"status": "none"}, "mapping": [], "added_at": "2026-10-12T00:00:00"})
        t = (DATA_DIR / "rq5" / "pool" / "Smart-Farm-moxer_r1_qwen_ADR.md").read_text(encoding="utf-8")
        ai = newproj.save_adr(name, t, "agreed_adr.md")
        check("모드B 입력 ADR 저장·항목 수·sha256·되읽기", ai["n_items"] == 5 and len(ai["sha256"]) == 64 and newproj.adr_input(name) == t.replace("\r\n", "\n"), f"{ai['n_items']}")
        bad = False
        try:
            newproj.save_adr(name, "# 제목만 있는 문서\n본문", "x.md")
        except ValueError:
            bad = True
        check("모드B 항목 머리 없는 파일 거부", bad, "")
        check("모드B 분석 미준비면 라이브 설정 없음 → G6 차단", newproj.live_cfg(name) is None and livefix.live_cfg(name) is None, "")
        j = newproj.load(name); j["sonar"].update(status="ready", setup_commit="a" * 40, baseline_tree="t" * 40); newproj.save(name, j)
        c = livefix.live_cfg(name)
        check("모드B 분석 준비 뒤 라이브 설정 = 시연용 사본·CI·기준선 tree", bool(c) and c["repo"] == f"rgkim-hsu/{name}" and c["analysis"] == "ci" and c["new"] and c["baseline_tree"] == "t" * 40, "")
        orig_start, started = ghloop.pipeline.start, []
        ghloop.pipeline.start = lambda *a, **k: started.append((a, k)) or True     # 실제 실행 없이 인자만 확인
        try:
            err = ""
            try:
                ghloop.start(name, "live", False, "record", "input")
            except Exception as e:
                err = str(e)
            newproj.clear_adr(name)
            err2 = ""
            try:
                ghloop.start(name, "live", False, "record", "input")
            except Exception as e:
                err2 = str(e)
        finally:
            ghloop.pipeline.start = orig_start
        check("모드B 입력 ADR 없으면 실행 거부 (있으면 시작 허용 · adr_src=input 전달)", err == "" and "입력 ADR" in err2 and started and started[0][1].get("adr_src") == "input", f"{err[:60]} / {err2[:60]}")
        py = "import os\n\n\ndef f(a, b):\n    if a:\n        if b:\n            return 1\n    return 0\n\n\nclass K:\n    def m(self):\n        return f(1, 2)\n"
        L = livefix._split_keep(py)
        js = "const a = 1;\nfunction foo(x) {\n  if (x) {\n    return 1;\n  }\n  return 2;\n}\n"
        LJ = livefix._split_keep(js)
        check("모드B 수정 구간 탐색 (Python 함수·JS 중괄호 블록)", livefix.span_for(L, 6, "f.py") == (4, 8) and livefix.span_for(L, 13, "f.py") == (12, 13)
              and livefix.span_for(LJ, 4, "f.js") == (2, 7), f"{livefix.span_for(L, 6, 'f.py')} {livefix.span_for(L, 13, 'f.py')} {livefix.span_for(LJ, 4, 'f.js')}")
        check("모드B 결정 경로 'input' 은 PQADC 경로 집합 밖 (통제 생략 표기)", "input" not in ("accept", "retry1", "retry2", "ensemble", "escalate", "escalate_hard") and control.R_MAX == 2, "")
    finally:
        shutil.rmtree(newproj.pdir(name), ignore_errors=True)


NYGARD_SAMPLE = """# ADR-003: Use MQTT broker for greenhouse sensor telemetry

## Status
Accepted

## Context
Our smart farm collects temperature and humidity readings from 40 sensors every 10 seconds.

## Decision Drivers
- write throughput

## Decision
We will use an MQTT broker with QoS 1 between the sensor gateway and the collection service.

## Consequences
The collection service must handle duplicate messages.

## Alternatives
- HTTP polling
"""


def test_rq1_doclist():
    """참조 1 문서 목록: RQ1 코퍼스 65건 전부, 문서마다 5 레퍼런스 × 3 모델 × 5 반복 = 75점."""
    d = core.rq1_scores()
    sizes = d.groupby("doc_id").size()
    check("참조1 문서 목록 = RQ1 코퍼스 65건 (문서당 75점, RQ2 문서 집합과 동일)",
          d.doc_id.nunique() == 65 and (sizes == 75).all() and set(d.doc_id) == set(core.rq2_table().doc_id), f"{d.doc_id.nunique()}")


def test_adrcheck():
    """탭 1 ADR 문서 검증: 생성 없이 입력 ADR 을 관문(Acc(D))·의미 규칙으로 판정, 형식 미준수와 내용 미달 구분, 검증 보고서 저장."""
    import shutil, time
    from engine import adrcheck, pipeline, control
    tau = core.thresholds("qwen", 0.8, 1.2)
    t = (DATA_DIR / "pool" / "1020190092258B1_9_1_r1_gemma_ADR.md").read_text(encoding="utf-8")
    fmt = adrcheck.detect_format(t)
    s = pipeline.measure(t)
    v = adrcheck.verdict(s, control.acc_detail(s, tau), tau)
    check("ADR검증 논문 템플릿 ADR: 형식 인식·정규화 불필요·관문 통과", fmt["format"] == "thesis" and not adrcheck.normalize(t)["changed"] and v["path"] == "pass",
          f"{fmt['format']} {v['path']}")
    fn = adrcheck.detect_format(NYGARD_SAMPLE)
    n = adrcheck.normalize(NYGARD_SAMPLE)
    mv = {m["from"]: m["to"] for m in n["moves"]}
    check("ADR검증 절 머리 형식(Nygard·MADR) 인식·절 이동 (Decision Drivers→근거, Alternatives→트레이드오프)",
          fn["format"] in ("sections", "madr") and mv.get("Decision Drivers") == "근거" and mv.get("Decision") == "결정" and mv.get("Alternatives") == "트레이드오프"
          and n["missing"]["ADR-003"] == [], f"{fn['format']} {mv}")
    sr, sn = pipeline.measure(NYGARD_SAMPLE), pipeline.measure(n["text"])
    vv = adrcheck.verdict(sr, control.acc_detail(sr, tau), tau, sn, control.acc_detail(sn, tau), hangul=adrcheck.hangul_ratio(NYGARD_SAMPLE))
    kinds = {r["kind"] for r in vv["reasons"]}
    check("ADR검증 정규화는 5요소를 회복하되 내용을 만들지 않음 (원문 0/5 → 5/5, 단어 수 증가 없음 수준)",
          sr["five_elements"] == 0 and sn["five_elements"] == 5 and abs(sn["words"] - sr["words"]) < 40, f"{sr['five_elements']}→{sn['five_elements']} 단어 {sr['words']}→{sn['words']}")
    check("ADR검증 미달 사유를 형식·분량으로 구분 · 영문 C 근거 약함 표시 · V 미적용 명시",
          vv["path"] == "revise" and {"형식", "분량"} <= kinds and any("한글 비율" in x for x in vv["notes"]) and any("V(불안정성)" in x for x in vv["notes"]), f"{kinds}")
    # 파이프라인 실행: 입력 → 관문 → 검토 → 보고서
    meta = adrcheck.save(NYGARD_SAMPLE, "nygard_test.md", "테스트")
    run = None
    try:
        run = pipeline.start("adr:" + meta["id"], "live", 1, "qwen", basis="raw")
        for _ in range(100):
            if any(e["type"] == "queue" for e in run.events):
                break
            time.sleep(0.05)
        pipeline.submit_review(run.id, "reject", "보완: 위험 절 추가")
        for _ in range(100):
            if run.finished:
                break
            time.sleep(0.05)
        files = sorted(x.name for x in run.dir.iterdir())
        types = [e["type"] for e in run.events]
        rep = (run.dir / "verification_report.md").read_text(encoding="utf-8")
        check("ADR검증 실행: 생성 0회·재시도/앙상블 없음·검토 후 보고서·정규화본 저장",
              run.mode == "input" and "ADR_normalized.md" in files and "verification_report.md" in files and "ADR_verified.md" not in files
              and types.count("gen_start") == 2 and not any(e["type"] == "decision" and e.get("action") in ("retry", "ensemble") for e in run.events)
              and "보완: 위험 절 추가" in rep and "탭 2" in rep, f"{files}")
    finally:
        if run:
            shutil.rmtree(run.dir, ignore_errors=True)
        shutil.rmtree(adrcheck.ADR_DIR / meta["id"], ignore_errors=True)


def test_calibration():
    """보정 프로파일: 풀 재생은 논문 기준 그대로, LIVE 는 실행 환경과 일치하는 프로파일만 쓴다."""
    from engine import calib
    p = calib.select("pool", "qwen")
    check("보정: 풀 재생은 논문 기준 τ·W_ref", p["name"] == calib.RQ2 and p["tau"] == core.thresholds("qwen", CFG["mult_S"], CFG["mult_V"])
          and p["w_ref"] == core.w_ref(), str(p["name"]))
    profs = {k: v for k, v in calib.profiles().items() if k != calib.RQ2}
    check("보정: 현행 프로파일 파일 존재", len(profs) >= 1, str(list(profs)))
    if not profs:
        return
    name = sorted(profs, reverse=True)[0]
    pr = profs[name]
    real_env, real_think = calib.env, CFG.get("think")
    try:
        fam = next((f for f in CFG["models"] if (pr["runtime"].get("think") or {}).get(f) is not None), "qwen")
        CFG["think"] = dict(pr["runtime"].get("think") or {})
        calib.env = lambda max_age=20.0: {"ok": True, "ollama_server": pr["runtime"]["ollama_server"], "model_ids": dict(pr["model_ids"])}
        a = calib.select("live", fam)
        check("보정: 환경 일치 시 LIVE 는 현행 프로파일", a["name"] == name and a["env_match"] and a["w_ref"] == pr["w_ref"], str(a["name"]))
        calib.env = lambda max_age=20.0: {"ok": True, "ollama_server": "0.0.0", "model_ids": dict(pr["model_ids"])}
        b = calib.select("live", fam)
        check("보정: 환경 불일치 시 논문 기준 + 미보정 표시", b["name"] == calib.RQ2 and not b["env_match"], str(b["name"]))
    finally:
        calib.env, CFG["think"] = real_env, real_think
    check("LIVE think 설정 명시(Qwen·Gemma 끔)", calib.think_for("qwen") is False and calib.think_for("gemma") is False,
          str({f: calib.think_for(f) for f in CFG["models"]}))


def test_calibration_tab2():
    """탭 2 보정 프로파일: 기록 재생·모드 B 는 논문 기준, LIVE 는 환경·생성 조건이 일치하는 탭 2 프로파일만 쓴다."""
    import hashlib
    import importlib.util
    from engine import calib, ghloop
    base_tau, base_w = ghloop.tau_rq5(), ghloop.w_ref_rq5()
    p = ghloop.tab2_calib("pool")
    check("탭2 보정: 실험 기록 재생은 논문 기준 τ·W_ref (부록 7)", p["name"] == calib.TAB2_BASE and p["env_match"]
          and p["tau"] == {k: float(v) for k, v in base_tau.items()} and p["w_ref"] == base_w, str(p["name"]))
    tag = CFG["models"]["qwen"]
    fake = {"label": "시험", "w_ref": 700.0, "runtime": {"ollama_server": "9.9.9"}, "model_ids": {tag: "abc"},
            "fingerprint": ghloop.tab2_fingerprint(), "models": {"qwen": {"tau_Q": 0.8, "tau_S": 0.5, "tau_C": 0.4, "tau_V": 0.05}}}
    real_env, real_profs = calib.env, calib.profiles_tab2
    try:
        calib.profiles_tab2 = lambda: {"tab2_20990101": fake}
        calib.env = lambda max_age=20.0: {"ok": True, "ollama_server": "9.9.9", "model_ids": {tag: "abc"}}
        a = ghloop.tab2_calib("live")
        check("탭2 보정: 환경·생성 조건 일치 시 LIVE 는 탭 2 프로파일", a["name"] == "tab2_20990101" and a["env_match"]
              and a["w_ref"] == 700.0 and a["tau"]["tau_Q"] == 0.8, str(a["name"]))
        b = ghloop.tab2_calib("live", "input")
        check("탭2 보정: 모드 B(입력 ADR)는 프로파일이 있어도 논문 기준", b["name"] == calib.TAB2_BASE and b["w_ref"] == base_w, str(b["name"]))
        calib.env = lambda max_age=20.0: {"ok": True, "ollama_server": "0.0.0", "model_ids": {tag: "abc"}}
        c = ghloop.tab2_calib("live")
        check("탭2 보정: 런타임 불일치 시 논문 기준 + 미보정 표시", c["name"] == calib.TAB2_BASE and not c["env_match"], str(c["name"]))
        calib.env = lambda max_age=20.0: {"ok": True, "ollama_server": "9.9.9", "model_ids": {tag: "abc"}}
        calib.profiles_tab2 = lambda: {"tab2_20990101": {**fake, "fingerprint": {**fake["fingerprint"], "prompt_sha16": "0" * 16}}}
        d = ghloop.tab2_calib("live")
        check("탭2 보정: 프롬프트 지문이 다르면 미보정", d["name"] == calib.TAB2_BASE and not d["env_match"], str(d["name"]))
    finally:
        calib.env, calib.profiles_tab2 = real_env, real_profs
    # 보정 스크립트의 재현 확인: 실험 생성 기록 그대로면 논문 기준을 유지하고, 한 건이라도 다르면 앵커 산출물로 재산출한다
    DEMO = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("calibrate_tab2", DEMO / "scripts" / "calibrate_tab2.py")
    T = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(T)
    ps = T.anchors("rq5")
    texts = {(q, r): ghloop.record(q, r)["text"] for q in ps for r in range(1, 6)}
    env = {"ok": True, "ollama_server": "9.9.9", "model_ids": {tag: "abc"}}
    out_dir = DEMO / "runs" / "calibration" / "_test"
    prof, _ = T.build_profile(ps, texts, env, out_dir)
    m = prof["models"]["qwen"]
    check("탭2 보정: 실험 기록과 sha256 전부 일치 → 재현 확인, 논문 기준 유지 (15/15)", prof["reproduced"] and prof["reproduction"]["compared"] == 15
          and prof["w_ref"] == base_w and all(abs(m[k] - float(base_tau[k])) < 1e-4 for k in base_tau), str(prof["reproduction"]))
    check("탭2 보정: 같은 풀의 앵커 산출값 = 부록 7 재산출값 (같은 분위 규칙)", prof["anchor_values"]["w_ref"] == base_w
          and all(abs(prof["anchor_values"]["tau"][k] - float(base_tau[k])) < 1e-4 for k in base_tau), str(prof["anchor_values"]))
    k0 = (ps[0], 1)
    texts2 = {**texts, k0: texts[k0] + "\n"}
    prof2, _ = T.build_profile(ps, texts2, env, out_dir)
    check("탭2 보정: 한 건이라도 다르면 재현 실패 → 앵커 산출물로 재산출", not prof2["reproduced"] and prof2["reproduction"]["matched"] == 14
          and prof2["w_ref"] == prof2["anchor_values"]["w_ref"], str(prof2["reproduction"]))


def _run_pool_once(doc: str) -> tuple[dict, dict, str]:
    """탭 1 실험 풀 재생을 한 번 끝까지 돌린다(검토는 자동 반려). 반환: (주요 이벤트, decision_log, 프롬프트). 실행 폴더는 지운다."""
    import shutil
    import time as _t
    old = CFG.get("pool_stream_cps")
    CFG["pool_stream_cps"] = 10 ** 7
    try:
        while pipeline._ACTIVE.locked():
            _t.sleep(0.05)
        run = pipeline.start(doc, "pool", 1, "qwen")
        got, i = {}, 0
        while not run.finished:
            for e in run.wait_events(i, 2.0):
                i += 1
                if e["type"] == "queue":
                    pipeline.submit_review(run.id, "reject", "자동 테스트")
                if e["type"] in ("context", "error"):
                    got[e["type"]] = e
        while pipeline._ACTIVE.locked():
            _t.sleep(0.05)
        lf, pf = run.dir / "decision_log.json", run.dir / "prompt.txt"
        log = json.loads(lf.read_text(encoding="utf-8")) if lf.exists() else {}
        prompt = pf.read_text(encoding="utf-8") if pf.exists() else ""
        shutil.rmtree(run.dir, ignore_errors=True)
        return got, log, prompt
    finally:
        CFG["pool_stream_cps"] = old


def test_ontology_layer():
    """온톨로지 계층(2026-11-23): 근거 조회는 판정을 바꾸지 않고, 구조 검색은 LIVE 생성에만 들어가며
    켜면 실행 기록과 보정 프로파일 대조에 반영된다. rdflib 가 없는 환경에서도 항목 수는 같다(꺼진 상태의 동작을 확인)."""
    from engine import calib, ontology
    RV = core.mod("rule_validator")
    on = ontology.enabled()
    pool = sorted((DATA_DIR / "pool").glob("*_ADR.md"))
    same, rel_only, n_rel = True, True, 0
    for f in pool:
        text = f.read_text(encoding="utf-8", errors="replace")
        m, rv = pipeline.measure(text), RV.evaluate_document(text, core.rules())
        same &= (m["C"] == float(rv["C"]) and m["hard"] == bool(rv["hard_violation"])
                 and m["n_applicable"] == rv["n_applicable"] and m["n_valid"] == rv["n_valid"])
        for r in m["rules_applied"]:
            if r["type"] == "relation":
                n_rel += 1
                rel_only &= (("onto" in r) == on)
            else:
                rel_only &= "onto" not in r
    check(f"온톨로지: 근거 조회가 C·hard·적용 수·통과 수를 바꾸지 않음 (번들 풀 {len(pool)}건)", bool(pool) and same, ontology.status())
    check("온톨로지: 근거 표시는 관계 규칙에만 붙음 (쓸 수 없는 환경에서는 붙지 않음)", rel_only and n_rel > 0, f"관계 규칙 판정 {n_rel}건")
    why_ok, n_no = True, 0
    for f in pool:
        for g in ontology.grounding(f.read_text(encoding="utf-8", errors="replace"), core.rules()).values():
            if g["grounded"]:
                why_ok &= g["reason"] is None and g["detail"] == ""
            else:
                n_no += 1
                why_ok &= g["reason"] in ("relation_undeclared", "subject", "object") and bool(g["detail"])
    g1 = ontology.grounding("센서가 조도와 CO2를 측정한다", core.rules()).get("R01", {})
    g2 = ontology.grounding("밸브로 관수를 제어한다", core.rules()).get("R02", {})
    g3 = ontology.grounding("센서로 온도를 측정한다", core.rules() + [{"id": "R99", "type": "relation", "subject": ["센서"],
                                                                      "object": ["온도"], "allowed_relations": ["측정"]}])
    check("온톨로지: 근거 없음의 사유를 구분 (관계 미선언 / 대응 IRI 없는 어휘 / 속성 계열 아님 / 대응 없는 규칙)",
          (why_ok and n_no > 0 and g1.get("reason") == "object" and "대응 IRI" in g1.get("detail", "")
           and g2.get("reason") == "object" and "속성" in g2.get("detail", "")
           and g3.get("R01", {}).get("grounded") is True and g3.get("R99", {}).get("reason") == "rule_unmapped") if on
          else (g1 == {} and g2 == {} and g3 == {}), f"근거 없음 {n_no}건 · {g1.get('detail')} · {g2.get('detail')}"[:200])
    sample = "센서와 관수 밸브로 온실의 토양 수분을 제어한다"
    old = CFG.get("structure_search")
    check("구조 검색: 기본값은 끔 → 제약 섹션 없음 (생성에 온톨로지를 넣지 않는다)", not old and ontology.constraint_section(sample) is None, str(old))
    real_env, real_think = calib.env, CFG.get("think")
    try:
        CFG["structure_search"] = True
        cs = ontology.constraint_section(sample)
        check("구조 검색: 켜면 제약 섹션을 만든다 (쓸 수 없는 환경에서는 None)",
              (cs is not None and cs["n_lines"] > 0 and cs["section"].startswith("[도메인 제약: SAREF4AGRI V1.1.2")) if on else cs is None, str(cs)[:120])
        profs = {k: v for k, v in calib.profiles().items() if k != calib.RQ2}
        if profs:
            name = sorted(profs, reverse=True)[0]
            pr = profs[name]
            fam = next((f for f in CFG["models"] if (pr["runtime"].get("think") or {}).get(f) is not None), "qwen")
            CFG["think"] = dict(pr["runtime"].get("think") or {})
            calib.env = lambda max_age=20.0: {"ok": True, "ollama_server": pr["runtime"]["ollama_server"], "model_ids": dict(pr["model_ids"])}
            a = calib.select("live", fam)
            check("구조 검색: 켜면 탭 1 LIVE 는 미보정 (프로파일은 제약 섹션 없이 만든 것)",
                  (not a["env_match"] and "구조 검색" in a["note"]) if on else (a["name"] == name and a["env_match"]), f"{a['name']} {a['env_match']}")
            CFG["structure_search"] = False
            b = calib.select("live", fam)
            check("구조 검색: 끄면 같은 환경에서 현행 프로파일로 판정", b["name"] == name and b["env_match"], f"{b['name']} {b['env_match']}")
            CFG["structure_search"] = True
        else:
            check("구조 검색: 켜면 탭 1 LIVE 는 미보정 (현행 프로파일 없음 → 건너뜀)", True, "")
            check("구조 검색: 끄면 같은 환경에서 현행 프로파일로 판정 (현행 프로파일 없음 → 건너뜀)", True, "")
        calib.env, CFG["think"] = real_env, real_think
        doc = sorted({p.name.rsplit("_r", 1)[0] for p in pool})[0]
        got, log, prompt = _run_pool_once(doc)
        ctx = got.get("context") or {}
        check("구조 검색: 실험 풀 재생에는 넣지 않고 사유를 알린다 (프롬프트는 실험 당시 구성 그대로)",
              "error" not in got and ctx.get("constraint") is None and bool(ctx.get("constraint_skip")) and "[도메인 제약" not in prompt and bool(prompt),
              str(got.get("error") or ctx.get("constraint_skip")))
        ss, oi = log.get("structure_search") or {}, log.get("ontology") or {}
        check("실행 기록에 구조 검색 설정·적용 여부와 온톨로지 버전(ttl sha256, rdflib)을 남긴다",
              ss.get("setting") is True and ss.get("applied") is False and bool(ss.get("skip")) and "status" in oi
              and ((len(oi.get("ttl_sha256") or "") == 64 and bool(oi.get("rdflib"))) if on else oi.get("ttl_sha256") is None), f"{ss} {oi}"[:200])
    finally:
        CFG["structure_search"] = old
        calib.env, CFG["think"] = real_env, real_think


def test_sonar_fallback():
    """탭 2 G7: SonarCloud 가 실험 시점(기준선·개입) 분석을 더 돌려주지 않으면 고정 수집본으로 대체하고 그 사실을 알린다 (2026-11-23)."""
    snap = ghloop._read_json(ghloop.SNAPSHOT)
    lp = T["rq5_loop"]

    class FX(ghloop.Fetcher):
        def __init__(self, over):
            super().__init__(False)
            self.over = over

        def get(self, url):
            if url in self.over:
                d = self.over[url]
                return None if d is None else {"data": d, "url": url, "source": "live", "fetched_at": "2099-01-01T00:00:00Z"}
            return super().get(url)

    purged_ok, intact_ok, partial_ok, det = True, True, True, []
    for p in ghloop.PROJECTS:
        ua, uh = ghloop.u_analyses(p), ghloop.u_history(p)
        an, hi = json.loads(snap[ua]["body"]), json.loads(snap[uh]["body"])
        exp = (lp["baseline"][p], lp["intervention"][p])
        gone = {"analyses": [a for a in an["analyses"] if not (a.get("revision") or "").startswith(exp)]}
        fx = FX({ua: gone, uh: hi})
        v = ghloop.sonar_view(p, fx)
        purged_ok &= (v["analyses_fallback"] and v["bc_match"] and v["sources"]["analyses"][0] == "snapshot"
                      and v["sources"]["history"][0] == "snapshot" and sum(1 for l in fx.log if l.get("note")) == 1)
        fx = FX({ua: an, uh: hi})
        v = ghloop.sonar_view(p, fx)
        intact_ok &= (not v["analyses_fallback"] and v["bc_match"] and v["sources"]["analyses"][0] == "live"
                      and not any(l.get("note") for l in fx.log))
        v = ghloop.sonar_view(p, FX({ua: an, uh: None}))
        partial_ok &= v["analyses_fallback"] and v["bc_match"] and [v["bc_before"], v["bc_after"]] == lp["project_bc"][p]
        det.append(f"{p} {v['bc_before']}→{v['bc_after']}")
    check("탭4 G7: SonarCloud 에 실험 시점 분석이 없으면 고정 수집본으로 대체하고 출처·사유를 남김", purged_ok, " · ".join(det))
    check("탭4 G7: 실시간 응답이 온전하면 대체하지 않음 (출처 = 실시간 조회)", intact_ok, "")
    check("탭4 G7: 분석 목록은 있고 지표 이력만 없을 때도 수집본 값 그대로 (B+C = 표 5-16)", partial_ok, " · ".join(det))


ALL = [test_table_4_6, test_grid, test_trace_equals_engine, test_rq5, test_signals_recompute,
       test_semantic_5_4, test_alignment, test_closed_loop, test_diagnostics, test_github_loop, test_tab4_samples_and_patches, test_intake_module, test_tab4_linkage, test_newproj, test_mode_b, test_adrcheck, test_rq1_doclist, test_calibration, test_calibration_tab2, test_ontology_layer, test_sonar_fallback]
# 시연 전용 기능 점검(논문 수치와 무관): 새 PDF 입력, 신규 저장소 등록, 모드 B, ADR 파일 검증, 보정 프로파일, 온톨로지 계층, 수집본 대체
FUNCTIONAL = {test_intake_module, test_newproj, test_mode_b, test_adrcheck, test_calibration, test_calibration_tab2, test_ontology_layer, test_sonar_fallback}


def run_all() -> int:
    RESULTS.clear()
    for f in ALL:
        _CAT[0] = "기능" if f in FUNCTIONAL else "대조"
        try:
            f()
        except Exception as e:
            check(f"{f.__name__} 실행", False, f"{type(e).__name__}: {e}")
    fails = [r for r in RESULTS if not r[1]]
    for cat, title in (("대조", "논문 본문·실험 기록 대조"), ("기능", "시연 전용 기능 점검 (논문 수치와 무관)")):
        print(f"[{title}]")
        for name, ok, det, c in RESULTS:
            if c == cat:
                print(("  OK   " if ok else "  FAIL ") + name + (f"  ({det})" if det and not ok else ""))
    def tally(cat):
        rs = [r for r in RESULTS if r[3] == cat]
        return f"{sum(r[1] for r in rs)}/{len(rs)}"
    print(f"\n논문 대조 {tally('대조')} · 시연 기능 {tally('기능')} · 전체 {len(RESULTS) - len(fails)}/{len(RESULTS)} 통과"
          + ("" if not fails else "  ← 실패 항목이 있으면 시연하지 마세요"))
    return 1 if fails else 0


def test_all():   # pytest 진입점
    assert run_all() == 0


if __name__ == "__main__":
    sys.exit(run_all())
