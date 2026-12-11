# -*- coding: utf-8 -*-
"""
make_fig7-3.py — 그림 7-3 생성: RQ5 패널 1차 판정의 퇴화 (제7장 제4절 4항)

표 7-2와 같은 자료를 쓰되, 표가 보여 주지 못하는 것을 보여 준다.
만장일치 비율(높음)과 '예' 판정 비율(0에 수렴)이 네 차원 모두에서 함께 나타나는 형태가
'일치'가 아니라 '상수 분류기'의 서명이라는 점이다. κ는 척도가 달라 같은 축에 올리지 않고
x축 아래에 병기한다(이중 축 금지).

입력: rq5_agreement.json, rq5_panel_long.csv  (없으면 확정 실측값으로 대체)
출력: fig7-3_panel_degeneration.png (300dpi)
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

# ── 한글 폰트 (본 논문 기존 그림과 동일 계열) ──
for cand in ("NanumGothic", "Malgun Gothic", "Noto Sans CJK KR", "Noto Sans CJK JP"):
    if any(f.name == cand for f in fm.fontManager.ttflist):
        plt.rcParams["font.family"] = cand
        break
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["font.size"] = 13

DIMS = ["P0", "P1", "P2", "P3"]
LABEL = {"P0": "P0 관련성", "P1": "P1 처방성", "P2": "P2 정합성", "P3": "P3 오도"}
BLUE, GREEN = "#3B76AF", "#2E9E63"

# ── 자료 ──
FALLBACK_KAPPA = {"P0": -0.0224, "P1": -0.1122, "P2": -0.1003, "P3": -0.1122}
FALLBACK_UNAN = {"P0": 0.6875, "P1": 0.8438, "P2": 0.8438, "P3": 0.8438}
FALLBACK_YES = {"P0": 35 / 284, "P1": 15 / 284, "P2": 7 / 284, "P3": 0 / 284}

kappa, unan, yes = FALLBACK_KAPPA, FALLBACK_UNAN, FALLBACK_YES
if Path("rq5_agreement.json").exists():
    a = json.loads(Path("rq5_agreement.json").read_text(encoding="utf-8"))
    kappa = a.get("fleiss_kappa", kappa)
    unan = a.get("unanimous_rate", unan)
if Path("rq5_panel_long.csv").exists():
    import pandas as pd
    df = pd.read_csv("rq5_panel_long.csv", keep_default_na=False)
    df.columns = [c.strip().lstrip("﻿") for c in df.columns]
    yes = {d: float((df[d] == "예").mean()) for d in DIMS}
    n_rows = len(df)
else:
    n_rows = 284

fig, ax = plt.subplots(figsize=(8.2, 4.6))
x = range(len(DIMS))
w = 0.36
b1 = ax.bar([i - w / 2 - 0.01 for i in x], [unan[d] * 100 for d in DIMS], w,
            label="만장일치 비율", color=BLUE)
b2 = ax.bar([i + w / 2 + 0.01 for i in x], [yes[d] * 100 for d in DIMS], w,
            label="'예' 판정 비율", color=GREEN)

for bars, vals in ((b1, [unan[d] * 100 for d in DIMS]), (b2, [yes[d] * 100 for d in DIMS])):
    for bar, v in zip(bars, vals):
        ax.annotate(f"{v:.1f}%", (bar.get_x() + bar.get_width() / 2, v),
                    xytext=(0, 3), textcoords="offset points",
                    ha="center", va="bottom", fontsize=12, color="#222222")

ax.set_ylabel("비율 (%)")
ax.set_ylim(0, 100)
ax.set_xticks(list(x))
ax.set_xticklabels([f"{LABEL[d]}\n(Fleiss κ = {kappa[d]:+.3f})" for d in DIMS])
ax.set_xlabel("판정 차원", labelpad=8)
ax.yaxis.grid(True, color="#E6E6E6", linewidth=0.8)
ax.set_axisbelow(True)
ax.xaxis.grid(False)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
for s in ("left", "bottom"):
    ax.spines[s].set_color("#9A9A9A")
ax.legend(frameon=False, loc="upper left", ncol=2, fontsize=12)
ax.margins(x=0.06)
fig.tight_layout()
fig.savefig("fig7-3_panel_degeneration.png", dpi=300, facecolor="white")
print(f"저장: fig7-3_panel_degeneration.png  (판정 {n_rows}건 기준)")
for d in DIMS:
    print(f"  {LABEL[d]}: 만장일치 {unan[d]*100:.1f}% · '예' {yes[d]*100:.1f}% · κ {kappa[d]:+.4f}")
