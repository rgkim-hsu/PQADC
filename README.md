# PQADC: 의사결정 통제형 소프트웨어 품질 보증 체계의 코드와 실험 기록

박사학위논문 「소규모 개발 조직을 위한 오픈소스 LLM 기반 의사결정 통제형 소프트웨어 품질 보증 체계: 스마트팜 IoT 서비스를 중심으로」(김용규, 한성대학교 대학원 스마트융합컨설팅학과, 지도교수 노광현, 2026)의 구현 코드, 시연 엔진, 실험 기록입니다.

Code, frozen experiment records, and the replay/demo engine for the doctoral dissertation on post-hoc quality-driven adaptive decision control (PQADC) of LLM-generated architecture decision records (Hansung University, 2026).

## 구성

| 폴더 | 내용 |
|---|---|
| `src/` | 실험에 쓴 코드 원본. `scripts/`가 생성, 계측, 재생, 분석 스크립트이고 나머지는 그 스크립트가 불러 쓰는 모듈 |
| `data/` | 논문 수치의 근거가 된 실험 기록. 연구 질문별 하위 폴더 |
| `demo/` | 시연 엔진(서버, 화면, 데이터 묶음, 논문 수치 대조 테스트). 실행 방법은 `demo/README.md` |

## 연구 질문별 대응

| 연구 질문 | 논문 | 스크립트 (`src/scripts/`) | 실험 기록 (`data/`) |
|---|---|---|---|
| RQ1 다중 레퍼런스 교차 평가 | 제3장 제2절 | `calculate_similarity.py` | `rq1/`, `demo/data/rq1/`. 평가 결과 전체는 [rgkim-hsu/SADRA](https://github.com/rgkim-hsu/SADRA) |
| RQ2 PQADC (H1~H3) | 제4장 제1~2절 | `build_rq2_manifest.py` → `generate_rq2_pool.py` → `prepare_rq2_scoring.py` → `measure_signals.py` → `replay_rq2.py` | `rq2/` (생성 풀 975건은 `rq2/pool/`) |
| q(D) 전문가 준거 타당도 | 제4장 제3절 | `build_expert_packets.py` → `collect_ratings.py` | `expert/` |
| 의미 검증 (H4~H6) | 제3장 제5절, 제4장 제4절 | `rule_validator.py`, `run_sec84_analysis.py`, `build_h6_recoding_sheet.py`, `analyze_h6_recoding.py` | `semantic/` (규칙 세트 `rules_draft.yaml`, 판정 자료 `h6_results/`) |
| RQ3, RQ4 정렬 분석 | 제5장 제4~8절 | `generate_rq3_adrs.py`, `sonar_export.py`, `sonar_measures.py`, `RQ3a_mapping_validated.py`, `run_rq3_coding_panel.py` | `rq3/` (`rq3_adrs/`, `sonar_snapshot/`) |
| RQ5 폐쇄 루프 (H7, H8) | 제5장 제9절 | `generate_rq5_b1_pool.py` → `select_rq5_b1.py` → `build_rq5_arms.py` → `run_rq5_panel.py` → `analyze_rq5_judgments.py` | `rq5/` (`rq5_snap/`, `rq5_patches/`, `rq5_개입_diff/`) |
| 사후 보완 검증 | 제6장 제5절, 부록 7 | 각 폴더 안의 스크립트 | `posthoc/` |

사후 보완 검증은 사전 등록 가설의 판정에 쓰지 않았습니다. 범위와 한계는 각 폴더의 결과 보고에 적었습니다.

일부 파일 이름의 장 번호(`fig7-5`, `table8-7`, `sec84` 등)는 초고의 장 구성을 따른 것입니다. 현행 논문에서는 `fig7-5`가 그림 5-12, `fig8-5`가 그림 5-6, `sec84`가 제4장 제4절에 해당합니다.

## 실행

```bash
conda env create -f environment.yml      # 또는 pip install -r requirements.txt
cp .env.example .env                     # API 키와 경로를 채운다
cd demo && python -m pytest tests        # 논문 수치 대조 테스트
```

- 생성 모델은 Ollama로 로컬 구동했습니다(Qwen 3.5 9B, Gemma 4 12B, Ministral 3 14B, RTX 2080 Ti 11GB 단일 워크스테이션).
- 정적 분석은 SonarCloud 무료 플랜과 GitHub Actions를 썼습니다.
- `src/`의 스크립트는 실험 당시의 경로 설정을 그대로 담고 있습니다. 다시 실행하려면 스크립트 머리의 경로를 환경에 맞게 고쳐야 합니다. 수치 확인만 하려면 `demo/`의 테스트로 충분합니다.

## 포함하지 않은 자료

- 입력 원문(특허 공보, 과제 보고서, 표준 문서)과 분석 대상 프로젝트의 소스는 제3자 저작물이어서 넣지 않았습니다. 분석 대상 저장소와 커밋은 논문 부록에 있습니다.
- 전문가 평정지와 판정 워크시트는 양식과 익명 집계만 넣었습니다. 원본은 요청하시면 제공합니다.
- 채점 입력, LLM 패널 원출력, 학습 모델, 벡터 DB는 용량 때문에 넣지 않았습니다. 요청하시면 제공합니다.

## 라이선스

코드는 MIT License(`LICENSE`), 실험 기록과 결과 데이터는 CC BY 4.0을 따릅니다.

## 인용

김용규 (2026). 소규모 개발 조직을 위한 오픈소스 LLM 기반 의사결정 통제형 소프트웨어 품질 보증 체계: 스마트팜 IoT 서비스를 중심으로. 박사학위논문, 한성대학교 대학원.
