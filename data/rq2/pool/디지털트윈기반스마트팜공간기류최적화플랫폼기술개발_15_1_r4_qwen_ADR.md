# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: Digital Twin의 하이브리드 모델링 및 혼합 데이터 검증 전략 도입 (Hybrid Modeling and Mixed Data Validation Strategy Adoption for DT)

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 시스템은 물리적 공장(Physical System)에서 공간적 복사물(Spatial copy), 행동 복사물(Behavioral copy - Simulation Model), 데이터 복사물(Data copy - Operation Data)을 통합하여 디지털 트윈(DT) 을 형성하고 있습니다. 특히 복잡한 유체 역학 현상을 다루는 '에어플로우 모델(Air Flow Model)'의 개발과 시뮬레이션을 수행하기 위해, 제한된 실제 운영 데이터를 기반으로만 모델을 검증하는 것은 비용이 많이 들고 시간이 오래 걸립니다. 따라서 고도화된 시뮬레이션 데이터를 활용하여 머신러닝 기반 DT 검증(Machine Learning based DT Validation) 을 효율화해야 합니다. |
| **결정(Decision)** | **1 단계:** `DT Formalism for Air Flow Model` 은 실제 물리적 시스템의 동작 법칙 (Behavior copy) 과 공간 구조(Spatial copy, GIS/BIM/3D-CAD) 를 모두 반영하는 하이브리드 모델을 사용하여 설계될 것입니다.<br>**2 단계:** 검증 과정에서는 단순한 시뮬레이션 데이터만 사용하는 대신, **실제 'Operation Data' 와 생성된 'Simulation Data'를 동시에 입력**하여 머신러닝 기반의 모델 정확도를 높이는 전략을 채택합니다. 즉, 실제 측정값과 시뮬레이션 값이 일치하는지(Matching) 비교하며 DT 를 정합화(Validation) 합니다.<br>**3 단계:** `DT Development` 및 `Simulation Data 생성 과정` 에서 발생할 수 있는 오차율을 최소화하기 위해 물리 기반 모델(PBD - Physics Based Modeling) 과 데이터 기반 모델(Data-Driven/ML Model) 을 융합 (Physics-Informed Machine Learning) 하여 사용합니다. |
| **근거(Rationale)** | 단순 시뮬레이션만 사용하면 실제 공장의 비선형적 현상이나 예기치 않은 변수를 반영하지 못해 검증이 빗나갈 수 있습니다. 반면, 100% 실데이터 수집은 센서 고장 등으로 인한 가용성 문제를 겪습니다.<br>**ISO/IEC 30141:2024**의 참조 아키텍처 원칙에 따라 재사용 가능한 설계와 공통 용어를 적용하여 시뮬레이션과 실제 데이터 간 장벽을 낮추고, **ITU-T X.1352**(IoT 보안) 등도 고려하되, ML 기반 검증은 모델 훈련 비용 절감과 고처리량 테스트 (High-Throughput Testing) 를 가능하게 합니다.<br>**ETSI EN 303 645**와 같은 IoT 보안 가이드라인을 준수하면서 디지털 트윈 데이터의 무결성을 보호합니다. |
| **결과(Consequences)**<br>(긍정적) | - DT 개발 기간 단축: 시뮬레이션으로 다양한 조건 테스트 가능.<br>- 검증 신뢰도 증가: 실제 데이터로 정합성(Calibration) 확보하여 ML 모델 오차율 감소.<br>- 비용 절감: 유해 환경 (유독가스, 고온 등) 에서 센서 설치 없이도 가상의 시나리오를 통해 DT 동작 확인. |
| **결과(Consequences)**<br>(부정적/단점 및 트레이드오프) | - 초기 구현 복잡성 증가: 물리 모델과 ML 모델을 동시에 다루려면 추가 개발 역량 필요.<br>- 데이터 불일치 가능성 (Data Mismatch): 시뮬레이션 환경이 실제와 다르면 머신러닝 훈련 과정에서 노이즈가 발생할 수 있음. 이를 위해 지속적인 재학습(Continuous Learning) 및 피드백 루프 구조화 필수. |

---

## ⚠️ 잠재적 위험 분석

### 1. 디지털 트윈 모델의 발산 (Digital Twin Model Drift / Divergence Risk)
- **설명:** 시간이 지남에 따라 실제 공장 설비의 노후화, 부품 교체, 환경 변화가 발생하면 정교한 물리 기반 시뮬레이션 (`Simulation Model`) 이 현재와 다른 공장을 정확히 표현하지 못할 수 있습니다. 이를 'Model Drift'라고 하며, 머신러닝 모델이 오래된 데이터로 학습되어 실제 상황 대응에 실패할 위험을 내포합니다.
- **심각도:** 🔴 High (모델 정합성 붕괴 시 시스템 신뢰도 전체 하락)
- **발생 가능성:** 🟡 Medium (설비 수명 주기 상 필연적인 현상)
- **대응 방안:** `Machine Learning based DT Validation` 과정에 실시간으로 수집된 `Operation Data` 를 지속적으로 피드백하여 시뮬레이션 파라미터를 자동 보정하고 모델을 재학습시키는 'Continuous Alignment' 프로세스 도입.

### 2. 데이터 포화 및 일관성 문제 (Data Saturation & Consistency Risk)
- **설명:** 시스템은 공간적 복사 (`GIS/BIM/3D-CAD`), 행동 복사, 데이터를 모두 통합해야 합니다. 각 단계에서 사용하는 형식이 상이할 경우(`DT Formalism`) 표준화된 인터페이스가 부재하면 데이터 손실이나 일관성 문제 (Data Silo) 가 발생할 수 있습니다. 특히 BIM 과 시뮬레이션 소프트웨어 간 상호 운용성이 낮으면 연계가 어렵습니다.
- **심각도:** 🟡 Medium (프로젝트 지연 및 유지보수 비용 증가 가능성 높음)
- **발생 가능성:** 🔴 High (다양한 도구와 데이터 소스 사용은 충돌 확률을 높임)
- **대응 방안:** **ISO/IEC 30141:2024** 참조 아키텍처 및 일반적인 CIM(Conceptual Interoperability Model) 기반의 공통 인터페이스 표준 준수. `oneM2M`과 같은 M2M 프로토콜이나 TTA 표준을 활용하여 데이터 교환 형식을 통일합니다.

### 3. 사이버 보안 위협 노출 (Security Exposure in Data Pipeline Risk)
- **설명:** 이미지에서 `Physical System` 에서 직접 `Operation Data` 가 하단 단계로 흐르는 과정이 있습니다. 이 파이프라인(`DT Formalism`, `Simulation`) 에 악성 코드가 개입하거나, 제 3 자에게 데이터 유출이 발생하면 물리적 공장을 공격하는 'Cyber-physical Attack'으로 이어질 수 있습니다. 또한 머신러닝 모델 자체를 입력 데이터 (Input Data) 를 통해 조작할 위험도 존재합니다.
- **심각도:** 🔴 High (공격 시 공장 제어권 상실, 안전 사고 유발 가능)
- **발생 가능성:** 🟡 Medium (IoT 환경 특성상 공격 표면이 넓음)
- **대응 방안:** 관련 문서 언급된 **ITU-T X.1352 **(보안 요구사항) 및 **ETSI EN 303 645**에 따라 네트워크 계층, 데이터 암호화 (TLS/SSL), 그리고 인증 시스템 구현. 특히 `Machine Learning based DT Validation` 서버와 운영 공장 간 통신 시 Zero Trust 보안 아키텍처 적용.

### 4. 지연 시간 및 실시간성 부족 (Latency Risk in Simulation Loop)
- **설명:** 이미지 하단의 플로우 (`DT Formalism` -> `Development` -> `Simulation`) 는 상대적으로 복잡한 프로세스를 거쳐 `Simulation Data` 를 생성합니다. 만약 이 과정이 실제 공장 변화 속도보다 느려질 경우, 검증되는 시나리오가 현재와 동떨어진 ('Stale'한) 상태를 반영할 수 있습니다. 특히 유체 역학 (에어플로우) 은 실시간으로 변하는 환경의 영향을 받으므로 지연은 치명적일 수 있음.
- **심각도:** 🟡 Medium (빠른 대응 시스템에서는 위험, 장기 계획용 DT에는 영향 낮음)
- **발생 가능성:** 🔴 High (복잡한 시뮬레이션 계산 시간 대비 데이터 수집 속도가 빠름)
- **대응 방안:** 필수적인 '검증' 용도로는 단순화된 근사 모델(Approximate Model/ML Surrogate) 을 사용하여 `DT Simulation` 시간을 단축. 또는 Edge Computing 방식을 도입하여 실시간성을 확보하고, 클라우드 환경은 비실시간 시뮬레이션 (`Simulation Data` 생성용) 에만 사용하도록 계층화 (Multi-tier Architecture).

### 5. 편향된 훈련 데이터 및 가짜 긍정/부정 문제 (Biased Training & Overfitting Risk in ML Validation)
- **설명:** `Machine Learning based DT Validation` 은 주로 `Operation Data`(실제