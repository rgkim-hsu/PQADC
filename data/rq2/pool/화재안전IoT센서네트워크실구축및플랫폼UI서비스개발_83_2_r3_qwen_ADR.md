# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: 계층적 프로토콜 추상화 및 공통 핵심 프레임워크 채택 (Adoption of Layered Protocol Abstraction and Common Core Framework)

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 다수의 이기종 IoT 디바이스(Consumer, Enterprise, Industrial 등) 는 Bluetooth, WiFi, Zigbee 등 서로 다른 통신 프로토콜과 비즈니스 요구사항을 내장하고 있습니다. 이러한 환경에서 개별적 통합 방식이 개발 비용과 복잡성을 급증시키며, 특히 'Industrial' 용도의 안정적이고 확장 가능한 시스템 구축 시 표준화된 인터페이스와 보안을 전제해야 하는 문제가 발생합니다.<br><br>주요 아키텍처적 과제는 다양한 전송층 (Transport) 에서 오는 기술적 이질성과 상단 비즈니스 애플리케이션의 요구사항을 효과적으로 분리하여, 중앙 집중형 보안 및 데이터 관리가 가능하도록 설계하는 것입니다. |
| **결정(Decision)** | 이미지에서 명시된 OCF 구조에 따라 아키텍처를 세 개의 주요 레이어로 분할하고 상호작용합니다:<br>1.  **상단 Profile Layer (Consumer, Enterprise, Industrial 등):** 애플리케이션 특이적 로직 및 비즈니스 요구사항을 담당.<br>2.  **중앙 Core Framework:** RESTful Interactions 와 `onetoData Models`, 그리고 보안(Discovery, Provisioning, Security) 을 중앙에서 관리합니다.<br>3.  **하단 Transport Layer (WiFi, Bluetooth 등):** 물리적 통신 매체만 제공하며 상부 API 에是无한으로 노출됩니다.<br><br>특히 산업용 ('Industrial') 환경에서는 Core Framework 를 통한 보안과 프로비저닝을 강제적으로 적용하여 표준화된 관리 절차를 따릅니다. |
| **근거(Rationale)** | 1.  **확장성:** 하단 Transport 레이어 변경이 상부 애플리케이션 로직에 영향을 주지 않도록 하여, 새로운 센서 기술 도입 시 재작업 비용을 최소화합니다.<br>2.  **보안 일관성:** 'Security, Identity & Permissions' 가 Core Framework 에서 공통으로 적용되므로, 각 디바이스별 보안 정책 제어를 중앙화하여 취약점을 줄입니다.<br>3.  **상호운용성 (Interoperability):** oneM2M 과 같은 국제 표준을 참조하고 있어, OCF 기반 아키텍처는 기존 사물인터넷 생태계와의 통합이 용이합니다.<br>4.  **데이터 일관성:** `onetoData Models` 를 통해 상단 Application 이나 하단 센서 간 데이터 포맷 변환 없이 논리적 호환성을 유지할 수 있습니다. |
| **결과(Consequences)**<br>(긍정적) | *   개발 시간 단축: Transport 계층을 교체해도 Core 와 App 로직은 수정 불필요.<br>*   보안 강화: Identity 기반의 인증/인가가 하단 네트워크까지 확장 적용되어 공격 표면을 최소화.<br>*   유지보수성 향상: 표준화된 RESTful API를 사용하여 다양한 디바이스 통합이 간소화됩니다. |
| **결과(Consequences)**<br>(부정적) | *   초기 설계 복잡도 증가: 레이어 간의 인터페이스 정의를 위한 긴 프로세스 필요.<br>*   실시간 성능 저하 가능성: Core 를 통한 중계 과정에서 발생하는 네트워크 지연 (Latency).<br>*   학습 비용 상승: OCF 의 특정 API 와 보안 모델 이해를 위한 교육 필수. |

---
## ⚠️ 잠재적 위험 분석

### 1. [보안 취약점 및 인증 리스크] - Authentication & Authorization Leakage Risk

- **설명:** 이미지 하단에 'Security, Identity & Permissions' 가 핵심 기반으로 강조되어 있으나, 다양한 Transport (WiFi Direct 등) 를 통해 네트워크가 연결되는 환경에서 악의적인 사용자가 Core Framework 에 접근하거나 디바이스를 무단으로 프로비저닝(provisioning) 시킬 위험이 있습니다. 또한, 산업용 ('Industrial') IoT 이 중요한 곳에서는 물리적 보안이 약한 경우 데이터 탈취 가능성이 높습니다.
- **심각도:** 🔴 High / 🟡 Medium (기술적 구현에 따라 변동성 큼)
- **발생 가능성:** 🔴 High / 🟡 Medium
- **대응 방안:** OCF 권장 Security Profile 을 철저히 준수하고, 전송 프로토콜별 암호화 (TLS/DTLS 등) 를 강제로 적용합니다. 또한 'Provisioning' 단계에서 하드웨어 인증을 추가하여 디바이스 등록 절차를 강화하며, 정기적인 보안 패치 및 취약점 감사를 실시합니다.

### 2. [네트워크 분기 및 지연 - Latency & Partition Risk]

- **설명:** OCF 아키텍처는 'Resource Model & RESTful Interactions' 를 통해 데이터를 전달합니다. 그러나 하단 Transport 계층이 WiFi 등 무선 네트워크에 의존할 경우, 신호 방해나 연결 불안정 (예: Industrial 환경 내 금속 간섭) 으로 인해 데이터 전송 지연이나 분리가 발생할 수 있습니다. 이는 실시간으로 제어해야 하는 산업용 IoT 시스템에서는 치명적일 수 있습니다.
- **심각도:** 🟡 Medium / 🔴 High (Industrial 용도 시 심각한 부하 발생 가능)
- **발생 가능성:** 🔴 High (무선 환경 특성에 따라 다름)
- **대응 방안:** 핵심 제어 명령은 MQTT 등 경량 및 실시간성 보장 프로토콜 사용 여부를 고려하거나, 엣지 게이트웨이 로직을 강화하여 Core 가 다운되더라도 기본적인 작동은 유지할 수 있도록 합니다.

### 3. [데이터 모델 불일치 - Data Model Mismatch Risk]

- **설명:** 상단 'Profile' 에서 정의된 데이터와 하단 센서에서 생성되는 원시 데이터를 `onetoData Models` 로 매핑하는 과정에서, 새로운 센서의 데이터 스키마가 기존 OCF 표준과 다를 경우 통합 오류나 잘못된 파싱이 발생할 수 있습니다. 이는 특히 여러 벤더의 디바이스가 혼합된 'Enterprise' 환경에서는 자주 발생합니다.
- **심각도:** 🟡 Medium / 🟢 Low (적극적인 설계 시)
- **발생 가능성:** 🔴 High (다양한 디바이스 통합 시)
- **대응 방안:** `onetoData Models` 규격과 반드시 일치하는 센서 드라이버 및 게이트웨이 소프트웨어를 사용합니다. 만약 새로운 데이터 포맷이 필수적일 경우, OCF 가 허용하는 범주 내에서 확장된 속성 추가 방식을 활용하고 표준 스키마를 우선으로 합니다.

### 4. [프로비저닝 오작동 - Provisioning Failure Risk]

- **설명:** 시스템의 초기 설정 단계인 'Provisioning' 이 핵심 기능 중 하나입니다. 하지만 대규모 IoT 기기 설치 시, 한 번에 많은 수의 디바이스를 등록하는 과정에서 Core 서비스 (Discovery 등) 가 과부하를 겪거나 네트워크가 불안정하면 기기의 등록이 제대로 완료되지 않을 수 있습니다. 이로 인해 관리할 수 없는 '로스트 디바이스' 상태가 발생하여 보안상 취약점이 됩니다.
- **심각도:** 🟡 Medium / 🔴 High (대규모 배포 시)
- **발생 가능성:** 🟡 Medium
- **대응 방안:** 백엔드 서버의 확장성을 고려한 클러스터링을 설계합니다. Provisioning 프로세스는 분산 처리되거나, 배치 등록을 위한 큐 시스템을 도입하여 과부하를 방지하도록 최적화해야 합니다.

### 5. [서버 의존성 및 단일 실패점 - Single Point of Failure]

- **설명:** Core Framework 가 시스템의 중추 역할을 수행하므로, 이 레이어가 장애 상태에 빠지면 Discovery, Security 관리 등 모든 기능이 마비됩니다. 특히 'Resource Model & RESTful Interactions' 를 통해 모든 데이터 흐름이 중앙을 지나게 되는 경우입니다. 이는 고가용성 (HA) 을 요구하는 산업 환경에서는 치명적인 단일 실패점이 될 수 있습니다.
- **심각도:** 🔴 High / 🟡 Medium
- **발생 가능성:** 🔴 Low/🟢 Low (적절한 설계 시 최소화 가능하지만 리스크는 존재)
- **대응 방안:** Core Framework 가 분산형 아키텍처를 따르도록 하여, 서버 중 하나라도 중단되더라도 다른 인스턴스가 기능을 유지하도록 합니다. 또한, 디바이스와 직접 통신하여 필요한 최소한의 기능만 제공하는 엣지 모드 (Edge Mode) 설정을 고려합니다.