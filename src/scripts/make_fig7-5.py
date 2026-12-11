# -*- coding: utf-8 -*-
"""
make_fig7-5.py — 그림 7-5 생성: 사례별 대상 이슈 수 before/after (제7장 제4절 5항)

SonarCloud 재분석 실측이 나온 뒤 실행한다. 표 7-5와 같은 자료를 쓰며, 표가 사례 단위인 데 비해
그림은 프로젝트 단위 집계를 보여 준다.

입력 파일 (rq5_intervention_results.csv) 열 정의
------------------------------------------------
  프로젝트   HomeBlaze | Plant-Disease-Detection | Smart-Farm-moxer
  issue_key  SonarCloud 이슈 키
  규칙       예: csharpsquid:S3776
  심각도     BLOCKER | CRITICAL
  before     개입 전 해당 이슈 존재 여부 (1/0)
  after      개입 후 존재 여부 (1/0)
  판정       해소 | 소멸 | 미해소 | 미개입
             해소  = 수정으로 결함이 제거됨            (해소율 분자)
             소멸  = 파일·코드 삭제/이동으로 규칙 대상에서 이탈 (분자 제외)
             미해소 = 개입했으나 이슈가 남음
             미개입 = 7.4.1절 사전 등록 상한으로 코드 개입을 하지 않음 (분모 제외)

출력: fig7-5_before_after.png (300dpi)
"""
import sys
from pathlib import Path

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

for cand in ("NanumGothic", "Malgun Gothic", "Noto Sans CJK KR", "Noto Sans CJK JP"):
    if any(f.name == cand for f in fm.fontManager.ttflist):
        plt.rcParams["font.family"] = cand
        break
plt.rcParams["axes.unicode_minus"] = False
BLUE, GREEN = "#3B76AF", "#2E9E63"

SRC = sys.argv[1] if len(sys.argv) > 1 else "rq5_intervention_results.csv"
if not Path(SRC).exists():
    raise SystemExit(f"[중단] {SRC} 가 없습니다. SonarCloud 재분석 실측 후 실행하십시오.\n"
                     f"       열 정의는 이 스크립트 상단 주석을 참고하십시오.")

df = pd.read_csv(SRC, keep_default_na=False)
df.columns = [c.strip().lstrip("﻿") for c in df.columns]
need = {"프로젝트", "before", "after", "판정"}
if need - set(df.columns):
    raise SystemExit(f"[중단] 열 누락: {sorted(need - set(df.columns))}")

if (df["판정"] == "소실(확인필요)").any():
    raise SystemExit("[중단] 판정이 확정되지 않은 행이 있습니다(소실(확인필요)). diff 확인 후 해소/소멸로 바꾸십시오.")
df["before"] = pd.to_numeric(df["before"], errors="coerce").fillna(0).astype(int)
df["after"] = pd.to_numeric(df["after"], errors="coerce").fillna(0).astype(int)

# 개입 대상만 집계한다(미개입은 분모에서 제외 — 7.4.5절)
g = df[df["판정"] != "미개입"]
if g.empty:
    raise SystemExit("[중단] 개입 대상 행이 없습니다.")
agg = g.groupby("프로젝트").agg(before=("before", "sum"), after=("after", "sum")).reset_index()
agg = agg.sort_values("before", ascending=False)

fig, ax = plt.subplots(figsize=(9.0, 4.8))
x = range(len(agg))
w = 0.36
b1 = ax.bar([i - w / 2 - 0.01 for i in x], agg["before"], w, label="개입 전(before)", color=BLUE)
b2 = ax.bar([i + w / 2 + 0.01 for i in x], agg["after"], w, label="개입 후(after)", color=GREEN)
for bars in (b1, b2):
    for bar in bars:
        ax.annotate(f"{int(bar.get_height())}",
                    (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                    xytext=(0, 3), textcoords="offset points",
                    ha="center", va="bottom", fontsize=10, color="#222222")

ax.set_ylabel("대상 이슈 수 (건)")
ax.set_xticks(list(x))
ax.set_xticklabels([f"{r.프로젝트}\n(개입 {int(r.before)}건)" for r in agg.itertuples()])
ax.set_xlabel("프로젝트", labelpad=10)
ax.set_ylim(0, max(4, agg["before"].max() * 1.25))
ax.yaxis.grid(True, color="#E6E6E6", linewidth=0.8)
ax.set_axisbelow(True)
ax.xaxis.grid(False)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
for s in ("left", "bottom"):
    ax.spines[s].set_color("#9A9A9A")
ax.legend(frameon=False, loc="upper right", ncol=2)
ax.margins(x=0.10)
fig.tight_layout()
fig.savefig("fig7-5_before_after.png", dpi=300, facecolor="white")

res = g["판정"].value_counts().to_dict()
n = len(g); solved = res.get("해소", 0)
print("저장: fig7-5_before_after.png")
print(f"  개입 대상 {n}건 · 판정 분포 {res}")
print(f"  해소율 = {solved}/{n} = {100*solved/n:.1f}%   (소멸은 분자에서 제외)")
