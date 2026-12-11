# vendor — 실험 스크립트 사본 (수정 금지)

Bot@re-view/2_CODE/scripts 의 원본을 바이트 그대로 복사한 것이다.
실험 PC에서 `botare_root` 가 잡히면 데모는 원본을 import 하고, 화면 상단 '엔진' 칩에
어느 파일을 썼는지와 SHA-256 앞 16자리를 표시한다. 원본이 없을 때만 이 사본을 쓴다.

| 파일 | SHA-256 (앞 16자리) | 역할 |
|---|---|---|
| replay_rq2.py | 748e957aa3038511 | PQADC 재생 (thresholds_for · replay_T · run_replay) |
| measure_signals.py | 0c541f86794a5ac6 | 운영 신호 Q·S 계측 |
| rule_validator.py | 951e184942e88636 | 의미 검증 규칙 엔진 (C·hard) |
| generate_rq5_b1_pool.py | b3f8ce3be45472ba | RQ5 생성 프롬프트(PROMPT)·seed 규칙(seed_for) — 탭 4가 그대로 import |
