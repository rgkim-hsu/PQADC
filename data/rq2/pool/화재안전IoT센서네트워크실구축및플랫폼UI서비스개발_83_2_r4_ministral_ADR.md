# 🏗️ 아키텍처 분석 보고서

---

## 📋 ADR (Architecture Decision Record)

### **ADR-001: OCF(Open Connectivity Foundation) 프레임워크 채택 및 Industry Profile 우선 적용**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | IoT 시스템의 상호운용성, 보안, 그리고 산업별 요구사항을 충족하기 위한 표준화된 아키텍처가 필요함. 특히 농업(스마트팜), 축산 등 Industry 분야에서 데이터 통합과 실시간 제어가 핵심 과제임. |
| **결정(Decision)** | OCF 프레임워크를 기반으로 **Industry Profile**을 우선 적용하고, Core Framework의 **Resource Model & RESTful Interactions**, **Security/Identity/Permissions** 모듈을 활용하여 시스템 아키텍처를 설계함. |
| **근거(Rationale)** | 1) OCF는 ISO/IEC 30141:2024 및 oneM2M과 호환 가능한 표준으로, 글로벌 IoT 상호운용성 보장 (ISO/IEC 30141 참조).<br>2) Industry Profile은 산업용 IoT 장비의 특수 요구사항(예: 실시간 데이터 처리, 장치 간 통신)을 지원함.<br>3) Core Framework의 **Security** 모듈은 ITU-T X.1352 및 ETSI EN 303 645와 연계하여 보안 준수를 확보함. |
| **결과(Consequences)** | ✅ 장점: 표준화된 인터페이스로 시스템 확장성 및 상호운용성 향상.<br>✅ 장점: Industry Profile을 통해 농업/축산 분야의 특수 요구사항 대응 가능.<br>❌ 단점: 초기 구축 시 OCF 프로토콜(CoAP/MQTT) 학습 곡선 존재.<br>❌ 단점: 보안 모듈 복잡성으로 개발 시간 증가 가능. |
| **트레이드오프(Trade-offs)** | - **표준화 vs. 커스터마이징**: OCF 표준 준수로 유연성이 제한될 수 있으나 글로벌 호환성을 확보함.<br>- **보안 강화 vs. 성능 오버헤드**: ETSI EN 303 645 준수 보안 프로토콜로 인해 네트워크 지연 발생 가능. |

---

### **ADR-002: Edge Computing 기반 데이터 처리 아키텍처**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | 스마트팜/축산 시스템에서 센서 데이터의 실시간 처리가 필요하며, 클라우드 전송 지연으로 인한 제어 오류를 방지해야 함. |
| **결정(Decision)** | **Edge Computing**을 도입하여 센서 데이터는 로컬 게이트웨이(예: Raspberry Pi + OCF Agent)에서 전처리하고, 핵심 분석은 클라우드로 전달함.<br>TTA의 "에지 기반 스마트 온실 서비스" 표준과 연계. |
| **근거(Rationale)** | 1) Edge Computing으로 latency를 최소화하여 실시간 제어 가능 (예: 온도/습도 조절).<br>2) OCF의 **Provisioning** 모듈을 통해 에지 장치 등록 및 관리.<br>3) TTA 표준과 호환되는 데이터 포맷(oneM2M 기반)으로 시스템 통합성 확보. |
| **결과(Consequences)** | ✅ 장점: 실시간 데이터 처리로 시스템 반응 속도 향상.<br>✅ 장점: 네트워크 트래픽 감소 및 클라우드 비용 절감.<br>❌ 단점: 에지 장치 보안 취약성 증가 가능 (ITU-T X.1352 준수 필요).<br>❌ 단점: 초기 하드웨어 투자 비용 발생. |
| **트레이드오프(Trade-offs)** | - **로컬 처리 vs. 클라우드 의존도**: 에지 장치에 과부하가 발생할 수 있으나 전체 시스템 안정성 향상.<br>- **보안 관리 복잡성**: 에지 장치별 보안 패치 관리가 필요함. |

---

### **ADR-003: MQTT/CoAP 프로토콜 선택 및 통신 계층 설계**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | IoT 장비 간 경량 통신이 필요하며, 전력 소모와 네트워크 대역폭을 최적화해야 함. |
| **결정(Decision)** | - **MQTT v5.0**: 신뢰성 있는 메시지 전달이 필요한 센서 데이터에 사용.<br>- **CoAP**: RESTful 인터페이스 요구사항이 있는 장치 간 통신에 사용.<br>OCF의 **Transports** 계층에서 지원함. |
| **근거(Rationale)** | 1) MQTT는 Pub/Sub 모델로 대량 센서 데이터 효율 처리 가능 (IETF 표준).<br>2) CoAP는 HTTP/UDP 기반으로 RESTful API와 호환성 높음.<br>3) OCF는 두 프로토콜 모두 지원하며, **Discovery** 모듈을 통해 자동 네트워크 구성 가능. |
| **결과(Consequences)** | ✅ 장점: 저전력 장치에 적합한 프로토콜로 배터리 수명 연장.<br>✅ 장점: CoAP으로 RESTful 서비스 통합 용이.<br>❌ 단점: MQTT의 QoS 설정 복잡성.<br>❌ 단점: CoAP 보안(DTLS) 구현 오버헤드 존재. |
| **트레이드오프(Trade-offs)** | - **MQTT vs. CoAP**: MQTT는 메시지 중심, CoAP는 요청/응답 중심으로 용도에 따라 선택.<br>- **보안 vs. 성능**: DTLS로 CoAP 보안을 강화하면 latency 증가 가능. |

---

## ⚠️ 잠재적 위험 분석

### 1. **표준 호환성 문제 (Interoperability Gaps)**
- **설명**:
  OCF Industry Profile이 신규 표준임에도 불구하고, 기존 농업 장비(예: legacy PLC)가 OCF 프로토콜을 지원하지 않아 시스템 통합에 실패할 가능성.
  특히 TTA의 "스마트팜 데이터 상호운용 프레임워크"와 충돌 발생 가능성 존재.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **어댑터層 도입**: OCF Gateway를 통해 legacy 장비와 통신 변환 (예: MQTT ↔ Modbus).
  - **TTA 표준과 동시 준수**: TTA의 "스마트팜 데이터 상호운용 프레임워크"와 OCF 프로토콜을 병행 지원.

### 2. **에지 장치 보안 취약성 (Edge Device Vulnerabilities)**
- **설명**:
  에지 게이트웨이(예: 로컬 서버)가 ITU-T X.1352 준수 보안을 적용하지 않으면, 물리적 접근이나 네트워크 공격으로 데이터 유출/변조 위험.
  특히 농촌 환경의 저가 장치에서 보안 패치 미이행 가능성 높음.
- **심각도**: 🔴 High
- **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **자동 업데이트 시스템**: OCF의 **Provisioning** 모듈을 활용한 원격 패치 관리.
  - **하드웨어 보안 모듈**: TPM(Trusted Platform Module) 통합을 통해 장치 인증 강화.

### 3. **네트워크 지연 및 대역폭 과부하 (Network Latency & Bandwidth)**
- **설명**:
  실시간 제어가 필요한 스마트팜 시스템에서 MQTT/CoAP 프로토콜의 QoS 설정 불량으로 인해 데이터 패킷 손실 또는 지연 발생.
  특히 무선 네트워크(WiFi Direct, Bluetooth LE)에서 대역폭 제한으로 성능 저하 가능성.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🔴 High
- **대응 방안**:
  - **QoS 최적화**: MQTT QoS 1(최소 한 번 전달) 사용 및 CoAP Confirmable 메시지 제한적 활용.
  - **로컬 캐싱**: 에지 장치에서 중요 데이터 캐싱하여 네트워크 트래픽 감소.

### 4. **프로파일 확장성 제한 (Profile Scalability Issues)**
- **설명**:
  OCF Industry Profile이 특정 산업용 케이스에 특화되어 있어, 미래에 신규 센서/장치가 추가될 때 프로파일 확장이 어려울 수 있음.
  예를 들어, TTA의 "무인항공기 기반 정밀농업" 시스템을 통합하기 어렵다.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🟢 Low (단기적)
- **대응 방안**:
  - **모듈러 디자인**: Core Framework의 **Resource Model**을 확장 가능한 JSON Schema로 설계.
  - **플러그인 아키텍처**: 신규 장치 지원용 플러그인을 동적으로 로드 가능하게 함.

### 5. **보안 인증 및 권한 관리 복잡성 (Security & Identity Complexity)**
- **설명**:
  OCF의 **Security/Identity/Permissions** 모듈이 다중 장치와 사용자 간 권한 관리를 복잡하게 만들 수 있음.
  특히 스마트팜에서 농부, 기술자, 제3자 서비스 제공자가 공존하는 경우 접근 통제 오류 발생 가능성.
- **심각도**: 🟡 Medium
- **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **역할 기반 접근 통제 (RBAC)**: TTA의 "스마트 축사환경 데이터 모니터링" 표준과 연계하여 역할 정의.
  - **OAuth 2.0 통합**: OCF와 호환되는 OAuth 서버를 통해 미들웨어 권한 관리.

---
**참고 표준 및 문서**:
- ISO/IEC 30141:2024 (IoT 참조 아키텍처)
- ITU-T X.1352 (IoT 기기 보안 요구사항)
- TTA 스마트팜 단체표준 (No.7, No.8)
- ETSI EN 303 645 (IoT 사이버보안)