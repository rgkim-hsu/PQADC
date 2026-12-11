# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: [중앙집중식 데이터 관리 및 분석 로직 통합]

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 이미지와 문서 정보를 보면, 시스템은 `Service provider` 내부에 집중된 아키텍처를 가지고 있습니다. 모든 고수준의 비즈니스 로직 (`Data Analysis Function`, `Plan Consulting Function`) 이 중앙 서버 (Provider) 에 존재하며, 하위 데이터 수집 기능들은 네트워크를 통해 데이터를 저장소로 전송합니다. 이는 스마트팜 환경에서 방대한 센서 데이터를 처리하고 복잡한 예측 모델을 실행하기 위한 것이지만, 동시에 모든 지능형 기능이 단일 클러스터에 모이는 구조임을 시사합니다.<br><br>**문서의 컨텍스트 (ISO/IEC 30141:2024 등):** 이러한 표준들은 재사용 가능한 디자인과 상호 운용성을 강조하므로, 센서 레벨에서는 단순 수집만 하고 핵심 로직은 중앙에서 처리하는 것이 옳은 설계입니다. |
| **결정(Decision)** | 시스템의 복잡한 알고리즘 (`Prediction`, `Calculation`) 과 데이터 레포지토리를 모두 단일 서비스 제공자 (Provider) 도메인 내에 유지하고, 지능형 분석과 예측 기능을 서버 단위로 집중 구현하기로 결정합니다.<br><br>사용자가 요청하는 것은 단순한 정보보다는 "농업 기술에 대한 자문" 이므로, 복잡한 계산 (`Calculation`) 과 미래 시나리오 생성 (`Prediction`) 을 중앙에서 수행하여 신뢰도를 높입니다. |
| **근거(Rationale)** <ul><li>**데이터 일관성:** `Agricultural Information Repository` 를 중심으로 데이터를 관리해야 하므로, 센서 노드 분산 처리보다는 저장소 기반 접근이 데이터 무결성에 유리합니다.</li><li>**분석의 깊이:** 예측 기능과 계산 기능이 상호작용 (`Double-headed arrow`) 하는 복잡한 피드백 루프가 필요하며, 이를 위한 컴퓨팅 파워는 중앙집중형 서버에서만 확보할 수 있습니다.</li></ul> |
| **결과(Consequences)** <br>+<b><i>(긍정적)</i>** 분석 모델의 일관성 유지 및 업데이트 관리 용이.<br>- 예측 정확도가 높음. (전체 데이터 기반)<br>- 시스템 통합 테스트를 통한 안정성 확보 가능.<br>- 센서 호환성 표준화 노력 (`ISO/IEC 30141`) 에 따라 상시 모니터링 기능 구현 가능.</b><hr>+<u>(부정적)</u> 중앙 서버 장애 시 전체 서비스 중단 (Single Point of Failure). |
| **트레이드오프(Trade-offs)** | <br>**장점:** 복잡한 예측 모델 관리가 수월함. 데이터 레포지토리 구조화 용이.<br><br>**단점/비용:** 네트워크 대역폭 부담 증가 (`Measured Data` 등 모든 원본 데이터 전송). 서버 구축 및 유지비 증가 (고성능 컴퓨팅 요구됨). |

---

### ADR-002: [예측과 계산을 위한 피드백 루프 구조화]

| 항목 | 내용 |
|------|------|
| **상황(Context)** <br>이미지의 `Data Analysis Function` 내부에는 `Prediction Functional Entity` 와 `Calculation Functional Entity` 가 존재하며, 이 둘 사이는 이중 화살표로 연결된 피드백 루프가 있습니다. 또한 데이터 저장소 (`Agricultural Information Repository`) 는 분석 기능과 밀접하게 연결되어 데이터를 공급받습니다.<br><br>**문서의 컨텍스트:** IoT 및 M2M 표준화 (`oneM2M`, `ETSI`) 에서 강조하듯이 상호 운용성을 위해 명확한 인터페이스와 API 구조가 필요합니다. |
| **결정(Decision)** <ul><li>시스템은 정적 계산 (Calculation) 과 동적 예측 (Prediction) 을 분리하여 운영하지만, 그 사이에는 지속적인 데이터 교환이 허용되도록 설계합니다.</li></ul><br>**기술적 구현:** `Plan Consulting Function` 은 최종 결과를 생성하기 위해 분석 기능에서 처리된 데이터를 가져와야 하므로, 요청-응답 흐름을 따릅니다. |
| **근거(Rationale)** <br>1. 계산과 예측은 상호 의존적입니다 (예: 계산을 통해 얻어진 실시간 데이터가 다음 시간대의 예측에 쓰임).<br>2. 저장소에서 `Expertise Data` 와 같은 도메인 지식 (`KnowHow`) 이 모델링 과정(`Calculation Functional Entity`, `Data Accumulation Function`) 에 반영되어 시스템이 진화하도록 합니다.<br><br>**관련 문서 참조:** `TTA K.O-10.1170`(스마트 온실 서비스 데이터 관리 요구사항) 등에서의 기능 구조를 고려하면 분석 엔진의 독립성이 확보되어야 함. |
| **결과(Consequences)** <br>+<b><i>(긍정적)</i>** 시스템이 외부 환경 변화나 새로운 지식(`Expertise Data`) 에 따라 학습하고 적응할 수 있음.<br>- 데이터 분석과 계획 수립 사이의 지연 최소화.</b><hr>+<u>(부정적)</u> 복잡한 내부 로직 (`Prediction` vs `Calculation`) 으로 인해 디버깅 및 버전 관리가 어려울 수 있음. |
| **트레이드오프(Trade-offs)** <br>**장점:** 분석 기능의 유연성과 확장성 확보.<br><br>**단점:** 두 엔티티 간의 데이터 동기화 오작동으로 인한 일관성 문제 발생 가능 (예: 계산 결과 갱신이 예측 지연 반영 시). |

---
## ⚠️ 잠재적 위험 분석

### 1. 중앙 저장소의 단일 실패 지점 (Single Point of Failure)
- **설명:** `Agricultural Information Repository` 와 `Data Collection Function` 은 시스템의 데이터 흐름과 모든 로직 (`Plan Consulting`, `Prediction`) 의 핵심입니다. 이 레포지토리에 장애가 발생하면, 사용자가 받는 "농업 정보"나 "자문 계획"(Cultivation Plan Consultation) 모두 중단됩니다.<br>특히 이미지 상에서 해당 저장소는 가장 중심에 있는 구조이기 때문에 네트워크 패킷 손실이나 디스크 공간 부족 시 시스템 전체 마비로 이어질 수 있습니다.
-