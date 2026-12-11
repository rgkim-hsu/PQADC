# RQ5 재분석 실측 — 실행 안내 (v2)

작성 2026-10-05 (같은 날 main 기반 측정으로 개정) · 대상: 제7장 제4절 5항 **표 7-5 · 표 7-6 · 그림 7-5**, H7 판정
(v1 2026-09-21 의 표 번호 7-3·7-4·그림 7-4 는 10/03 개편으로 7-5·7-6·그림 7-5 가 되었다.)

---

## 0. 한눈에 보기

```
[완료 10/05]  ① rq5/baseline(트리거 1줄) 푸시  ② main → rq5/baseline 이동·재분석  ③ before 추출·32건 대조
[연구자]      ④ rq5/intervention 에 12커밋(이슈당 1커밋) 작성·푸시
[Claude]      ⑤ main → rq5/intervention 이동·분석  ⑥ after 추출 + commits_*.txt
              ⑦ rq5_diff_before_after.py → rq5_intervention_results.csv
[연구자]      ⑧ '소실(확인필요)' 행을 diff 로 보고 해소/소멸 확정
[Claude]      ⑨ make_fig7-5.py · rq5_fill_tables.py → 표 7-5·7-6·그림 7-5 반영, H7 서술
              ⑩ main 원복(revert)
```

**역할은 설계상 고정되어 있다.** 최소 수정(diff)은 연구자가 직접 작성한다(7.4.6절: LLM Agent 패치는 교란 변수로 범위 제외). 토큰은 환경변수(`SONAR_TOKEN`)로만 다루며 스크립트 인자·출력에 남지 않는다.

모든 명령은 `2_CODE\scripts` 에서 실행한다.

---

## 1. 분석 방식 — main 에서 before·after 를 차례로 측정 (2026-10-05 변경)

처음 설계는 `rq5/baseline`·`rq5/intervention` 두 브랜치를 SonarCloud 에서 각각 분석하는 것이었으나, rgkim-hsu 조직(무료 플랜)은 main 외 브랜치의 분석 데이터를 내주지 않는다(`Organization is not allowed to access data from non main branches`). 그래서 다음과 같이 바꿨다.

- 개입 커밋은 그대로 `rq5/intervention` 브랜치에 이슈당 1커밋으로 남긴다 → 감사 단위(7.4.3절)는 유지된다.
- 분석은 main 을 `rq5/baseline` → `rq5/intervention` 순서로 앞으로 옮기며(fast-forward) 두 번 수행한다.
- 측정이 끝나면 main 을 원래 코드로 되돌린다(revert 커밋). 2026-07 스냅숏은 `sonar_snapshot/` CSV 와 sha256 대장으로 보존되어 있다.
- 논문 7.4.3·7.4.5절에 이 실행 변경과 사유를 적어야 한다(가설·지표·판정 기준은 그대로).

### 1-1. 워크플로 트리거 (2026-10-05 완료)

`sonarcloud.yml` 의 push 트리거에 `'rq5/**'` 를 더한 커밋이 `rq5/baseline` 의 유일한 커밋이다(코드 변경 없음). 해시는 `rq5_baseline_commits.csv`, 로컬 클론은 사용자 PC `C:\rq5_work\`.

### 1-2. 프로젝트별 분석 경로

| 프로젝트 | 분석 경로 | 비고 |
|---|---|---|
| HomeBlaze | GitHub Actions (dotnet-sonarscanner) | 성공 |
| Plant-Disease-Detection | GitHub Actions (sonarcloud-github-action) | 성공 |
| Smart-Farm-moxer | **SonarCloud Automatic Analysis** | Actions 는 매번 exit code 3 으로 실패하지만(2026-05 부터 동일) 자동 분석이 main 푸시마다 결과를 올린다. 2026-07 스냅숏도 자동 분석 결과이므로 before·after 모두 같은 경로로 측정된다. Actions 실패는 무시해도 된다 |

---

## 2. 기준선 → `rq5_snap/` 의 before (2026-10-05 완료)

main 을 `rq5/baseline` 으로 옮겨(코드 동일) 지금의 분석기 버전으로 새로 분석했고, 세 프로젝트 모두 분석 커밋이 `rq5/baseline` 과 일치함을 확인한 뒤 추출했다.

```powershell
python rq5_sonar_branch.py --branch main --tag before      # 완료. 다시 돌리면 --force 없이는 멈춘다
python rq5_check_baseline.py                                # 사전 등록 32건 대조 → rq5_snap/baseline_vs_july.csv
```

기준선 결과 (7.4.5절 "두 스냅숏의 차이" 기록용):

| 프로젝트 | 2026-07 미해결 (B+C) | 기준선 2026-10-05 (B+C) | 사전 등록 대상 |
|---|---|---|---|
| HomeBlaze | 1,088 (90) | 1,138 (90) | 24건 모두 유지 (심각도·복잡도 동일) |
| Plant-Disease-Detection | 97 (17) | 79 (12) | 4건 모두 유지 |
| Smart-Farm-moxer | 43 (7) | 38 (7) | 4건 모두 유지 |

코드는 같고 분석기 규칙만 바뀌어 비대상 이슈가 늘거나 줄었다. PDD 의 B+C 감소분(S3516 BLOCKER 3→1, S1192 CRITICAL 3→1, S1186 CRITICAL 1→0)은 모두 대상 규칙(S3776) 밖이다. 대상 32건은 위치·심각도·복잡도 원값이 그대로이므로 사전 등록 목록을 수정할 필요가 없다. before·after 를 같은 분석기 버전에서 재는 것이 기준선을 새로 산출한 이유이다.

---

## 3. 개입 → `rq5_snap/` 의 after

### 3-1. 최소 수정 (연구자)

```bash
cd C:\rq5_work\<저장소>
git switch -c rq5/intervention rq5/baseline
# 이슈 1건 = 커밋 1건. 커밋 제목에 사전 등록 issue key 를 반드시 넣는다.
git commit -m "RQ5 AZ6Bno94rWOMbpgyTbKS: <ADR 근거 요지>"
...
git push -u origin rq5/intervention
```

- 12건의 issue key 는 `rq5_target_issues_preregistered.csv` (구분=개입) 에 있다.
- 대상과 무관한 변경(포매팅, 의존성, ADR이 지시하지 않은 리팩터링)은 넣지 않는다.
- 브랜치 푸시만으로는 분석되지 않는다(무료 플랜). 푸시가 끝났다고 알려 주면 다음 단계를 진행한다.

### 3-2. main 이동 → 분석 → after 추출

```bash
git push origin rq5/intervention:main          # fast-forward
```

세 프로젝트의 main 분석 커밋이 `rq5/intervention` 끝 커밋과 같아진 것을 확인한 뒤:

```powershell
python rq5_sonar_branch.py --branch main --tag after
git log --name-only --format=@@%h%x09%s rq5/baseline..rq5/intervention > <scripts>\rq5_snap\commits_<프로젝트>.txt   # 저장소마다
```

### 3-3. main 원복

after 추출이 끝나면 main 을 원래 코드로 되돌린다(이력은 남긴다).

```bash
git switch main && git pull
git revert --no-edit rq5/baseline..rq5/intervention
git push origin main
```

워크플로 트리거 1줄은 남겨도 되고 함께 되돌려도 된다(되돌리려면 범위를 `origin/main@{2026-10-05}` 이전 커밋부터로 잡는다).

---

## 4. `rq5_intervention_results.csv` 만들기

```powershell
python rq5_diff_before_after.py
```

처음 실행하면 템플릿에서, 이후에는 기존 결과 파일에서 읽는다. **사람이 확정한 '해소'·'소멸'과 ADR_근거문장은 재실행해도 보존된다.**

### 열 사전

| 열 | 채우는 주체 | 내용 |
|---|---|---|
| 프로젝트·ADR·규칙·issue_key·심각도·파일·라인·구분·복잡도_before·before | 사전 등록 (고정) | 템플릿 그대로 |
| after | 스크립트 | 개입 브랜치에 같은 이슈가 남았으면 1 |
| 복잡도_after | 스크립트 | 남은 이슈의 인지 복잡도 값 (S3776만) |
| 판정 | 스크립트 → **사람** | 스크립트는 `미해소` / `소실(확인필요)` / `미개입` 만 찍는다. `소실(확인필요)` 는 diff 를 열어 **해소** 또는 **소멸** 로 바꾼다 |
| 신규유입_변경파일내 | 스크립트 | 그 이슈의 커밋이 바꾼 파일에 새로 생긴 BLOCKER·CRITICAL 수 |
| 신규유입_변경파일외 | 스크립트 | 행 단위로는 귀속 불가 → `—`. 프로젝트 합계는 `rq5_snap/new_issues_summary.csv` |
| 커밋해시·변경파일_라인 | 스크립트 | 커밋 제목의 issue key 로 찾음 |
| ADR_근거문장 | **사람** | 추적표의 근거 문장 (7.4.3절) |
| 비고 | 스크립트·사람 | 매칭 실패, 부분 감소 등 |

### 판정 규칙 (사전 등록, 논문 7.4.5절과 표 7-5 주에 반영됨)

- **해소**: 수정으로 결함이 제거됨 → 해소율 분자
- **소멸**: 파일·코드의 삭제·이동으로 규칙 대상에서 이탈 → 분자 제외
- **미해소**: 이슈가 남음. 인지 복잡도가 줄었으나 15를 넘으면(예: 58→22) 미해소로 두고 전후 값을 병기
- **미개입**: HomeBlaze 사전 등록 상한 제외 20건 → 분모 제외 (해소율 분모 = 12)

### 매칭 방식 (참고)

SonarCloud 는 브랜치마다 이슈 키를 새로 발급할 수 있으므로 키에 의존하지 않는다. 기준선에서는 키 → (규칙·파일·행) → (규칙·파일·복잡도 원값) 순으로 대상 이슈를 찾고, before↔after 는 (규칙·파일·정규화 메시지) 묶음 안에서 행 거리가 가까운 순으로 **일대일** 대응시킨다. 같은 파일에 같은 규칙 이슈가 둘인 HueBridge.cs(107행·348행)에서 한 after 이슈가 두 대상에 동시에 붙는 오류를 막기 위해서다.

---

## 5. 그림·표 반영

```powershell
python make_fig7-5.py rq5_intervention_results.csv                       # → fig7-5_before_after.png
python rq5_fill_tables.py "<논문>.docx" "<논문>_실측반영.docx"
```

`rq5_fill_tables.py` 는 기계적 반영만 한다.

- 표 7-5: 행별 복잡도 전→후·후·판정·신규 유입(내), 합계 행의 해소 n/12 와 신규 유입 내/외
- 표 7-6: 프로젝트별 Issues/KLOC 전·후 (대상 컴포넌트 합산), Quality Gate 전·후
- 그림 7-5: 그림 자리 단락을 그림으로 교체
- 세 캡션의 "실측 미수행" 꼬리표와 두 주)의 "2026년 10월 현재 … 실측 전" 문장 제거
- `소실(확인필요)` 가 남아 있으면 중단

실행 후 콘솔에 **H7 서술용 수치**(사례별 H7 성립 여부, 해소율, 유입 수, Issues/KLOC·QG 변화)가 출력된다. 이를 바탕으로 다음 문장들을 갱신한다 — 결과를 해석하는 문장이므로 스크립트가 쓰지 않는다.

- 7.4.5절 H7 결과 서술 (표 7-7 앞)
- 7.4.6절 "현 단계에서 확인된 것은 …" 단락
- 표 3-7 RQ5 상태 열, 표 7-10 H7 행, ¶"종합에는 미완의 영역이 두 가지 남는다", 7.6절 일곱째 한계
- 제8장 RQ5 결과, 국문초록·ABSTRACT (해당 시)
- 목차 쪽번호 (표·그림이 늘면 쪽이 밀린다)

---

## 6. 산출물 보존 (부록 7)

`rq5_snap/` 전체, `rq5_intervention_results.csv`, 세 저장소의 `rq5/baseline` 해시와 `rq5/intervention` 커밋 목록, `fig7-5_before_after.png`. 두 브랜치는 삭제하지 않는다(언제든 재조회 가능).

---

## 부록: 검증 상태

- `rq5_diff_before_after.py` → `make_fig7-5.py` → `rq5_fill_tables.py` 는 2026-07 스냅숏으로 만든 **가상 before/after** (부분 감소 58→22, 행 이동, 해소 2·소멸 1, 변경 파일 내/외 신규 유입 각 1) 로 끝까지 실행해 표·그림 반영과 H7 수치 출력까지 확인했다. 가상 자료는 어디에도 저장하지 않았다.
- `rq5_sonar_branch.py` 의 SonarCloud API 호출(issues/search, measures/component_tree, qualitygates/project_status, project_branches/list)은 작업 환경에서 sonarcloud.io 접속이 막혀 실호출 시험을 하지 못했다. 첫 실행은 `--tag before` 로 하고, 세 프로젝트 모두 "미해결 n건 · 파일 n개"가 출력되는지 확인하면 된다.
