# 처음 설계 명세 (기록)

[README](../../README.md) › [설계](README.md)

> **기록용 문서입니다.** 프로젝트를 시작할 때(2026-10) 쓴 처음 설계 명세이고, 고치지 않고 남겨 둡니다. 지금 동작은 [설계](README.md)와 [검색과 신뢰도 판정](retrieval-and-trust.md)을, 바꾼 이유는 [결정 기록](../decisions.md)을 보세요. 주요 차이(2026-11-21 확인):
> - 글 모델: OpenAI `gpt-4o`/`gpt-4o-mini` → **Claude Sonnet 5.5**(`claude-sonnet-5-5`). OpenAI는 임베딩(`text-embedding-3-small`)에만 씁니다. `LLM_PROVIDER=timely`로 Timely의 공급사별 API를 쓸 수도 있습니다([D-27](../decisions.md#모델과-공급사), [D-29](../decisions.md#모델과-공급사)).
> - 답변 기준 점수: τ=0.70 → `TRUST_THRESHOLD` 기본 **0.45**. 점수 공식도 바뀌었습니다([점수](retrieval-and-trust.md#점수), [신뢰도 공식과 논문](trust-formula-vs-paper.md)).
> - **답을 거부(보류)하지 않습니다.** 기준 미달이면 낮은 신뢰도 경고와 함께 답합니다. 아래 3장 (3)의 `REJECTED` 응답은 더 이상 나오지 않습니다([낮은 신뢰도 답변](retrieval-and-trust.md#낮은-신뢰도-답변)).
> - 웹 검색: 점수 미달 때 자동으로 찾는 구조가 아니라 `WEB_SEARCH_ENABLED`(기본 꺼짐)로 켜며, 웹 글은 근거로 쓰지 않습니다.
> - Vector DB는 Qdrant(Chroma 코드는 지움), 지식 그래프는 NetworkX가 아니라 SQLite(`graph.py`), 감사 기록은 LangSmith가 아니라 SQLite(`audit.py`, `AUDIT_DB_PATH`)입니다.
> - 화면은 Next.js가 아니라 Vite + React(`web/`)입니다. 폴더 구조도 아래 5장과 다릅니다.

### 1. 질의응답 기반 검토 및 기술 권장 사항

#### ① 단일 Vector DB의 장점

* **운영 단순화**: 시스템 복잡도(Chroma + Elasticsearch 등 이원화)를 줄여 인프라 구축 및 동기화 오류를 방지합니다.

* **개발 속도 최적화**: Python 환경에서 단일 API 호출만으로 벡터 검색 및 필터링(Metadata Filtering)이 가능하여 AI 코딩 도구가 작성하는 코드의 가독성과 안정성이 높아집니다.
* **추천**: **Qdrant** 또는 **Chroma** (로컬/서버 겸용 및 Python 호환성 우수)

#### ② 지식 그래프(Knowledge Graph) 구현 도구 추천

* **추천**: **NetworkX** (파이썬 로컬 기반) $\rightarrow$ 추후 필요 시 **Neo4j** 확장
* **추진 이유**: 조문 간 참조/위임 관계를 규칙 기반(Regex Script)으로 자동 파싱할 예정이므로, Python 딕셔너리 및 그래프 알고리즘 데이터 구조 기반인 `NetworkX`가 호환성 측면에서 가장 직관적이고 경량화되어 있습니다.

#### ③ 모니터링 및 Audit Log 도구 (LangSmith / Arize Phoenix) 쓰임새

* **LangSmith / Phoenix 역할**: 에이전트가 어떤 법령 문서를 조회했는지, 지식 그래프를 어떻게 순회했는지(Trajectory), 최종 신뢰도 점수($T$)가 몇 점으로 계산되어 답변/거부 판정을 내렸는지의 전체 흐름을 자동 로깅합니다.

* **Admin Dashboard 활용**: 모니터링 도구에 누적된 Trajectory 및 RAGAS 정량 평가 결과를 대시보드 화면에 시각화하여 모니터링합니다.

---

### 2. 기술 스택 명세 (Tech Stack Specification)

| 구분 | 기술 / 도구 | 선정 사유 |
| --- | --- | --- |
| **Language** | **Python 3.11+** | AI/LLM 생태계 표준 및 규칙 기반 파싱 스크립트 작성에 최적 |
| **Backend Framework** | **FastAPI** | 고성능 비동기 RESTful API 제공 및 AI 도구 작성 편의성 |
| **Orchestration** | **LangChain / LangGraph** | 에이전트 상태 관리, Web Search/Doc Edit Tool Calling, RAG 흐름 제어 |
| **LLM Engine** | **OpenAI API (`gpt-4o` / `gpt-4o-mini`)** | 높고 안정적인 에이전트 추론 성능 및 Function Calling 지원 |
| **Vector DB** | **Qdrant** 또는 **Chroma DB** | Markdown 법령 문서의 스키마 기반 검색 및 메타데이터 필터링 |
| **Knowledge Graph** | **NetworkX** | 규칙 기반 조문 위임/참조 관계 파싱 및 그래프 탐색(Traverse)|
| **Audit & Evaluation** | **LangSmith** + **RAGAS** | 에이전트 추론 궤적(Trajectory) 자동 기록 및 정량 평가|
| **Frontend UI** | **Next.js (React) + Tailwind CSS** (또는 **Streamlit**) | AI 코딩 에이전트가 가장 정확하게 생성하는 UI 컴포넌트 구조 |

---

### 3. Trust-Aware 신뢰도 평가 및 거절 메커니즘 설계

#### (1) 출처 가중치 Matrix ($P_s$) 설계

법률 시스템의 엄격성을 반영하여 법령의 위계 구조에 따라 가중치를 부여합니다.

$$P_s = \sum (\text{법령 위계 점수} \times \text{최신성 점수})$$

* **법원/출처 위계 (Authority Weight)**

  1. **대한민국 헌법 / 법률 (Statutes)**: `1.0`

  2. **대법원 판례 (Precedents)**: `0.85`

  3. **지방자치단체 조례 및 자치법규 (Ordinances)**: `0.70`

  4. **행정규칙 / 지침 (Guidelines)**: `0.60`

  5. **웹 검색 결과 (Web Search Fallback)**: `0.30`

#### (2) 통합 신뢰도 산출 공포 ($T$)

$$T = \alpha P_s + \beta C_g + \gamma R_c \quad (\alpha=0.4, \beta=0.4, \gamma=0.2, \; \alpha+\beta+\gamma=1.0)$$

* **$P_s$ (출처 신뢰도)**: 검색된 문서의 법령 위계 가중치 평균.

* **$C_g$ (그래프 경로 신뢰도)**: 지식 그래프에서 조문 간 참조/위임 연결 경로가 끊어지지 않고 완전하게 매핑되었는지 여부.

* **$R_c$ (검색 일관성)**: Vector DB 검색 결과와 Knowledge Graph 탐색 결과 조문 간의 유사/중복도.

#### (3) 임계값 ($\tau = 0.70$) 미만 시 답변 거부 및 원인 설명 메커니즘

점수가 $\tau$ 미만일 경우 답변 생성을 중단하고, 아래 형식으로 거발 원인을 구체적으로 명시합니다.

```json
{
  "status": "REJECTED",
  "trust_score": 0.54,
  "threshold": 0.70,
  "message": "신뢰할 수 있는 법률 근거를 찾지 못했습니다.",
  "reasons": [
    "요청하신 질의에 해당하는 법률/조례 직접 조문(Authority >= 0.7)이 검색되지 않았습니다.",
    "벡터 검색 결과와 지식 그래프의 조문 참조 경로 불일치율이 높습니다."
  ],
  "suggested_action": "더 구체적인 사건 정황이나 관련 법령명을 포함하여 재질의해 주세요."
}

```

---

### 4. 단계별 기능 명세서 (PRD)

#### F-01. Markdown 법령 레포지토리 전처리 및 지식 그래프 자동 구축

* **입력 데이터**: 이미 markdown 형태로 정리된 법령/조례 레포지토리.

* **기능**:

1. **조/항 단위 Chunking**: Markdown의 `#`, `##` 헤더를 기준으로 조/항 단위 분할 및 메타데이터(법령명, 조문 번호, 시행일) 부착.

2. **Rule-based KG Parser**: 파이썬 정규식을 이용해 문서 내 `"제X조제Y항에 따라"`, `"XX법 참조"` 구문을 추출하여 (원조문 $\rightarrow$ 참조조문) Edge 관계를 NetworkX 그래프 데이터로 자동 적재.

3. **Vector DB Indexing**: 각 텍스트 덩어리를 OpenAI Embeddings(`text-embedding-3-small`)로 변환하여 Qdrant/Chroma에 색인.

#### F-02. Trust-Aware Agent Orchestrator (핵심 에이전트 엔진)

* **기능**:

1. **Dual Search**: 사용자 질의 수신 시 Vector DB (의미 검색)와 Knowledge Graph (참조 조문 탐색) 동시 수행.

2. **Trust Evaluation**: 위계 가중치 기반으로 $T$ 점수 계산.

3. **Conditional Routing**:

* $T \ge 0.70$: 검색된 법령 조문과 판례 근거를 원문 그대로 인용하여 자연어 답변 생성.

* $T < 0.70$: 웹 검색(Web Search Tool)을 실시하여 보완 탐색 시도. 재계산 후에도 미달 시 거절 사유 반환.

#### F-03. Audit Logging & Evaluation Admin Dashboard

* **기능**:

1. **Audit Logger**: 모든 대화의 사용자 질의, 에이전트 추론 과정(Trajectory), 도구 호출 히스토리, 신뢰도 점수 및 최종 출력 여부를 LangSmith/DB에 기록.

2. **RAGAS Evaluator**: 관리자 화면에서 특정 질문 세트에 대해 충실성(Faithfulness), 답변 적합성(Answer Relevance), 인용 정확도(Citation Accuracy) 정량 평가 실행.

3. **Trajectory Viewer**: 에이전트의 자기 교정(Self-Refine) 성공률 및 루프 횟수 모니터링.

---

### 5. AI 에이전트를 위한 권장 프로젝트 디렉토리 구조

AI 코딩 도구가 프로젝트를 한눈에 이해하고 코드를 생성할 수 있도록 다음 프로젝트 구조를 제안합니다.

```text
legal-agentic-rag/
├── README.md
├── pyproject.toml
├── data/
│   ├── raw_markdown/           # 기존 Markdown 법령 파일 레포지토리
│   └── knowledge_graph.json    # Rule-parser로 생성된 KG 데이터
├── scripts/
│   ├── parse_markdown.py       # Markdown 헤더 기반 Chunking 스크립트
│   └── build_graph.py          # 정규식 기반 참조/위임 연관관계 추출 스크립트
├── src/
│   ├── main.py                 # FastAPI 엔드포인트
│   ├── config.py               # 환경 변수 및 가중치/임계값 설정
│   ├── core/
│   │   ├── vector_db.py        # Qdrant/Chroma 연동 모듈
│   │   ├── graph_db.py         # NetworkX 그래프 탐색 모듈
│   │   └── trust_engine.py     # 신뢰도 점수(T) 산출 및 Reject 판정 로직
│   ├── agents/
│   │   ├── orchestrator.py     # LangChain/LangGraph 에이전트 워크플로우
│   │   └── tools/              # Web Search 및 문서 검토 툴
│   └── eval/
│       ├── ragas_eval.py       # RAGAS 기반 정량 평가 로직
│       └── logger.py           # LangSmith Audit Logging 연동
└── frontend/                   # Web 대화형 UI 및 Admin Dashboard
```
