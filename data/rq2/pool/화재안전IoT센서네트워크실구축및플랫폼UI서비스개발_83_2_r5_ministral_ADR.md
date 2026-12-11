# 🏗️ 아키텍처 분석 보고서

---

## 📋 ADR (Architecture Decision Record)

### **ADR-001: OCF(Open Connectivity Foundation) 프레임워크 채택 및 산업별 프로파일 확장 결정**

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 이미지에서 확인된 **OCF 개념 프레임워크**는 IoT 기기 간 상호운용성을 위한 표준화된 아키텍처를 제공하며, **Industrial 프로파일**을 중심으로 확장해야 하는 요구가 발생함. 관련 문서에서는 **ISO/IEC 30141:2024**, **oneM2M**, **ETSI EN 303 645** 등 글로벌 표준과의 연계가 필수적임. 특히 산업용 IoT 시스템은 **보안, 데이터 모델 일관성, 자원 발견(Discovery), 프로비저닝(Provisioning)** 등의 요구사항이 높음. |
| **결정(Decision)** | 1) **OCF Core Framework**를 기반으로 **Resource Model & RESTful Interactions**를 채택하여 표준화된 데이터 모델을 구축<br>2) **Industrial 프로파일**을 우선적으로 개발 및 확장하여 산업용 IoT 시스템의 요구사항 대응<br>3) **Discovery, Provisioning, Security/Identity/Permissions** 모듈을 필수 컴포넌트로 선정<br>4) **Wi-Fi Direct, BLE, Zigbee 등 다중 트랜스포트 프로토콜** 지원 확대를 통해 네트워크 유연성 확보 |
| **근거(Rationale)** | - **OCF**는 **Matter**, **oneM2M**과 호환 가능한 프레임워크로 글로벌 표준인 **ISO/IEC 30141:2024**와 일치<br>- **Industrial 프로파일**은 **ETSI EN 303 645**(사이버보안) 및 **ITU-T X.1352**(보안 요구사항)과 연계 가능<br>- **Resource Model**은 **RESTful API**를 통해 개발자 친화적인 통합을 지원하며, **Provisioning/Discovery**는 **MQTT/CoAP** 프로토콜과 호환성 높음<br>- 관련 문서에서 **TTA(Korea)**가 **스마트팜/축산 IoT 표준화**를 추진 중으로, **OCF 기반 확장**이 국내외 상호운용성에 유리함 |
| **결과(Consequences)** | ✅ **장점**:<br> - 글로벌 표준과의 호환성 강화<br> - 산업용 IoT 시스템의 보안 및 상호운용성 향상<br> - 다중 네트워크 프로토콜 지원으로 유연성 확보<br>❌ **단점**:<br> - 초기 구축 비용 증가(표준 준수 및 프로파일 개발)<br> - Legacy 시스템과의 통합 복잡성 발생 가능 |
| **트레이드오프(Trade-offs)** | - **표준 준수 vs. 개발 속도**: OCF 표준 준수는 글로벌 시장에서의 신뢰성을 높이나, 초기 개발 주기를延長시킬 수 있음.<br>- **다중 프로토콜 지원 vs. 복잡성**: 네트워크 유연성은 높이나, 시스템 복잡성과 유지보수 비용 증가 가능.<br>- **프로파일 확장 vs. 리소스 할당**: Industrial 프로파일 우선 개발은 산업용 요구사항을 충족시키지만, 다른 프로파일(Health, Education 등) 개발이 지연될 수 있음. |

---

### **ADR-002: 보안 및 인증 모델 결정 (Security, Identity & Permissions)**

| 항목 | 내용 |
|------|------|
| **상황(Context)** | IoT 시스템의 **사이버보안**은 **ETSI EN 303 645**, **ISO/IEC 27030:2020**, **ITU-T X.1352** 등 글로벌 표준에서 필수 요구사항으로 규정됨. 특히 **Industrial 프로파일**은 **기밀성, 무결성, 가용성**이 critical함.<br>OCF 프레임워크의 **Security 모듈**은 **OAuth 2.0**, **DTLS**, **ACE(Authentication and Authorization for Constrained Environments)** 등을 지원해야 함. |
| **결정(Decision)** | 1) **OCF Security 모듈을 기반으로 DTLS 1.3 + ACE 프로토콜** 채택<br>2) **역할 기반 접근 통제(RBAC)**를 적용하여 Industrial 프로파일에서 **기기 인증, 사용자 권한 관리** 강화<br>3) **KISA가 제안한 ITU-T X.1352 보안 기준**을 준수하여 국내외 인증 통합 지원<br>4) **Zero Trust 아키텍처** 원칙 적용: "Never trust, always verify" |
| **근거(Rationale)** | - **DTLS + ACE**: IoT 기기의 제약된 리소스 환경에서도 안전한 통신을 보장<br>- **RBAC**: 산업용 시스템의 복잡한 권한 구조를 효율적으로 관리 가능<br>- **KISA 기준 준수**: 글로벌 시장에서의 인증 제품 경쟁력 강화<br>- 관련 문서에서 **ISO/IEC 27030:2020**이 안전한 디자인 가이드라인으로 권장됨 |
| **결과(Consequences)** | ✅ **장점**:<br> - 글로벌 보안 표준 준수 및 인증 제품 경쟁력 강화<br> - Industrial 프로파일의 사이버보안 위험 최소화<br>❌ **단점**:<br> - 초기 구축 시 보안 인프라 비용 증가<br> - 복잡한 인증 프로토콜로 시스템 성능 영향 가능 |
| **트레이드오프(Trade-offs)** | - **강화된 보안 vs. 성능 오버헤드**: DTLS/ACE는 보안을 강화하지만, 기기 성능에 영향을 줄 수 있음.<br>- **RBAC 복잡성 vs. 관리 효율성**: 권한 관리가 복잡해지지만, 산업용 시스템의 요구사항을 충족시킴. |

---

## ⚠️ 잠재적 위험 분석

### 1. **표준 호환성 문제 (Interoperability Gaps)**
- **설명**:
  OCF 프레임워크가 **Matter**, **oneM2M**과 호환되지만, **Legacy 시스템**이나 **비표준 프로토콜**을 사용하는 기존 기기와 통합 시 호환성 이슈 발생 가능. 특히 **Industrial 프로파일**이 확장되더라도, **제조사별 독자적 프로토콜**로 인해 상호운용성 실패 위험 있음.
  - 예: 스마트팜 시스템에서 **TTA 표준**과 **OCF Industrial 프로파일** 간의 데이터 모델 불일치.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🔴 High
- **대응 방안**:
  - **어댑터 레이어(Adapter Layer)** 구축: Legacy 시스템용 변환 모듈 개발.
  - **TTA 표준과 OCF 간의 매핑 테이블** 작성 및 공유.
  - **PI(Plugfest) 이벤트** 참여하여 실제 호환성 테스트 수행.

### 2. **보안 취약점 노출 (Security Vulnerabilities)**
- **설명**:
  **DTLS/ACE 프로토콜**은 안전한 통신을 보장하지만, 구현 오류나 **미사용 기기**가 네트워크에 접속 시 **MITM(Man-in-the-Middle) 공격**이나 **DDoS** 위험 발생 가능. 특히 **Industrial IoT** 시스템의 경우, 공격 성공 시 물리적 피해로 연결될 수 있음.
  - 예: 스마트 축사 환경 제어 기기가 해킹되어 온실 온도 조작.
- **심각도**: 🔴 High
- **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **KISA 보안 인증 기준**을 준수하여 **Penetration Testing** 및 **Vulnerability Assessment** 정기 수행.
  - **Zero Trust 네트워크 접근 제어** 도입: 기기 인증 전 통신 차단.
  - **OTA(Firmware) 업데이트 메커니즘** 강화하여 취약점 패치 자동화.

### 3. **프로비저닝 및 디스커버리 복잡성 (Provisioning & Discovery Complexity)**
- **설명**:
  **OCF의 Provisioning/Discovery 모듈**은 **mDNS**, **DNS-SD**, **CoAP** 등을 사용하지만, 대량 기기 네트워크에서 **네임 충돌**이나 **디스커버리 지연** 발생 가능. 특히 **Industrial 환경**에서는 **실시간성 요구사항**으로 인해 디스커버리 실패가 시스템 장애로 연결될 수 있음.
  - 예: 스마트 온실에서 센서 기기 등록 지연으로 데이터 수집 실패.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🔴 High
- **대응 방안**:
  - **Hybrid Discovery** 방식 채택: **mDNS + Cloud-based Registry** 병행 사용.
  - **Priority-based Provisioning** 도입: Critical 기기 우선 등록 처리.
  - **Load Testing**을 통해 디스커버리 성능 최적화.

### 4. **다중 프로토콜 지원으로 인한 시스템 복잡성 (Protocol Complexity)**
- **설명**:
  **Wi-Fi Direct, BLE, Zigbee 등 다중 트랜스포트 프로토콜** 지원을 위해 **프로토콜 스택 통합**이 필요하지만, 이는 **코드 중복**, **메모리 사용량 증가**, **디버깅 복잡성**을 초래할 수 있음. 특히 **Resource-constrained 기기**에서는 성능 저하 발생 가능.
  - 예: 스마트 축산 센서의 BLE 프로토콜 구현으로 배터리 수명 단축.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🟢 Low (설계 단계에서 관리 가능)
- **대응 방안**:
  - **Unified Protocol Abstraction Layer** 개발: 공통 인터페이스 제공.
  - **Lightweight 프로토콜 우선 채택**: BLE/Zigbee보다 **MQTT-SN** 등 경량 프로토콜 활용.
  - **모듈화 설계**를 통해 프로토콜별 코드 분리 및 재사용성 강화.

### 5. **규제 및 준수 위험 (Compliance Risks)**
- **설명**:
  글로벌 표준(**ISO/IEC 30141**, **ETSI EN 303 645**)과 국내 표준(**TTA**, **KISA**)의 **요구사항 변화**에 대응하지 못하면 **시장 진입 금지** 또는 **법적 제재** 위험 발생. 특히 **Industrial IoT**는 **산업 안전 규제**와 연계되어 있음.
  - 예: EU의 **Cyber Resilience Act** 준수 미비로 유럽 시장에서 배제됨.
- **심각도**: 🔴 High
- **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **Compliance Tracking System** 구축: 규제 변화 모니터링 및 자동 알림.
  - **TTA/KISA와 협력**하여 국내외 규제 동향 공유.
  - **ISO/IEC 30141:2024**의 **Audit Trail** 기능을 활용한 준수 증명 자료 생성.

---
**※ 추가 고려사항**:
- **스마트팜/축산 IoT 표준화 가이드북** 참조하여 **TTA 단체표준**과 OCF 간의 **공통 프레임워크** 정의 필요.
- **에지 컴퓨팅** 도입을 통해 **Provisioning/Discovery 성능** 최적화 검토.