# 부록 B. 의미 검증 규칙 세트 v1.0 (13개 규칙)

규칙 세트는 §6.3 절차에 따라 존재(Existence)·관계(Relation)·제약(Constraint) 유형으로 구성되며, 
심각도는 hard(파국 게이트)·soft(품질 신호)로 구분한다. 출처(source)는 thesis(초기 seed 규칙)와 
draft(LLM 보조 확장 규칙, §6.4 인간 검수 반영)로 표기한다. V1 구성은 seed 규칙(source=thesis)만, 
V2 구성은 전체 13개(seed + draft)를 적용한다.

| ID | 유형 | 심각도 | 출처 | 설명 |
|----|------|--------|------|------|
| E01 | existence | soft | thesis | 센서 데이터 수집 결정에는 데이터 전송 프로토콜 명시가 존재해야 한다 |
| E02 | existence | soft | thesis | 보안 관련 결정에는 인증 방식 언급이 존재해야 한다 |
| E03 | existence | soft | draft | 실시간 제어 결정에는 지연(latency) 요건 또는 응답 시간 언급이 존재해야 한다 |
| E04 | existence | soft | draft | 데이터 저장 결정에는 저장소 유형 명시가 존재해야 한다 |
| E05 | existence | soft | draft | 무선 통신 채택 결정에는 전력 또는 통신 거리 고려가 존재해야 한다 |
| E06 | existence | soft | draft | 장애/가용성 관련 결정에는 복구 또는 이중화 방안 언급이 존재해야 한다 |
| R01 | relation | soft | draft | 센서-측정속성 관계는 측정 어휘(measuresProperty 계열)로 표현되어야 한다 |
| R02 | relation | soft | draft | 액추에이터-제어속성 관계는 제어 어휘(controlsProperty 계열)로 표현되어야 한다 |
| R03 | relation | soft | draft | 장치-구성요소 관계는 구성 어휘(consistsOf 계열)로 표현되어야 한다 |
| C01 | constraint | hard | thesis | 엣지 디바이스 단독 결정에 클라우드 전용 서비스 의존을 결합 금지 |
| C02 | constraint | hard | thesis | 실시간 제어 루프에 배치 처리 전제 금지 |
| C03 | constraint | soft | draft | 저전력 무선 노드에 고빈도 대용량 영상 전송 전제 금지 |
| C04 | constraint | soft | draft | 폐쇄망/온프레미스 전제 결정에 외부 SaaS 필수 의존 금지 |

**구성별 규칙 배정:**

- V1 (seed): E01, E02, C01, C02 (4개)
- V2 추가 (draft): E03, E04, E05, E06, R01, R02, R03, C03, C04 (9개)
- hard 규칙 (파국 게이트): C01, C02

**v1.0 동결 이력:** v0.1(초기) → v0.2(E01 프로토콜 어휘 확장, §6.4 1회전 검수) → 
v1.0(R02 관계 규칙·E03 존재 규칙 잔여 검수 반영 후 동결). C = N_valid / N_applicable.