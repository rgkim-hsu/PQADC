# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: 계층적 프레임워크 구조 도입 및 산업별 프로필 채택

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 다양한 통신 프로토콜과 하드웨어 환경이 혼재한 IoT 생태계에서, 기기 간 상호운용성과 호환성을 확보하면서도 특정 업계의 요구사항 (예: Industrial 자동화, Consumer 가전 등) 을 모두 충족해야 합니다. 또한 관련 표준 문서에 명시된 것처럼 국제적 안전 기준(ITU-T X.1352 등) 과 국내 TTA 가이드라인을 준수하는 것이 중요합니다.<br><br>시스템이 직면한 핵심 아키텍처적 과제는 단일 프로토콜만 사용하지 않고 이질적인 기술 (Wi-Fi, Bluetooth, Zigbee 등) 을 통합하되, 이를 위한 공통 언어와 관리 메커니즘(Core Framework) 을 어떻게 정의할 것인가입니다. |
| **결정(Decision)** | Open Connectivity Foundation (OCF) 의 개념적 프레임워크를 기반으로 합니다.<br>1. **프로필 계층 (Profiles):** 시스템 요구사항에 따라 Consumer, Enterprise 등 다양한 산업용 'Profile'을 선택하거나 조합하여 정의합니다.<br>2. **핵심 프레임워크 계층 (Core Framework):** Discovery, Provisioning, Comms 기능을 포함하는 공통 레이어를 구축하며, 이에는 'Security, Identity & Permissions'가 최하단에 배치됩니다.<br>3. **자원 모델 및 데이터:** Resource Model 과 RESTful Interactions 를 표준화하여 사용하며, oneIoTa Data Models 을 활용합니다.<br>4. **통신 계층 (Transports):** Wi-Fi, Bluetooth LE, Zigbee 등 다양한 물리 레이어를 투명하게 지원하도록 설계합니다. |
| **근거(Rationale)** | 1. 이미지에서 보듯 OCF 프레임워크는 위에서 아래로 Profile -> Core Framework -> Transport 의 명확한 계층을 가지고 있어 유지보수가 용이하고 확장성이 뛰어납니다.<br>2. 'Security, Identity & Permissions'가 하단에 고정되어 있으므로 각 응용 프로그램 (Consumer 등) 에 따라 개발 부담 없이 동일한 보안 정책을 적용할 수 있습니다.<br>3. 문서에서 언급된 ISO/IEC 30141 등의 표준처럼 공통 참조 아키텍처를 사용하는 것이 기술의 장기적 생존성과 생태계 확대에 유리합니다.<br>4. 다양한 Transport 를 지원하므로 사용자가 네트워크 환경 (가정, 공장 등) 에 따라 최적화된 통신 방식을 선택할 수 있어 유연성이 보장됩니다. |
| **결과(Consequences)** | - <strong>(긍정적)</strong>: 여러 산업군에서 동일한 기술 스택을 활용할 경우 생태계 확장이 가속화되고 상호 운용성이 크게 개선될 것입니다.<br>- <strong>(부정적)</strong> : Core Framework 의 구현이 복잡해질 수 있으며, Security 레이어를 관리하는 데 추가적인 리소스가 필요할 수 있습니다. |
| **트레이드오프(Trade-offs)** | - **유연성 vs 복잡성**: 다양한 Profile 을 지원하면 요구사항을 잘 맞출 수 있지만 (Flexibility), 이들을 모두 유지하고 버전 관리를 해야 하므로 아키텍처가 무거워질 수 있습니다.<br>- **보안 강화 vs 성능/비용**: 강력한 인증 및 권한 부여 레이어는 보안을 높여주지만, 저전력/IoT 기기에는 오버헤드가 될 수 있어 경량화된 보안 프로토콜 선정이 필수적입니다. |

---

## ⚠️ 잠재적 위험 분석

### 1. [보안 취약점: 인증 및 권한 부여 관리 실패]
- **설명:** OCF 프레임워크의 하단에 위치한 `Security, Identity & Permissions` 레이어가 제대로 구현되거나 제네릭 (Generic) 으로 처리될 경우, 민감한 Industrial 데이터나 Consumer 개인정보가 무단으로 접근받을 수 있습니다. 특히 관련 문서에서 언급된 ETSI EN 303 645 같은 유럽 보안 기준이나 ITU-T X.1352 와도 맞지 않을 위험이 있습니다.
- **심각도:** 🔴 High
- **발생 가능성:** 🟡 Medium (구현 시나리오에 따라 다름)
- **대응 방안:** 핵심 프레임워크 구현 단계부터 최소 권한 원칙(Principle of Least Privilege) 을 준수하는 인증 서버를 강제적으로 도입합니다. OCF 스펙에서 정의된 Security 프로토콜을 외부 툴킷 없이 직접 구현하지 않고 검증된 라이브러리만 사용합니다.

### 2. [호환성 문제: 비표준 Transport 레이어 혼입]
- **설명:** 이미지 하단에 있는 Wi-Fi, Bluetooth 등 다양한 `Transports` 를 지원해야 하지만, 제3 자 벤더가 OCF 표준에 완벽히 adherent 하지 않은 프로토콜 버전을 사용하거나, 커스텀 헤더를 추가하는 경우 시스템 연동에서 충돌이 발생할 수 있습니다. 이는 스마트팜 같은 복잡한 환경 (TTA 규격 준수 등) 에서 치명적일 수 있습니다.
- **심각도:** 🟡 Medium
- **발생 가능성:** 🔴 High (다양한 하드웨어 사용 시 필연적이지는 않지만 매우 가능함)
- **대응 방안:** Transport 레이어 연결 전에 반드시 OCF 표준 준수 여부(Conformance Statement) 를 검증하는 테스트 프로세스를 마련합니다. 비표준 인터페이스가 노출되지 않도록 게이트웨이 층에서 필터링 기능을 구현합니다.

### 3. [프로파일 복잡도 증가: 산업별 요구사항 충돌]
- **설명:** 이미지 상단의 `Profiles` 섹션에는 Consumer, Enterprise, Industrial 등 다양한 카테고리가 있습니다. 한 시스템에 너무 많은 Profile 이 동시에 적용되거나, 서로 다른 표준 (예: Matter 와 OCF) 이 병행될 경우 설정 관리의 난이도가 급증하고 논리적 충돌이 발생할 수 있습니다.
- **심각도:** 🟡 Medium
- **발생 가능성:** 🔴 High (규모가 커질수록 발생 확률 증가)
- **대응 방안:** Profile 간의 계층 구조를 명확히 정의한 후, 'Profile Composition' 정책으로 어떤 기능이 활성화될지 관리 가능한 레거시를 구축합니다. 특정 기능군을 위해 별도의 Microservice 를 분리하는 Modular 아키텍처 적용 고려.

### 4. [네트워크 불안정성: 이질적 네트워크 환경 연동]
- **설명:** `Transports`에 다양한 기술 (Wi-Fi, Zigbee, BLE 등) 이 포함됩니다. 이러한 이질적인 네트워크들이 서로 연결되는 엣지 노드에서 지연(Latency) 이 발생할 수 있으며, 특히 Industrial용 프로파일처럼 실시간 제어가 필요한 환경에서는 통신 불안정이 직접적인 장비 고장으로 이어질 수도 있습니다.
- **심각도:** 🟡 Medium
- **발생 가능성:** 🟢 Low (유연한 네트워크 설계 시 저감 가능)
- **대응 방안:** 각 Transport 의 QoS(Quality of Service) 설정을 아키텍처 수준에서 통합 관리합니다. 지연 시간이 중요한 트래픽에는 전용 VLAN 또는 우선 순위 처리를 적용하는 등 네트워킹 레이어의 격리 (Segmentation) 를 고려합니다.

### 5. [데이터 프라이버시 위협: 과도한 데이터 수집]
- **설명:** `Resource Model & RESTful Interactions` 을 통해 다양한 리소스를 제어하고 데이터를 교환하게 됩니다. 만약 설계 단계에서 Data Models(oneIoTa 등) 을 제대로 정의하지 않고 무분별하게 센서 데이터를 노출하거나, 권한 없이 Device 정보를 조회할 경우 (Discovery 기능 남용), 개인정보 보호법 위반 등의 법적/윤리적 문제가 발생할 수 있습니다.
- **심각도:** 🔴 High
- **발생 가능성:** 🟡 Medium (개발자 실수 또는 보안 인식 부족 시)
- **대응 방안:** Privacy by Design 접근법을 적용하여 Discovery 기능을 통해 노출되는 최소한의 데이터만 허용하도록 설정합니다. 관련 표준 문서에 명시된 대로, 민감 정보의 암호화와 익명화 처리를 Core Framework 구현 단계에서 강제로 포함시킵니다.