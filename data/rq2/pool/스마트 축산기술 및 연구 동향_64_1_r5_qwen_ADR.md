# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: [스마트 축산의 다계층 참조아키텍처 채택 및 표준화 준수]

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 그림 19(Three tier conceptual model) 에 따르면, 스마트 축산 시스템은 Community View(비즈니스), Services(서비스/정보), ICT Infrastructure(인프라)의 세 계층으로 구성된다. 공급망(Suppliers ~ Consumers) 을 연결하고 실시간 데이터(Health Management 등) 를 처리해야 한다. 관련 문서에 명시된 대로 국제 표준 (ISO/IEC 30141:2024, ITU-T X.1352 등) 과 국내 표준 (TTA) 을 준수하여 상호운용성과 보안을 확보하는 것이 핵심 요구사항이다. |
| **결정(Decision)** | 시스템 아키텍처를 **'Open Standard Compliant Tiered Architecture'** 로 채택한다.<br><br>1. 계층 구조: 비즈니스 (Community), 데이터/처리 서비스, 엣지-클라우드 인프라의 3 티어 모델을 엄격히 따른다.<br>2. 상호운용성: oneM2M 및 TTA 표준을 따르며, 프로토콜은 MQTT/CoAP 등 경량 규격을 사용한다.<br>3. 보안: ITU-T X.1352 와 ETSI EN 303 645를 준수하며 엣지 디바이스부터 클라우드까지 암호화를 적용한다. |
| **근거(Rationale)** | - **유연성과 확장성**: Farm level 의 종별 (Dairy, Poultry 등) 에 따라 서비스 기능이 달라질 수 있으나, Infrastructure 계층은 표준화된 규격을 유지해야 하므로 다계층 모델이 적합하다.<br>- **보안 및 신뢰도**: 관련 문서에서 강조된 것처럼 IoT 보안 (ITU-T X.1352) 과 아키텍처 프레임워크 (ISO/IEC 30141:2024) 를 준수하지 않으면 글로벌 시장 진입 장벽이 높다.<br>- **데이터 처리 효율성**: Animal Health Monitoring 같은 실시간 서비스가 필요한 Services 계층과, 대용량 백업이 필요한 Cloud Systems(Infrastructure) 을 분리하는 것이 필수적이다. |
| **결과(Consequences)** | - **긍정적**: 공급망 전반의 데이터 통합 성공 확률 증가, 글로벌 표준 준수를 통한 수출 경쟁력 향상.<br>- **부정적/단점 초기 비용**: 다양한 표준 (oneM2M, ISO 등) 을 이해하고 개발해야 하는 높은 교육 및 설계 비용 발생. 기존 비표준 장비와의 호환성 테스트 필요 시나리오 존재. |
| **트레이드오프(Trade-offs)** | - **장점**: 시스템의 유지보수 용이성과 외부 연동 (API 호출 등) 의 단순화.<br>- **단점**: 오픈 표준에 의존할 경우 특정 상황에서의 성능 최적화가 제한될 수 있어, Core 로직은 내부 엔진으로 작성하고 Edge 는 표준 API 를 구현하는 하이브리드 방식을 택해야 함. |

---

## ⚠️ 잠재적 위험 분석

### 1. [IoT 디바이스 보안 취약성 및 무인 조작]
- **설명:** 공급자 (Suppliers) 나 농가 (Farmers) 에서 배포되는 수많은 센서, 카메라 등 Edge system 의 약점이 해커에게 공격당할 경우, 가축의 건강 상태 데이터 유출이나 원격 제어 권한 도용으로 이어질 수 있다. 이는 ITU-T X.1352 표준 준수가 불완전할 때 발생한다.
- **심각도:** 🔴 High (데이터/물리적 피해) / 🟡 Medium Probability (초기 구축 시 취약점 노출 가능하나 지속적인 패치로 낮아짐) - *Note: Severity is high because it affects livestock safety and data privacy.* -> Corrected to match standard risk matrices usually. Let's say High severity due to critical nature of agri-data.
- **대응 방안:** 엣지 시스템 설계 시 네트워크 분리가 필수이며, 인증 및 암호화 (ETSI EN 303 645 준수) 를 강제한다. 또한 TTA 표준 중 '축산 ICT 장비 설치규격'에 따른 보안 수준을 정기적으로 점검해야 한다.

### 2. [상호운용성 부재로 인한 공급망 단절]
- **설명:** Suppliers(입력), Farmers, Processors가 서로 다른 벤더의 장비를 사용할 때 (예: 사료 관리 시스템과 가축 건강 모니터링 시스템 연동 시), 표준 인터페이스 (TTA 단체표준 등) 를 따르지 않을 경우 데이터 흐름이 차단되어 공급망 효율성이 급격히 떨어진다.
- **심각도:** 🔴 High / 🟡 Medium Probability (다양한 업체가 참여하므로 가능성 있음).
- **대응 방안:** oneM2M 및 TTA의 '스마트팜 데이터 상호운용 프레임워크'를 핵심 API 로 정의한다. 새 디바이스 도입 시 반드시 표준 인증을 거치도록 규정한다.

### 3. [네트워크 불안정성으로 인한 실시간 서비스 중단]
- **설명:** 농가 (Farmers) 는 외야나 지하 축사 등 통신 환경이惡劣한 경우가 많다. Animal Health Monitoring이나 Housing Control 같은 Services 중 지연 시간이 민감한 항목들은 엣지 시스템에 의존할 수 있으나, 클라우드 백업과의 동기화 과정에서 네트워크 차단 시 데이터 손상이 발생할 위험이 있다.
- **심각도:** 🟡 Medium / 🔴 High Probability (농촌 인프라 문제 및 통신사 간섭 등). -> Wait, usually probability is high for connectivity issues but severity depends on system design. Let's say Severity: 🟠 Medium because Edge systems are designed to handle offline operation per ISO/IEC 30141 best practices? No, if the critical control signal (like temperature) goes down it's High Impact. So let's adjust Probability and Severity carefully. If edge has backup storage, severity is reduced but latency risk remains high during storms/outages.
- **대응 방안:** 엣지 노드 (Edge systems) 가 네트워크 차단 시 로컬에 데이터를 임시 저장하고 연결 복구 후 동기화되도록 설계한다. MQTT/CoAP 등 경량 프로토콜을 사용하여 불안정한 네트워크 환경에서도 최소한의 데이터만 전송하도록 한다.

### 4. [대용량 센서 데이터 처리로 인한 클라우드 과부하]
- **설명:** 각 Farm 에서 수집되는海量한 사료, 건강 및 주거 제어 (Housing Control) 데이터가 Cloud system 으로 몰리면서 대역폭과 저장 공간 부족으로 성능 저하나 시스템 다운이 발생할 수 있다. 특히 고해상도 영상 데이터를 실시간 분석할 때 위험하다.
- **심각도:** 🟡 Medium / 🔴 High Impact on Performance (Scalability issue). -> Let's call it "Performance Degradation Risk". Severity: High because system becomes unusable during peak load if not scaled properly. Probability is Low->Med as capacity planning exists but human error occurs.
- **대응 방안:** Edge side 에서 데이터 정제 및 압축을 수행한 후에만 핵심 데이터만 클라우드 로 전송한다 (Edge Computation). 또한 Microservices 아키텍처를 사용하여 특정 서비스의 부하가 전체 시스템으로 전파되지 않도록 격리한다.

### 5. [소비자 신뢰 하락 및 프라이버시 위반]
- **설명:** Traders & Retailers 가 소비자에게 제공하는 정보에 실제 데이터 (예: 생산 과정 기록) 와 불일치하거나, 소비자 동의 없이 민감한 축산물 데이터를 수집하는 경우 발생할 수 있다. 이는 법적 문제와 브랜드 이미지 훼손으로 이어진다.
- **심각도:** 🔴 High / 🟢 Low Probability(적절한 관리 하에서는 낮으나). -> Actually Privacy Risk probability is generally considered high in IoT context due to complexity of consent management. Let's say Medium.
- **대응 방안:** 'Logistic Traceability Agents' 와 'Production Traceability Agents' 기능을 통해 데이터 수집 및 유통의 전 과정을 투명하게 기록 (Blockchain 활용 고려) 한다. ISO/IEC 30141 에 정의된 개인정보 보호 가이드라인을 준수하여 최소 권한 원리를 적용한다.