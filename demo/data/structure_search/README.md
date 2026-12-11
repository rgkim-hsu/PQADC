# 구조 검색(SAREF4AGRI SPARQL) 비교 실험 자료 (2026-11-22, 사후 탐색)

논문 제3장 제5절 2항이 설계한 구조적 검색 계층을 실험 원본 파이프라인은 수행하지 않았다(검색은 벡터 + BM25).
이 폴더는 그 계층을 따로 구현해 주입 유무를 비교하기 위한 자료이며, 시연 화면과 판정 로직은 바꾸지 않는다.

| 파일 | 내용 |
|---|---|
| `structure_search.py` | 어휘 사전으로 개체를 인식하고 클래스별 SPARQL 4종(owl:Restriction, subClassOf, domain, range)을 질의해 제약 섹션을 만든다. rdflib 필요 |
| `saref4agri_v1.1.2.ttl` | ETSI TS 103 410-6 V1.1.2 배포 파일(참고문헌 [023]과 같은 파일) |
| `constraint_sections_65.json` | RQ2 대상 65건의 보조 텍스트에 대해 미리 만든 제약 섹션. 실험 PC에는 rdflib를 설치하지 않고 이 파일을 쓴다 |
| `..\..\scripts\exp_structure_search.py` | 같은 문서, 같은 seed로 A(현행)와 B(제약 섹션 추가)를 생성해 로컬 신호와 규칙 판정을 기록한다. 결과는 `runs_exp\` |

실행(실험 PC, 시연 폴더에서): `python scripts\exp_structure_search.py --docs 10 --reps 3 --model qwen`
생성 60회, 약 50분. 중단한 뒤 `--out <같은 폴더>`로 다시 실행하면 이어서 한다.
