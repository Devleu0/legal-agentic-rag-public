# 데이터 준비

[README](../../README.md) › [설치와 실행](setup.md) · **데이터 준비** · [API](api.md)

원문(약 3.55GB)과 그로부터 만든 청크 저장소·지식 그래프·Qdrant 벡터(합쳐 약 53GB)는 Git에 없습니다. **보통은 [2. 팀 공유 데이터로 복원](#2-팀-공유-데이터로-복원하기)하면 됩니다(임베딩 비용 0).** 원문이나 전처리를 바꿨을 때만 [3. 직접 만들기](#3-직접-만들기-청크그래프벡터-색인)를 합니다. 다시 색인하면 OpenAI Batch를 새로 제출해 비용이 듭니다.

- [1. 원문 데이터](#1-원문-데이터)
- [2. 팀 공유 데이터로 복원하기](#2-팀-공유-데이터로-복원하기)
- [3. 직접 만들기: 청크·그래프·벡터 색인](#3-직접-만들기-청크그래프벡터-색인) · [Qdrant 벡터 저장소](#qdrant-벡터-저장소)
- [4. 출처와 재현성](#4-출처와-재현성)

## 1. 원문 데이터

`raw_markdown/`에는 법령 Markdown 원문을 둡니다. 현재 로컬 데이터는 다음 네 컬렉션입니다.

| 디렉터리 | 데이터 |
| --- | --- |
| `admrule-kr-main/` | 행정규칙 |
| `legalize-kr-main/` | 법령 |
| `ordinance-kr-main/` | 자치법규 |
| `precedent-kr-main/` | 판례 |

현재 작업공간의 원문은 약 3.55GB이며, Git에는 포함하지 않습니다. 원본은 상류에서 갱신될 수 있으므로 직접 수정하지 마세요.

### 새 작업공간에서 원문 받기

데이터가 없는 작업공간에서 필요한 저장소만 내려받습니다. 이미 같은 디렉터리가 있으면 다시 clone하지 마세요. 지금 색인과 같은 원문이 필요하면 받은 뒤 [2절](#내용)의 커밋으로 맞춥니다.

```powershell
New-Item -ItemType Directory -Force data\raw_markdown | Out-Null
git clone --depth 1 https://github.com/legalize-kr/admrule-kr.git data\raw_markdown\admrule-kr-main
git clone --depth 1 https://github.com/legalize-kr/legalize-kr.git data\raw_markdown\legalize-kr-main
git clone --depth 1 https://github.com/legalize-kr/ordinance-kr.git data\raw_markdown\ordinance-kr-main
git clone --depth 1 https://github.com/legalize-kr/precedent-kr.git data\raw_markdown\precedent-kr-main
```

## 2. 팀 공유 데이터로 복원하기

공유 폴더에는 앱 실행에 필요한 데이터가 모두 들어 있습니다. 받아서 넣기만 하면 되고,
OpenAI 임베딩을 다시 만들 필요가 없습니다(비용 0).

| 파일 | 크기 | 넣을 위치(프로젝트 루트 기준) |
| --- | --- | --- |
| legal_chunks-…snapshot | 약 34GB | 아무 곳(아래 4단계에서 경로 지정) |
| chunks.sqlite3 | 9.4GB | `data\processed\chunks.sqlite3` |
| knowledge_graph.sqlite3 | 0.5GB | `data\knowledge_graph.sqlite3` |
| article_dates.sqlite3 | 33MB | `data\article_dates.sqlite3` |
| SHA256SUMS.txt | 작음 | 참고용: 위 네 파일의 SHA-256 |

### 내용
- 청크 3,906,595개(문서 318,351건) 전부에 `text-embedding-3-small` 벡터(1536차원)가 들어 있는 Qdrant 컬렉션 `legal_chunks`
- 조례 청크에 지역 필드(`region`, 예: "대구광역시/동구")가 붙어 있어, 질문한 지역의 조례만 찾습니다.
- 법령 조문마다 시행일(`data\article_dates.sqlite3`). 없어도 앱은 돌아가지만 시행일이 법령 단위로 나옵니다.
  원문이 있으면 `python scripts\build_article_dates.py`로 직접 만들 수도 있습니다(1~2분).
- 원문: legalize-kr 저장소 4개를 2026-10-13에 받은 아래 커밋으로 고정했습니다(공유 폴더의 `PINNED_COMMITS.json`에도 있음). 원문에서 다시 만들 때만 필요합니다.
  `admrule-kr` `bd0dbd93428`, `legalize-kr` `6e1112acf0`, `ordinance-kr` `232bce62b22`, `precedent-kr` `50ebb1d74d`
- 만든 날: 2026-10-30(코드 `main` `47f911a` 기준). 원문이나 파서를 바꾸면 청크 id·본문이 달라질 수 있으니 이 네 파일은 한 세트로 쓰세요.

### 예전 데이터를 이미 받았다면
- **2026-10-30 데이터:** 조문별 시행일 파일만 받아 `data\article_dates.sqlite3`에 둡니다. 다른 파일은 그대로입니다.
- **2026-10-24 데이터:** `chunks.sqlite3`와 `knowledge_graph.sqlite3`는 그때와 같습니다(`SHA256SUMS.txt`로 비교할 수 있습니다). 그때 스냅샷에는 조례 지역 필드가 없으니, 새 스냅샷과 조문별 시행일 파일을 받아 아래 3단계부터 진행합니다. 기존 컬렉션을 덮어쓰므로, 먼저 Qdrant를 끄세요.

### 복원 순서 (Windows PowerShell, 프로젝트 루트에서)
1. 프로젝트를 받고 [설치와 실행의 "환경 설치와 설정"](setup.md#1-환경-설치와-설정)대로 `.venv`와 `.env`를 준비합니다.
   Qdrant v1.19.2 Windows 실행 파일을 내려받아 `tools\qdrant\qdrant.exe`에 둡니다([Qdrant 벡터 저장소](#qdrant-벡터-저장소)).
2. 무결성 확인(권장). 각 파일의 출력이 `SHA256SUMS.txt`의 값과 같아야 합니다. 큰 파일은 몇 분 걸립니다.
   ```powershell
   (Get-FileHash <파일 경로> -Algorithm SHA256).Hash.ToLower()
   ```
3. 스냅샷을 뺀 세 파일(청크 저장소, 그래프, 조문별 시행일)을 위 표의 위치에 복사합니다.
4. Qdrant를 스냅샷에서 복원하며 띄웁니다. 처음 한 번만 `--snapshot`을 붙이고, 이후에는 빼고 실행합니다.
   ```powershell
   tools\qdrant\qdrant.exe --config-path config\qdrant.yaml --snapshot "<스냅샷 경로>:legal_chunks" --force-snapshot
   ```
   `--force-snapshot`은 이미 있는 `legal_chunks` 컬렉션을 덮어씁니다(처음 설치라면 없어도 됩니다).
   복원 후 http://127.0.0.1:6333/collections/legal_chunks 에서 `points_count`가 3906595,
   `status`가 `green`이고 `payload_schema`에 `region`이 있는지 확인합니다.
5. [설치와 실행의 "실행"](setup.md#3-실행)대로 API와 화면을 띄웁니다.
   `http://127.0.0.1:8000/health`에서 `graph_ready: true`, `vector_index.ready: true`면 끝입니다.

### 주의
- 디스크는 복원 후 약 53GB(Qdrant 약 43GB + 청크 저장소 9.4GB + 그래프 0.5GB)를 씁니다.
  복원하는 동안에는 스냅샷 파일 공간(약 34GB)이 더 필요합니다.
- RAM이 16GB면 Qdrant가 약 6GB를 씁니다. 가상머신·게임·브라우저 탭을 많이 띄우면 검색이 시간 초과될 수 있습니다.
- 데이터를 잃었을 때도 `index_vectors_batch.py`로 다시 색인하지 말고 이 스냅샷으로 복원하세요. 다시 색인하면 OpenAI Batch를 새로 제출해 비용이 듭니다.
- 공유 폴더에는 감사 로그(`data\audit.sqlite3`)와 `.env`가 없습니다. 감사 로그는 API를 처음 띄울 때 새로 만들어집니다.

## 3. 직접 만들기: 청크·그래프·벡터 색인

파싱 산출물은 `data\processed\chunks.jsonl`, 청크 저장소는 `data\processed\chunks.sqlite3`, 그래프는 `data\knowledge_graph.sqlite3`, 조문별 시행일은 `data\article_dates.sqlite3`(`scripts\build_article_dates.py`), 벡터는 로컬 Qdrant(`data\qdrant\`)에 생성됩니다. 조례의 지역 필드(`region`)는 색인할 때 같이 씁니다(`qdrant_store.chunk_payload`). 파서 실행 시 기존 청크 JSONL 파일은 덮어씁니다. 데이터나 전처리 결과를 바꿨다면 그래프와 벡터 인덱스도 다시 생성해야 합니다.

명령은 반드시 아래 순서로 실행합니다. 모든 산출물은 로컬 `data\` 아래에 생성되며 Git에 포함되지 않습니다.

### 먼저 일부 파일로 확인

```powershell
python scripts\parse_markdown.py --max-files 100
python scripts\build_chunk_store.py
python scripts\build_graph.py
python scripts\index_vectors.py --max-chunks 100 --skip-existing
```

색인 스크립트(`index_vectors.py`, `index_vectors_batch.py`)는 Qdrant에 씁니다. Qdrant 서버가 실행 중이고 청크 저장소가 먼저 만들어져 있어야 합니다. 컬렉션이 없으면 만들고, 있으면 그대로 써서 이미 색인된 청크는 건너뜁니다.

- `parse_markdown.py`: 최대 100개 Markdown 파일을 읽어 `data\processed\chunks.jsonl`을 만듭니다. 제한 없이 실행할 때는 `--max-files 100`을 제거합니다.
- `build_chunk_store.py`: 청크를 `data\processed\chunks.sqlite3`에 저장합니다.
- `build_graph.py`: 청크 저장소에서 조문 참조 그래프를 만들어 `data\knowledge_graph.sqlite3`에 씁니다. 실제 청크로 이어지는 연결만 저장하므로, API는 그래프를 메모리에 올리지 않고 디스크에서 바로 조회합니다. "이 조문을 인용한 판례"를 찾는 역방향 색인과 질문 속 법령 이름을 알아보기 위한 법령명 표도 함께 만듭니다.
- `index_vectors.py`: 동기식 소량 임베딩 검증에 사용합니다. 전체 색인은 `index_vectors_batch.py`로 Batch API에 제출합니다.

### 전체 자료 처리

샘플 확인이 끝나면 다음처럼 실행합니다.

```powershell
python scripts\parse_markdown.py
python scripts\build_chunk_store.py
python scripts\build_graph.py
python scripts\build_article_dates.py
python scripts\index_vectors_batch.py
```

- `build_chunk_store.py`는 청크 본문과 메타데이터를 저장합니다. 법령명과 조문 번호, 또는 원문 경로로 조문을 바로 찾을 수 있고, 본문이 30자 미만인 청크(`is_short`)와 본문이 같은 중복 청크(`duplicate_of`)를 표시합니다. 전체 코퍼스 기준 약 4분이 걸리고 약 9.4GB입니다.
- `build_article_dates.py`는 법령 조문마다 개정 표시와 부칙에서 시행일을 계산합니다(1~2분, 경로는 `ARTICLE_DATES_PATH`, [D-04](../decisions.md#데이터와-색인)). 없어도 앱은 돌아가지만 시행일이 법령 단위로 나옵니다.
- `index_vectors_batch.py`는 전체 임베딩을 OpenAI Batch API로 제출합니다.

Batch API 작업은 비동기이며 완료에 최대 24시간이 걸릴 수 있습니다.

- 진행 상태와 작업 ID는 `data\processed\batch_index\manifest.json`에 저장됩니다(다른 곳을 쓰려면 `--work-dir`). 중단 후에는 같은 명령(같은 `--work-dir`)으로 재실행하면 기존 작업을 이어서 확인하며, 이미 색인된 청크는 다시 임베딩하지 않습니다.
- 입력은 파일당 최대 45,000개 청크로 나누고, 한 번에 하나의 Batch만 제출해 API 할당량 초과를 피합니다.
- 이미 완료된 manifest로 다시 실행하면 처리할 작업이 없어 아무것도 쓰지 않습니다. 원문이나 임베딩 모델을 바꾸려면 기존 manifest를 보존한 채 같은 경로에서 재실행하지 마세요.
- 작은 검증 실행은 `--max-chunks 100 --work-dir data\processed\batch_index_smoke`를 사용합니다.
- API 서버를 재시작하거나 화면을 여는 것만으로 코퍼스를 다시 임베딩하지는 않습니다. 질의할 때는 질의 임베딩과 답변 생성 API 호출이 발생합니다.

청크 수와 텍스트 양에 따라 임베딩 비용이 달라집니다. 색인 전에 `--max-chunks`로 소량 시험을 권장합니다. `--max-files 100`과 `--max-chunks 100`은 **동일한 제한이 아닙니다**. 앞은 원문 파일 수, 뒤는 파싱된 청크 수를 제한합니다.

주의: 파서 실행 시 기존 `data\processed\chunks.jsonl`을 새 결과로 덮어씁니다. 전체 데이터로 전환할 때는 전체 파싱을 다시 실행하고, 그 결과에 대해 그래프를 다시 만든 뒤 전체 벡터 색인을 실행하세요.

### 판례 인용 색인 (선택)

판례 보기 화면의 "이 판례를 인용한 판례 N건"([D-69](../decisions.md#화면))은 판례끼리의 인용을 담은 색인 파일 `data\precedent_citations.sqlite3`(경로는 `PRECEDENT_CITATIONS_PATH`)에서 셉니다. 없어도 앱은 돌아가고, 그 칸만 "아직 만들지 않았어요"로 나옵니다. 그래프(`data\knowledge_graph.sqlite3`)에는 판례끼리의 연결이 없고 `scripts\build_graph.py`가 그 파일을 통째로 다시 만들기 때문에, 색인은 별도 파일입니다. 모델·임베딩 호출 없이 청크 저장소만 읽는 무료 로컬 작업입니다.

```powershell
python scripts\build_precedent_citations.py
```

- 판례 청크 중 `## 참조판례` 절만 읽어 사건번호를 꺼내고(`precedent_citations.parse_cited_cases`), 우리 자료의 판례 파일 이름(`법원_선고일_사건번호.md`)과 맞춥니다. 같은 사건번호가 여러 법원에 있으면 적힌 선고일·법원으로 좁히고, 그래도 하나로 정해지지 않으면 연결하지 않습니다.
- 표 `precedent_citations(citing_document_id, cited_case_number, cited_date, cited_court, cited_document_id)`: 우리 자료에 없는 사건은 `cited_document_id`가 `NULL`인 채로 남습니다. 표 `citation_counts`는 판례마다 인용한 판례 수, 표 `meta`는 진행 위치(`checkpoint`)와 완료 표시(`complete`)입니다.
- 같은 실행이 뒤집힌 판례도 표 `precedent_overrulings`에 담습니다([D-73](../decisions.md#화면)). `## 참조판례` 절에서 사건번호 바로 뒤의 `(변경)`·`(판례변경)`·`(본판결로 변경)`·`(폐기)`·`(일부폐기)`(`precedent_citations.parse_overruled_marks`)와, 판결 본문에서 "이 판결의 견해에 배치되는 범위에서 … 변경하기로 한다" 문장에 적힌 사건번호(`parse_overruling_sentences`)를 읽습니다. `source`는 `reference` 또는 `body`이고, 한 사건이 둘 다면 `reference`입니다. 변경된 판례(`overruled_document_id`)를 인용 색인과 같은 방식으로 우리 판례에 잇고, 하나로 정해지지 않으면 `NULL`로 두며, 변경한 판결이 더 앞선 날짜이면 버립니다. 옛 색인에는 `meta.overrulings_complete`가 없어 같은 명령이 이 부분만 더하고, 없으면 화면은 뒤집힘을 표시하지 않습니다.
- 판례 본문(`판례내용`) 속 일반 사건번호는 읽지 않습니다. 모든 본문 청크를 읽어야 해서 오래 걸립니다.
- 다시 실행해도 안전합니다. 중간에 멈추면 같은 명령이 마지막 위치부터 이어서 하고, 끝난 색인은 그대로 두고 개수만 출력합니다. 처음부터 다시 만들려면 `--rebuild`를 붙입니다.
- 센 수는 우리 자료 안의 판례만 기준이라 실제 인용 수보다 적을 수 있습니다.

### Qdrant 벡터 저장소

벡터 검색은 로컬 Qdrant 서버(v1.19.2)를 사용합니다([D-01](../decisions.md#데이터와-색인)). 실행 파일은 Git에 없으니 공식 [릴리스 페이지](https://github.com/qdrant/qdrant/releases)에서 Windows용을 내려받아 `tools\qdrant\qdrant.exe`에 둡니다. 설정은 `config/qdrant.yaml`을 쓰고, 데이터는 `data\qdrant\`에 저장됩니다.

```powershell
tools\qdrant\qdrant.exe --config-path config\qdrant.yaml
```

색인이나 복원 직후에는 Qdrant가 HNSW 인덱스와 int8 양자화를 만듭니다. 진행 중에는 `/health`의 `collection_status`가 `yellow`, 끝나면 `green`입니다.

## 4. 출처와 재현성

상류 저장소 및 원천 데이터의 수집·라이선스 정보는 각 저장소 README와 공지에서 확인하세요. 재현이 필요하면 데이터 출처, 가져온 날짜, 상류 revision/커밋 ID, 전처리 설정을 별도 메타데이터로 기록할 수 있습니다. 자격 증명이나 대용량 원문은 기록하거나 Git에 올리지 마세요.

최신 법령의 효력이나 특정 시점의 법령 상태가 중요하다면 국가법령정보센터 등 공식 원문과 대조하세요.
