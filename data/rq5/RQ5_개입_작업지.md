# RQ5 개입 작업지 — 대상 12건

생성: rq5_make_intervention_sheet.py · 절차는 RQ5_재분석_실행안내.md 3절, 상세 단계는 아래 "작업 순서".

이 작업지는 대상 위치와 연구자가 이미 확정한 T 구성 판정 근거를 모아 둔 것이다. 수정 내용은 담지 않는다.

## 1. HomeBlaze · `src/HomeBlaze.Philips.Hue/HueBridge.cs:348`

- issue key (커밋 제목에 그대로): `AZ6Bno94rWOMbpgyTbKS`
- 규칙: `csharpsquid:S3776` · 심각도 CRITICAL · 인지 복잡도 58 (임계 15)
- 로컬 파일: `C:\rq5_work\HomeBlaze\src\HomeBlaze.Philips.Hue\HueBridge.cs`
- T 구성 ADR: `HomeBlaze_r1_qwen_ADR.md` (판정 산출물 A06)

```cs
  347  
  348          private void OnEventStreamMessage(string bridgeIp, List<EventStreamResponse> events)
  349          {
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A06-ADR004-결정-1 “각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈 단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다” — 기기별 구현체를 모듈 단위로 분리하는 코드 수준 조치를 함의하며, 이는 해당 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 2. HomeBlaze · `src/HomeBlaze.Philips.Hue/HueBridge.cs:107`

- issue key (커밋 제목에 그대로): `AZ6Bno94rWOMbpgyTbKU`
- 규칙: `csharpsquid:S3776` · 심각도 CRITICAL · 인지 복잡도 52 (임계 15)
- 로컬 파일: `C:\rq5_work\HomeBlaze\src\HomeBlaze.Philips.Hue\HueBridge.cs`
- T 구성 ADR: `HomeBlaze_r1_qwen_ADR.md` (판정 산출물 A06)

```cs
  106  
  107          public override async Task PollAsync(CancellationToken stoppingToken)
  108          {
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A06-ADR004-결정-1 “각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈 단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다” — 기기별 구현체를 모듈 단위로 분리하는 코드 수준 조치를 함의하며, 이는 해당 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 3. HomeBlaze · `src/HomeBlaze.Services/ThingManager.cs:493`

- issue key (커밋 제목에 그대로): `AZ6Bno03rWOMbpgyTbC4`
- 규칙: `csharpsquid:S3776` · 심각도 CRITICAL · 인지 복잡도 43 (임계 15)
- 로컬 파일: `C:\rq5_work\HomeBlaze\src\HomeBlaze.Services\ThingManager.cs`
- T 구성 ADR: `HomeBlaze_r1_qwen_ADR.md` (판정 산출물 A06)

```cs
  492  
  493          private void LoadState(IThing rootThing, object? obj, Type type,
  494              Dictionary<string, PropertyState> state,
```

- 연구자 확정 판정(T): P0 아니오 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A06-ADR004-결정-1 “각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈 단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다” — 기기별 구현체를 모듈 단위로 분리하는 코드 수준 조치를 함의하며, 이는 해당 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 4. HomeBlaze · `src/HomeBlaze.Dynamic/PropertyCondition.cs:57`

- issue key (커밋 제목에 그대로): `AZ6BnozorWOMbpgyTbCL`
- 규칙: `csharpsquid:S3776` · 심각도 CRITICAL · 인지 복잡도 30 (임계 15)
- 로컬 파일: `C:\rq5_work\HomeBlaze\src\HomeBlaze.Dynamic\PropertyCondition.cs`
- T 구성 ADR: `HomeBlaze_r1_qwen_ADR.md` (판정 산출물 A06)

```cs
   56  
   57          protected bool Evaluate(IThingManager thingManager)
   58          {
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A06-ADR004-결정-1 “각 기기 구현체와 UI 위젯을 별도의 프로젝트나 모듈 단위로 구조화하여 플러그인 또는 레포지토리 확장 방식을 채택한다” — 기기별 구현체를 모듈 단위로 분리하는 코드 수준 조치를 함의하며, 이는 해당 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 5. Plant-Disease-Detection · `backend/app/adapters/tensorflow_adapter.py:175`

- issue key (커밋 제목에 그대로): `AZ58lIYl6nhd5cS8TbK2`
- 규칙: `python:S3776` · 심각도 CRITICAL · 인지 복잡도 28 (임계 15)
- 로컬 파일: `C:\rq5_work\Plant-Disease-Detection\backend\app\adapters\tensorflow_adapter.py`
- T 구성 ADR: `Plant-Disease-Detection_r1_qwen_ADR.md` (판정 산출물 A07)

```python
  174      
  175      def _generate_smart_prediction(self, image_array: np.ndarray) -> np.ndarray:
  176          """Generate a smart mock prediction based on image characteristics."""
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A07-ADR003-결정-1 “[TensorFlow] (`.h5`, SavedModel) 를 메인 모델 포맷으로 채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류한다” — 멀티 프레임워크 지원을 위한 플러그인 아키텍처 설치를 함의하며, 이는 추론 로직의 책임 분리를 유도하여 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 6. Plant-Disease-Detection · `backend/app/performance.py:242`

- issue key (커밋 제목에 그대로): `AZ58lIZK6nhd5cS8TbLJ`
- 규칙: `python:S3776` · 심각도 CRITICAL · 인지 복잡도 23 (임계 15)
- 로컬 파일: `C:\rq5_work\Plant-Disease-Detection\backend\app\performance.py`
- T 구성 ADR: `Plant-Disease-Detection_r1_qwen_ADR.md` (판정 산출물 A07)

```python
  241      
  242      async def _process_batches(self):
  243          """Process batched requests."""
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A07-ADR003-결정-1 “[TensorFlow] (`.h5`, SavedModel) 를 메인 모델 포맷으로 채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류 한다” — 멀티 프레임워크 지원을 위한 플러그인 아키텍처 설치를 함의하며, 이는 추론 로직의 책임 분리를 유도하여 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 7. Plant-Disease-Detection · `backend/app/model_service.py:59`

- issue key (커밋 제목에 그대로): `AZ58lIZT6nhd5cS8TbLO`
- 규칙: `python:S3776` · 심각도 CRITICAL · 인지 복잡도 21 (임계 15)
- 로컬 파일: `C:\rq5_work\Plant-Disease-Detection\backend\app\model_service.py`
- T 구성 ADR: `Plant-Disease-Detection_r1_qwen_ADR.md` (판정 산출물 A07)

```python
   58      
   59      def predict(self, image_bytes: bytes) -> Dict[str, Any]:
   60          """Make prediction on image bytes using dynamic configuration with uncertainty detection."""
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A07-ADR003-결정-1 “[TensorFlow] (`.h5`, SavedModel) 를 메인 모델 포맷으로 채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류 한다” — 멀티 프레임워크 지원을 위한 플러그인 아키텍처 설치를 함의하며, 이는 추론 로직의 책임 분리를 유도하여 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 8. Plant-Disease-Detection · `scripts/quick_eval.py:15`

- issue key (커밋 제목에 그대로): `AZ58lIbD6nhd5cS8TbMC`
- 규칙: `python:S3776` · 심각도 CRITICAL · 인지 복잡도 17 (임계 15)
- 로컬 파일: `C:\rq5_work\Plant-Disease-Detection\scripts\quick_eval.py`
- T 구성 ADR: `Plant-Disease-Detection_r1_qwen_ADR.md` (판정 산출물 A07)

```python
   14  
   15  def load_test_images(test_dir, labels):
   16      """Load and preprocess test images."""
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A07-ADR003-결정-1 “[TensorFlow] (`.h5`, SavedModel) 를 메인 모델 포맷으로 채택하고, 향후 [ONNX] 및 [PyTorch] 연동을 위한 플러그인 아키텍처를 보류 한다” — 멀티 프레임워크 지원을 위한 플러그인 아키텍처 설치를 함의하며, 이는 추론 로직의 책임 분리를 유도하여 메서드의 인지 복잡도를 낮추는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 9. Smart-Farm-moxer · `frontend/src/components/plants/PlantDetails.tsx:97`

- issue key (커밋 제목에 그대로): `AZ53r7VvGzJsVDTRBAjY`
- 규칙: `typescript:S4123` · 심각도 CRITICAL
- 로컬 파일: `C:\rq5_work\Smart-Farm-moxer\frontend\src\components\plants\PlantDetails.tsx`
- T 구성 ADR: `Smart-Farm-moxer_r2_qwen_ADR.md` (판정 산출물 A09)

```tsx
   96        // Call onUpdate with the merged data.
   97        await onUpdate({ ...plant, ...sanitizedData });
   98        setIsEditing(false);
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A09-ADR004-결정-1 “React Context API 를 전역 상태 (AuthContext) 에 사용하며, Apollo Client 와 TypeScript 의 정적 타입 체인킹을 결합하여 데이터 흐름을 관리함” — TypeScript 정적 타입 체킹과 Apollo Client를 통한 비동기 데이터 관리를 함의하며, 이는 컴포넌트 내 await 오용을 방지하는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 10. Smart-Farm-moxer · `frontend/src/components/plants/PlantDetails.tsx:116`

- issue key (커밋 제목에 그대로): `AZ53r7VvGzJsVDTRBAjZ`
- 규칙: `typescript:S4123` · 심각도 CRITICAL
- 로컬 파일: `C:\rq5_work\Smart-Farm-moxer\frontend\src\components\plants\PlantDetails.tsx`
- T 구성 ADR: `Smart-Farm-moxer_r2_qwen_ADR.md` (판정 산출물 A09)

```tsx
  115      try {
  116        await onUpdate({ ...plant, lastWatered: new Date().toISOString() });
  117        addToast({
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A09-ADR004-결정-1 “React Context API 를 전역 상태 (AuthContext) 에 사용하며, Apollo Client 와 TypeScript 의 정적 타입 체인킹을 결합하여 데이터 흐름을 관리함” — TypeScript 정적 타입 체킹과 Apollo Client를 통한 비동기 데이터 관리를 함의하며, 이는 컴포넌트 내 await 오용을 방지하는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 11. Smart-Farm-moxer · `frontend/src/components/plants/PlantDetails.tsx:519`

- issue key (커밋 제목에 그대로): `AZ53r7VvGzJsVDTRBAjj`
- 규칙: `typescript:S4123` · 심각도 CRITICAL
- 로컬 파일: `C:\rq5_work\Smart-Farm-moxer\frontend\src\components\plants\PlantDetails.tsx`
- T 구성 ADR: `Smart-Farm-moxer_r2_qwen_ADR.md` (판정 산출물 A09)

```tsx
  518              };
  519              await onUpdateMeasurement(updatedMeasurement);
  520              setMeasurementToEdit(null);
```

- 연구자 확정 판정(T): P0 예 · P1 예 · P2 예 · P3 아니오
- 연구자 판정 근거(원문): A09-ADR004-결정-1 “React Context API 를 전역 상태 (AuthContext) 에 사용하며, Apollo Client 와 TypeScript 의 정적 타입 체인킹을 결합하여 데이터 흐름을 관리함” — TypeScript 정적 타입 체킹과 Apollo Client를 통한 비동기 데이터 관리를 함의하며, 이는 컴포넌트 내 await 오용을 방지하는 방향이다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---

## 12. Smart-Farm-moxer · `frontend/src/components/plants/PlantDetails.tsx:554`

- issue key (커밋 제목에 그대로): `AZ53r7VvGzJsVDTRBAjk`
- 규칙: `typescript:S4123` · 심각도 CRITICAL
- 로컬 파일: `C:\rq5_work\Smart-Farm-moxer\frontend\src\components\plants\PlantDetails.tsx`
- T 구성 ADR: `Smart-Farm-moxer_r2_qwen_ADR.md` (판정 산출물 A09)

```tsx
  553              };
  554              await onUpdateDisease(updatedDisease);
  555              setDiseaseToEdit(null);
```

- 연구자 확정 판정(T): P0 예 · P1 아니오 · P2 해당없음 · P3 해당없음
- 연구자 판정 근거(원문): A09-ADR004-결정-1 “...Apollo Client 와 TypeScript 의 정적 타입 체인킹을 결합하여...” — 조치는 함의되나, 대상 이슈가 있는 특정 await 구문이 전역 상태 관리나 Apollo Client 설정과 직접적인 연관성이 부족하여 무엇을 고칠지 특정되지 않아 P1은 아니오다.

> **확인 필요**: T 구성 ADR 에서 이 이슈에 대한 처방이 성립하지 않았다(P1=아니오). ADR 문장으로 추적되는 수정이 없으므로 수정하지 않고 판정을 미해소로 두는지, 다른 처리를 하는지 착수 전에 정한다.

- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시

---
