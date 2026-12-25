# CLAUDE.md

AI 코딩 도구(Claude Code 등)와 사람이 이 저장소에서 일할 때 먼저 읽는 규칙과 지도입니다. 길게 설명하지 않고 어디를 보면 되는지만 적습니다. 사람용 설명은 [작업 방식](docs/how-we-work.md)에 있습니다.

## 무엇을 하는 프로젝트인가

한국 법령·자치법규·행정규칙·판례 원문(청크 3,906,595개)을 검색해, 원문에 근거한 답을 주민이 읽을 수 있는 말로 주는 서비스입니다. 전월세·임금·해고 등 7개 쟁점은 되묻기 → 규칙 진단 → 기한·금액 계산 → 서식 초안 → 기관 안내까지 돕습니다. 백엔드는 FastAPI(`src/legal_agentic_rag/`), 화면은 React(`web/`)입니다.

## 바꾸기 전에 읽을 것

1. [결정 기록](docs/decisions.md): 지금 코드가 왜 이렇게 생겼는지. **여기 적힌 결정과 다르게 동작을 바꾸려면 먼저 사용자에게 묻습니다.**
2. [설계](docs/design/README.md): 모듈 지도와 질문 하나의 흐름. 검색·신뢰도는 [검색과 신뢰도 판정](docs/design/retrieval-and-trust.md), 사건은 [사건 처리](docs/design/case-handling.md).
3. [로드맵](docs/ROADMAP.md): 열린 작업 카드와 아직 정하지 않은 것.

## 명령 (Windows PowerShell)

```powershell
python -m pip install -e ".[dev]"                         # 설치
python -m pytest -q                                       # 테스트 (문서 검사 tests/test_docs.py 포함)
cd web; npm test; npx tsc -p tsconfig.app.json --noEmit; npm run lint   # 화면 테스트·타입·린트
```

실행은 `.claude/launch.json`의 `qdrant` → `api` → `web` 순서입니다(Qdrant가 없으면 API가 503). 자세한 것은 [설치와 실행](docs/guide/setup.md).

## 지켜야 할 것 (결정 없이 바꾸지 않음)

- **답의 근거는 자료 안의 원문뿐입니다.** 웹 글과 모델의 기억은 근거가 아닙니다. 답변 속 조문·날짜·금액은 코드가 근거와 대조합니다(D-18, D-22).
- **사건의 진단·할 일·기한·금액·서식은 코드(규칙)가 만듭니다.** 모델에게 쓰게 하지 않습니다(D-31, D-33, D-40).
- **개인정보는 서버에 남기지 않습니다.** 사건 기록, 서식 빈칸 값, 계약서 본문은 저장하지 않습니다(D-32, D-43, D-47).
- **글 모델 호출은 모두 `llm.py`를 지납니다.** OpenAI는 임베딩에만 씁니다(D-27).
- **신뢰도가 낮아도 답하고 경고를 붙입니다.** 보류 경로를 되살리려면 먼저 결정을 바꿉니다(D-26).
- **법 내용은 원문으로 확인합니다.** 규칙·기한·서식에 넣는 조문과 기간은 청크 저장소나 국가법령정보센터로 확인하고, 모델이 만든 조문 번호를 그대로 쓰지 않습니다.

## 돈과 데이터

- **유료 API를 부르는 실행**(평가 스크립트, 색인, 실제 모델을 부르는 확인)은 실행 전에 예상 금액을 사용자에게 말하고 허락을 받습니다. 가능하면 소량으로 먼저 시험하고, 이미 있는 보고서 JSON을 다시 읽는 분석(무료)으로 먼저 확인합니다.
- 잠근 평가셋 `data/eval/heldout_v1.jsonl`의 결과를 보고 규칙·프롬프트를 고치지 않습니다(D-50).
- 평가 보고서(`data/eval/reports/`)는 지우지 않고 새 파일로 남깁니다.
- 평가 캐시(`data/processed/eval_cache/`)의 키는 `runs.cache_key`로 만들고 재료와 순서를 바꾸지 않습니다. 바뀌면 다음 실행이 모든 모델 호출을 다시 사서 비용이 듭니다(D-63, `tests/test_eval_cache_keys.py`가 검사).
- KLAC 원문·추출 셋·채점 파일은 커밋하지 않습니다(공공누리 제4유형, D-54).

## 변경을 끝냈다고 보는 기준

1. `python -m pytest -q`가 통과합니다. 화면을 바꿨으면 화면 테스트(`npm test`), 타입 검사와 린트도 통과합니다.
2. 동작·정책·평가 방법을 바꿨으면 [결정 기록](docs/decisions.md)에 한 줄을 더합니다. 이유를 모르면 "기록 없음"이라고 적습니다.
3. **결정을 뒤집었으면 옛 결정이 남긴 코드(분기, 화면, 설정, 문구)를 같은 변경에서 지웁니다.** 남겨 두면 실행될 수 없는 코드가 쌓입니다.
4. 바뀐 동작을 설명하는 살아 있는 문서(README, guide, design, evaluation 안내, 로드맵)를 같은 변경에서 고칩니다. `docs/updates/`의 날짜별 노트는 측정·실험 결과를 남길 때만 새로 쓰고, 지난 노트는 고치지 않습니다.
5. 코드 주석에 "왜"를 적을 때는 사라질 수 있는 문서 경로 대신 결정 ID(D-NN)나 커밋 해시를 씁니다. 문서에서 코드를 가리킬 때는 줄 번호 대신 `모듈.이름`을 씁니다(테스트가 검사합니다).

## 어디에 무엇을 적나

| 무엇 | 어디 |
| --- | --- |
| 지금 어떻게 동작하나 | `docs/design/`, `docs/guide/` |
| 왜 그렇게 정했나, 무엇을 버렸나 | `docs/decisions.md` |
| 앞으로 할 일, 정하지 않은 것 | `docs/ROADMAP.md` |
| 측정·실험 결과 | `data/eval/reports/`의 JSON + `docs/updates/`의 날짜별 노트 |
| 일하는 방식 | `docs/how-we-work.md`, 이 파일 |

## 알아 둘 함정

- 쟁점 하나에만 속한 지식(키워드, 규칙, 반박 카드, 후속 질문, 서식 초안)은 `src/legal_agentic_rag/issues/<id>.py` 한 곳에 있고, `issues/__init__.py`의 `MODULES`에 등록합니다(D-62). 여러 쟁점이 함께 쓰는 사실(`case.FACTS`), 서식 화면(`forms.TEMPLATES`), 계산기, 기관, 범위 문구(`scope.py`), 화면의 쟁점 id(`web/src/types.ts`)는 따로 고칩니다. 쟁점을 바꾸거나 더할 때는 로드맵 5.1절을 따릅니다.
- 사건 흐름의 출력(진단, 할 일, 서식, 후속 질문, 반박 카드)은 `tests/test_case_golden.py`가 고정합니다. 규칙이나 문구를 일부러 바꾸면 이 테스트가 실패하니, `python tests/test_case_golden.py`로 골든을 다시 만들고 바뀐 내용을 검토한 뒤 함께 커밋합니다.
- 신뢰도 이유 코드(`reason_codes`)를 더하거나 고칠 때는 `reasons.REASONS`에 개발자용·주민용 문장을 함께 적습니다. `trust.py`·`citations.py`·화면에 문장을 따로 쓰지 않습니다(D-61, `tests/test_reasons.py`가 검사).
- 코드 주석의 "live test R1~R7"과 로드맵의 "R1~R10"은 서로 다른 목록입니다. 옛 자료는 결정 기록의 [옛 자료 찾기](docs/decisions.md#옛-자료-찾기)에 있습니다.
- `google-genai`가 설치되지 않은 환경에서는 `tests/test_timely.py`의 Gemini 테스트 2개가 실패합니다. `pip install -e ".[dev]"`로 의존성을 다시 설치하면 됩니다.
- 임시 작업본(`git worktree`)에 `data/`나 `web/node_modules`를 junction·symlink로 연결하지 않습니다. `git worktree remove --force`와 `rm -r`이 링크를 따라가 원본(Qdrant 색인, 청크 저장소, 평가 캐시)을 지웁니다. 이 폴더들은 Git에 없어 복구할 수 없습니다. 삭제 전에는 대상이 링크인지 확인합니다.
- 커밋 메시지는 저장소 관례대로 영어 명령문 한 줄(마침표 없이), 본문에 이유를 적습니다. 작업 카드 하나에 브랜치 하나입니다.
