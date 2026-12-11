# 🏗️ **스마트 livestock farming 시스템 아키텍처 분석 보고서**

---

## 📋 **ADR (Architecture Decision Record)**

### **ADR-001: 모듈형 서비스 오케스트레이션 및 Edge-Cloud 하이브리드 아키텍처 채택**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | 스마트 livestock 시스템은 실시간 모니터링(Animal Health, Manure Management), 분산된 농장 환경에서 저지연 처리가 필수적이며, 중앙 집중형 클라우드만으로는 확장성과 보안 요구를 충족하기 어려움. 또한, 각 서비스(Feed Management, Grassland Management 등)가 독립적으로 운영되지만 상호 연계되어야 함. |
| **결정(Decision)** | 1) **모듈형 마이크로서비스 아키텍처** 채택: 각 기능별로 독립된 서비스로 분리하여 개발/운영 효율성 향상<br>2) **Edge-Cloud 하이브리드 모델**: Edge 시스템에서 실시간 데이터 처리(예: Animal Health Monitoring), 클라우드에서 분석/저장 및 글로벌 트레이서빌리티 관리 |
| **근거(Rationale)** | - **ISO/IEC 30141:2024**의 참조 아키텍처가 Edge-Cloud 하이브리드를 권장<br>- **oneM2M 표준**에서 정의한 서비스별 독립성 및 상호운용성 요구사항 준수<br>- **ETSI EN 303 645** 보안 요구에 따라 Edge 단에서 데이터 암호화 처리 |
| **결과(Consequences)** | ✅ **장점**: 실시간 처리가 가능해지므로 Animal Health Monitoring 등 시간 민감한 서비스 성능 향상<br>✅ **확장성**: 각 모듈 독립적 배포로 시스템 확장 용이<br>❌ **단점**: Edge-Cloud간 데이터 동기화 복잡성 증가, 보안 관리의 중복 발생 가능 |
| **트레이드오프(Trade-offs)** | - **Edge 처리 vs. 클라우드 처리**: Edge에서 로컬 분석으로 네트워크 비용 절감 vs. 클라우드에서 고급 AI 분석을 위한 데이터 전송 필요성<br>- **모듈 분리 vs. 통합**: 독립적 개발 용이성 vs. 서비스 간 통신 오버헤드 |

---

### **ADR-002: 표준화된 API 및 이벤트 드리븐 아키텍처 채택**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | Farmers, Processors, Traders 간 데이터 공유가 필수적이나, 각 시스템의 프로토콜/포맷이 다름. 또한 실시간 알림(예: 질병 발생 시)이 필요함. |
| **결정(Decision)** | 1) **OAS 3.0 기반 RESTful API 표준화**: 모든 서비스 간 통신에 일관된 인터페이스 제공<br>2) **이벤트 드리븐 아키텍처(Kafka/NATS)**: 실시간 이벤트 처리(예: Animal Health Alert → Farmer Notification) |
| **근거(Rationale)** | - **IEEE 2413** 표준에서 권장하는 API 프레임워크 준수<br>- **Matter/OCF** 상호운용성 원칙 적용<br>- **ITU-T X.1352** 보안 요구에 따른 API 인증/인가 통합 |
| **결과(Consequences)** | ✅ **장점**: 시스템 간 데이터 공유 용이, 실시간 알림 기능 강화<br>✅ **보안성**: 중앙 집중형 인증(예: OAuth 2.1) 적용 가능<br>❌ **단점**: 이벤트 처리 복잡성 증가, API 버전 관리 필요 |
| **트레이드오프(Trade-offs)** | - **REST vs. gRPC**: REST의 간편성 vs. gRPC의 성능 요구에 따른 선택적 사용<br>- **이벤트 소싱 vs. CRUD**: 실시간성 vs. 데이터 일관성 관리 |

---

### **ADR-003: 분산형 트레이서빌리티 데이터베이스 및 블록체인 보안 레이어**
| 항목 | 내용 |
|------|------|
| **상황(Context)** | Traders & Retailers가 요구하는 Production Traceability는 불변성 및 투명성이 필수적이며, 중앙 DB는 단일 장애 지점이 될 수 있음. |
| **결정(Decision)** | 1) **IPFS + Smart Contract**: 트레이서빌리티 데이터 분산 저장 및 블록체인 기반 검증<br>2) **Hybrid DB**: Edge에서 실시간 로그 저장, 클라우드에서 분석용 집계 DB |
| **근거(Rationale)** | - **ISO/IEC 30141:2024**의 분산 아키텍처 권장 사항 준수<br>- **ETSI EN 303 645** 보안 요구에 따른 데이터 무결성 강화<br>- **KISA 표준**과 연계된 블록체인 기반 인증 방식 |
| **결과(Consequences)** | ✅ **장점**: 데이터 위변조 방지, 글로벌 트레이서빌리티 지원<br>✅ **신뢰성**: 분산 저장으로 단일 장애점 제거<br>❌ **단점**: 블록체인 처리 지연, 초기 구축 비용 증가 |
| **트레이드오프(Trade-offs)** | - **공개형 vs. 프라이빗 블록체인**: 투명성 vs. 데이터 민감성 관리<br>- **IPFS vs. 전통적 DB**: 저장 비용 vs. 검색 성능 |

---

## ⚠️ **잠재적 위험 분석**

### **1. Edge-Cloud 동기화 실패**
- **설명**: Edge에서 처리된 데이터와 클라우드 DB 간의 일치성 오류로 인해 Animal Health Monitoring 데이터 손실 또는 오류 발생.
  - 예: Edge 시스템 재부팅 시 버퍼 데이터 유실
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **체크포인트 메커니즘** 도입(예: Edge에서 주기적 클라우드 동기화)
  - **WAN-Optimized DB**(예: Couchbase Mobile) 사용

### **2. API 보안 취약점**
- **설명**: RESTful API의 인증/인가 오류로 인해 불법적인 데이터 접근 또는 조작 가능.
  - 예: Farmers가 Processors의 Production Traceability 데이터를 변조
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **OAuth 2.1 + JWT** 강제 적용
  - **API Gateway**(예: Kong) 기반 중앙 인증 처리

### **3. 모듈 간 결합도 증가**
- **설명**: 마이크로서비스 분리에도 불구하고, 공통 로직(예: Traceability ID 생성)이 중복되어 유지보수 비용 증가.
- **심각도**: 🟡 Medium | **발생 가능성**: 🟢 Low
- **대응 방안**:
  - **공통 라이브러리** 모듈화(예: Traceability SDK)
  - **Domain-Driven Design** 적용

### **4. 블록체인 처리 지연**
- **설명**: 트레이서빌리티 데이터의 블록체인 기록 지연으로 실시간성 저하.
  - 예: Traders가 즉각적인 검증이 필요할 때
- **심각도**: 🟡 Medium | **발생 가능성**: 🟢 Low
- **대응 방안**:
  - **오프체인 처리 + 주기적 동기화** (예: Hyperledger Fabric)
  - **Layer-2 솔루션**(예: Polygon) 적용

### **5. 데이터 표준 미준수**
- **설명**: 각 Farmers의 장비에서 제공하는 데이터 포맷이 표준에 미준수하여 시스템 통합 실패.
  - 예: 특정 Feeding Machine의 JSON 스키마가 OAS 3.0 표준과 불일치
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **TTA 단체표준** 준수 강제(예: 스마트 축사 데이터 포맷 가이드)
  - **자동 변환 레이어**(예: Apache NiFi) 도입

### **6. Edge 장비 장애**
- **설명**: 원격 농장에서 Edge Gateway가 고장나면 실시간 모니터링 시스템 전체 마비.
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **다중 Edge 노드** 배포(예: Active-Standby)
  - **LoRaWAN + 5G** 중복 네트워크 지원

### **7. 규제 준수 실패**
- **설명**: GDPR/개인정보 보호법 위반으로 Farmer 데이터 유출 위험.
  - 예: Animal Health 데이터가 무단으로 Traders에게 노출
- **심각도**: 🔴 High | **발생 가능성**: 🟡 Medium
- **대응 방안**:
  - **KISA 기준** 준수 인증 획득
  - **데이터 마스킹**(예: 동적 필드 암호화) 적용

---
**※ 추가 고려사항**
- **국내 표준 연계**: TTA의 "디지털 트윈 기반 스마트 축사 가상 센서 프레임워크"와 연동하여 Edge 데이터 모델 표준화
- **국제 상호운용성**: oneM2M/ETSI 표준과 호환되는 API 제공을 통해 글로벌 Processor(예: Cargill)와의 통합 지원