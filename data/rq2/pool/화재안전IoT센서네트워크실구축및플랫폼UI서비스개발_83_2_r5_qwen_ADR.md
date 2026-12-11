# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: [OCF 계층형 상호운용성 프레임워크 도입]

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 다양한 산업 분야 (Consumer, Industrial 등) 와 이기종 통신 기술 (Wi-Fi, Bluetooth, Zigbee 등) 간에 원활한 데이터 교환이 필요함. 특히 'Industrial' 프로파일 강조와 같이 제조 및 공장 자동화 환경에서 디바이스 간의 연결성과 확장성이 요구됨.<br>다양한 하드웨어 생태계가 공존하므로 단일 아키텍처로 통일하는 것보다 표준화된 코어 기능과 외부 인터페이스를 분리하여 유연하게 설계해야 함. |
| **결정(Decision)** | OCF (Open Connectivity Foundation) 개념 프레임워크의 계층적 구조를 도입함.<br>1. 상단에는 산업별 요구사항을 반영한 다양한 'Profiles' (Consumer, Enterprise 등) 를 정의할 것임.<br>2. 하단에 공통된 Core Framework (Resource Model, RESTful Interactions, Discovery, Provisioning) 를 구축하여 모든 Profile 이 공유할 수 있는 기반을 마련함.<br>3. 가장 밑단은 통신 기술과 무관하게 표준화된 'Transports' 계층을 사용하여 물리적 연결성을 추상화함.<br>4. 각 레이어는 독립적으로 발전하되 상향 호환성을 유지하는 전략 채택. |
| **근거(Rationale)** | *   **유연성:** 비즈니스 로직 (Profile) 과 통신 기술 (Transport) 을 분리하여, 예를 들어 Wi-Fi 에서 Bluetooth 로 변경해도 코어 기능만 바꾸면 됨.<br>*   **재사용성:** Core Framework 내의 보안 및 발견 메커니즘은 모든 산업별 Profile 에서 재사용 가능하게 함.<br>*   **산업 표준 준수:** ISO/IEC 30141:2024 등 국제 참조 아키텍처 요구사항과 부합하며, OCF 는 IoT 생태계 내 상호운용성 강화를 입증한 사례임. |
| **결과(Consequences)** | *   **긍정적:** 시스템의 확장성과 유지보수성이 크게 향상됨.<br>*   **부정적/도전 과제:** 초기 통합 비용이 발생할 수 있으며, 다양한 프로토콜을 관리하는 코어 프레임워크가 복잡해질 위험 있음. 이를 위해 명확한 인터페이스 정의 (API Gateway 활용 등) 가 필수적이 됨.<br> |

---

## ⚠️ 잠재적 위험 분석

### 1. [서버 중심의 인증 취약점]
- **설명:** OCF 코어 프레임워크 내에서 'Security, Identity & Permissions' 계층이 존재하지만, 이 보안 레이어가 제대로 구현되지 않거나 약한 암호화가 사용될 경우 전체 네트워크 (Discovery 및 Comms 를 포함한) 가 해킹당할 수 있음. 특히 Industrial Profile 에서 중요한 실시간 제어가 이루어질 때 인증 정보가 유출되면 생산 공정이 조작될 위험이 큼.<br>- **심각도:** 🔴 High<br>- **발생 가능성:** 🟡 Medium |
- **대응 방안:** OCF 표준화된 Security Model 을 반드시 적용하여, 각 Resource 가 고유한 토큰이나 인증서를 발급받게 함. 또한 ETSI EN 303 645 와 같은 IoT 기기 사이버보안 요구사항을 준수하도록 설정하고, 정기적인 보안 감사 (Security Audit) 를 실시함.<br>- **심각도:** 🔴 High<br>- **발생 가능성:** 🟡 Medium |
- **대응 방안:** OCF Security Policy 모델에 따라 디바이스별 권한 분리 및 최소 권한 원칙 적용. <br><br>### 2. [네트워크 불안정으로 인한 지연 (Latency)]
- **설명:** 다양한 Transports (Bluetooth, Wi-Fi Direct 등) 를 사용하므로 네트워크 상태가 변동될 수 있음. 특히 Industrial 환경에서는 실시간으로 센서 데이터를 수집하고 제어 명령을 내려야 하는데, 무선 간섭이나 포화 상태에서 데이터 손실 또는 대역폭 확보 실패로 인해 시스템 지연이 발생할 수 있음.<br>- **심각도:** 🟡 Medium<br>- **발생 가능성:** 🔴 High |
- **대응 방안:** 중요한 실시간 제어 메시지는 MQTT QoS 2 로 전송하거나, 에지 디바이스에서 데이터 필터링을 수행하여 핵심 정보만 Cloud/WAN 으로 상향전송하는 방식을 채택. Wi-Fi 등 대역폭이 제한적인 환경에서는 CoAP 프로토콜의 경량화된 특성을 활용함.<br>- **심각도:** 🔴 High<br>- **발생 가능성:** 🟡 Medium |
- **대응 방안:** Discovery 및 Provisioning 단계에서 각 Resource 의 QoS 요구사항을 명확히 정의하고, 네트워크 부하 모니터링 도구를 통해 실시간 트래픽 관리.<br><br>### 3. [프로토콜 복잡성으로 인한 호환성 이슈]
- **설명:** 다양한 Transports (Zigbee, Ziglite 등) 와 RESTful Interactions 를 통합해야 하므로, 프로토콜 변환 과정이나 데이터 모델 매핑 시 발생할 수 있는 상호운용성 문제 발생 가능.<br>- **심각도:** 🟡 Medium<br>- **발생 가능성:** 🔴 High |
- **대응 방안:** oneM2M 및 ISO/IEC 표준과 같은 중재 계층 (Adoption Layer) 을 구축하여 프로토콜 간 데이터 변환 로직을 중앙화. OCF Data Model 이나 onetoTa Data Models 를 활용하여 데이터를 표준화된 형식으로 통일함.<br>- **심각도:** 🔴 High<br>- **발생 가능성:** 🟡 Medium |
- **대응 방안:** 개발 단계부터 시뮬레이션 (Digital Twin) 을 통해 다양한 Transport 환경에서의 동작 검증 및 통합 테스트 수행.<br><br>### 4. [프로필 의존성 증가로 인한 유지보수 부담]
- **설명:** Consumer, Enterprise 등 다른 산업별 Profiles(그림 상단 참조) 도 존재하므로 해당 분야의 변화에 따라 코어 프레임워크나 프로파일을 업데이트해야 함. 이로 인해 시스템 업그레이드 주기가 자주 돌아오거나 비용이 발생할 수 있음.<br>- **심각도:** 🟡 Medium<br>- **발생 가능성:** 🟢 Low |
- **대응 방안:** ADR 001 에서 언급한 대로 Core 와 Profile 을 분리하되, 버전 관리 체계 (Semantic Versioning) 를 엄격히 적용하여 Backward Compatibility를 확보. 새로운 기능 추가 시 기존 시스템과의 호환성을 먼저 검증함.<br>- **심각도:** 🔴 High<br>- **발생 가능성:** 🟡 Medium |
- **대응 방안:** 마이그레이션 계획 수립 및 자동화된 테스트 케이스 구축을 통해 업데이트 비용 최소화.<br><br>### 5. [모바일 네트워크 환경에서의 에너지 효율성 저하]
- **설명:** Industrial IoT 디바이스나 Consumer 기기는 배터리로 구동되는 경우가 많음. Wi-Fi, Bluetooth 등 다양한 Transport 계층이 동시에 활성화되면 전력 소모가 급증하여 배터리 수명 단축 가능성이 있음.<br>- **심각度:** 🟡 Medium<br>- **발생 가능성:** 🔴 High |
- **대응 방안:** OCF 프레임워크의 'Resource Model' 에 따라 필요 없는 프로토콜 (Transport) 은 디바이스 레이블에 의해 사용하지 않도록 설정. Bluetooth Low Energy(BLE), LoRaWAN 등 저전력 Transport 를 활용하거나, Sleep/Wake 사이클을 최적화함.<br>- **심각도:** 🔴 High<br>- **발생 가능성:** 🟢 Medium |
- **대응 방안:** 에너지 프로파일을 고려한 디바이스 설계 및 효율적인 스케줄링 (Discovery 시 대기 모드 유지 등) 적용.