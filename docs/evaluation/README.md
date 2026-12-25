# 평가

[README](../../README.md) › 평가

무엇을 어떤 질문으로 재는지, 어떻게 돌리는지, 지금 결과가 어떤지를 모은 곳입니다. **최종 수치는 처음 보는 질문으로 만든 잠근 평가셋에서만 냅니다**([D-50](../decisions.md#평가)). 새 평가셋의 정답은 공식 기관 자료(법령 원문, 대한법률구조공단 상담 답변 등)에서 가져오고, 우리 규칙에서 만든 정답은 기록용으로만 씁니다. **지금 수치는 모두 AI 채점이고 사람 검수 전입니다**([사람 검수](#사람-검수)).

## 한눈에 보기

| 재는 것 | 평가셋 | 명령 | 지금 결과 |
| --- | --- | --- | --- |
| 답변 속 법적 주장 (**지금 기준**) | `heldout_v2.jsonl` 중 앞 80문항 (잠금, 공단 40 + AI 40) | `compare_baselines.py` → `regrade_claims.py` | [2026-11-25](../updates/2026-11-25-heldout-v2-cross-model.md): GPT·Gemini·Claude 세 모델 모두 우리 방식의 정답 비율이 같은 모델 단독보다 15~37%p 높고 오답도 적음. Claude는 91.1% 대 54.1%. [2026-11-26 검정](../updates/2026-11-26-significance.md): 정답률 차이는 세 모델 모두 유의(보정 p < 0.001), 오답 감소는 GPT·Claude만 유의. [2026-12-08](../updates/2026-12-08-judge-check.md): 두 번째 채점 모델로는 오답 감소가 유의하지 않고 보류 문항마다 틀린 주장 1~4개로 뒤집혀, 두 번째 채점 모델 기준으로는 정답률 향상만 확인됨. [2026-12-08 확증 검정](../updates/2026-12-08-confirmatory-81-100.md)(사전 등록 81~100번, solar-pro4): 세 모델 합산 정답률 향상과 오답 감소 모두 유의. 앞선 [2026-11-19](../updates/2026-11-19-cross-model-eval.md)(`heldout_v1` 30문항)도 18~35%p |
| 답변 전체 채점 | `heldout_v1.jsonl` 38문항 (잠금) | `evaluate_trust.py --rewrite --verify --answer` → `compare_baselines.py --judge-model` | [2026-11-10](../updates/2026-11-10-claude-heldout.md): 원문 채점 31/31 맞음. 다만 가장 가벼운 채점자(Flash Lite)라 후했을 수 있음. 주장 단위로 다시 보니 오답 5~6개가 나옴. [2026-11-13](../updates/2026-11-13-rubric-and-contract-baseline.md) 100점 채점은 85.3 대 88.4로 차이 없고 법적 사실 점수만 18.0 대 15.6 |
| 실제 상담 질문 | [KLAC 비교셋](klac.md) 중 158문항 | `grade_klac.py`, `grade_klac_standalone.py`, `compare_klac_grades.py` | [2026-11-12](../updates/klac-model-comparison-2026-11-12.md): 평균 3.36 대 Claude 단독 3.32로 무승부, 결론이 틀린 1점 답은 9 대 17. 고칠 때 보지 않은 133문항에서는 나아지지 않음 |
| 계약서 점검 | `contract_official_v1.jsonl` 9문항 | `evaluate_contract.py`, `compare_contract_baseline.py` | [2026-11-19](../updates/2026-11-19-cross-model-eval.md#3-계약서-점검-평가-9건--3회): 우리 방식 27/27(Claude·Gemini), 24/27(GPT). Claude 단독 9/27, Gemini 단독 26/27 |
| 사건 처리 (H3) | `case_scenarios.jsonl` 36개 | `evaluate_scenarios.py` | [아래](#사건-시나리오-채점-h3). Claude로는 아직 다시 재지 않음 |
| 검색 품질 | `legal_eval_v1.jsonl` 187문항 | `evaluate_retrieval.py` | [평가셋 설명](datasets.md#측정) |

명령은 모두 `python scripts\<이름>`으로 프로젝트 루트에서 실행합니다. 결과 보고서는 `data/eval/reports/`에 쌓이고, 지우지 않습니다. **API를 부르는 명령은 돌리기 전에 예상 금액을 알리고 승인을 받습니다**([로드맵 0장](../ROADMAP.md#0-작업-규칙-모든-작업-공통)). 비용 상한은 `--max-cost-krw`(`evaluate_trust.py`, `compare_baselines.py`, `regrade_claims.py`, `evaluate_contract.py`, `compare_contract_baseline.py`)와 `--max-usd`(`grade_klac.py`, `grade_klac_standalone.py`)로 겁니다.

## "답함"과 "보류"의 뜻

2026-11-11부터 서비스는 답을 보류하지 않습니다. 점수가 기준값(0.45) 미만이면 "신뢰도가 낮은 답변" 경고를 붙여 답합니다([D-26](../decisions.md#근거-확인과-신뢰도)). 그런데 평가 보고서와 노트에는 옛 이름이 남아 있습니다.

- `evaluate_trust.py` 보고서의 `answered_when_found`, `answered_when_missed`, `unanswerable_withheld`, `gate0`와 노트의 "답함·보류·답 안 함"은 **점수가 기준값 이상인지 미만인지**를 뜻합니다. 화면에서는 기준값 미만인 답도 경고와 함께 나갑니다.
- `evaluate_trust.py --answer`는 12-08 전에는 기준값 이상인 문항에만 답을 써서, 그 보고서와 비교 채점의 "진흥 보류" 문항은 서비스라면 경고와 함께 답했을 문항입니다(대응쌍에서 빠짐). 12-08부터는 모든 문항에 답을 쓰고 기준값 미만 답에 `low_confidence`를 붙입니다.
- `grade_klac.py`는 모든 답을 채점합니다. 2026-11-12 비교에서 우리 서비스의 보류가 0인 이유입니다.
- 비교 대상(같은 모델 단독)의 "보류"는 모델이 스스로 "답할 수 없음"이라고 쓴 진짜 보류입니다.

## 문서

| 문서 | 내용 |
| --- | --- |
| [평가셋](datasets.md) | `data/eval/`의 파일, 구성, 필드, 검색·신뢰도 측정 방법 |
| [KLAC 비교셋](klac.md) | 대한법률구조공단 상담 사례 300문항: 출처·이용 조건, 모델 채점과 사람 채점 방법 |
| [정답을 놓치고도 답한 22개 분석](missed-but-answered.md) | 신뢰도 점수가 틀린 답을 통과시킨 원인 (2026-10 기록) |
| [초기 평가 기록](history.md) | 2026-10 GPT 시절 수치: 신뢰도 단계별 개선, 기준값·신호 분석, 사건 시나리오, GPT 비교 |
| [업데이트](../updates/README.md) | 측정할 때마다 남긴 날짜별 노트 |
| [결정 기록](../decisions.md#평가) | 채점 방식·잠근 평가셋·비교 대상을 왜 이렇게 정했나 |

## 스크립트

| 무엇 | 스크립트 | API 비용 |
| --- | --- | --- |
| 신뢰도·답변 (평가셋 질문에 검색·근거 확인·답변까지) | `evaluate_trust.py` | `--rewrite`, `--verify`, `--answer`면 있음 |
| 같은 모델 단독과 비교, 전체 채점 | `compare_baselines.py` (`--model`로 다른 모델, `--judge-model`로 채점) | 있음 |
| 답변 속 법적 주장을 원문과 대조 (채점 기본 `solar-pro4`, [D-53](../decisions.md#평가)) | `regrade_claims.py` | 있음 |
| 주장 채점 보고서로 진흥 대 단독 차이 검정 (질문 단위 짝 순열·부트스트랩, [D-67](../decisions.md#평가)) | `significance_claims.py` | 없음 |
| 신뢰도 보고서와 채점 보고서를 이어 정확도·AUC | `grade_report.py` | 없음 |
| 검색 hit@k·MRR | `evaluate_retrieval.py` | 질문 임베딩(첫 실행만) |
| KLAC: 우리 서비스 답 채점 / Claude 단독 답 채점 / 두 결과 비교 | `grade_klac.py` / `grade_klac_standalone.py` / `compare_klac_grades.py` | 있음 / 있음 / 없음 |
| 계약서 점검 (기본 `contract_official_v1.jsonl`) / Claude 단독과 비교 | `evaluate_contract.py` / `compare_contract_baseline.py` | 있음 |
| 사건 시나리오 (H3) | `evaluate_scenarios.py` | 있음 |
| 평가셋 만들기·점검 | `build_eval_set.py`, `build_klac_eval.py`, `build_contract_eval.py`, `check_answer_key_sources.py`, `independent_answer_key.py` | [평가셋](datasets.md) 참고 |
| API 키 확인 | `check_claude.py`, `check_timely.py` | 아주 작은 호출 한두 번 |

새 평가 스크립트는 이미 있는 것을 가져다 씁니다. JSONL 읽기·모델 호출 캐시·시각을 붙인 보고서는 `src/legal_agentic_rag/eval/runs.py`, 가격표와 비용 계산은 `src/legal_agentic_rag/eval/cost.py`, KLAC 채점 기준·채점 파일은 `src/legal_agentic_rag/eval/klac.py`에 있습니다. 캐시 키(`runs.cache_key`)를 만드는 재료나 순서를 바꾸면 `data/processed/eval_cache/`에 쌓인 답을 모두 다시 사게 되므로 바꾸지 않습니다(`tests/test_eval_cache_keys.py`가 검사).

## 최신 결과

- **답변 속 법적 주장 (2026-11-16, 11-19, 11-25):** 잠근 평가셋 30문항의 답에서 법적 주장을 뽑아 근거 원문만 보고 정답·오답·판정 불가로 가렸습니다. 11-16에는 Claude로 우리 방식 312개 중 오답 5개, Claude 단독 315개 중 오답 26개였습니다([평가 보고서](../capstone/assessment-report-2026-11-16.md)). 11-19에 같은 방법을 GPT·Gemini·Claude로 다시 했고, 세 모델 모두 우리 방식의 정답 비율이 높았습니다([업데이트](../updates/2026-11-19-cross-model-eval.md)). 11-25에 새 잠금셋 `heldout_v2`의 80문항으로 다시 재도 세 모델 모두 같은 방향이었고, 우리 방식이 답한 질문만 남겨도 차이가 거의 같았습니다([업데이트](../updates/2026-11-25-heldout-v2-cross-model.md)).
  - 11-16 채점에 쓴 스크립트는 저장소에 없고, `regrade_claims.py`는 그 뒤 다시 만든 것입니다. 채점 모델이 달라(11-19는 `solar-pro4`) 오답 수가 11-16과 다릅니다(Claude 단독 26 → 18).
- **답변 전체 채점 (2026-11-10, 11-13):** 원문 채점(`compare.GROUNDED_JUDGE_PROMPT`)으로 우리 답 31개 모두 "맞음"이었지만, 채점자가 가장 가벼운 무료 모델이라 후했을 수 있습니다. 같은 답을 100점으로 다시 채점하면 전체 점수는 차이가 없고 법적 사실 점수만 우리가 높았습니다.
- **실제 상담 질문 (2026-11-12):** 공단 질문 158개를 1~6점으로 채점했습니다. 평균은 Claude 단독과 같고, 결론이 틀린 답은 절반입니다. 고친 뒤 오른 점수는 거의 모두 고칠 때 본 25문항에서 나왔습니다([업데이트](../updates/klac-model-comparison-2026-11-12.md#10-고친-서비스로-158문항-전체-다시-채점)).
- **계약서 점검:** 첫 측정(2026-11-10)은 찾아야 할 14건 모두 찾고 잘못 찾은 것 0건([업데이트](../updates/2026-11-10-contract-check.md)), Claude 단독과 비교(11-13)는 27/27 대 7/27, 모델별(11-19)은 위 표와 같습니다. 11개 항목 중 4개는 공식 사례가 없어 아직 재지 못했습니다.
- **초기 기록 (2026-10, GPT 시절):** 일상어 질문 165개로 단계별 개선을 잰 표, 기준값 0.45를 고른 이유, 신호별 변별력은 [초기 평가 기록](history.md)에 있습니다.

## 사건 시나리오 채점 (H3)

기획안 v3의 가설 H3("사건을 올바르게 처리한다")을 재는 채점기입니다. 시나리오는 `data/eval/case_scenarios.jsonl`에 있습니다. 해고 6, 임금 체불 5, 퇴직금 4, 보증금 반환 9, 계약 갱신 6, 빌려준 돈 2, 과태료·행정처분 2, 가게 임대차(쟁점 없음) 2, 모두 36개입니다. 기록된 결과는 처음 30개(앞의 다섯 쟁점)로 잰 것입니다.

시나리오마다 들어 있는 것:
- **첫 메시지:** 일부 사실이 빠져 있습니다. 예: "일한 지 3개월쯤 됐어요"에는 입사일이 없습니다.
- **실제 사실:** 에이전트가 물으면 가상의 사용자가 이 값으로 답합니다. 시나리오에 없는 사실을 물으면 "모르겠어요"라고 답합니다.
- **꼭 알려야 할 일:** 예: 노동위원회 구제신청, 임차권등기명령.
- **틀린 주장:** 예: 4명 이하 사업장에 구제신청을 안내하는 것.
- **기한:** 예: 2027-01-16.

```bash
python scripts\evaluate_scenarios.py
```

기본 비교 대상은 우리(`ours`), 같은 모델에 첫 메시지만 준 경우(`claude`), 실제 사실을 모두 적어 준 경우(`claude_facts`)입니다. 도구를 준 에이전트(법령 MCP 대용) 비교 대상은 Claude로 다시 재지 않은 채 2026-11-21에 지웠습니다([D-58](../decisions.md#리팩터링-2026-11-21)).

채점 방법과 단계별 결과(GPT 시절 채점, 도구를 준 GPT 에이전트와의 비교, "30/30을 그대로 믿으면 안 되는 이유")는 [초기 평가 기록](history.md#사건-시나리오-채점-결과-h3)에 있습니다. 같은 질문을 GPT 단독·GPT+웹 검색과 비교한 점검 1 기록도 [같은 문서](history.md#gpt와의-비교-점검-1)에 있습니다.

## 사람 검수

지금 수치는 모두 AI가 채점했습니다. 잠근 평가셋의 모범 답안도 사람 검수 전입니다(`heldout_v1.jsonl`의 `reviewed: false`). 발표·보고서에 수치를 확정해 쓰려면 일부를 사람이 다시 채점해 AI 채점과 얼마나 맞는지 보여야 합니다. 할 때는 아래 규칙을 따릅니다.

- **따로, 가리고:** 채점자는 2명 이상이 서로 보거나 상의하지 않고 따로 채점합니다. 어느 방식의 답인지 가리고 출처 번호(`[1]`)를 지운 답을 줍니다(`compare.blind`).
- **같은 기준:** 비교할 AI 채점자와 같은 기준을 씁니다. 원문 채점이면 `compare.GROUNDED_JUDGE_PROMPT`, 모범 답안만 보는 예전 방식이면 `compare.JUDGE_PROMPT`, KLAC는 1~6점 `klac.JUDGE_SYSTEM`입니다.
- **판정(verdict):** `correct`는 질문의 핵심에 모범 답안과 같은 결론으로 답함, `partial`은 결론은 맞지만 중요한 요건·예외가 빠졌거나 일부만 답함, `wrong`은 결론이 다르거나 질문에 답하지 못함. 길이나 형식으로 점수를 올리지 않습니다.
- **틀린 법적 사실(false_claim):** 법령 이름·조문 번호·기간·금액·요건 같은 구체적인 법적 사실을 하나라도 틀리게 단정했으면 `true`. 결론이 맞아도 `true`일 수 있습니다. 확인해도 확실하지 않으면 `false`로 두고 메모에 `불확실:`을 씁니다.
- **메모 머리말:** 모범 답안이 현행 법과 다르면 `모범답안 오류:`로 시작해 어느 조문과 어떻게 다른지 적고, 판정은 현행 법 기준으로 매깁니다. 판단하기 어려우면 `불확실:`로 시작합니다.
- **집계:** 사람끼리 일치율과 Cohen's kappa를 먼저 봅니다. **kappa 0.6 이상**이면 기준이 공유된 것이고, 낮으면 어긋난 행을 같이 보고 합의합니다. 그다음 합의한 사람 판정과 AI 판정의 일치율·kappa, AI가 방식별로 후했는지 짰는지, `모범답안 오류:` 행을 넣었을 때와 뺐을 때를 함께 적습니다.
- **보고:** 일치도가 높으면 일치도와 함께 AI 채점 수치를 쓰고, 낮으면 사람 판정 수치를 함께 쓰고 나머지는 "AI 채점 기준"이라고 밝힙니다.

준비된 표본은 `docs/capstone/data/judge_check_sample.csv`(답변 40개, 방식을 가림)와 정답지 `docs/capstone/data/judge_check_key.csv`(채점이 끝날 때까지 열지 않음)입니다. 2026-10-17 GPT 시절 보고서에서 예전 방식(gpt-4o, `compare.JUDGE_PROMPT`)과 비교하려고 뽑은 것이라, 지금 방식(원문 채점, 주장 단위 채점)과 비교하려면 새 보고서에서 다시 뽑아야 합니다. KLAC 사람 채점은 1~5점 비슷한 정도로 매기므로([KLAC 비교셋](klac.md#사람-채점)), AI의 1~6점과 맞춰 볼 기준은 아직 없습니다([로드맵](../ROADMAP.md#7-열린-결정과-검수)).
