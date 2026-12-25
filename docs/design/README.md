# 설계

[README](../../README.md) › 설계

시스템이 지금 어떻게 동작하는지 설명하는 문서입니다. 각 동작을 **왜** 그렇게 정했는지는 [결정 기록](../decisions.md)에, 측정은 [평가](../evaluation/README.md)에 있습니다.

| 문서 | 내용 |
| --- | --- |
| [검색과 신뢰도 판정](retrieval-and-trust.md) | 질의 흐름, 종류별·지역 검색, 질문 바꿔 쓰기, 판례 찾기, 근거 검토, 신뢰도 점수, 답변 양식, 답변 검사, 낮은 신뢰도 답변, 시행 예정 조문 |
| [사건 처리](case-handling.md) | 되묻기, 규칙 진단과 할 일, 상대가 이렇게 말하면, 범위 밖 질문, 도움받을 곳, 문서 초안, 금액 계산기, 사건 화면, 위기 안내 |
| [읽기 지도](reading-map.md) | 질문 하나가 코드를 지나가는 길 (함수 단위) |
| [신뢰도 공식과 논문](trust-formula-vs-paper.md) | 논문(Trust-Aware Agentic RAG)의 Ps·Cg·Rc와 지금 공식의 차이 |
| [계약서 점검](../updates/2026-11-10-contract-check.md) | 주택 임대차 계약서의 11개 항목 점검(만든 때의 기록이 사양 역할) |
| [처음 설계 명세](original-spec.md) | 프로젝트 시작 때 명세(F-01~F-03). 기록용, 지금 코드와 다름 |
| [API](../guide/api.md) | 경로별 요청·응답 |

## 화면

주민용 화면은 React(`web/`)입니다. 사건에만 붙는 기능(사건 흐름, 달력, 체크리스트, 상담 메모, 후속 질문, 문서 초안)은 [사건 처리](case-handling.md#사건-화면)에 있습니다.

| 기능 | 하는 일 | 코드 |
| --- | --- | --- |
| 첫 화면 | "어떤 일로 오셨어요?" 아래 일곱 쟁점의 상황 카드, 질문창, 사는 곳 설정(브라우저에만 저장, 첫 화면에서는 사이드바의 같은 칸을 숨김). 사이드바의 대화는 하나씩 지울 수 있고, 첫 질문이 같은 대화는 시작한 시각을 함께 보임 | `web/src/components/Home.tsx`, `web/src/components/Sidebar.tsx` |
| 답변 첫 카드 | 답변을 머리말(결론 / 지금 할 일 / …)로 나눠 결론 → (규칙이 만든 할 일이 없을 때만) 지금 할 수 있는 일 → 어려운 말 풀이를 먼저 보여 주고, 근거·예외는 접음. 할 일·기한·도움받을 곳은 바로 아래 할 일 카드나 범위 안내에 한 번만([D-78](../decisions.md#화면)). 머리말이 없는 답은 한 덩어리로 | `web/src/components/AnswerOverview.tsx`, `web/src/answerSections.ts` |
| 어려운 말 풀이 | 대항력, 임차권등기명령, 지급명령 등 16개를 조문 원문 안에서 사람이 쓴 사전. 첫 카드의 결론·할 일에 나온 말 최대 4개를 보여 줌([D-45](../decisions.md#화면)) | `web/src/glossary.ts` |
| 신뢰도 띠 | 등급·점수 대신 확인하고 답한 근거와 스스로 확인할 것을 보여 주고, 점수는 "답할지 정한 기준 보기"에 접음([D-44](../decisions.md#화면)) | `web/src/components/TrustBand.tsx` |
| 낮은 신뢰도 경고 | 기준 미달 답 위에 경고와 다음에 할 일([낮은 신뢰도 답변](retrieval-and-trust.md#낮은-신뢰도-답변)) | `web/src/components/LowConfidence.tsx` |
| 근거 문장 형광펜 | 근거 검토가 인용한 "답이 되는 문장"을 출처 카드의 원문 안에 표시하고 그 위치로 스크롤. 근거 미리보기도 그 문장을 보여 줌. 서버의 인용 대조와 같은 규칙으로 위치를 찾음 | `web/src/format.ts`, `web/src/components/SourceCard.tsx` |
| 출처 패널 | 답변에 쓴 근거와 그 밖의 자료, 조례 담당 부서, 시행 예정·별표 표시 | `web/src/components/SourcesPanel.tsx` |
| 조문 찾기 | 법령 이름과 조문 번호로 원문, 개정 이력, 그 조문을 인용한 최근 판례 10건 보기(`GET /articles`) | `web/src/components/ArticleView.tsx`, `articles.lookup_articles` |
| 판례 보기 | 판례 하나: 법원이 쓴 판시사항·판결요지("판례 요점"), 주문과 결과 표시, 이 판례를 인용한 판례(우리 자료 안 참조판례만 센 수), 이 판례가 인용한 판례, 글이 비슷한 판례, 참조조문 링크, 전문. 출처 카드, 조문 찾기의 인용 판례, 사건번호만 입력해서 열고, 답변에서 열면 인용 문장을 표시. 보관함에 저장([D-69](../decisions.md#화면)). 판례를 보이는 곳(판례 보기, 비슷한 판례, 출처 카드)마다 "뒤집힌 판례" 경고와 "판결 뒤 바뀐 조문" 표시([D-73](../decisions.md#화면)) | `web/src/components/PrecedentView.tsx`, `precedents.precedent_view` |
| 쉬운 요약 | "요약해줘" 같은 순수 요청만 직전 답의 요약으로 보내고, 답에 없는 숫자가 든 문장은 뺌([D-46](../decisions.md#화면)) | `web/src/routing.ts`, `summarize.summarize` |
| 원하는 문서 먼저 | 첫 말에서 "문서를 써 달라"·"계약서를 점검해 달라"를 사건 흐름의 모델 호출이 함께 읽음. 화면은 바꾸지 않고 답과 함께, 사건의 사실을 채운 초안을 답변 위에 펼치거나 문서 만들기·계약서 점검을 여는 버튼을 둠([D-75](../decisions.md#화면)) | `case.WANTS`, `web/src/components/TurnView.tsx` |
| 계약서 점검 | 계약서를 붙여 넣거나 파일(PDF·사진·.docx·.txt)로 불러오면 조항별 점검 결과. 파일은 브라우저에서 글자로 읽어 상자에 넣고 저장하지 않음([D-79](../decisions.md#화면)). 올린 문서가 임대차 계약서로 보이면 답변 아래 "이 계약서 조항 점검하기"로 같은 글을 보냄 | `web/src/components/ContractView.tsx` |
| 내 문서로 묻기 | 질문창 클립으로 PDF·사진·글 파일(.txt, .docx) 3개까지 올림. 글이 있는 파일은 브라우저가 읽고(PDF는 pdf.js), 사진·스캔 PDF(앞 5쪽)는 이미지로 그려 `POST /document/read`로 읽음. 읽은 글을 고친 뒤 질문하면 번호를 가려 답변에 사실 자료로만 쓰고 출처·인용에는 쓰지 않음([D-68](../decisions.md#화면)) | `web/src/components/DocumentAttach.tsx`, `web/src/documentReader.ts`, `web/src/documentFiles.ts`, `web/src/useDocument.ts` |
| 보관함 | 답변·요약·초안·상담 메모를 브라우저에 저장하고 .docx로 받기 | `web/src/components/SavedView.tsx`, `web/src/docx.ts` |
| 글자 크기·낭독 | 상단 "가가"로 글자 16·18·20px, 화면 낭독기에는 상태 한 줄만 알림 | `web/src/components/TextSize.tsx`, `web/src/components/StatusLine.tsx` |

관리자 화면은 감사 로그 조회만 하는 Streamlit 페이지입니다(`frontend/app.py`, [D-59](../decisions.md#리팩터링-2026-11-21)).

## 주요 코드 경로

`src/legal_agentic_rag/`의 모듈을 하는 일로 묶었습니다.

| 묶음 | 모듈 | 하는 일 |
| --- | --- | --- |
| 자료 준비 | `parser.py` | 원문 Markdown을 조문 단위 청크(최대 6,000자)로 나누고 머리말 메타데이터를 붙임 |
| | `chunk_store.py` | 청크 본문·메타데이터를 SQLite에서 조회. 조문별 시행일 덮어쓰기, 판례 파일 이름·조례 제목 찾기 |
| | `graph.py` | 조문 인용을 찾아 SQLite 지식 그래프로 저장·탐색 |
| | `article_dates.py` | 법령 조문별 시행일 계산과 `is_scheduled` |
| | `qdrant_store.py`, `indexing.py` | Qdrant 벡터 검색·색인(조례 `region` 필드 포함), 색인 스크립트가 쓰는 연결과 배치 나누기 |
| | `regions.py` (+ 이름 목록 `src/legal_agentic_rag/regions.txt`, `src/legal_agentic_rag/region_pairs.txt`, `src/legal_agentic_rag/rule_agencies.txt`) | 질문 속 지역·기관 읽기, 원문 경로의 지역, 조례 담당 부서, 지명 오타 고치기 |
| 질의 흐름 | `main.py` | FastAPI 앱, 경로, 서비스 조립, 시작 예열, 웹 화면 제공(`SERVE_WEB`) |
| | `orchestrator.py` | LangGraph 질의 흐름(검색 → 판정 → 웹 검색 → 답변), 답변에 넘길 근거 고르기, 결과 만들기 |
| | `prompts.py` | 답변 모델과 웹 검색에 주는 지시문, 답변 양식, 판례 이름, 모델이 옮겨 적은 내부 표시 지우기 |
| | `answer_writer.py` | 답 쓰기 → 조문·날짜·금액·규칙 검사 → 한 번 다시 쓰기 → 문장 빼기 |
| | `rewrite.py` | 일상어 질문을 법률 용어 문장·법령·조문 후보로 바꾸기 |
| | `retrieval.py` | 종류별·지역 검색, 질문 속 조문·사건번호, 법령 범위 검색, 판례 찾기, 읽기 순서 |
| | `verify.py` | 찾은 자료가 질문에 직접 답하는지 모델이 읽고 인용, 코드가 인용 대조 |
| | `trust.py` | 신뢰도 점수, 상한·하한, 이유 코드 |
| | `reasons.py` | 이유 코드마다 개발자용·주민용 문장을 둔 표 하나(`reasons.REASONS`) |
| | `answer_check.py`, `numbers.py` | 답변 속 조문 대조와 문장 빼기, 날짜·금액 대조 |
| | `citations.py` | 화면용 출처 목록, 출처 번호 정리, 판례 정보, 별표, 주민용 이유 문장 모으기, 후속 질문 |
| | `articles.py` | 조문 바로 찾기와 인용 판례(`GET /articles`), 판례 인용 수 |
| | `precedents.py`, `precedent_citations.py` | 판례 보기(`GET /precedents/{document_id}`): 절 나누기, 주문 꺼내기와 결과 표시 규칙, 비슷한 판례, 판례끼리의 인용·변경(뒤집힘) 색인 만들기·읽기 |
| | `citation_status.py` | 판례가 뒤집혔는지, 참조조문이 판결 뒤 개정됐는지 읽는 규칙(D-73, 모델 없음) |
| | `summarize.py` | 쉬운 요약(`POST /summarize`) |
| 사건 | `case.py` | 쟁점 찾기, 사실 뽑기, 되묻기, 근속·기한 계산(`POST /case`) |
| | `issues/` | 쟁점마다 모듈 하나(`src/legal_agentic_rag/issues/deposit_return.py` 등 7개): 쟁점 정의·키워드, 규칙 진단과 할 일·기한, 반박 카드, 후속 질문, 서식 초안. 등록표는 `src/legal_agentic_rag/issues/__init__.py`, 쟁점 모듈이 함께 쓰는 부품(`Plan`, `Step`, `Facts`, 돈 받기 공통 단계)은 `src/legal_agentic_rag/issues/common.py` |
| | `plan.py` | 쟁점 규칙 실행(`plan.make_plan`, `plan.RULES`), 규칙 위반 검사 |
| | `pushback.py`, `guide.py` | 쟁점 모듈의 "상대가 이렇게 말하면" 카드와 후속 질문을 모은 표 |
| | `scope.py` | 범위 밖 질문(형사, 가게 임대차, 지역 지원 제도 등) 안내 |
| | `documents.py`, `forms.py` | 문서 초안의 틀과 쟁점별 초안 고르기, 두 쟁점이 함께 쓰는 진정서, 고소장, 문서 만들기 화면의 서식 8종 |
| | `agencies.py`, `calculators.py`, `crisis.py` | 도움받을 곳, 해고예고수당·퇴직금·인지대·지연손해금 계산, 위기 안내 |
| 계약서 | `contract.py`, `masking.py` | 계약서 조항 나누기와 11개 항목 점검(`POST /contract/check`), 주민번호·전화·계좌 가리기 |
| 올린 문서 | `upload.py` | 올린 문서의 번호 가리기와 길이 제한(`upload.prepare`), 임대차 계약서 알아보기(`upload.looks_like_lease`), 사진 읽기(`POST /document/read`, `llm.read_image`). 질문에는 `document`로 붙어 답변 지시문과 날짜·금액 검사에만 쓰임 |
| 모델 | `llm.py`, `timely.py` | 모든 글 모델 호출(Anthropic SDK, 거절 시 대체, JSON 꺼내기, 웹 검색 도구). `LLM_PROVIDER=timely`면 Timely 공급사별 API로 |
| | `config.py` | `.env` 설정 읽기와 검사, 평가용 모델 바꾸기(`config.with_model`) |
| 운영 | `audit.py`, `rate_limit.py` | 로컬 SQLite 감사 로그와 보관 기간, 요청 수 제한 |
| 평가 | `eval/compare.py`, `eval/judging.py` | 답변 채점(원문 채점, 블라인드), 여러 회사 채점자와 일치도 |
| | `eval/retrieval_eval.py`, `eval/scenarios.py` | 검색 평가, 사건 시나리오 채점 |
| | `eval/cost.py` | 가격표 하나(`cost.PRICES`)와 비용 계산: 원화 상한(`cost.CostCap`), KLAC 채점의 달러 계산(`cost.UsdMeter`) |
| | `eval/klac.py` | KLAC 1~6점 채점 기준(`klac.JUDGE_SYSTEM`)과 채점, 이어 쓰는 채점 파일, 요약 |
| | `eval/runs.py` | 평가 스크립트가 함께 쓰는 것: JSONL 읽기(`runs.read_jsonl`), 모델 호출 캐시(`runs.cache_key`, `runs.JsonCache`), 시각을 붙인 보고서(`runs.report_path`, `runs.write_report`) |

스크립트는 자료를 만드는 것과 평가하는 것으로 나뉩니다.

| 경로 | 설명 |
| --- | --- |
| `scripts/parse_markdown.py`, `scripts/build_chunk_store.py`, `scripts/build_graph.py`, `scripts/build_article_dates.py`, `scripts/build_regions.py` | 원문에서 청크, 청크 저장소, 지식 그래프, 조문별 시행일, 지역 이름 목록 만들기([데이터 준비](../guide/data.md)) |
| `scripts/build_precedent_citations.py` | 판례의 참조판례 절에서 판례끼리의 인용·변경(뒤집힘) 색인 만들기(무료, 로컬) |
| `scripts/index_vectors.py`, `scripts/index_vectors_batch.py` | Qdrant 임베딩 색인(소량 동기 / Batch API 전체) |
| 평가 스크립트(evaluate_…, compare_…, grade_…, `scripts/regrade_claims.py` 등) | 평가 실행과 채점([평가](../evaluation/README.md)) |
| [`web/`](../../web/) | React 사용자 화면 |
| [`tests/`](../../tests/) | 자동 테스트(가짜 Claude·벡터 DB를 써서 API 비용 없음) |
