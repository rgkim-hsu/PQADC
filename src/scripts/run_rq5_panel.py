# -*- coding: utf-8 -*-
"""
run_rq5_panel.py — RQ5 처방 실행가능성 판정: LLM 패널 1차 판정 (7.4.4절)

6.2.3절의 LLM-Primary with Human-Triage 프로토콜 가운데 (1) 패널 1차 코딩 단계를
RQ5 판정에 적용한다. 이질 계열 3개 모델(Google·Alibaba·Mistral)이 동일 프롬프트로
각 패킷을 독립 판정한다. 판정 결과의 집계·합의 판정·인간 Triage 표본 추출은
analyze_rq5_judgments.py 가 담당한다.

주의
----
- 패널 구성은 사전 등록 사항이므로 임의로 바꾸지 않는다. 부득이 변경 시 사유를 대장에 남긴다.
- 본 실험의 산출물은 모두 qwen 계열이 생성하였고 패널에도 qwen이 포함된다.
  자기 계열 평가의 편향 가능성이 있으나, 세 팔이 모두 동일 생성기에서 나왔으므로
  그 편향은 팔에 공통으로 작용하며 팔 간 대조(H8)에는 상쇄된다. 그럼에도 모델별
  판정을 분리 보관하여 계열 효과를 사후 점검할 수 있게 한다(7.4.4절).
- 각 (패킷, 모델) 쌍의 seed 는 사전 등록 해시로 유도하여 재현 가능하게 한다.

실행
----
  python run_rq5_panel.py --packets rq5_judge_packets --out rq5_panel_raw
  (중단 후 재실행하면 이미 저장된 응답은 건너뛴다)
"""

from __future__ import annotations
import argparse
import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

OLLAMA = "http://localhost:11434"
REG_DATE = "20260906"

# 사전 등록 패널 — 이질 3계열 (config_models.py 와 동일 태그)
PANEL = {"M1": "gemma4:12b", "M2": "qwen3.5:9b", "M3": "ministral-3:14b"}


def seed_for(item: str, judge: str) -> int:
    h = hashlib.sha256(f"judge|{item}|{judge}|{REG_DATE}".encode()).hexdigest()
    return int(h, 16) % (2 ** 31 - 1) + 1


def chat(model: str, prompt: str, seed: int, npred: int = 8192,
         nctx: int = 16384, temp: float = 0.0) -> dict:
    """Ollama 응답 본문과 종료 사유·토큰 수를 함께 돌려준다.

    done_reason·eval_count 는 서버 판본에 따라 빠질 수 있으므로 없으면
    None 으로 남기고, 진단을 위해 최상위 키 목록을 함께 돌려준다."""
    payload = {"model": model,
               "messages": [{"role": "user", "content": prompt}],
               "stream": False, "think": False,
               "options": {"seed": seed, "num_ctx": nctx, "num_predict": npred,
                           "temperature": temp}}
    req = urllib.request.Request(
        f"{OLLAMA}/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=1800) as r:
        d = json.loads(r.read().decode("utf-8"))
    msg = d.get("message") if isinstance(d.get("message"), dict) else {}
    return {"text": msg.get("content", ""),
            "done": d.get("done"),
            "done_reason": d.get("done_reason"),
            "prompt_tokens": d.get("prompt_eval_count"),
            "gen_tokens": d.get("eval_count"),
            "keys": sorted(d.keys())}


def parse_json(text: str) -> list | None:
    """코드펜스·앞뒤 설명을 걷어내고 JSON 배열을 추출한다."""
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i, j = t.find("["), t.rfind("]")
    if i < 0 or j <= i:
        return None
    try:
        v = json.loads(t[i:j + 1])
        return v if isinstance(v, list) else None
    except json.JSONDecodeError:
        return None


def n_issues(item_dir: Path) -> int:
    m = re.search(r"\((\d+)건\)", (item_dir / "대상이슈.md").read_text(encoding="utf-8"))
    return int(m.group(1)) if m else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 LLM 패널 1차 판정")
    ap.add_argument("--packets", default="rq5_judge_packets")
    ap.add_argument("--out", default="rq5_panel_raw")
    ap.add_argument("--judges", nargs="*", default=list(PANEL))
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--num-predict", type=int, default=8192,
                    help="1회차 출력 토큰 예산. 재시도마다 배수로 늘린다.")
    ap.add_argument("--num-ctx", type=int, default=16384,
                    help="1회차 문맥 창. 2회차부터 2배로 늘린다.")
    ap.add_argument("--retry-temperature", type=float, default=0.0,
                    help="3회차 재시도의 온도. 0이면 사전 등록 조건(탐욕적 복호화)을 "
                         "유지하며, 이 경우 재시도는 같은 출력을 재현한다. "
                         "0보다 크게 주면 편차로 기록된다.")
    args = ap.parse_args()

    pk, out = Path(args.packets), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    items = sorted(d for d in (pk / "items").iterdir() if d.is_dir())
    if not items:
        raise SystemExit(f"[중단] 패킷 없음: {pk/'items'}")

    log = out / "run_log.jsonl"
    total, done = len(items) * len(args.judges), 0
    print(f"패킷 {len(items)}개 × 판정자 {len(args.judges)}명 = {total}회 호출\n")

    for judge in args.judges:
        model = PANEL.get(judge)
        if not model:
            raise SystemExit(f"[중단] 미등록 판정자: {judge}")
        # 제시 순서 파일이 있으면 그 순서를 따른다
        order_fp = pk / f"제시순서_{judge}.txt"
        if order_fp.exists():
            ids = re.findall(r"\b(A\d{2})\b", order_fp.read_text(encoding="utf-8"))
            seq = [pk / "items" / i for i in ids if (pk / "items" / i).is_dir()]
        else:
            seq = items

        for d in seq:
            done += 1
            item = d.name
            fp = out / f"{item}_{judge}.json"
            if fp.exists():
                print(f"[{done}/{total}] {item} {judge} — 건너뜀"); continue

            prompt = (d / "_프롬프트.txt").read_text(encoding="utf-8")
            need = n_issues(d)
            seed = seed_for(item, judge)
            rec, raw, el, tries = None, "", 0.0, []
            seed_used, temp_used = seed, 0.0
            for att in range(1, args.retries + 1):
                # 재시도 정책. temperature=0 은 탐욕적 복호화이므로 seed 를 바꾸어도
                # 출력이 바뀌지 않는다. 즉 온도를 올리지 않는 한 재시도는 원리상
                # 같은 바이트열을 되풀이한다. 실제로 A07/M2 는 num_ctx 를 2배로
                # 늘리고 seed 를 파생시켜도 608바이트 동일 출력을 재현하였다.
                # 따라서 (1) 출력 예산과 문맥 창은 회차마다 넓히되 — 잘림이 원인일
                # 때를 대비 — (2) 결정성을 실제로 깨는 수단은 온도뿐이므로
                # --retry-temperature 로 명시적으로 켤 때만 마지막 회차에서 올린다.
                # 사전 등록 조건은 온도 0이므로, 온도를 올린 회차는 산출물과 로그에
                # 그 사실을 남겨 편차로 보고한다(기본값 0.0 = 편차 없음).
                npred = args.num_predict * att
                nctx = args.num_ctx * (2 if att >= 2 else 1)
                temp = args.retry_temperature if att >= 3 else 0.0
                s = seed if temp == 0.0 else seed + att
                t0 = time.time()
                r = chat(model, prompt, s, npred, nctx, temp)
                el = time.time() - t0
                raw = r["text"]
                rec = parse_json(raw)
                tries.append({"att": att, "seed": s, "temperature": temp,
                              "num_predict": npred, "num_ctx": nctx,
                              "done": r["done"], "done_reason": r["done_reason"],
                              "prompt_tokens": r["prompt_tokens"],
                              "gen_tokens": r["gen_tokens"],
                              "resp_keys": r["keys"], "raw_bytes": len(raw),
                              "n_parsed": (len(rec) if rec is not None else None)})
                if rec is not None and len(rec) == need:
                    seed_used, temp_used = s, temp
                    break
                meta = (f"done={r['done']} · done_reason={r['done_reason']} · "
                        f"프롬프트 {r['prompt_tokens']}토큰 · 생성 {r['gen_tokens']}토큰 · "
                        f"원문 {len(raw)}바이트")
                if r["done_reason"] == "length":
                    got = f"출력 절단(예산 {npred} · 문맥 {nctx} · {meta})"
                elif rec is None:
                    got = f"파싱 실패({meta})"
                else:
                    got = f"{len(rec)}건(요구 {need}건 · {meta})"
                print(f"    시도 {att}: {got} — 재시도")
                if att == 1 and r["done_reason"] is None:
                    print(f"      · 응답 최상위 키: {r['keys']}")
                rec = None

            if rec is None:
                (out / f"{item}_{judge}.RAW.txt").write_text(raw, encoding="utf-8")
                print(f"    ⚠ {item} {judge}: {args.retries}회 실패 — 원문만 저장, 수기 확인 필요")
            else:
                fp.write_text(json.dumps(
                    {"item_id": item, "judge": judge, "model": model,
                     "seed_registered": seed, "seed_used": seed_used,
                     "temperature_used": temp_used,
                     "deviation": (None if temp_used == 0.0 else
                                   f"사전 등록 온도 0에서 {temp_used}로 상향(재시도)"),
                     "attempts": tries, "n_issues": need,
                     "elapsed_sec": round(el, 1),
                     "judgments": rec}, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"[{done}/{total}] {item} {judge} — {el:.0f}s, {len(rec)}건")

            with open(log, "a", encoding="utf-8") as lf:
                lf.write(json.dumps({"item": item, "judge": judge, "model": model,
                                     "seed": seed, "ok": rec is not None,
                                     "attempts": tries,
                                     "elapsed_sec": round(el, 1)}, ensure_ascii=False) + "\n")

    ok = len([f for f in out.glob('A*_M*.json') if f.stem.split('_')[1] in args.judges])
    print(f"\n완료 → {out}  (이번 실행 대상 판정자 기준 성공 {ok}/{total})")
    print("다음: python analyze_rq5_judgments.py --panel rq5_panel_raw --key rq5_blind_key.csv")


if __name__ == "__main__":
    main()
