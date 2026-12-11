# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: 표준화된 IoT 참조 아키텍처 기반 구축 결정 | ISO/IEC 및 TTA 표준 준수 적용

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 해당 시스템은 `Pre-production`부터 `Post-production`에 이르는 농업 공급망의 전 과정(생산, 유통, 소비자)을 아우릅니다. <br>시스템 하단 `Network provider` 계층과 중간 정보 저장소(`Agricultural information repository`)를 통해 생산자(농부/축산), 서비스 제공자(컨설턴트), 그리고 최종 소비자의 데이터를 연결해야 합니다.<br><br>다양한 농업 센서, IoT 디바이스, 그리고 유통망 시스템 간의 원활한 상호운용성을 확보하지 못하면 `Food traceability` (식품 추적성) 와 `Demand forecasting` 등 핵심 기능이 불가능하며, 공급망의 단절로 이어질 수 있습니다. 문서에 언급된 ISO/IEC 30141:2024 및 TTA 표준들은 이러한 공통 언어와 재사용 가능한 설계가 필수적입니다. |
| **결정(Decision)** | 시스템 하부 네트워크 및 데이터 통신 계층(`Network provider`)에서 국제 기준인 **[ISO/IEC 30141]** 또는 국내 TTA의 IoT 상호운용성 표준을 채택합니다.<br>또한, `Agricultural producer`와 `Service provider` 간의 서비스 제공 시 **oneM2M** 기반 API 명세를 사용하며, 데이터 수집 및 전송 시 ITU-T X.1352 보안 가이드라인에 맞는 암호화를 적용하여 공급망 전체의 신뢰성을 확보합니다. |
| **근거(Rationale)** | 1. 문서에서 강조된 **[ISO/IEC 30141:2024]**는 IoT 시스템 구축을 위한 공통 용어와 업계 모범 사례를 제공하므로, 다양한 하드웨어(센서) 가 제조사 간에 호환성을 갖출 수 있게 합니다.<br>2. 공급망(`Supply chain`)은 농업생산자에서 유통소비자로 이어지는 장기적인 과정으로, 각 단계 (`Production stage`, `Post-production stage`)마다 서로 다른 기술 스택이 있을 경우 데이터 연속성이 깨질 위험 (Data Silo) 이 있습니다.<br>3. **`Food traceability`(식품 추적성)** 기능은 공급망의 모든 링크에서 동일한 데이터를 참조해야 하므로 표준화된 인터페이스 없이는 불가능합니다. |
| **