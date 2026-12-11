# -*- coding: utf-8 -*-
"""
capture_online.py — 탭 4 온라인 조회 결과를 시연 전에 고정 (data/gh/online_snapshot.json)

심사장 네트워크가 막혀도 탭 4가 같은 화면을 보이도록, GitHub·SonarCloud 공개 API
(읽기 전용, 인증 불필요) 응답 28건(GitHub 16 · SonarCloud 12)을 받아 번들에 저장한다. 시연 전날 한 번 실행.

    python scripts/capture_online.py

GitHub 비인증 한도는 시간당 60회(이 스크립트는 16회 사용). 부족하면 config.local.json 에
"github_token" 을 넣는다(읽기 권한만 있으면 됨).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import ghloop  # noqa: E402

if __name__ == "__main__":
    r = ghloop.capture_snapshot()
    print(f"저장 {r['saved']}건 → {ghloop.SNAPSHOT}")
    for e in r["errors"]:
        print("  실패:", e)
    sys.exit(1 if r["errors"] else 0)
