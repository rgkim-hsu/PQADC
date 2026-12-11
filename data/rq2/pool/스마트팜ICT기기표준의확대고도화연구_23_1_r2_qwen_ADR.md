# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: [중앙 집중식 데이터 레포지토리를 통한 다원화 농업 정보 통합 처리]

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 시스템은 네트워크를 통해 다양한 환경 모니터링 장치 및 수확/관제 기기에서 생성되는 'Measured Data', 로그, 전문 지식 데이터를 수집해야 합니다. 이 데이터는 서로 다른 형식과 출처 (IoT 센서, 관행 지시 등) 를 가지고 있어 표준화되지 않은 상태에서 처리되어야 합니다.<br>또한, 최종 사용자가 'Decisions'를 내리기 위해 통합된 분석 결과와 컨설팅 정보가 필요하며, 이는 고도의 정밀 예측 및 계산 기능을 요구합니다. |
| **결정(Decision)** | 시스템은 모든 수집된 데이터 (환경 모니터링, 축적 데이터, 노하우) 를 중앙에 위치한 **'Agricultural Information Repository'**로 먼저 집합시킨 후 처리하는 구조를 채택했습니다.<br>데이터는 'Data Collection Function'을 통해 레포지토리로 유입되며, 이후 'Plan Consulting Function', 'Prediction Functional Entity', 'Calculation Functional Entity' 순으로 파이프라인화되어 전달되도록 설계되었습니다. |
| **근거(Rationale)** | 이미지와 관련 표준 문서 (ISO/IEC 30141 등) 에 따르면 IoT 시스템의 상호운용성 확보를 위해서는 중앙 데이터 관리가 필수적입니다.<br>1 단계에서 수집된 원시 데이터를 레포지토리에 보관하고, 분석 및 예측 기능을 통해 가공한 후 컨설팅 결과물을 제공하는 흐름은 복잡한 비즈니스 로직 (예: 작물 재배 계획 수립) 을 구현하기 위한 가장 표준적인 ETL(Extract-Transform-Load) 패턴과 일치합니다. 이를 통해 모듈성 (Modularity) 을 확보할 수 있습니다. |
| **결과(Consequences)** | **(+) 장점:** 다양한 소스의 데이터를 일관된 형식으로 통합하여 예측 및 분석의 정확도를 높일 수 있으며, 시스템 각 기능 블록 (수집/분석/제시) 간의 결합을 약화시켜 유지보수가 용이합니다.<br>**(--) 단점:** 'Agricultural Information Repository'가 전체 아키텍처의 단일 고장 지점(Single Point of Failure - SPOF) 역할을 할 가능성이 높으므로, 장애 발생 시 시스템 전체의 가용성이 떨어질 위험이 있습니다. |
| **트레이드오프(Trade-offs)** | 데이터 처리 속도 향상과 기능 유지보수의 용이성을 얻었지만, 이를 위해 중앙 레포지토리에 대한 강력한 백업 및 복구 전략 (High Availability), 그리고 트래픽 분산 로드밸런싱 도입 등 추가적인 인프라 투자가 필요하게 되었습니다. |

---

## ⚠️ 잠재적 위험 분석

### 1. [데이터 유출 및 불법 접근]
- **설명:** 'Service Users'와 외부 네트워크 사이에 노출되어 있는 데이터 전송 경로 (Network) 를 통한 중간자 공격이나, 중앙 서버인 Service Provider 내부의 보안 약점을 통해 농업 정보 저장소 ('Agricultural Information Repository') 에 포함된 개인 농가 정보나 노하우에 대한 유출이 발생할 수 있습니다.
- **심각도:** 🔴 High / 🟡 Medium
- **발생 가능성:** 🔴 High (IoT 기기 및 네트워크 취약점 증가) / 🟢 Low
- **대응 방안:** ETSI EN 303 645(시큐리티), ITU-T X.1352(보안 표준) 등 관련 규정에 맞춰 엔드투엔드 암호화를 적용하고, 'Network' 구간은 방화벽과 침입 탐지 시스템(IDS/IPS) 을 배치하여 접근 통제를 강화해야 합니다.

### 2. [중앙 집중식 레포지토리의 과부하 및 장애]
- **설명:** 모든 데이터가 하나의 중앙 저장소 ('Agricultural Information Repository') 로 유입되므로, 대용량의 실시간 센서 데이터를 처리할 경우 I/O 병목 현상이 발생할 수 있습니다. 또한 해당 레포지토리에 고장이 발생하면 'Plan Consulting Function'과 'Data Analysis Function' 모두 멈추게 됩니다.
- **심각도:** 🔴 High / 🟡 Medium
- **발생 가능성:** 🔴 High (IoT 기기 급증 및 트래픽 증가) / 🟢 Low
- **대응 방안:** 데이터 레포지토리를 샤딩하거나, 'Measured Data'와 같은 읽기 전용 데이터를 캐싱 처리하도록 분산 스토리지 기술 도입. 장애 발생 시 다른 노드로 자동 전환되는 FaaS(Functions as a Service) 기반의 탄력적 확장 아키텍처를 적용해야 합니다.

### 3. [데이터 일관성 및 무결성 유지 어려움]
- **설명:** 'Environment Monitoring Functional Entity'에서 들어오는 측정 데이터와 'KnowHow Base Mgmt.' 에서 들어가는 전문 지식 정보가 서로 충돌하거나 업데이트 주기가 다르면, 'Prediction Function'이 잘못된 예측을 할 수 있습니다 (예: 환경 데이터가 지연되면 재배 계획 오류 발생).
- **심각도:** 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High | 시스템 가동률 유지 시 필수적) / 🟢 Low
- **대응 방안:** 모든 기능 엔티티 ('Functional Entity') 사이에 이벤트 소싱(Event Sourcing) 패턴이나, 트랜잭션을 통한 일관성 보장을 위한 ACID 규격 준수 및 데이터 동기화 프로토콜 (예: MQTT QoS 2 level 이상 사용) 을 적용하여 일관성을 확보합니다.

### 4. [실시간 반응 속도 저하]
- **설명:** 복잡한 'Prediction Function'과 'Calculation Function'이 중앙 레포지토리를 경유하면서 처리가 길어질 수 있습니다. 스마트팜은 환경 변화에 즉각적으로 대응해야 하므로 이러한 지연 시간이 허용 한계를 초과하면 실시간 제어가 불가능해집니다.
- **심직도:** 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High (데이터 양 증가 시) / 🟡 Medium
- **대응 방안:** 'Calculation Function'과 같은 무거운 컴퓨팅 작업을 엣지 서버(Edge Server)로 이전하여 Edge Computing 아키텍처를 적용하고, 지연이 허용 가능한 부분만 클라우드로 전송하는 에이지 기반 최적화를 수행합니다.

### 5. [스태크홀더 및 이해관계자 요구사항 변화에 대한 유연성 부족]
- **설명:** 'Service Users' (농민 등) 의 요청이나 새로운 농작물 재배 데이터가 발생할 경우, 기존의 기능 블록 구조 ('Plan Consulting Function', etc.) 를 변경해야 할 수도 있습니다. 고정된 아키텍처는 비즈니스 요구사항 변화에 둔감해질 수 있으며 확장성이 떨어집니다.
- **심직도:** 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High (시장 경쟁 심화) | Business Needs Change 시 발생 가능)/🟡 Medium
- **대응 방안:** 마이크로서비스 아키텍처(MSA) 를 기반으로 각 기능 블록을 독립적으로 분리하여 개발하고 배포하는 방식으로 변경하며, 개방형 API(oneM2M 등 참조)를 표준 인터페이스로 사용하여 이해관계자 간의 연동 유연성을 확보합니다.