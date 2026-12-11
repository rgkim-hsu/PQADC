# RQ5 개입 커밋 검토본 (Claude 작성, 연구자 승인 대기)

작성 2026-10-05 · 대상 rq5/intervention (기준 rq5/baseline) · 모든 커밋에 Co-Authored-By: Claude 표기

승인 전에는 푸시하지 않는다. 각 커밋은 사전 등록 issue key 를 제목에 담고, 본문에 ADR 근거 문장(연구자 판정 근거와 동일)·변경 내용·확인 결과를 적었다.

## HomeBlaze

### RQ5 AZ6Bno94rWOMbpgyTbKS: HueBridge.OnEventStreamMessage 기기 리소스 유형별 처리 분리 (A06-ADR004-결정-1)

```
ADR 근거: A06-ADR004-결정-1 "각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈
단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다"

변경: 이벤트 스트림 처리 메서드 안에 if/else if 로 이어져 있던 기기 리소스
유형별(button, light, grouped_light, motion, temperature, light_level,
device_power) 처리 블록을 유형별 private 메서드 7개로 분리하고, 원 메서드는
유형에 따라 해당 메서드를 호출하는 switch 만 남겼다. 각 블록의 본문은 들여쓰기
외에 변경하지 않았으며, 비어 있던 scene/else 분기는 동작이 없으므로 제거했다.
동작은 동일하다.

대상: csharpsquid:S3776 (Cognitive Complexity 58), HueBridge.cs:348
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ6Bno94rWOMbpgyTbKU: HueBridge.PollAsync 기기 유형별 생성·갱신 처리 분리 (A06-ADR004-결정-1)

```
ADR 근거: A06-ADR004-결정-1 "각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈
단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다"

변경: 폴링 메서드 안의 CreateOrUpdate 에 람다로 들어 있던 기기 유형별(전구,
모션 센서, 버튼, 일반 기기) 갱신·생성 로직을 UpdateDevice / CreateDevice
메서드로 분리하고, 두 메서드가 쓰는 조회 결과 7종은 HueDeviceResources 레코드로
묶어 넘긴다. 분기 조건과 호출은 그대로이며 '<응답>.Data' 참조만
'resources.<항목>' 으로 바뀌었다. 동작은 동일하다.

대상: csharpsquid:S3776 (Cognitive Complexity 52), HueBridge.cs:107
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ6Bno03rWOMbpgyTbC4: ThingManager.LoadState 상태 속성 종류별 처리 분리 (A06-ADR004-결정-1)

```
ADR 근거: A06-ADR004-결정-1 "각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈
단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다"

변경: 상태 적재 메서드의 속성 반복문 안에 있던 두 처리 블록 — 상태 특성
([State]) 속성의 상태 생성과 상태 탐색([ScanForState]) 속성의 재귀 적재 — 을
LoadAttributedPropertyState / LoadScannedPropertyState 로 분리했다. 반복문
안에서 갱신되던 lastUpdated 는 ref 로 넘겨 이후 반복·재귀에 같은 값이 전달되도록
했고, null 검사가 끝난 StateAttribute 는 매개변수로 넘겨 nullable 흐름 분석을
유지했다. IStateProvider 처리 블록은 그대로 두었다. 동작은 동일하다.

대상: csharpsquid:S3776 (Cognitive Complexity 43), ThingManager.cs:493
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ6BnozorWOMbpgyTbCL: PropertyCondition.Evaluate 비교 연산자 해석 분리 (A06-ADR004-결정-1)

```
ADR 근거: A06-ADR004-결정-1 "각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈
단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다"

변경: 조건 평가 메서드 안에서 중첩 삼항 연산자 6단으로 비교 연산자를 식으로
바꾸던 부분을 BuildComparisonExpression 메서드로 분리하고, 같은 대응표를 switch
식으로 옮겼다. 연산자가 null 이거나 목록에 없으면 "false" 를 돌려주는 기존 동작을
유지한다. 동작은 동일하다.

대상: csharpsquid:S3776 (Cognitive Complexity 30), PropertyCondition.cs:57
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

변경 파일:

```
 src/HomeBlaze.Dynamic/PropertyCondition.cs |  29 +-
 src/HomeBlaze.Philips.Hue/HueBridge.cs     | 428 ++++++++++++++++-------------
 src/HomeBlaze.Services/ThingManager.cs     | 146 +++++-----
 3 files changed, 335 insertions(+), 268 deletions(-)
```

## Plant-Disease-Detection

### RQ5 AZ58lIYl6nhd5cS8TbK2: TensorFlowAdapter._generate_smart_prediction 클래스별 가중 규칙 분리 (A07-ADR003-결정-1)

```
ADR 근거: A07-ADR003-결정-1 "[TensorFlow] (.h5, SavedModel) 를 메인 모델 포맷으로
채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류한다"
(연구자 판정: 멀티 프레임워크 플러그인 구조를 함의하며 추론 로직의 책임 분리를 유도)

변경: 대체 예측 생성 메서드의 라벨 반복문 안에 있던 클래스별 확률 가중 규칙
(healthy 강화, 병해 강화, spot/blight/rust/scab 패턴)을 정적 메서드
_apply_label_bias 로 분리했다. 조건식과 곱셈 순서는 그대로이며 동작은 동일하다.

대상: python:S3776 (Cognitive Complexity 28), tensorflow_adapter.py:175
로컬 확인: py_compile 통과, complexipy 기준 28 → 7 (분리 메서드 15, 허용 범위)
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ58lIZK6nhd5cS8TbLJ: RequestBatcher._process_batches 수집·결과 전달·오류 전파 분리 (A07-ADR003-결정-1)

```
ADR 근거: A07-ADR003-결정-1 "[TensorFlow] (.h5, SavedModel) 를 메인 모델 포맷으로
채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류한다"
(연구자 판정: 멀티 프레임워크 플러그인 구조를 함의하며 추론 로직의 책임 분리를 유도)

변경: 배치 처리 루프에 함께 있던 세 책임 — 요청 수집, 결과 전달, 오류 전파 — 을
_collect_batch / _set_results / _set_exception 으로 분리했다. 수집은 호출자의
batch·futures 리스트에 그대로 채우므로, 수집 도중 예외가 나도 그때까지 모인
future 에 예외가 전파되는 기존 동작이 유지된다. 동작은 동일하다.

대상: python:S3776 (Cognitive Complexity 23), performance.py:242
로컬 확인: py_compile 통과, complexipy 기준 분리 후 5 (분리 메서드 4·3·3)
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ58lIZT6nhd5cS8TbLO: ModelService.predict 클래스별 결과 구성 분리 (A07-ADR003-결정-1)

```
ADR 근거: A07-ADR003-결정-1 "[TensorFlow] (.h5, SavedModel) 를 메인 모델 포맷으로
채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류한다"
(연구자 판정: 멀티 프레임워크 플러그인 구조를 함의하며 추론 로직의 책임 분리를 유도)

변경: 추론 메서드의 결과 반복문 안에서 클래스 설정·심각도 정보로 상세 예측 결과를
만들던 부분을 _build_prediction_result 로 분리했다. 필드 구성과 기본값(심각도 0,
#10B981, 빈 목록·문자열)은 그대로이며 동작은 동일하다.

대상: python:S3776 (Cognitive Complexity 21), model_service.py:59
로컬 확인: py_compile 통과
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ58lIbD6nhd5cS8TbMC: quick_eval.load_test_images 정답 라벨 추론 분리 (A07-ADR003-결정-1)

```
ADR 근거: A07-ADR003-결정-1 "[TensorFlow] (.h5, SavedModel) 를 메인 모델 포맷으로
채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류한다"
(연구자 판정: 멀티 프레임워크 플러그인 구조를 함의하며 추론 로직의 책임 분리를 유도)

변경: 평가 이미지 적재 함수 안에서 파일명으로 정답 라벨을 추론하던 반복문을
infer_label_from_filename 함수로 분리했다. 첫 일치 라벨을 돌려주고 없으면 None 을
돌려주는 기존 동작(break 후 None 기본값)과 같다.

대상: python:S3776 (Cognitive Complexity 17), quick_eval.py:15
로컬 확인: py_compile 통과, complexipy 기준 분리 후 10 (분리 함수 5)
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

변경 파일:

```
 backend/app/adapters/tensorflow_adapter.py | 43 +++++++++++++++-----------
 backend/app/model_service.py               | 46 +++++++++++++++-------------
 backend/app/performance.py                 | 48 +++++++++++++++++++-----------
 scripts/quick_eval.py                      | 13 ++++----
 4 files changed, 89 insertions(+), 61 deletions(-)
```

## Smart-Farm-moxer

### RQ5 AZ53r7VvGzJsVDTRBAjY AZ53r7VvGzJsVDTRBAjZ: PlantDetails onUpdate 기본값을 Promise 반환 함수로 (A09-ADR004-결정-1)

```
ADR 근거: A09-ADR004-결정-1 "React Context API 를 전역 상태 (AuthContext) 에
사용하며, Apollo Client 와 TypeScript 의 정적 타입 체인킹을 결합하여 데이터 흐름을
관리함" (연구자 판정: 정적 타입 체킹과 비동기 데이터 관리를 함의하며 컴포넌트 내
await 오용을 방지하는 방향)

변경: onUpdate 의 선언 타입은 (plantData) => Promise<void> 인데 기본값이 동기
함수 noop 이라 실제 타입이 void | Promise<void> 가 되어, 이를 await 하는 두 곳
(97행 handleSave, 116행 handleWaterPlant)이 함께 S4123 에 걸렸다. 같은 원인이므로
기본값만 async 빈 함수(asyncNoop)로 바꿔 두 이슈를 한 커밋으로 처리한다.
onUpdate 를 넘기지 않은 경우에도 await 결과는 undefined 로 같다.

대상: typescript:S4123 (CRITICAL) PlantDetails.tsx:97, :116 — 동일 원인 2건
로컬 확인: TypeScript 타입 검사기로 두 await 피연산자 타입이 void | Promise<void>
→ Promise<void> 로 바뀐 것 확인, tsc 오류 목록 변화 없음(기존 오류만 존재)
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

### RQ5 AZ53r7VvGzJsVDTRBAjj: onUpdateMeasurement 타입을 실제 비동기 처리기에 맞춰 Promise 반환으로 (A09-ADR004-결정-1)

```
ADR 근거: A09-ADR004-결정-1 "React Context API 를 전역 상태 (AuthContext) 에
사용하며, Apollo Client 와 TypeScript 의 정적 타입 체인킹을 결합하여 데이터 흐름을
관리함" (연구자 판정: 정적 타입 체킹과 비동기 데이터 관리를 함의하며 컴포넌트 내
await 오용을 방지하는 방향)

변경: 측정값 수정 처리기는 실제로 async 함수(MyPlants.handleUpdateMeasurement)가
전달되는데 PlantDetails·PlantDetailsModal 의 prop 타입이 (measurement) => void 로
선언되어 있어 519행의 await 가 비-Promise 값을 기다리는 것으로 판정되었다. 두
컴포넌트의 prop 타입을 Promise<void> 반환으로 고치고, PlantDetails 의 기본값을
asyncNoop 으로 바꿨다. 실행 동작은 같고 타입 선언만 실제 데이터 흐름과 일치시켰다.

대상: typescript:S4123 (CRITICAL) PlantDetails.tsx:519
로컬 확인: 타입 검사기로 await 피연산자 void → Promise<void> 확인, tsc 오류 목록 변화 없음
작성: Claude (LLM 보조 구현, RQ5 개입 실행 변경 2026-10-05), 연구자 검토·승인 후 반영

```

변경 파일:

```
 frontend/src/components/plants/PlantDetails.tsx      | 7 ++++---
 frontend/src/components/plants/PlantDetailsModal.tsx | 2 +-
 2 files changed, 5 insertions(+), 4 deletions(-)
```

