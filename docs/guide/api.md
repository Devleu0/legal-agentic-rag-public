# API

[README](../../README.md) › [설치와 실행](setup.md) · [데이터 준비](data.md) · **API**

실행 중인 API의 자동 문서는 `http://127.0.0.1:8000/docs`에 있습니다. 실행 방법은 [설치와 실행](setup.md#3-실행)을 보세요. 경로는 모두 `src/legal_agentic_rag/main.py`에 있습니다.

## 사용자 API

**제한** 칸의 경로는 모델을 부르므로 `QUERY_RATE_LIMIT_PER_MINUTE`를 설정하면 클라이언트 IP당 분당 요청 수를 합쳐 셉니다(넘으면 `429`, [외부에 열 때](setup.md#외부에-열-때)).

| 경로 | 제한 | 하는 일 |
| --- | --- | --- |
| `POST /query` | 제한 | 질문 하나에 답합니다. `question`(2~4,000자), 선택 `top_k`(기본 5), 선택 `home`(화면에서 정한 사는 곳, 예: "광주광역시 북구": 지역 질문을 그 지역 조례에서 찾음), 선택 `document`(올린 문서의 글, 최대 30,000자)와 `document_files`(문서 수, 0~3). 응답은 [아래](#query-응답)에 있습니다. |
| `POST /case` | 제한 | 사건 대화 한 턴. 응답은 [아래](#case-응답)에 있습니다. 서버는 사건을 저장하지 않습니다([D-32](../decisions.md#사건-처리)). |
| `POST /case/stream` | 제한 | `POST /case`를 서버 전송 이벤트(SSE)로 돌려줍니다. 화면은 이 경로를 씁니다. 이벤트는 [아래](#case-응답)에 있습니다. |
| `POST /document/read` | 제한 | 문서 사진·스캔본의 글을 읽습니다. `images`(1~5개, 각 `media_type`은 `image/png`·`image/jpeg`·`image/webp`, `data`는 5MB 이하 base64)를 받아 Claude 시각(`llm.read_image`)으로 옮겨 적고, 번호를 가려 `{"text", "truncated"}`를 돌려줍니다. 형식·크기·개수가 맞지 않으면 `422`. 이미지와 글을 저장하지 않고 감사 로그에도 남기지 않습니다([D-68](../decisions.md#화면)). PDF·글 파일은 화면이 브라우저에서 읽으므로 이 경로를 거치지 않습니다. |
| `POST /summarize` | 제한 | 화면에 있는 답변을 쉬운 말로 줄입니다. `answer`(필수), `question`(선택)을 받아 `{"summary", "dropped"}`를 돌려줍니다. `dropped`는 답변에 없는 숫자가 들어 있어 뺀 문장 수입니다([D-46](../decisions.md#화면)). 검색하지 않고 감사 로그에 남기지 않습니다. |
| `POST /contract/check` | 제한 | 주택 임대차 계약서 점검. `text`(20~30,000자)를 받아 조항 목록(`clauses`), 찾은 항목(`findings`: 항목·심각도·설명·할 일·근거 조문·인용 문구), 점검 항목 전체(`rules`), 잘렸는지(`truncated`)를 돌려줍니다. 조항을 못 찾으면 `422`. 번호를 가린 채 모델에 보내고, 계약서는 감사 로그에도 남기지 않습니다([D-47](../decisions.md#계약서-점검)). |
| `GET /documents/templates` | | "문서 만들기" 화면의 서식 목록. `{"templates": [{"id", "title", "summary", "group", "fields"}]}` |
| `POST /documents/draft` | | 서식 하나를 채웁니다. `template`(id)과 `fields`(칸 id → 값)를 받아 `{"document"}`를 돌려줍니다. 없는 서식이면 `404`, 값이 형식에 맞지 않으면 `422`. 모델을 부르지 않고 아무것도 저장하지 않습니다. |
| `POST /calculate` | | 금액 계산. `{"kind": "notice_pay" \| "severance" \| "court_fee" \| "late_interest", ...}`를 받아 금액, 계산식, 가정을 돌려줍니다. 입력은 `monthly_wage`(원), `start_date`, `end_date`, 인지대는 `claim_amount`(원금), `procedure`(`payment_order` \| `complaint`), `e_filing`, 지연손해금은 `principal`, `commercial`, `agreed_rate`(연 %), `service_date`(소장 송달일)입니다. 퇴직금 대상이 아니면(1년 미만) `amount`가 `null`입니다. |
| `GET /articles?q=민법 750` | | 조문 바로 찾기. "민법 제750조", "민법 750조", "민법 750" 모두 됩니다. 원문과 이 조문을 인용한 판례 수, 최근 판례 10건을 돌려줍니다. `title`과 `article`로 나눠 보내도 됩니다. 청크 저장소와 그래프만 쓰므로 API 키 없이도 됩니다. |
| `GET /precedents/{document_id}` | | 판례 보기([D-69](../decisions.md#화면)). 사건 정보(법원·선고일·사건번호·사건종류·원문 주소), `result`(주문을 읽는 코드 규칙의 `label`과 주문 원문 `order`, 규칙에 안 맞으면 `label`이 `null`), `highlights`(법원의 판시사항·판결요지), `sections`(판시사항·판결요지·참조조문·참조판례·주문·전문 순서), `referenced_articles`(참조조문과 `/articles`로 찾을 질의), `cited_by`(우리 자료 안에서 이 판례를 참조판례에 적은 판례의 수와 최신순 20건. 인용 색인이 없으면 `available: false`), `cites`(참조판례에 적힌 사건과 우리 자료의 `document_id`), `similar`(저장된 벡터로 찾은 비슷한 판례 5건. Qdrant가 없으면 `available: false`), `status`(뒤집힌 판례·판결 뒤 바뀐 조문, 아래 설명)를 돌려줍니다. `status.overruled_by`는 이 판례를 변경한 우리 자료의 판결(`document_id`·`case_number`·`court`·`decision_date`·`source`)이고, `status.changed_articles`는 참조조문 중 우리 법령에서 판결 선고일 뒤의 개정 표시가 있는 조문(`law`·`article`·`amended_on`·`scheduled`·`repealed`)입니다([D-73](../decisions.md#화면)). 빈 목록은 "없음"이 아니라 "말할 수 없음"까지 포함하고, 조문이 바뀌지 않았다는 뜻으로 읽지 않습니다. 인용 색인이 옛 것이면 `overruled_by`는 비어 있습니다. 없는 id면 `404`. 모델·임베딩 호출이 없습니다. |
| `GET /precedents?case_number=2019다12345` | | 같은 판례 보기를 사건번호로 찾습니다. 같은 사건번호의 판결이 여럿이면 가장 최근 것을 돌려주고 나머지는 `other_matches`에 둡니다. 형식이 맞지 않으면 `422`, 자료에 없으면 `404`. |
| `GET /meta` | | 검색 범위: 자료 종류별 문서 수와 가장 최근 시행일. 청크 저장소를 만들 때 집계한 값이며, 예전 저장소에는 `python scripts\build_chunk_store.py --stats-only`로 추가합니다(약 30초). |
| `POST /feedback` | | 답변 평가. `audit_id`, `rating`(`good`/`bad`), 선택 사유 `reason`을 받아 감사 로그에 붙입니다. |
| `GET /health` | | 준비 상태. `graph_ready`, `vector_index`(`ready`, Qdrant 점 수 `points`, 인덱스 상태 `collection_status`), `openai_configured` |

질문을 처리하는 경로(`/query`, `/case`, `/case/stream`, `/summarize`)는 OpenAI 키, 글 모델 키, Qdrant가 모두 있어야 합니다. 하나라도 없으면 `503`과 이유를 돌려줍니다. 모델 호출이 실패하거나 두 Claude 모델이 모두 거절하면 `502`입니다.

### /query 응답

신뢰도가 기준(`TRUST_THRESHOLD`, 기본 0.45)에 못 미쳐도 답합니다. 그때는 `low_confidence`가 `true`이고 경고가 함께 옵니다([낮은 신뢰도 답변](../design/retrieval-and-trust.md#낮은-신뢰도-답변), [D-26](../decisions.md#근거-확인과-신뢰도)).

| 필드 | 내용 |
| --- | --- |
| `status` | 늘 `"ANSWERED"` |
| `answer` | 답변. 근거 번호 `[n]`은 `citations` 순서와 같습니다 |
| `low_confidence` | 신뢰도가 기준 미만이거나 답변 대부분이 근거로 확인되지 않았으면 `true` |
| `warnings` | 낮은 신뢰도의 이유를 사용자 말로(`user_reasons`와 같음) |
| `message` | 낮은 신뢰도일 때 답변 위에 보일 한 줄, 아니면 `null` |
| `suggested_action` | 낮은 신뢰도일 때 다음에 해 볼 일 |
| `trust_score`, `threshold`, `trust` | 점수, 기준값, 점수 계산의 세부(신호, 이유 코드 `reason_codes`, 확인된 근거 `supporting`) |
| `reasons` | 이유 코드를 개발자 말로 |
| `similar_cases` | 내 상황과 비슷한 판례 최대 5건([D-70](../decisions.md#화면)). 답변이 인용한 판례가 먼저. 각 항목은 `document_id`·`court`·`decision_date`·`case_number`·`document_title`·`result`(코드가 주문을 읽어 만든 `label`과 주문 원문 `order`)·`summary`(법원의 첫 판시사항)·`cited_in_answer`·`quote`·`status`(`GET /precedents`의 `status`와 같음). 모델 호출 없이 청크 저장소만 읽고, 오류면 `[]` |
| `citations` | 근거 목록. 법령·조문·시행일·원문 경로, 편·장 경로(`section_path`), 답변에 인용됐는지, 근거 확인이 인용한 문장(`quote`), 조례 담당 부서(`office`), 인용한 판례 수, 판례 근거의 `status`(뒤집힌 판례·판결 뒤 바뀐 조문, `GET /precedents`와 같음) |
| `interpretation` | 질문을 바꿔 쓴 문장과 짚은 법령·조문(화면의 "찾아본 내용") |
| `verification` | 근거 확인 결과: 읽은 자료, 질문에 답한다고 확인된 자료, 인용 문장 |
| `article_check`, `number_check`, `rule_check` | 답변 속 조문·날짜·금액 중 근거로 확인되지 않은 것, 규칙 진단과 어긋난 말(한 번 다시 쓴 뒤에도 남은 것) |
| `regions` | 조례를 찾은 지역 폴더(예: "대구광역시/동구"). 전국을 찾았거나 조례가 아니면 빈 목록 |
| `suggested_questions` | 이어서 물을 질문 |
| `trajectory`, `timings` | 처리 단계 기록과 단계별 걸린 초 |
| `audit_id` | 감사 로그 id. `POST /feedback`에 씁니다 |
| `document` | 문서를 올려 물었을 때만: `{"chars", "files", "lease"}`. `lease`가 `true`(임대차 낱말 3개 이상, `upload.looks_like_lease`)면 화면이 "이 계약서 조항 점검하기"를 보여 줍니다 |
| `crisis` | 질문에 생명·신체 위험이 드러나면 긴급 연락처([위기 안내](../design/case-handling.md#위기-안내)), 아니면 빈 목록 |

### /case 응답

요청: 화면이 들고 있는 사건 기록 `case`(새 대화면 비움), 메시지 `message`, 화면에서 고른 답 `answers`(사실 id → 값), 지금 아는 사실로 답하라는 `skip`, `top_k`, `home`, `document`·`document_files`(`/query`와 같음). 새 대화인데 메시지가 2자 미만이면 `422`.

- 답에 필요한 사실이 빠졌으면 `{"action": "ask", "case", "questions": [...], "crisis"}`. 되묻기는 한 번, 3개까지입니다.
- 7개 쟁점 중 하나면 `{"action": "answer", "case", "result", "plan", "documents", "guide", "crisis"}`
  - `result`: `/query`와 같은 형태
  - `plan`: 규칙으로 만든 진단(`diagnosis`), 할 일(`steps`: 기한·금액·근거·기관), 근거 조문(`articles`), 도움받을 곳(`agencies`), "상대가 이렇게 말하면" 카드(`pushbacks`). 규칙이 없으면 `null`
  - `documents`: 확인한 사실을 채운 문서 초안
  - `guide`: 쟁점별 후속 질문(`follow_ups`)
- 쟁점 밖의 질문이면 `{"action": "answer", "case": null, "result", "scope", "crisis"}`. `scope`는 이 서비스가 끝까지 돕지 않는 분야라는 안내와 상담 기관입니다.

`/case/stream`의 이벤트 순서: 사실이 더 필요하면 `ask` 하나로 끝납니다. 아니면 `plan`(`case`, `plan`, `documents`, `scope`, `guide`, `crisis`: 코드가 바로 계산), 답변 단계가 끝날 때마다 `stage`(`retrieve`, `assess`, `web_search`, `answer`), 마지막에 `result`(`/query`와 같은 형태) 또는 `error`입니다.

## 관리자 API

- `X-Admin-API-Key` 헤더에 `.env`의 `ADMIN_API_KEY`를 넣어 호출합니다. 키가 설정돼 있지 않으면 `503`, 틀리면 `401`입니다.
- 감사 로그 조회: `GET /admin/audit?limit=50`
- 평가 받은 답변 내보내기: `GET /admin/feedback-cases.jsonl?limit=1000`. 사람이 평가한 답변을 한 줄에 하나씩(JSON Lines) 질문, 마지막 평가(`good`/`bad`), 사유, 상태, 신뢰도와 함께 돌려줍니다. 평가셋에 넣을 질문을 고를 때 씁니다. 전화번호, 계좌번호, 주민등록번호, 이메일은 가리고(`masking.mask`), 날짜와 금액은 그대로 둡니다.
- 문서를 올려 물은 질문은 질문 원문과 글자 수·파일 수만 남기고 문서 글과 그 답변(문서를 인용할 수 있음)은 남기지 않습니다([D-68](../decisions.md#화면)).
- 감사 DB는 `.env`의 `AUDIT_DB_PATH`(기본 `data\audit.sqlite3`)입니다. 질문 원문과 응답 전체가 저장되며, 사건 대화의 첫 메시지처럼 개인 사정이 담길 수 있습니다. `AUDIT_RETENTION_DAYS`(일)를 설정하면 그보다 오래된 기록과 그 평가를 지웁니다(API가 감사 로그를 처음 열 때와 이후 기록할 때 1시간마다). 기본값 `0`은 계속 보관입니다.
- 관리자 화면(`frontend/app.py`, Streamlit)은 감사 로그 조회만 합니다([실행](setup.md#3-실행)).
