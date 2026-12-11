# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: 디지털 트윈 통합 모델링 및 검증 로직의 채택

| 항목 | 내용 |
|------|------|
| **상황(Context)**<br>(Situation)<br>시스템은 물리적 공장(Plant Factory)을 기반으로 GIS/BIM, 시뮬레이션 모델, 운영 데이터 등 3 가지 차원('Spatial copy', 'Behavior copy', 'Data copy')의 데이터를 디지털 트윈(DT) 으로 통합하고 있습니다. 특히 공기역학적 특성을 고려한 "DT Formalism for Air Flow Model" 이 필요하며, 최종 출력물의 정확도를 위해 ML 기반 검증이 요구됩니다.<br>또한 관련 문서 (TTA 표준 등) 에 따르면 사물인터넷 환경의 상호운용성과 데이터 관리가 중요하므로 단순 물리 모델링을 넘어 실시간 운영 데이터를 반영하는 아키텍처가 필요합니다. |
| **결정(Decision)**<br>**Hybrid Modeling & ML-Driven Validation Pipeline 을 채택합니다.** 디지털 트윈 핵심엔진(DT Core) 에서 GIS/시뮬레이션/운영데이터를 통합하고, 이를 'DT Formalism' 단계에서 물리 법칙 기반 공력 모델로 변환 후 개발 및 시뮬레이션을 거쳐 검증된 데이터는 ML 모델을 통해 다시 피드백받도록 구조화합니다. 즉, "Simulate & Validate" 를 순환적인 루프로 운영하며, 특히 Operation Data 와 Simulation Data 는 각각 독립적이면서도 서로 교차검증되는 채널로 연결됩니다.<br>또한 관련 문서에 언급된 TTA 표준 (No 1~5 등) 과 ISO/IEC 참조 아키텍처를 준수하여 시스템의 확장성을 확보합니다. |
| **근거(Rationale)**<br>**기술적 근거:**<br>- 물리적 공장 데이터만으로는 복잡한 공조나 유체 역학적 변화를 완벽하게 모델링하기 어렵습니다.<br>→ 이를 위해 "Air Flow Model" 과 같은 고도화된 Formalism 이 필요하며, 여기에 ML 이 결합되어 실제 노이즈 있는 운영데이터('Operation Data') 를 보정하면 정확도가 상승합니다.<br>- 시뮬레이션 데이터 (Simulation Data) 만으로는 부족하므로, 실시간 공장 로그 ('Machine Learning based DT Validation' 입력점) 가 필수적입니다. |
| **결과(Consequences)**<br>**긍정적 결과:** 물리 환경의 변화에 따라 디지털 트윈이 자가 수정(Auto-correction) 능력을 갖게 되어 정확도가 유지됩니다.<br>**부정적 결과 (Trade-off):** 개발 주기와 복잡도 증가 ('DT Formalism for Air Flow Model' 구축 비용). |
| **트레이드오프(Trade-offs)**<br>단순 물리 시뮬레이션 대신 ML 과 Formulation 을 결합하면 정확도는 오르는 반면, 아키텍처의 투명성과 해석 가능성은 떨어질 수 있습니다. 이를 위해 'DT Formalism' 단계에서 모델 가시성을 높여야 합니다. |

---

## ⚠️ 잠재적 위험 분석

### 1. [모델 드리프트 및 물리-디지털 괴리 (Model Drift)]
- **설명:** 공기 흐름 모델 ('Air Flow Model') 과 같은 복잡한 시뮬레이션에서 시간이 지남에 따라 실제 공장 환경의 변화(설비 노후화, 온도 습도 패턴 변경) 를 반영하지 못하면 디지털 트윈과 물리적 시스템 간의 괴리가 발생합니다. 특히 TTA 표준 (No 4~13 등) 에 요구되는 정밀한 데이터 모니터링이 불가능해지거나 오경보가 발생할 수 있습니다.<br>
- **심각도:** 🔴 High<br>
- **발생 가능성:** 🟡 Medium<br>
- **대응 방안:** 시뮬레이션 모델에 'DT Formalism' 을 적용할 때, 주기적인 재학습 (Retraining) 사이클을 설정하고 'Machine Learning based DT Validation' 단계를 통해 실시간 오차를 감지하여 물리 파라미터를 자동 보정하는 Self-Correcting Loop 를 구현합니다.

### 2. [실시간 데이터 전송 지연 및 동기화 손실]
- **설명:** 상단 다이어그램에서 Operation Data 가 Digital Twin 으로 'Data copy' 되지만, 공장 환경에서의 대용량 센서 데이터 흐름은 네트워크 병목이나 처리 지연을 겪을 수 있습니다.<br>특히 GIS/BIM 모델과 시뮬레이션 데이터를 실시간으로 연동해야 할 때 지연이 발생하면 디지털 트윈의 현재 상태가 실제 상황과 달라질 수 있어 (Drifting), 제어 명령의 오작동을 유발할 수 있음. 관련 문서에 언급된 '스마트팜 데이터 상호운용 프레임워크' 구현 실패 시 아키텍처 전체 파행.<br>
- **심각도:** 🔴 High<br>
- **발생 가능성:** 🟡 Medium (네트워크 환경 및 부하 여부에 따라)<br>
- **대응 방안:** 에지 컴퓨팅을 활용한 데이터 전처리와 표준 프로토콜(IETF CoAP, MQTT 등 - 참조문서) 을 사용하여 대역폭 최적화. 핵심 제어 명령에 대한 지연容忍성을 설계하며, 비실시간 분석용 데이터는 백그라운드 큐로 분리 처리합니다.

### 3. [ML 검증 모델의 편향성 및 공격 (Adversarial Attacks)]
- **설명:** 아키텍처 하단에 있는 'Machine Learning based DT Validation' 은 학습 데이터(Simulation Data, Operation Data) 의 품질에 매우 취약할 수 있습니다.<br>악의적인 사용자가 조작된 운영 데이터를 유입시켜 ML 모델을 훈련시킨다면(False Positive/Negative), 검증 단계에서 실제 위험을 감지하지 못하거나 오히려 허위 경보를 발생시킬 수 있습니다. 또한 학습 데이터가 특정 환경 (예: 정상 상태) 만으로는 현실 전체를 대표할 수 없음.<br>
- **심각도:** 🔴 High<br>
- **발생 가능성:** 🟢 Low (초기 단계는 위험하지만 장기적 관점에서)<br>
- **대응 방안:** 데이터 증강(Data Augmentation) 기법으로 다양성 확보. 그리고 관련 문서에 언급된 'ITU-T X.1352' 또는 'ETSI EN 303 645' 같은 IoT 보안 표준을 적용하여 ML 입력 단계를 암호화하고, 이상 탐지 알고리즘을 추가합니다.

### 4. [복잡한 Formalism 모델링의 구축 비용과 어려움]
- **설명:** 다이어그램 중 'DT Formalism for Air Flow Model' 단계는 매우 전문적인 지식이 필요합니다.<br>공기 역학 (CFD) 모델을 일반화하고 이를 소프트웨어 아키텍처에 통합하는 것은 고난도입니다. 만약 이 단계가 수동으로 이루어지면 개발 기간이 길어지고 유연성이 떨어집니다. 또한 TTA 표준 (No 5, No 7 등) 에 맞는 인터페이스 설계 시 기존 GIS 모델과 충돌할 가능성 있음.<br>
- **심각도:** 🟡 Medium<br>
- **발생 가능성:** 🔴 High<br>
- **대응 방안:** 오픈 소스 CFD 라이브러리 활용 및 모듈화된 Formalism 엔진 개발. 표준 API (oneM2M 등 참조문서 언급) 를 정의하여 타겟팅 시스템과 연동 가능하도록 설계하며, 자동 모델링 도구 도입을 검토합니다.

### 5. [시공간 데이터의 불일치 관리 실패]
- **설명:** 상단의 'Spatial copy' (GIS/BIM/3D-CAD) 와 하단 시뮬레이션 간의 좌표계 또는 단위 체계가 일치하지 않을 경우, 아키텍처 전체 연동이 무너집니다.<br>특히 GIS 기반 위치 데이터와 센서의 1:1 매핑 실패는 'Spatial copy' 단계부터 오류를 유발하며 이는 후속 시뮬레이션 (DT Simulation) 에 전염됩니다. 스마트팜 환경에서는 GPS 오차가 작지만 복잡한 내부 공간 구조의 BIM 모델링은 정밀도가 중요함.<br>
- **심각도:** 🟡 Medium<br>
- **발생 가능성:** 🔴 High<br>
- **대응 방안:** 공통 좌표계 시스템 (예: WGS84 or Projected Coordinate System) 을 아키텍처 수준에서 강제 적용. 데이터 파이프라인에 GeoSpatial Transforms 모듈을 포함하여 입력 전 단계에서의 단위/좌표 변환 오류를 자동 포착합니다.