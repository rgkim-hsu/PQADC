# -*- coding: utf-8 -*-
"""
build_expert_packets.py — 전문가 준거 타당도 평정 블라인드 패키지 생성

역할(프로토콜 §4·§5·§6):
  expert_sampling_key.csv 의 30건(+보정 2건)에 대해
    (1) 로컬 생성 풀에서 ADR 산출물 텍스트를 찾아
    (2) 모델 식별 단서를 제거(블라인딩)하고 E01~E30 으로 재명명,
    (3) 원 입력(개념도/컨텍스트)을 동봉,
    (4) 평정자(R1/R2/R3)별로 제시 순서를 독립 무작위화한 패킷과
    (5) 평정지(부록 A 양식)를 생성한다.

블라인드 해제 키(expert_sampling_key.csv)는 연구자만 보관하며 패킷에 넣지 않는다.

실행:
  python build_expert_packets.py ^
    --key expert_sampling_key.csv ^
    --calib expert_calibration_key.csv ^
    --pool-dir "D:\\Drives\\rgApexAI\\Bot@re-view\\3_RESULT\\rq2_pool" ^
    --input-dir "D:\\Drives\\rgApexAI\\Bot@re-view\\3_RESULT\\ADR_only" ^
    --raters R1 R2 R3 ^
    --out expert_packets

--pool-dir : 975 생성 산출물이 있는 폴더(하위 폴더 탐색). 파일명에 doc_id·model·rep 이
             포함되어 있다고 가정하고 유연 매칭한다.
--input-dir: (선택) 각 문서의 원 입력 자료(개념도 png/컨텍스트). doc_id 로 매칭.
"""
from __future__ import annotations
import argparse, csv, hashlib, random, re, shutil
from pathlib import Path

MODEL_TOKENS = {
    "gemma": ["gemma", "gemma-4", "gemma4", "12b", "e4b"],
    "qwen": ["qwen", "qwen3", "qwen3.5", "qwen-3"],
    "ministral": ["ministral", " minist", "mistral-3"],
}
# 블라인딩: 모델명·특유 머리말 마스킹
GENERIC_MASK = "[모델·식별정보 제거됨]"


def load_key(fp: Path) -> list[dict]:
    with open(fp, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def find_output(pool: Path, doc_id: str, model: str, rep: str) -> Path | None:
    """doc_id·model·rep 을 파일명/경로에 포함하는 산출물 유연 탐색."""
    cand = []
    rep_pats = [f"_{rep}", f"rep{rep}", f"r{rep}", f"-{rep}"]
    for p in pool.rglob("*.md"):
        s = str(p).lower()
        if doc_id.lower() in s and model.lower() in s and any(r in s for r in rep_pats):
            cand.append(p)
    if not cand:  # rep 없이 doc+model 로 완화
        for p in pool.rglob("*.md"):
            s = str(p).lower()
            if doc_id.lower() in s and model.lower() in s:
                cand.append(p)
    return sorted(cand)[0] if cand else None


def blind_text(text: str) -> str:
    """모델명·식별 단서 마스킹."""
    out = text
    for toks in MODEL_TOKENS.values():
        for t in toks:
            out = re.sub(re.escape(t), GENERIC_MASK, out, flags=re.IGNORECASE)
    # 흔한 자기소개 머리말 제거
    out = re.sub(r"(?im)^\s*(as an ai|저는 .*?(모델|assistant).*?)$", GENERIC_MASK, out)
    return out


RATING_SHEET = """# 전문가 평정지 — 산출물 {eid}

평정자: {rater}    일시: __________

[먼저 함께 제공된 입력 자료(개념도·컨텍스트)를 확인한 뒤 산출물을 평정하십시오.]

각 항목을 1(매우 미흡)~5(매우 우수)로 표기하십시오.

| 항목 | 정의 | 점수(1–5) |
|------|------|:--------:|
| A1 논리 일관성 | 상황–결정–근거의 연결이 논리적으로 성립하는가 |  |
| A2 기술적 타당성 | 결정·근거가 해당 시스템 유형의 공학적 상식·제약에 타당한가 |  |
| A3 입력 정합성 | 산출물이 제시된 개념도·컨텍스트와 사실적으로 일치하는가(환각 여부) |  |
| A4 위험 분석 실질성 | 위험 항목이 실질적·구체적인가(일반론 나열이 아닌가) |  |
| A5 형식 완결성 | ADR 형식 요건(항목 완비, 표·구조)이 충족되는가 |  |

**종합 채택 판정** (하나 선택):

- [ ] 4 — 수정 없이 실무 초안으로 사용 가능
- [ ] 3 — 경미한 수정 후 사용 가능(30분 이내 손질)
- [ ] 2 — 대폭 수정 필요(핵심 내용 재작성 수준)
- [ ] 1 — 사용 불가(오류·환각으로 폐기 대상)

판정 근거(선택): ______________________________________________
"""


def build(args) -> None:
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    pool = Path(args.pool_dir)
    key = load_key(Path(args.key))
    calib = load_key(Path(args.calib)) if args.calib else []
    allitems = calib + key  # 보정 먼저

    # 1) 블라인드 산출물 마스터 생성 (E/C 공용)
    master = out / "_blinded_master"; master.mkdir(exist_ok=True)
    missing = []
    for row in allitems:
        eid = row["eid"]
        src = find_output(pool, row["doc_id"], row["model"], row["rep"])
        d = master / eid; d.mkdir(exist_ok=True)
        if src is None:
            missing.append(eid); (d / "MISSING.txt").write_text(
                f"산출물 미발견: doc_id={row['doc_id']} model={row['model']} rep={row['rep']}\n"
                f"--pool-dir 경로와 파일명 규칙을 확인하세요.", encoding="utf-8")
            continue
        txt = blind_text(src.read_text(encoding="utf-8", errors="replace"))
        (d / f"{eid}_산출물.md").write_text(txt, encoding="utf-8")
        # 입력 자료 동봉(있으면)
        if args.input_dir:
            idir = Path(args.input_dir)
            for ip in idir.rglob("*"):
                if ip.is_file() and row["doc_id"].lower() in str(ip).lower():
                    shutil.copy(ip, d / f"입력_{ip.name}")
                    break

    # 2) 평정자별 무작위 순서 패킷 (보정 C01·C02 는 맨 앞 고정)
    for rater in args.raters:
        rdir = out / rater; rdir.mkdir(exist_ok=True)
        seed = int(hashlib.sha256((rater + "20260708").encode()).hexdigest(), 16) % (2**31)
        rng = random.Random(seed)
        eids = [r["eid"] for r in key]; rng.shuffle(eids)
        seq = [c["eid"] for c in calib] + eids  # 보정 2건 선두
        (rdir / "제시순서.txt").write_text(
            f"평정자 {rater} — 제시 순서(seed={seed})\n" + "\n".join(
                f"{i+1:>2}. {e}" for i, e in enumerate(seq)), encoding="utf-8")
        for order_i, eid in enumerate(seq, 1):
            pk = rdir / f"{order_i:02d}_{eid}"; pk.mkdir(exist_ok=True)
            for f in (master / eid).glob("*"):
                shutil.copy(f, pk / f.name)
            (pk / f"평정지_{eid}.md").write_text(
                RATING_SHEET.format(eid=eid, rater=rater), encoding="utf-8")

    # 3) 안내문
    (out / "평정자_안내.md").write_text(
        "# 전문가 평정 안내\n\n"
        "1. 폴더 번호 순서대로 진행하십시오(순서는 평정자마다 다릅니다).\n"
        "2. 각 폴더에서 '입력_*' 자료를 먼저 확인한 뒤 'E##_산출물.md'를 평정하십시오.\n"
        "3. 평정지(평정지_E##.md)의 A1~A5와 종합 판정을 기입하십시오.\n"
        "4. 앞의 C01·C02는 보정용입니다. 보정 세션에서 함께 논의 후 본 평정을 시작하십시오.\n"
        "5. 1회 세션 최대 12건, 2세션 분할을 권장합니다. 평정자 간 상의는 금지입니다.\n",
        encoding="utf-8")

    print(f"완료 → {out}")
    print(f"  블라인드 마스터: {master} (E01~E30, C01~C02)")
    print(f"  평정자 패킷: {', '.join(args.raters)} (독립 무작위 순서)")
    if missing:
        print(f"  ⚠ 미발견 {len(missing)}건: {missing} — --pool-dir 확인 필요")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="expert_sampling_key.csv")
    ap.add_argument("--calib", default="expert_calibration_key.csv")
    ap.add_argument("--pool-dir", required=True)
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--raters", nargs="+", default=["R1", "R2", "R3"])
    ap.add_argument("--out", default="expert_packets")
    build(ap.parse_args())
