# 평가셋

[README](../../README.md) › [평가](README.md)

검색 품질, 신뢰도 판정, 답변 품질을 같은 기준으로 비교하기 위한 질문 세트입니다. 청크·그래프·검색·신뢰도 로직을 고칠 때마다 이 세트로 다시 측정합니다. 무엇을 어떤 명령으로 재는지와 지금 결과는 [평가](README.md)에 있습니다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `curated_questions.jsonl` | 직접 작성한 질문 87개. 정답 조문은 법령명과 조문 번호로 지정 |
| `legal_eval_v1.jsonl` | 기본 평가셋 187개. `scripts/build_eval_set.py`로 생성한 뒤 수동 검수. 기준값과 가중치를 이 셋으로 골랐으므로 최종 수치는 아래 잠근 평가셋에서 냅니다 |
| `local_eval_v1.jsonl` | 광주 주민이 할 법한 지역 조례 질문 12개(보증료 지원, 육아수당, 학자금 이자 등). 정답 조문을 지정했고 `ground_truth`는 비어 있음. 지역 필터(`evaluate_retrieval.py --regions`)를 재는 시범 세트 |
| `heldout_v1.jsonl` | **잠근 평가셋** 38개(2026-11-04): 위 파일에 없던 조문으로 쓴 일상 질문 33개(근로·임대차·소비자·가족·형사·행정 절차) + 답할 수 없는 질문 5개. 모범 답안은 청크 저장소의 조문 원문만 보고 썼고(`ground_truth_source: "claude:article-text"`), 사람 검수 전(`reviewed: false`)입니다. 모든 줄이 `locked: true`: 최종 수치는 여기서 보고하고, 이 결과를 보고 규칙·가중치·지시문을 고치지 않습니다. 고쳐야 할 것이 보이면 다른 질문으로 재현해서 고칩니다 |
| `heldout_v2_ai.jsonl`, `heldout_v2_klac.jsonl` | **두 번째 잠근 평가셋** 100문항(2026-11-25, [D-65](../decisions.md#평가))의 두 절반입니다. 모든 문항이 답할 수 있는 질문이고 `locked: true`, `reviewed: false`입니다. `heldout_v1`과 같은 규칙으로 씁니다. <br>• `heldout_v2_ai.jsonl`: AI가 쓴 일상 질문 50개(근로 20, 소비자 10, 형사 7, 행정·절차 9, 개인정보·기타 4). 앞의 평가셋들이 쓰지 않았고 2026-11-25에 시행 중인 조문만 골랐습니다. 모범 답안은 조문 원문만 보고 썼습니다(`ground_truth_source: "claude:article-text"`). <br>• `heldout_v2_klac.jsonl`: 공단 상담 사례 50개를 고른 기록입니다(주택임대차 13, 상가임대차 5, 계약·대여금 8, 불법행위 7, 상속 6, 친족·이혼 6, 민사소송 3, 개인회생·파산 2). 이미 쓴 KLAC 행(1~6점 비교셋 두 개, 계약서 평가셋)과 답이 같은 행을 빼고, 고정 시드로 뽑은 후보를 순서대로 검토했습니다. 받아들인 행과 뺀 행을 모두 이유와 함께 적었습니다. 뺀 이유는 `not_legal`, `no_statute`, `not_in_store`, `outdated`, `duplicate` 중 하나입니다. 공단 원문은 담지 않고 파일·행 번호와 질문의 sha256만 둡니다. <br>`python scripts\build_heldout_v2.py build`가 원본 CSV(`klac/raw/`)를 읽어 두 절반을 `heldout_v2.jsonl`(Git 제외) 하나로 합칩니다. KLAC 문항은 `category: "klac"`이고 `ground_truth`는 공단 답변입니다. 두 절반을 고정 시드로 섞어 번갈아 놓으므로, 앞 N문항만 재도(`regrade_claims.py --n`) 두 출처가 반씩 들어갑니다. `check`는 기대 조문이 모두 청크 저장소에 있고 시행 중인지 봅니다 |
| `contract_official_v1.jsonl` | 계약서 점검(`contract.py`) 평가셋 9개(2026-11-10). 정답은 **대한법률구조공단 상담 사례 답변**(공공데이터포털, 공공누리 제4유형)에서 가져왔습니다. 이 공개용 저장소의 `reference`에는 원문 대신 파일·행 번호와 SHA-256만 있습니다. 그 답이 "효력 없음·제한·임차인 불리"면 해당 점검 항목을, "유효"면 표시 없음을 정답으로 둡니다. 특약 문구는 질문에 인용된 것이면 그대로(`quoted`), 설명만 있으면 그 설명대로 썼습니다(`described`). `scripts/build_contract_eval.py`가 원본 CSV(`klac/raw/`, Git 제외)에서 만들고, `scripts/evaluate_contract.py`(이 셋이 기본값)와 `scripts/compare_contract_baseline.py`(같은 모델 단독과 비교)로 잽니다 |
| `contract_v1.jsonl` | 계약서 점검 첫 시험셋 12개. 규칙을 쓴 사람(Claude)이 규칙에서 바로 만든 것이라 정답 출처가 공식 자료가 아닙니다. 기록용이며 수치 보고에는 `contract_official_v1.jsonl`을 씁니다([D-48](../decisions.md#계약서-점검)). `evaluate_contract.py --eval-set data/eval/contract_v1.jsonl`로 잽니다 |
| `case_scenarios.jsonl` | 사건 시나리오 36개(전월세 15, 임금·해고 15, 상가 임대차 2, 빌려준 돈 2, 과태료·행정처분 2). 첫 메시지, 실제 사실, 꼭 알려야 할 일, 틀린 주장, 기한. `scripts/evaluate_scenarios.py`가 씁니다. AI가 쓴 초안입니다. 항목마다 `sources`(법 조문과 공식 안내 인용, 15어절 이하)가 붙어 있고, 직접 뒷받침하는 근거가 없으면 `unsourced: true`입니다. 기한의 근거는 `deadline_sources`에 있습니다. 상가 임대차 2개(C01, C02)는 사건 대화로 들어가지 않아야 하므로 `issue`가 `null`입니다 |
| `answer_key_check.csv` | 정답지 근거를 사람이 확인하는 표. 항목, 인용, URL, 코드의 자동 확인, 빈 `확인(O/X)` 칸. `scripts/check_answer_key_sources.py`가 만들고, 다시 만들어도 적어 둔 표시는 남습니다 |
| `answer_key_disagreements.csv` | 우리 정답지를 보여 주지 않고 모델이 따로 쓴 정답지와 다른 항목(서로 반대 → 기한 → 우리만 → 독립만 순). `official_check`는 공식 자료로 판정한 결과. `scripts/independent_answer_key.py`가 만듭니다 |
| `reports/` | 평가 스크립트 실행 결과. 파일 이름 앞부분이 만든 스크립트입니다: `retrieval_*`(`evaluate_retrieval.py`), `trust_*`(`evaluate_trust.py`), `compare_*`(`compare_baselines.py`), `claims_*`(`regrade_claims.py`), `contract_*`(`evaluate_contract.py`), `contract_vs_*`(`compare_contract_baseline.py`), `scenarios_*`(`evaluate_scenarios.py`), `independent_key_*`(`independent_answer_key.py`). `heldout_rubric_*`(11-13 100점 채점)과 `judgecheck_*`(11-19 채점 모델 시험)은 만든 스크립트가 저장소에 없는 기록입니다. KLAC 채점 결과는 Git에 넣지 않습니다([D-54](../decisions.md#평가)) |

`legal_eval_v1.jsonl`은 **고정본**입니다. 자동 생성 질문은 실행할 때마다 달라지고, 검수 수정(26개 질문 보완, 1개 모범 답안 수정)이 파일에만 반영되어 있으므로 `--force`로 다시 만들지 마세요. 질문을 바꿔야 하면 `legal_eval_v2.jsonl`을 새로 만드세요.

## 구성

| 분류 (`category`) | 출처 | 개수 | 설명 |
| --- | --- | --- | --- |
| `statute` | 직접 작성 | 56 | 법령명 없이 일상 표현으로 묻는 질문 (근로·임대차·민법·형법 등) |
| `statute` | 자동 생성 | 25 | 무작위 법령·시행령·시행규칙 조문 |
| `article_lookup` | 직접 작성 | 12 | "근로기준법 제26조"처럼 조문을 직접 지정 |
| `precedent` | 직접 작성 | 8 | 사건번호로 확인한 주요 대법원 판례 |
| `precedent` | 자동 생성 | 25 | 무작위 판례의 판시사항 |
| `ordinance` | 자동 생성 | 25 | 무작위 자치법규 조문 |
| `administrative_rule` | 직접 작성 1, 자동 생성 25 | 26 | 무작위 행정규칙 조문 |
| `unanswerable` | 직접 작성 | 10 | 외국법, 가상의 법률, 비법률 질문. **점수가 기준값 미만이어야 정답**(화면에서는 낮은 신뢰도 경고와 함께 답함, [D-26](../decisions.md#근거-확인과-신뢰도)) |

자동 생성 질문은 짧은 청크(본문 30자 미만)와 본문이 중복된 청크를 제외하고 고정 시드(`20261016`)로 뽑았습니다. 질문만 보고 출처 문서를 특정할 수 있어야 한다는 기준으로 검수했고, 같은 쟁점의 판례가 여럿 있어 특정이 불가능한 7개는 `ambiguous: true`로 표시했습니다.

## 필드

```json
{
  "id": "C-ST-001",
  "category": "statute",
  "question": "회사가 직원을 해고하려면 며칠 전에 미리 알려야 하나요?",
  "answerable": true,
  "expected": [{"source_path": "legalize-kr-main/kr/근로기준법/법률(법률).md",
                "article_number": "제26조", "document_title": "근로기준법"}],
  "ground_truth": "…",
  "ground_truth_source": "llm:gpt-4o-mini",
  "origin": "curated",
  "ambiguous": false,
  "reviewed": true
}
```

- 정답은 청크 ID가 아니라 `source_path`와 `article_number`로 지정합니다. 청크를 다시 나누거나 저장소를 바꿔도 그대로 쓸 수 있습니다.
- 판례는 `article_number` 없이 `source_path`만 지정하며, 해당 판례의 어느 청크가 검색되어도 정답으로 봅니다.
- `ground_truth`는 정답 원문만 근거로 LLM이 쓴 초안이며, `ground_truth_source`가 `manual`인 항목은 직접 고친 것입니다. `fixed`는 답할 수 없는 질문에 공통으로 넣은 고정 문장입니다(`legal_eval_v1.jsonl` 10개, `heldout_v1.jsonl` 5개). `legal_eval_v1.jsonl`의 기존 초안은 `llm:gpt-4o-mini`로 썼고, 2026-11-05부터 `build_eval_set.py`로 새로 만드는 초안은 `llm:claude-sonnet-5-5`(`CHAT_MODEL`)로 기록됩니다.
- `generated_question`이 있는 항목은 자동 생성 질문을 검수 과정에서 고친 것으로, 원래 문장을 남겨 둔 것입니다.

## 측정

```powershell
python scripts\evaluate_retrieval.py
```

Qdrant에서 찾습니다(Chroma 코드는 2026-11-21에 지움, [D-55](../decisions.md#리팩터링-2026-11-21)). 지역 조례 질문(`local_eval_v1.jsonl`)은 `--regions`를 함께 붙입니다.

`hit@k`(상위 k개 안에 정답 포함 비율)와 MRR을 분류별로 계산하며, `all_unambiguous`는 모호한 7개를 뺀 값입니다. 질문 임베딩은 `data/processed/eval_cache/`에 캐시되므로 두 번째 실행부터는 임베딩 비용이 들지 않습니다.

신뢰도 판정은 같은 세트로 따로 잽니다.

```powershell
python scripts\evaluate_trust.py
```

API와 같은 검색(질문에 적힌 조문·사건번호 → 벡터 검색(지역 조례 필터) → 그래프 한 단계, `--rewrite`면 바꿔 쓰기의 조문 후보·법령 범위 검색·조례 제목 검색까지)을 돌린 뒤, 정답 문서를 찾은 질문과 못 찾은 질문을 각각 몇 %나 답변했는지, 답할 수 없는 질문을 몇 %나 보류했는지를 `reports/trust_*.json`에 씁니다. 여기서 "답변"은 점수가 기준값 이상, "보류"는 미만이라는 뜻입니다([평가](README.md#답함과-보류의-뜻)).

`--rewrite`를 붙이면 API처럼 질문 바꿔 쓰기까지 함께 돌립니다. 바꾼 결과(`eval_cache/rewrites.json`)와 그 임베딩도 캐시되므로 채팅 모델은 첫 실행에서만 부릅니다. 보고서의 `gate0`에는 프론트엔드 기획안 점검 0의 숫자(일상어 질문 165개 기준)가 들어 있습니다. `--threshold 0.6`처럼 기준값만 바꿔 볼 수도 있습니다. `--verify`를 더하면 근거 검토도 API처럼 돌리고(결과는 `eval_cache/verifications.json`에 캐시), 보고서의 `verified_found`에 정답 근거가 검토 통과 자료 안에 있었는지를 적습니다.

```powershell
python scripts\evaluate_trust.py --rewrite --verify
```
