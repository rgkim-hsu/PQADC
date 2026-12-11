# -*- coding: utf-8 -*-
"""RQ5 패널 A07 패킷의 M2(qwen3.5:9b) 판정 사후 재실행 (2026-11-18)

2026-09 사전 등록 실행에서 A07/M2는 출력이 끊겨 회수되지 않았다(rq5_panel_raw/A07_M2.RAW.txt).
이 스크립트는 같은 프롬프트를 M2에 다시 넣어 판정을 받는다. 결과는 9월 실행 기록과 섞지 않고
A07_M2_rerun_20261118.json 에만 남기며, 논문의 284건 회수와 kappa 계산에는 쓰지 않는다.

시도 순서
  1회차: 사전 등록 조건 그대로(온도 0, 등록 seed, num_predict 8192, num_ctx 16384)
  2회차: 출력 예산과 문맥 창을 2배로(온도 0)
  3회차: 온도 0.2 (사전 등록 조건에서 벗어남. 결과에 deviation 으로 기록)
4건이 모두 파싱되면 그 회차에서 멈춘다.

실행: python rerun_a07_m2_20261118.py        (Ollama 실행 중, qwen3.5:9b 설치 상태)
"""
import hashlib, json, re, sys, time, urllib.request
from pathlib import Path

OLLAMA = "http://localhost:11434"
REG_DATE = "20260906"
MODEL = "qwen3.5:9b"
ITEM, JUDGE, NEED = "A07", "M2", 4
HERE = Path(__file__).resolve().parent
PROMPT_SHA16 = "a5c7e2eb4133ecc3"


def seed_for(item, judge):
    h = hashlib.sha256(f"judge|{item}|{judge}|{REG_DATE}".encode()).hexdigest()
    return int(h, 16) % (2 ** 31 - 1) + 1


def get(path):
    with urllib.request.urlopen(OLLAMA + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def post(path, payload, timeout=3600):
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_json(text):
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i, j = t.find("["), t.rfind("]")
    if i < 0 or j <= i:
        return None
    try:
        v = json.loads(t[i:j + 1])
        return v if isinstance(v, list) else None
    except json.JSONDecodeError:
        return None


def main():
    prompt = (HERE / "A07_프롬프트.txt").read_text(encoding="utf-8")
    sha = hashlib.sha256((HERE / "A07_프롬프트.txt").read_bytes()).hexdigest()[:16]
    if sha != PROMPT_SHA16:
        sys.exit(f"[중단] 프롬프트 파일이 원본과 다릅니다: {sha}")
    env = {"ollama_version": get("/api/version").get("version")}
    tags = [m for m in get("/api/tags").get("models", []) if m.get("name") == MODEL]
    if not tags:
        sys.exit(f"[중단] {MODEL} 이 설치되어 있지 않습니다. 실험 PC에서 실행하거나 ollama pull {MODEL} 후 다시 실행하십시오.")
    env["model_digest"] = tags[0].get("digest"); env["model_modified"] = tags[0].get("modified_at")
    env["quantization"] = (tags[0].get("details") or {}).get("quantization_level")
    seed = seed_for(ITEM, JUDGE)
    plan = [(1, 0.0, seed, 8192, 16384), (2, 0.0, seed, 16384, 32768), (3, 0.2, seed + 3, 24576, 32768)]
    tries, rec, used = [], None, None
    for att, temp, s, npred, nctx in plan:
        t0 = time.time()
        d = post("/api/chat", {"model": MODEL, "messages": [{"role": "user", "content": prompt}], "stream": False,
                               "think": False, "options": {"seed": s, "num_ctx": nctx, "num_predict": npred, "temperature": temp}})
        raw = (d.get("message") or {}).get("content", "")
        parsed = parse_json(raw)
        tries.append({"att": att, "temperature": temp, "seed": s, "num_predict": npred, "num_ctx": nctx,
                      "done_reason": d.get("done_reason"), "prompt_tokens": d.get("prompt_eval_count"),
                      "gen_tokens": d.get("eval_count"), "raw_bytes": len(raw.encode("utf-8")),
                      "n_parsed": (len(parsed) if parsed is not None else None), "elapsed_sec": round(time.time() - t0, 1)})
        (HERE / f"A07_M2_rerun_att{att}.RAW.txt").write_text(raw, encoding="utf-8")
        print(f"시도 {att}: 온도 {temp} · {tries[-1]['raw_bytes']}바이트 · 파싱 {tries[-1]['n_parsed']}건 · {tries[-1]['elapsed_sec']}초")
        if parsed is not None and len(parsed) == NEED:
            rec, used = parsed, (att, temp, s); break
    out = {"kind": "사후 재실행(2026-11-18). 2026-09 사전 등록 실행의 기록이 아니며 논문의 회수 건수와 kappa에 포함하지 않는다.",
           "item_id": ITEM, "judge": JUDGE, "model": MODEL, "seed_registered": seed, "environment": env,
           "attempts": tries, "ok": rec is not None,
           "attempt_used": (used[0] if used else None), "temperature_used": (used[1] if used else None),
           "deviation": (None if not used or used[1] == 0.0 else f"사전 등록 온도 0에서 {used[1]}로 상향"),
           "judgments": rec}
    (HERE / "A07_M2_rerun_20261118.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장: A07_M2_rerun_20261118.json ·", "성공" if rec else "세 번 모두 실패")
    if rec:
        for j in rec:
            print("  이슈", j.get("issue_no"), {k: j.get(k) for k in ("P0", "P1", "P2", "P3")})


if __name__ == "__main__":
    main()
