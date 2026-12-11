# 🏗️ **분산 신원(Decentralized Identity) 시스템 아키텍처 분석 보고서**

---

## 📋 **ADR (Architecture Decision Record)**

### **ADR-001: 분산형 신원 관리 프레임워크 채택 및 W3C DID 표준 적용**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | 기존 중앙집중식 인증 시스템의 단점(단일 실패 지점, 개인 데이터 통제 부재, 상호운용성 저하)을 해결하기 위해 분산형 신원 관리(DID: Decentralized Identifier)를 도입해야 함. 또한 IoT 및 스마트팜과 같은 분야에서 장치 간 신뢰성 있는 인증이 요구됨. |
| **결정(Decision)** | 1) **W3C DID 표준**을 기반으로 분산형 신원 관리 시스템 구축 <br> 2) **Verifiable Credential (VC)** 및 **Verifiable Data Registry**를 활용한 데이터 무결성 보장 <br> 3) **Holder-Issuer-Verifier** 역할 분리 및 API 기반 상호작용 정의 |
| **근거(Rationale)** | - W3C DID 표준은 ISO/IEC 27018(개인정보 보호)과 호환되며, ITU-T X.1352와 유사한 보안 요구사항을 충족 <br> - Verifiable Credential은 ETSI EN 303 645의 사이버보안 요구사항과 일치 <br> - 분산형 저장소는 단일 실패 지점 제거 및 데이터 소유권 강화에 효과적 |
| **결과(Consequences)** | ✅ **장점**: 보안성 향상, 개인 데이터 통제 가능, 상호운용성 개선 <br> ❌ **단점**: 초기 구축 복잡성, 네트워크 지연 가능성, 표준화 미비로 인한 호환성 이슈 |
| **트레이드오프(Trade-offs)** | - **보안 vs. 성능**: 분산형 저장소의 추가 검증 프로세스가 시스템 지연을 유발할 수 있으나, 중앙 집중식 시스템보다 보안성이 우수 <br> - **호환성 vs. 표준화**: W3C DID는 글로벌 표준이지만, 일부 레거시 시스템과의 연동이 어려울 수 있음 |

---

### **ADR-002: Blockchain 기반 Verifiable Data Registry 구현**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | 신원 정보의 위변조 방지와 투명성을 보장하기 위해 불변성(immutability)이 필요한데, 중앙 집중식 데이터베이스로는 이를 만족할 수 없음. |
| **결정(Decision)** | 1) **Permissioned Blockchain** (예: Hyperledger Fabric) 또는 **IPFS + Merkle Tree**를 활용한 분산형 저장소 구축 <br> 2) **Off-chain 데이터 저장**과 **On-chain 해시 기록**을 병행하여 성능과 보안의 균형을 도모 |
| **근거(Rationale)** | - Permissioned Blockchain은 IoT 환경에서 필요한 성능(TPS: Transactions Per Second)을 제공 <br> - IPFS + Merkle Tree는 데이터 무결성을 유지하면서 저장 비용을 절감할 수 있음 <br> - ISO/IEC 27030과 유사한 보안 가이드라인을 적용 가능 |
| **결과(Consequences)** | ✅ **장점**: 데이터 무결성 보장, 위변조 방지 <br> ❌ **단점**: 블록체인 네트워크의 스케일링 이슈, 초기 구축 비용 증가 |
| **트레이드오프(Trade-offs)** | - **공개성 vs. 개인정보 보호**: Permissioned Blockchain은 개인 데이터를 노출하지 않지만, 완전 공개형 블록체인보다 검열 저항성이 낮음 <br> - **비용 vs. 성능**: IPFS는 저렴하지만, Merkle Tree 기반 검증 프로세스가 추가 latency를 유발 |

---

### **ADR-003: API 표준화 및 oneM2M/ETSI 인터페이스 정의**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | Holder, Issuer, Verifier 간의 상호작용을 표준화하지 않으면 시스템 간 호환성 이슈가 발생하며, IoT 플랫폼과의 연동이 어려움. |
| **결정(Decision)** | 1) **RESTful API** 및 **WebSocket**을 기반으로 인터페이스 정의 <br> 2) **oneM2M Base Protocol (BP)**과 **ETSI MCA API**를 참조하여 IoT 장치와의 상호운용성 보장 <br> 3) **OpenID Connect (OIDC)** 확장을 통해 신원 인증 프로토콜 표준화 |
| **근거(Rationale)** | - oneM2M은 TTA 단체표준과 호환되며, ETSI EN 303 645의 보안 요구사항을 충족 <br> - OIDC는 글로벌 인증 표준으로 Matter 및 OCF와 통합 가능 <br> - RESTful API는 IoT 장치와의轻量화 통신을 지원 |
| **결과(Consequences)** | ✅ **장점**: 상호운용성 향상, 기존 IoT 플랫폼과의 연동 용이 <br> ❌ **단점**: API 버전 관리 복잡성, 표준화 미비로 인한 구현 차이 가능성 |
| **트레이드오프(Trade-offs)** | - **표준화 vs. 유연성**: oneM2M은 표준화된 인터페이스 제공하지만, 커스터마이징이 어려움 <br> - **성능 vs. 보안**: WebSocket은 실시간 통신을 지원하지만, RESTful API보다 보안 구현이 복잡 |

---

## ⚠️ **잠재적 위험 분석**

### **1. 데이터 무결성 위반 (Supply Chain Attack)**
- **설명**: Verifiable Data Registry가 해킹되거나 악의적인 노드가 네트워크에 추가되어 위조된 신원 정보가 기록될 경우, 전체 시스템의 신뢰성이 손상됨.
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **Permissioned Blockchain**을 사용하여 노드 접근 제어 강화
  - **Merkle Proof**를 통해 데이터 무결성 검증 프로세스 추가
  - 정기적 **보안 오디트** 및 **Penetration Test** 수행

### **2. 성능 저하 (Latency & Throughput)**
- **설명**: 분산형 저장소와 블록체인 기반 검증 프로세스가 시스템 latency를 증가시킴. 특히 IoT 장치에서 실시간 인증이 요구되는 경우 문제 발생 가능성 높음.
- **심각도**: 🟡 Medium | **발생 가능성**: 🔴 High
- **대응 방안**:
  - **Off-chain 데이터 저장**과 **On-chain 해시 기록** 병행
  - **Edge Computing**을 통해 지역별 검증 프로세스 최적화
  - **Caching Layer** 도입 (예: Redis)하여 반복적인 검증 요청 처리 속도 향상

### **3. 표준화 미비로 인한 호환성 이슈**
- **설명**: W3C DID 및 Verifiable Credential이 아직 완전하게 표준화되지 않거나, 레거시 시스템과의 연동이 어려울 경우 상호운용성 문제 발생 가능.
- **심각도**: 🟡 Medium | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **Adaptor Layer** 구축하여 기존 시스템과 연동 가능하게 함
  - **TTA 및 KISA 표준**을 참조하여 국내외 호환성 테스트 수행
  - **Open Source 라이브러리** (예: Hyperledger Aries) 활용하여 표준화된 구현 제공

### **4. 개인정보 유출 위험**
- **설명**: Holder가 신원 정보를 불필요하게 공유하거나, Verifier가 데이터를 부적절하게 저장/처리할 경우 개인정보 보호법 위반 및 데이터 유출 발생 가능.
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **Zero-Knowledge Proof (ZKP)**를 통해 민감한 데이터 노출 최소화
  - **GDPR 및 ISO/IEC 27018** 준수하여 개인정보 처리 방침 강화
  - **Data Minimization 원칙** 적용 (필요한 정보만 전송)

### **5. 운영 및 유지보수 복잡성**
- **설명**: 분산형 시스템의 복잡성으로 인해 운영 팀의 학습 곡선 증가 및 유지보수 비용 상승 가능.
- **심각도**: 🟡 Medium | **발생 가능성**: 🔴 High
- **대응 방안**:
  - **Automated Monitoring & Logging** 시스템 구축 (예: Prometheus + Grafana)
  - **Documentation as Code**를 통해 자동화된 문서 관리
  - **DevOps Pipeline** 도입하여 CI/CD 프로세스 표준화

---
**※ 추가 고려사항**:
- **IoT 장치와의 연동**: 스마트팜 및 축산 IoT 장치의 경우, **MQTT/CoAP 프로토콜**을 활용한轻量화 통신 지원 필요.
- **국내 법적 준수**: **개인정보 보호법**, **전자서명법**, **IoT 보안지침**에 따른 시스템 설계 필수.