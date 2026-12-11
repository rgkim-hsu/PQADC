# -*- coding: utf-8 -*-
"""Ollama /api/chat 스트리밍 호출 한 벌 (탭 1 LIVE, 탭 2 LIVE, 라이브 수정안이 함께 쓴다).

호출 조건(payload)은 호출하는 쪽이 정한다. 여기서는 스트림을 읽고, 오류를 빠짐없이 돌려준다.
  - HTTP 오류(모델 로드 실패 등은 본문에 사유가 온다)
  - 스트림 도중의 {"error": ...} 줄(메모리 부족 등) — 잡지 않으면 조용히 빈 출력이 된다
  - 연결 실패·시간 초과
오류는 예외로 던지지 않고 결과의 "error" 로 돌려준다. 실행을 끝낼지는 호출하는 쪽이 정한다.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from .config import CFG

STAT_KEYS = ("eval_count", "eval_duration", "prompt_eval_count", "load_duration", "total_duration", "done_reason")


def stream_chat(payload: dict, on_text=None, on_thinking=None, cancel=None, flush: float = 0.2,
                timeout: float | None = None) -> dict:
    """payload 를 그대로 보내고 스트림을 끝까지 읽는다.

    on_text(묶음, 누적 글자 수): flush 초마다 모아서 호출.  on_thinking(누적 글자 수): 1초마다.
    cancel(): True 를 돌려주면 읽기를 멈춘다.
    반환: {text, error, cancelled, thinking_chars, first_token, elapsed, stats, tok_per_s}
    """
    req = urllib.request.Request(CFG["ollama_url"].rstrip("/") + "/api/chat",
                                 data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    buf, pending, last = [], [], time.time()
    total = think_chars = 0
    last_th = 0.0
    first_tok = None
    stats: dict = {}
    err = None
    cancelled = False
    resp = None
    try:
        resp = urllib.request.urlopen(req, timeout=timeout or CFG.get("live_timeout_sec", 600))
    except urllib.error.HTTPError as e:
        err = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:500]}"
    except Exception as e:
        err = f"{type(e).__name__}: {e}"[:500]
    if resp is not None:
        try:
            with resp:
                for line in resp:
                    if cancel and cancel():
                        cancelled = True
                        break
                    if not line.strip():
                        continue
                    obj = json.loads(line.decode("utf-8"))
                    if obj.get("error"):
                        err = str(obj["error"])[:500]
                        break
                    msg = obj.get("message") or {}
                    piece = msg.get("content") or ""
                    th = msg.get("thinking") or ""
                    if th:
                        think_chars += len(th)
                        if on_thinking and time.time() - last_th > 1.0:
                            on_thinking(think_chars)
                            last_th = time.time()
                    if piece:
                        if first_tok is None:
                            first_tok = time.time() - t0
                        buf.append(piece)
                        pending.append(piece)
                        total += len(piece)
                    if pending and on_text and time.time() - last > flush:
                        on_text("".join(pending), total)
                        pending, last = [], time.time()
                    if obj.get("done"):
                        stats = {k: obj.get(k) for k in STAT_KEYS}
                        break
        except Exception as e:      # 스트림 도중 연결 끊김·시간 초과·깨진 줄
            err = f"{type(e).__name__}: {e}"[:500]
    if pending and on_text:
        on_text("".join(pending), total)
    tps = None
    if stats.get("eval_count") and stats.get("eval_duration"):
        tps = stats["eval_count"] / (stats["eval_duration"] / 1e9)
    return {"text": "".join(buf), "error": err, "cancelled": cancelled, "thinking_chars": think_chars,
            "first_token": first_tok, "elapsed": time.time() - t0, "stats": stats, "tok_per_s": tps}
