# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: 서비스 계층 간 명확한 경계 설정 및 인터페이스 표준화 적용

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 제공된 시스템 개념도는 Pre-production(기초 생산 계획), Production(생산 단계), Post-production(유통 및 소비)의 3 단계를 구분하고 있으며, 이를 지원하는 Agricultural producer(농업 생산자), Service provider(서비스 제공자/컨설팅), Network provider 등 다양한 이해관계자가 존재합니다. 특히 Service provider 영역에서 'Plan/production consulting', 'Demand forecasting' 등의 기능이 각 단계와 연결되어 있습니다.<br><br>이러한 이원화된 구조는 기술적 효율성을 해칠 수 있으며, 표준화된 인터페이스가 부재할 경우 서비스 제공자 간의 상호운용성이 저하될 위험이 존재합니다. |
| **결정(Decision)** | 시스템은 기능적으로 독립적이지만 데이터 흐름을 공유하는 계층으로 설계해야 함.<br><br>1.  **[Functional Decoupling]** Planning, Seeding 등 개별 단계를 담당하는 서비스와 Demand forecasting, Market consulting 과 같은 전략적 분석 서비스를 논리적으로 분리하되, `API Gateway` 또는 표준화 된 프로토콜 (ISO/IEC 30141:2024 참조 아키텍처에 기반) 을 통해 통신.<br><br>2.  **[Standardization]** TTA(KO-10 시리즈 등) 및 국제표준 (oneM2M, MQTT/CoAP 등 경량 프로토콜) 이나 ISO 표준을 활용하여 농축산 데이터와 서비스 간의 상호운용성을 보장해야 함. |
| **근거(Rationale)** | - **[상호운용성]:** 제공된 문서는 "IoT 시스템 구축 관련 국내외 표준 현황"에서 강조하는 것처럼, TTA 및 국제표준 (ITU-T X.1352 등) 이 중요하다고 언급함.<br><br>- **[확장성]:** Network provider 가 농촌 지역이나 특정 환경에 분산되어 있는 경우를 고려하면, 각 서비스 모듈을 독립적으로 배포하고 연동하는 것이 유연성을 높임.<br><br>- **[데이터 정확도]:} "Agricultural information repository" 는 중추적 역할을 하므로, 이를 통해 데이터를 일관된 형식으로 관리해야 할 필요성이 있음. |
| **결과(Consequences)** | - **(+) 장점:** 시스템의 유지보수가 용이해지고 (Modularity), 특정 기능 확장 시 장애영역 최소화.<br>- **(-) 단점):** 초기 표준화 비용 증가 및 다양한 프로토콜 연동을 위한 추가 개발 노력 발생. |
| **트레이드오프(Trade-offs)** | 기술적 유연성 확보와 이를 위한 높은 초기 투자 사이에서 균형을 찾아야 함. 특히 ISO/IEC 30141:2024 에 따른 공통 언어 사용은 장기적으로는 비용 절감 효과를 가져오지만, 도입 단계에서는 학습 곡선이 필요함.

---

### ADR-002: 분산 데이터 소스 통합 및 중추 정보 리포지토리 관리 전략 수립

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 이미지에서 "Agricultural information repository" 가 Production stage 와 연결되어 있으며, Planning/Seeding/Breeding/Harvesting 등의 데이터를 저장하는 것으로 보입니다. 또한 Network provider 영역은 물리적 인프라를 연상시키며, Service provider 의 데이터 흐름을 지지합니다.<br><br>농업 생산의 특성상 현장 (현장 센서 등) 에서는 엣지 디바이스가 많고, 중앙 서버에는 포괄적인 정보가 존재하기 때문에 분산 데이터를 효과적으로 통합하는 전략이 필요합니다. |
| **결정(Decision)** | 중추 리포지토리는 `Data Lake` 또는 `Time-series DB` 기반으로 구축하되,<br><br>1.  **[Edge-to-Cloud]** Field 단에서 수집된 Raw Data 는 Edge 에서 전처리 (필터링) 후 중앙의 Agricultural information repository 로 전송.<br><br>2.  **Event-driven Architecture:** Production 단계에서의突发事件(재해 등) 이 발생했을 때, Network provider 와 Service Provider 가 실시간으로 대응할 수 있도록 `Pub/Sub` 기반 이벤트 드리븐 아키텍처 도입.<br><br>3.  **[Traceability Support]** "Food traceability" 요구사항을 충족하기 위해 블록체인이나 Immutable Log 기능을 포함한 데이터 관리 전략 수립 (ISO/IEC 표준의 Data Management 원칙 준수). |
| **근거(Rationale)** | - **[Data Integrity):** 농산물 특성상 환경, 생육 주기 등 복잡한 변수를 고려해야 하므로 일관된 형식의 리포지토리가 필수.<br><br>- **[Real-time Processing):** "Demand forecasting" 와 "Market consulting" 이 실시간 데이터를 기반으로 결정하므로 지연 없는 데이터 처리가 필요. |
| **결과(Consequences)** | - **(+) 장점:** 식자재 유통 및 관리의 투명성 증가 (Food traceability), 생산 계획 변경 시 신속한 대응 가능.<br>- **(-) 단점):** 대규모 데이터 저장 및 실시간 처리에 대한 인프라 용량 요구 사항 증가. |

---

## ⚠️ 잠재적 위험 분석

### 1. IoT 기기의 취약성과 보안 사고
- **설명:** Smart Farm 환경에서 네트워크 내 센서나 제어기 등 수많은 IoT 기기들이 존재하며, 제공된 문서 (ITU-T X.1352) 에서 언급되는 대로 이 기기들의 보안을 확보해야 합니다. 약간의 설정 오류로 전체 시스템의 데이터 유출이나 무단 제어가 가능할 수 있습니다.<br><br>**심각도:** 🔴 High
- **발생 가능성:** 🟡 Medium (설정 부주의 시 발생 가능, 최근 IoT 취약점 증가)
- **대응 방안:** ITU-T X.1352 기준에 따라 기기별 인증 강화 및 네트워크 구간 분리. 정기적인 취약성 테스트 수행.

### 2. 농축산 데이터 유출로 인한 경제적/사회적 피해
- **설명:** 이미지 중 Agricultural producer(농업 생산자) 가 사용하는 Planning, Seeding 등 민감한 생육 데이터를 외부가 접근하면 경쟁사 분석이나 가격 조정에 악영향을 미칠 수 있습니다.<br><br>**심각도:** 🔴 High
- **발생 가능성:** 🟢 Low (대부분의 기업은 보안 의식이 높으나, 내부 위협 고려 필요)
- **대응 방안:** ISO/IEC 27030 이나 관련 국내 표준을 준수한 암호화 통신 및 접근 제어 정책 수립.

### 3. 네트워크 불안정으로 인한 시스템 장애
- **설명:** Image 에서 Network provider 영역은 분산되어 있으며, 농촌 지역 등 지리적 제한으로 인해 인터넷 연결이 끊길 수 있습니다.<br><br>**심각도:** 🟡 Medium (운영 중단 위험)
- **발생 가능성:** 🔴 High (기상 변화, 통신 장애 시 빈번함)
- **대응 방안:** 엣지 컴퓨팅 활용. 네트워크 연동 부재 시에도 최소한의 로컬 데이터 처리 및 백업 모드로 전환 가능하도록 설계.

### 4. 표준화 미흡으로 인한 상호운용성 붕괴
- **설명:** 제공된 문서에 따르면 TTA 등 국내 기준과 ISO/IEC 등 국제기구의 규격이 혼재할 수 있습니다.<br><br>**심각도:** 🟡 Medium (확장 및 통합 비용)
- **발생 가능성:** 🟢 Low (시스템 개발 초기 단계에서 고려해야 할 사항)
- **대응 방안:** oneM2M, ISO/IEC 30141:2024 등 최신 표준을 참고하여 설계부터 표준 프로토콜 사용.

### 5. 데이터 형식 불일치로 인한 분석 오류 및 시스템 비효율
- **설명:** "Agricultural information repository" 가 각 단계를 거쳐 데이터를 받아들이지만, 서로 다른 장비나 업체마다 사용하는 데이터 포맷 (JSON vs XML 등) 이 다르면 통합이 어렵습니다.<br><br>**심각도:** 🟡 Medium (분석 결과 신뢰성 저하)
- **발생 가능성:** 🔴 High (서로 다른 벤더 제품 도입 시 빈번함)
- **대응 방안:** 중계 서버나 ETL 도구를 활용하여 포맷 변환을 표준화.