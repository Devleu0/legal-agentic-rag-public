# 설치와 실행

[README](../../README.md) › **설치와 실행** · [데이터 준비](data.md) · [API](api.md)

처음 받은 PC에서 앱을 띄우기까지의 순서입니다: **환경 설치 → 데이터 준비 → Qdrant·API·화면 실행.**

- [1. 환경 설치와 설정](#1-환경-설치와-설정) · [글 모델과 공급사](#글-모델과-공급사)
- [2. 데이터 준비](#2-데이터-준비)
- [3. 실행](#3-실행) · [외부에 열 때](#외부에-열-때) · [발표 시연용 공개 주소](#발표-시연용-공개-주소-cloudflare-tunnel)

## 1. 환경 설치와 설정

Python 3.11 이상이 필요합니다. 프로젝트 루트에서 PowerShell을 열고 실행합니다.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
notepad .env
```

`.env`에 실제 API 키를 입력합니다. 모든 설정값과 설명은 `.env.example`에 있습니다.

```dotenv
ANTHROPIC_API_KEY=발급받은_Anthropic_키
OPENAI_API_KEY=발급받은_OpenAI_키
ADMIN_API_KEY=관리자용_임의의_긴_키
```

`.env`는 Git에 올리지 마세요.

| 키 | 필요한 기능 | 없으면 |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | 질문 처리 전체(바꿔 쓰기, 근거 확인, 답변, 웹 검색, 사건 처리), 쉬운 요약, 계약서 점검, 평가 채점 | `LLM_PROVIDER=timely`면 Timely 키로 대신합니다(아래) |
| `OPENAI_API_KEY` | 임베딩 색인과 질의 임베딩 | 질문 처리와 쉬운 요약이 `503`으로 응답합니다. 조문 찾기·문서 만들기·금액 계산·계약서 점검은 됩니다 |
| `ADMIN_API_KEY` | 관리자 API와 관리자 화면 | 관리자 기능이 `503`으로 응답합니다 |

키가 워크스페이스에 묶여 있지 않으면 `ANTHROPIC_WORKSPACE_ID`(`wrkspc_...`)를 함께 적습니다. 요청마다 `anthropic-workspace-id` 헤더로 보냅니다. `ANTHROPIC_AUTH_TOKEN`도 Anthropic 키로 인정합니다.

### 글 모델과 공급사

글을 읽고 쓰는 호출(답변, 질문 바꿔 쓰기, 근거 확인, 사건 사실 추출, 규칙 대조, 웹 검색, 요약, 계약서 점검, 평가 채점)은 모두 `llm.py` 한 곳을 지납니다. 기본은 Anthropic의 Claude Sonnet 5.5(`claude-sonnet-5-5`)입니다([D-27](../decisions.md#모델과-공급사)). OpenAI는 임베딩(`text-embedding-3-small`)에만 씁니다. 저장된 390만 개 벡터가 이 모델로 만들어져 있어서, 질문도 같은 모델로 임베딩해야 비교할 수 있기 때문입니다([D-03](../decisions.md#데이터와-색인)).

- `CHAT_MODEL`(기본 `claude-sonnet-5-5`): 아래 두 값을 비울 때 쓰는 모델
- `ANSWER_MODEL`, `VERIFY_MODEL`: 답변·근거 확인 모델(비우면 `CHAT_MODEL`). Anthropic 공급사에서는 `claude-`로 시작하지 않으면 시작할 때 오류가 납니다.
- `ANSWER_EFFORT`(기본 `medium`, `low`·`medium`·`high`·`xhigh`·`max`): 답변 모델이 얼마나 깊이 생각할지. 짧은 JSON 작업(바꿔 쓰기·근거 확인 등)은 `low`, 채점은 모델 기본값입니다. 잠근 평가셋으로 아직 재지 않은 값입니다.
- `ANSWER_EXTRA_SOURCES`(기본 4): 답변 모델은 근거 확인이 고른 자료와 그 밖의 상위 이 수만큼만 받습니다([D-19](../decisions.md#답변-작성과-검사)).
- 거절(`refusal`)이 나면 API가 다른 Claude 모델로 한 번 다시 답합니다. 그것도 거절하면 API 오류처럼 `502`가 됩니다.
- 예전 `OPENAI_MODEL`, `OPENAI_ANSWER_MODEL`, `OPENAI_VERIFY_MODEL`은 더 읽지 않고 경고만 남깁니다.

**Timely 공급사.** `LLM_PROVIDER=timely`로 두면 같은 호출을 Timely GPT로 보냅니다. 단, `ANTHROPIC_API_KEY`가 있으면 Anthropic이 우선이라 이 값은 무시됩니다([D-28](../decisions.md#모델과-공급사)).

- 키: `TIMELYGPT_API_KEY`(`tgpt_sk_...`, `TIMELY_API_KEY`로 적어도 됩니다)
- 모델: `TIMELY_CHAT_MODEL`(기본 `claude-sonnet-5-5`), `TIMELY_ANSWER_MODEL`, `TIMELY_VERIFY_MODEL`(비우면 `TIMELY_CHAT_MODEL`). 공급사 접두어 없는 공식 이름을 씁니다(`claude-sonnet-5-5`, `gemini-3.5-flash`, `gpt-5.5`, `solar-pro4`).
- 주소: 2026-11-18부터 공급사별 direct API입니다(`https://hello.timelyai.io/api/v2/chat/direct/{anthropic, google, openai/v1, upstage/v1}`, [D-29](../decisions.md#모델과-공급사)). Claude는 Anthropic SDK, Gemini는 Google Gen AI SDK, GPT·Solar는 OpenAI SDK로 부릅니다. 주소의 뿌리를 바꿀 때만 `TIMELYGPT_BASE_URL`을 적습니다. 예전 OpenAI 호환 브리지 주소가 적혀 있으면 경고 후 무시합니다.
- 쓸 수 없는 것: "anthropic/..." 같은 예전 "회사/모델" 이름과 Grok은 설정 단계에서 거절합니다. `gpt-5.5-pro`, `gpt-5.3-codex`는 Responses API 전용이라 거절합니다.
- 경로마다 다른 점: Claude 경로에서는 Anthropic 전용인 거절 대체를 보내지 않고, Timely가 웹 검색 도구를 거절하면 도구 없이 다시 부릅니다. Gemini 경로는 effort를 thinking level로, 웹 검색을 Google Search 그라운딩으로 옮깁니다. GPT·Solar 경로에서는 웹 검색 도구를 뺍니다.
- 연결 확인: `python scripts\check_timely.py`(작은 유료 호출 한두 번).

**평가에서 다른 모델로 재기.** 평가 스크립트(`scripts/evaluate_trust.py`, `scripts/compare_baselines.py` 등)는 `--model`로 모델 이름을 받아 그 모델의 공급사로 보냅니다(`llm.client_for`, `config.with_model`, [D-30](../decisions.md#모델과-공급사)). 운영 설정은 바뀌지 않습니다. Gemini 채점자는 `GEMINI_API_KEY`가 있을 때만 씁니다.

## 2. 데이터 준비

원문과 색인 데이터는 Git에 없습니다. 팀 공유 폴더의 데이터를 받아 복원하면 임베딩 비용 없이 바로 쓸 수 있습니다([데이터 준비](data.md#2-팀-공유-데이터로-복원하기)). 처음부터 만드는 방법도 [같은 문서](data.md#3-직접-만들기-청크그래프벡터-색인)에 있습니다. Qdrant 실행 파일도 Git에 없으니 [Qdrant 벡터 저장소](data.md#qdrant-벡터-저장소)대로 내려받습니다.

## 3. 실행

API를 실행하기 전에 Qdrant 서버가 실행 중이어야 합니다([Qdrant 띄우기](data.md#qdrant-벡터-저장소)). **PowerShell 터미널 A**에서 프로젝트 루트로 이동하고 가상환경을 활성화한 뒤 FastAPI를 실행합니다.

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn legal_agentic_rag.main:app --app-dir src --reload
```

이 명령은 서버를 계속 실행하므로, 같은 터미널에 다음 명령을 이어 입력하지 마세요. 서버가 뜨면 검색을 한 번 돌려 디스크의 벡터를 미리 읽습니다(`WARM_UP_ON_START`, 기본 켜짐, [D-21](../decisions.md#답변-작성과-검사)).

**별도의 PowerShell 터미널 B**에서 React 사용자 화면을 실행합니다. 처음 한 번은 `npm install`이 필요합니다(Node.js 20 이상).

```powershell
cd web
npm install
npm run dev
```

화면 코드를 바꾼 뒤에는 `web` 폴더에서 테스트, 타입 검사, 린트를 돌립니다. 서버나 API 키는 필요 없습니다.

```powershell
cd web
npm test                                   # 화면 테스트 (Vitest, src/*.test.ts)
npx tsc -p tsconfig.app.json --noEmit      # 타입 검사
npm run lint                               # 린트
```

화면 테스트는 화면을 그리지 않고 순수 함수만 확인합니다: 답변을 머리말로 나누기, 요약 요청 가르기, 상담 메모, 기한과 달력 파일, 대화 기록 저장, .docx 만들기 등입니다. 일부 테스트는 백엔드 파일을 직접 읽어 화면과 어긋나지 않았는지 봅니다. 답변 머리말은 `prompts.ANSWER_LAYOUT`, 신뢰도 비중은 `trust.WEIGHTS`와 비교합니다. 그래서 `web/vitest.config.ts`가 `web` 밖의 파일 읽기를 테스트에서만 허용합니다.

관리자 화면(감사 로그 조회)은 Streamlit입니다. 필요할 때 **터미널 C**에서 실행합니다. `.env`는 읽지 않으므로, 다른 주소의 API를 보려면 그 터미널에서 `$env:API_BASE_URL`을 정합니다(기본 `http://127.0.0.1:8000`).

```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run frontend\app.py
```

- 사용자 화면: `http://localhost:5173`
- 관리자 화면: `http://localhost:8501`
- API 문서: `http://127.0.0.1:8000/docs`
- 준비 상태: `http://127.0.0.1:8000/health`

API 경로와 응답 형식은 [API](api.md)에 있습니다.

React 화면은 기본으로 `http://127.0.0.1:8000`의 API를 부릅니다. 주소를 바꾸려면 `web` 폴더의 `.env.local` 파일에 `VITE_API_BASE_URL`을, API가 허용할 화면 주소는 `.env`의 `WEB_ORIGINS`를 설정합니다.

FastAPI는 기본으로 루트 홈페이지(`/`)를 만들지 않으므로(아래 "발표 시연용 공개 주소"의 `SERVE_WEB=true`일 때만 화면을 서빙) `http://127.0.0.1:8000/`의 `404 Not Found`는 정상입니다. `favicon.ico`나 `sw.js`의 404도 해당 경로를 제공하지 않는 데 따른 것입니다.

`WEB_SEARCH_ENABLED=true`를 `.env`에 설정하면 신뢰도 기준 미달인 질문에서 Claude 웹 검색 도구를 한 번 부릅니다(기본값 `false`, [D-22](../decisions.md#답변-작성과-검사)). 질문마다 Claude 2회와 임베딩 1회가 더 듭니다. 웹 글은 근거로 쓰지 않고, 웹이 짚은 조문만 자료에서 찾아 다시 확인합니다. 동작은 [검색과 신뢰도 판정](../design/retrieval-and-trust.md)에 있습니다. 웹 검색이 실패하면 기록만 남기고 낮은 신뢰도 표시와 함께 답합니다.

### 외부에 열 때
- `QUERY_RATE_LIMIT_PER_MINUTE`: 모델을 부르는 경로 `/query`, `/case`, `/case/stream`, `/summarize`, `/contract/check`, `/document/read` 요청을 합쳐 클라이언트 IP당 분당 이 수로 제한합니다(넘으면 `429`). 질문 하나가 Claude를 3~5번(임베딩은 OpenAI를 1~2번) 부르므로 외부에 열 때 설정하세요. 기본값 `0`은 제한 없음입니다. API 프로세스 하나 안에서만 세므로, 여러 프로세스를 띄울 때는 프록시에서 제한하세요. 클라이언트는 접속한 주소(`request.client.host`)로 구분합니다. 다른 주소의 프록시 뒤에 두면 모든 사용자가 한 묶음으로 세어지므로, 이때도 프록시에서 제한하세요. 화면은 `429`에 "1분쯤 뒤에 다시 보내 달라"고 안내합니다.
- CORS(`WEB_ORIGINS`)는 다른 사이트의 화면만 막고 스크립트 호출은 막지 못합니다.
- `AUDIT_RETENTION_DAYS`: 감사 로그 보관 기간(일). 질문 원문에 개인 사정이 담길 수 있습니다([API](api.md#관리자-api)).

### 발표 시연용 공개 주소 (Cloudflare Tunnel)

데이터(약 53GB)를 옮기지 않고 이 PC에서 돌린 채로 외부 주소를 엽니다. API가 화면(`web/dist`)도 같이 서빙하므로 주소 하나로 됩니다. Qdrant를 먼저 띄운 뒤:

```powershell
cd web; npm run build:tunnel; cd ..          # 화면이 자기 주소의 API를 부르도록 빌드 (web/.env.tunnel)
$env:SERVE_WEB = "true"
uvicorn legal_agentic_rag.main:app --app-dir src --port 8000
```

다른 터미널에서 `cloudflared`(`winget install Cloudflare.cloudflared`)로 터널을 엽니다. 출력에 나오는 `https://….trycloudflare.com`이 공개 주소이고, 실행할 때마다 바뀝니다.

```powershell
cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000
```

- 발표 동안 PC가 켜져 있고 절전에 들어가지 않아야 합니다.
- 터널을 거친 요청은 모두 `127.0.0.1`에서 온 것으로 보이므로 `QUERY_RATE_LIMIT_PER_MINUTE`는 사람별이 아니라 전체 한도로 작동합니다. 주소가 퍼져도 API 비용이 늘지 않도록 값(예: 20)을 정해 두세요.
- 관리자 경로(`/admin/*`)는 `ADMIN_API_KEY` 없이는 열리지 않습니다.
