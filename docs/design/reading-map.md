# 읽기 지도: 질문 하나가 지나가는 길

[README](../../README.md) › [설계](README.md)

목표: 질문 하나가 API에 들어와서 답(필요하면 낮은 신뢰도 경고와 함께)으로 나갈 때까지의 경로를 내 손으로 따라가고, 내 말로 설명할 수 있게 되는 것. 각 단계의 설명은 [검색과 신뢰도 판정](retrieval-and-trust.md)에, 왜 그렇게 정했는지는 [결정 기록](../decisions.md)에 있습니다.

규칙
- 정거장마다 **적힌 함수만** 읽습니다. 나머지는 지금 몰라도 됩니다. 줄 번호 대신 함수 이름으로 적었으니, 파일을 열고 이름으로 찾으세요(코드가 바뀌어도 이 지도가 틀어지지 않게).
- 질문에 대한 답은 **코드를 보고, AI 없이** 노트에 먼저 적습니다. 막히면 그 줄을 디버거로 멈춰 보고, 그래도 막히면 그때 "내 답이 맞는지" 물어보세요.
- 정거장마다 흐름도를 한 칸씩 직접 그려 나갑니다. 마지막에 그림 한 장이 남아야 합니다.

---

## 0. 추적하는 방법 (돈 안 드는 것부터)

**무료: 테스트에 멈춤점 걸기.** 테스트는 가짜 Claude와 가짜 벡터 DB([tests/claude_fake.py](../../tests/claude_fake.py), [tests/test_orchestrator.py](../../tests/test_orchestrator.py))를 쓰기 때문에 API 비용이 들지 않습니다.

1. 보고 싶은 줄 위에 `breakpoint()`를 한 줄 넣습니다. 예: [orchestrator.py](../../src/legal_agentic_rag/orchestrator.py)의 `LegalOrchestrator._retrieve` 첫 줄
2. 실행:

```bash
.venv/Scripts/python -m pytest tests/test_orchestrator.py -k answers_only -s
```

3. 멈추면 `p state`, `n`(다음 줄), `s`(함수 안으로), `c`(계속)로 돌아다닙니다.
4. 끝나면 `breakpoint()`를 꼭 지웁니다.

**유료: 실제 서버로 한 번.** API 서버를 띄워 질문하면 질문 하나에 OpenAI 임베딩과 Claude 호출이 여러 번 나갑니다. 무료 추적을 끝낸 뒤 비교용으로 한두 번만 해 보세요. 응답의 `trajectory`와 `timings`를 보면 어떤 단계를 지났는지 나옵니다.

---

## 1. 입구: API

- [main.py](../../src/legal_agentic_rag/main.py): `query`(`POST /query`), `_services`, `_answer`, `_record`, `_attached`(올린 문서의 번호를 가리고 길이를 자름. 문서는 `LegalOrchestrator.query_events`의 `document`로 답변 지시문과 숫자 검사에만 가고 감사 로그에는 글자 수만 남음, D-68)

질문
1. `_services`에 `@lru_cache`가 붙어 있습니다. 없으면 요청마다 무슨 일이 생길까요?
2. OpenAI 키가 없으면 몇 번 상태 코드가 나가나요? 왜 500이 아니라 그 번호일까요?
3. 이 시스템에서 OpenAI가 하는 일과 Claude가 하는 일을 한 줄씩 적어 보세요. 근거가 된 줄은?
4. 답이 나간 뒤 기록은 어디에 남나요? 기록에 무엇이 들어가나요?

## 2. 전체 지도: 워크플로 그래프

- [orchestrator.py](../../src/legal_agentic_rag/orchestrator.py): `LegalOrchestrator._build_workflow`, `LegalOrchestrator._route`, `LegalOrchestrator.query_events`

질문
1. 노드 4개(`retrieve`, `assess`, `web_search`, `answer`)와 START·END, 화살표를 종이에 그리세요. **이 그림이 이후 모든 정거장의 지도입니다.**
2. `assess → web_search → assess`는 고리입니다. 무한히 돌지 않게 막는 것은 무엇인가요?
3. 웹 검색은 기본값이 켜져 있나요, 꺼져 있나요? ([config.py](../../src/legal_agentic_rag/config.py)에서 찾아보세요)
4. `_route`가 고를 수 있는 끝은 몇 가지인가요? 점수가 기준보다 낮으면 어디로 가나요?
5. "에이전트"라고 부를 만한 판단은 이 그래프의 어디에 있나요? LLM이 경로를 정하나요, 코드가 정하나요?

## 3. 질문 바꿔 쓰기와 임베딩

- [orchestrator.py](../../src/legal_agentic_rag/orchestrator.py): `LegalOrchestrator._retrieve` 앞부분, `LegalOrchestrator.__init__`의 주석
- [rewrite.py](../../src/legal_agentic_rag/rewrite.py): 모듈 설명, `rewrite.PROMPT`, `rewrite.interpret`

질문
1. 왜 일상 질문을 그대로 검색하면 법조문을 놓칠까요? 모듈 설명의 예시를 내 말로 바꿔 설명해 보세요.
2. 바꿔 쓰기와 임베딩을 왜 동시에 돌리나요? `__init__`에서 OpenAI 클라이언트를 미리 건드리는 주석은 어떤 버그를 막고 있나요?
3. 바꿔 쓰기가 실패하면 시스템은 멈추나요? 어느 줄이 그것을 정하나요?
4. 모델이 낸 `articles`(조문 추측)와 `laws`(법령 이름)는 틀릴 수 있습니다. 시스템은 이걸 그대로 믿나요? 어디서 걸러지나요? (5·6번 정거장에서 다시 확인)

## 4. 검색: 결과 묶음 여덟 가지

- [retrieval.py](../../src/legal_agentic_rag/retrieval.py): `retrieval.retrieve`, `retrieval.split_search`, `retrieval.cap_per_group`, `retrieval.find_scoped_articles`, `Retrieval` 클래스
- [qdrant_store.py](../../src/legal_agentic_rag/qdrant_store.py): `QdrantVectorStore.search_by_vector`

질문
1. `Retrieval`에 담기는 결과 종류 여덟 가지(`article_results`, `guessed_results`, `scoped_results`, `web_results`, `title_results`, `vector_results`, `reworded_results`, `graph_results`)마다 "어디서 왔는지"를 한 줄씩 적어 보세요.
2. 한 번에 top_k를 검색하지 않고 법령·판례·행정규칙처럼 묶음별로 나눠 검색하는 이유는 무엇일까요? 조례는 언제만 찾나요?
3. `retrieve`는 바꿔 쓴 질문으로 찾은 결과의 거리를 **원래 질문 기준으로 다시 잽니다.** 이걸 안 하면 6번 정거장의 점수가 어떻게 틀어질까요?
4. `reworded_results`(바꿔 쓴 질문의 판례)는 왜 다시 재지 않고 따로 두나요? 점수 계산에 들어가나요?
5. 지식 그래프(`KnowledgeGraph.expand`)는 검색 결과에 무엇을 더하나요?
6. 질문에 "민법 제750조"처럼 조문을 직접 쓰면 어떤 묶음에 들어가고, 그게 왜 특별한가요?

## 5. 읽는 모델: 근거 확인

- [verify.py](../../src/legal_agentic_rag/verify.py): 모듈 설명, `verify.PROMPT`, `verify.excerpt`, `verify.quoted_in`, `verify.verify`
- [retrieval.py](../../src/legal_agentic_rag/retrieval.py): `Retrieval.for_reading`
- [orchestrator.py](../../src/legal_agentic_rag/orchestrator.py): `LegalOrchestrator._assess`

질문
1. 유사도 점수가 있는데 왜 모델에게 원문을 한 번 더 읽히나요?
2. 모델에게 근거 번호만 고르게 하지 않고 **원문 문장을 그대로 인용**하게 한 이유는? 인용이 진짜인지는 누가 확인하나요?
3. `MAX_SOURCES = 10`을 3으로 줄이면 무엇이 좋아지고 무엇이 나빠질까요? `for_reading`이 읽는 순서를 정하는 이유는?
4. 긴 조문은 500자에서 자르지 않고 어떻게 줄이나요(`excerpt`)? 왜 그렇게 바꿨을까요?
5. 사건 흐름(9번 정거장)에서는 이 모델에게 무엇이 더 주어지나요? 왜 필요했나요?
6. 모델 호출이 두 번 다 실패하면 무슨 일이 생기나요? 6번 정거장의 어느 줄과 이어지나요?

## 6. 신뢰도 점수: 확신 있게 답할 수 있나

- [trust.py](../../src/legal_agentic_rag/trust.py): 모듈 설명(**이 파일은 설명부터 천천히 읽으세요**), 맨 위 상수(`trust.WEIGHTS`, `trust.CONFIRMED_FLOOR` …), `trust.assess_trust`, `trust.off_scope`

질문
1. 손으로 계산해 보세요. 조문 직접 언급 없음, 가장 가까운 추측 조문 거리 0.62, 가장 가까운 검색 결과 거리 0.40(법률), 같은 묶음에서 가장 먼 결과 거리 0.46, 읽는 모델 확인 결과 없음(실행은 됨). 점수는? 답에 낮은 신뢰도 경고가 붙을까요?
2. 같은 조건에서 읽는 모델이 추측 조문 하나를 인용으로 확인했다면 점수는 어떻게 바뀌나요? 어느 줄 때문인가요?
3. 가중치 0.4 / 0.2 / 0.2 / 0.2와 기준 0.45는 어디서 왔나요? 그 과정을 다시 돌려 볼 수 있는 스크립트는? (`scripts/` 안에서 찾기)
4. 평가 세트에 맞춰 정한 숫자입니다. 평가 세트에 없는 종류의 질문이 들어오면 어떤 위험이 있을까요?
5. 다른 지역의 조례를 근거로 쳐 주지 않는 규칙(`off_scope`)은 어떤 실제 실패에서 나왔나요? ([결정 기록](../decisions.md)에서 찾기)

## 7. 답 쓰기와 사후 검사

- [orchestrator.py](../../src/legal_agentic_rag/orchestrator.py): `orchestrator.select_sources`, `LegalOrchestrator._answer`
- [prompts.py](../../src/legal_agentic_rag/prompts.py): `prompts.source_heading`, `prompts.answer_prompt`와 `prompts.ANSWER_LAYOUT`(프롬프트 문장을 소리 내 읽어 보세요), `prompts.strip_internal_marks`
- [answer_writer.py](../../src/legal_agentic_rag/answer_writer.py): `answer_writer.write_checked`(쓰기 → 검사 → 다시 쓰기 → 문장 빼기)
- [answer_check.py](../../src/legal_agentic_rag/answer_check.py): `answer_check.check_articles`, `answer_check.drop_sentences`

질문
1. 근거를 전부 주지 않고 "확인된 것 + 4개 + 판례 몇 건"만 주는 이유는? 그 숫자를 정한 근거는 어디에 적혀 있나요?
2. 판례 근거의 이름에 법원·선고일·사건번호를 붙이는 이유는(`source_heading`)?
3. 답을 쓴 뒤 검사가 세 가지 돕니다. 각각 무엇을 잡나요? (`check_articles`, `contradicted_rules`, `check_numbers`)
4. 검사에 걸리면 다시 쓰기는 몇 번까지 하나요? 그래도 걸리면 문장은 어떻게 되나요?
5. 문장 절반 넘게 근거가 확인되지 않으면 어떻게 되나요? 점수와 `label`은 어떻게 바뀌나요?
6. 답 속 `[1]` 같은 출처 번호는 프롬프트의 번호와 화면의 번호가 다릅니다. 어느 줄이 그 둘을 이어 주나요?

## 8. 출구: 화면에 보내는 결과

- [orchestrator.py](../../src/legal_agentic_rag/orchestrator.py): `LegalOrchestrator._result`, `LegalOrchestrator._low_confidence_action`
- 화면 쪽: [web/src/api.ts](../../web/src/api.ts), [web/src/components/TrustBand.tsx](../../web/src/components/TrustBand.tsx), [web/src/components/LowConfidence.tsx](../../web/src/components/LowConfidence.tsx)

질문
1. 점수가 기준보다 낮을 때 사용자는 무엇을 받나요? `low_confidence`, `warnings`, `message`, `suggested_action`은 각각 어떤 내용인가요?
2. 화면의 신뢰도 띠는 결과의 어느 필드를 읽나요? 왜 점수를 바로 보여 주지 않을까요?

## 9. 곁길: 내 사건 상담 흐름 (`/case`)

- [main.py](../../src/legal_agentic_rag/main.py): `case_turn_stream`(`POST /case/stream`)
- [case.py](../../src/legal_agentic_rag/case.py): `case.advance`, `case.next_step`, `case._answer_case`
- [plan.py](../../src/legal_agentic_rag/plan.py): `plan.make_plan`, 그리고 쟁점 하나(예: [issues/deposit_return.py](../../src/legal_agentic_rag/issues/deposit_return.py)의 `rule`, `pushbacks`, `drafts`)

질문
1. 사건의 쟁점(해고, 보증금 등)은 키워드가 정하나요, 모델이 정하나요? 둘 다라면 순서는?
2. "판단(규칙)" 줄은 **코드**가 계산하나요, **모델**이 쓰나요? 왜 그렇게 나눴을까요?
3. 서버는 사건을 저장하지 않는다고 적혀 있습니다. 그럼 대화가 이어질 때 사건 정보는 어디에 있나요?
4. "상대가 이렇게 말하면" 카드(`pushback.py`)는 답변 모델에 들어가나요? 왜 그렇게 했을까요?
5. 예전에 상가와 주택 임대차가 섞인 문제가 있었습니다. 이 흐름에서 그런 혼동이 끼어들 수 있는 지점을 두 군데 찾아보세요.

---

## 마지막 점검

위 정거장을 다 돌았다면 아래 질문에 AI 없이 답해 보세요. 막히는 질문이 곧 다시 읽을 곳입니다.

1. 내가 그린 흐름도 한 장으로 시스템 전체를 3분 안에 설명할 수 있나요?
2. "왜 그냥 벡터 검색만 하지 않았나요?"
3. "신뢰도 점수는 어떻게 정했고, 맞는지 어떻게 확인했나요? 왜 점수가 낮아도 답하나요?"
4. "환각(근거 없는 조문·숫자)은 어떻게 막나요? 막지 못하는 경우는?"
5. [config.py](../../src/legal_agentic_rag/config.py)에서, 값이 잘못돼도 **에러 없이 품질만 조용히 떨어지는** 설정을 세 개 찾아보세요. 지시를 잘못 내려 프로젝트가 꼬였다면 대개 이런 곳입니다.
6. 직접 바꿔 보기: `trust_threshold`를 0.45에서 0.6으로 올리면 무엇이 달라질지 **먼저 예측해서 적고**, 테스트나 평가 스크립트로 확인해 보세요.
