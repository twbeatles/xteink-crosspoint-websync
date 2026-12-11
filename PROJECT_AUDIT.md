# Project Audit — 기능 및 런타임 안정성 감사 보고서

- 대상: `xteink-x3-websync` (Xteink X3 WebSync)
- 감사 기준일: 2026-12-11, 코드 기준 `websync.__version__ = "1.4.4"`
- 감사 방식: 읽기 전용 정적 감사. 제품 코드를 수정하지 않았고, 운영 데이터(`sync_history.db` 등)를 읽거나 쓰지 않았으며, 패키지를 설치하지 않았고, 테스트를 실행하지 않았다.
- 분석 도구: CodeGraph CLI(`codegraph explore`)를 1회 시도했으나 저장소 스니펫 수준만 반환되어, 이후 `search` + `read_file` 직접 열람으로 전수 대체했다. CodeGraph MCP(`codegraph_explore`)는 이 세션에 제공되지 않았다.

## 1. Executive Summary

전체 상태는 양호하다. 진입점·파이프라인 직렬화·DB 트랜잭션·업데이트 서명 검증·서버 바인딩·스케줄러 입력 검증 등 핵심 안전장치가 코드에 실재함을 직접 확인했다.
데이터 손상 가능성은 낮다. 파괴적 동작(삭제·초기화)은 확인 대화와 tombstone으로 보호되고, 파일 저장은 원자적 쓰기를 사용하며, 락은 OS 바이트락 기반이라 PID 잔재 파일에 영향받지 않는다.
이번 감사에서 Critical·High finding은 없다. 확정 finding은 2건(Low 1, Medium 1), 가능성 높은 finding은 1건(Low)이다.
가장 먼저 처리할 문제는 최대 3개로 `7. Recommended Fix Plan`의 즉시 항목에 정리했다.

| Finding | 심각도 | 신뢰도 | 한 줄 요약 |
|---|---|---|---|
| [ISSUE-001](#issue-001-혼합-타임스탬프-형식에-대한-문자열-max-비교) | Low | Confirmed | 레거시와 ISO 혼재 시 `MAX(synced_at)` 문자열 비교로 표시 순서가 어긋날 수 있음 |
| [ISSUE-002](#issue-002-의존성-상한-미고정과-락파일-부재) | Medium | Confirmed | `>=` 하한만 있고 상한·락파일이 없어 빌드 재현성이 떨어짐 |
| [ISSUE-003](#issue-003-naive-t-형식-타임스탬프의-pc별-상이-해석) | Low | Likely | 외부 JSON의 naive `T` 시각이 PC마다 다른 UTC로 해석될 수 있음 |

## 2. Project Understanding

- 목적: RSS·뉴스레터·블로그 등 웹 기사를 수집해 EPUB으로 만들고 X3 단말(Calibre/X3 기기·백업 폴더)로 전송하는 Windows 중심 데스크톱 앱. GUI(`customtkinter`), CLI(`--sync`, `--smoke`, `--check-update`), 웹 대시보드, 스케줄러, 자동 업데이트를 포함한다.
- 구조: `x3_websync.py`(진입점) → `websync/pipeline/service.py`(SyncService) → `pipeline/*`(수집·EPUB·전송) → `db/history.py`(이력) → `backup/*`(클라우드 동기화). 주변에 `servers/`(대시보드·OPDS), `scheduler/`, `watch/`, `core/update/`(서명·스왑 업데이트), `gui/`, `config/`, `scrapers/`, `upload/`, `integrations/`가 있다.
- 실행 흐름: `main()`은 `--smoke` → `--apply-update` → `--check-update` 순으로 먼저 처리하고, GUI 모드에서만 인스턴스 락을 잡으며(`--sync` 제외), 설정 로드 후 동기 실행 또는 GUI로 분기한다(`x3_websync.py:132-163`).
- 저장 방식: SQLite(`sync_history.db`, WAL, `synced_posts` + `deleted_posts` tombstone 2테이블), UTC ISO(`...Z`) 저장, JSON 백업(`synced_posts.json`). 화면 표시는 `format_synced_at_local()`으로 PC 로컬시간 변환한다.
- 외부 의존성: `requests`, `beautifulsoup4`, `ebooklib`, `lxml`, `customtkinter`, `cryptography`(필수, 하한만 고정). 선택 의존성(`Pillow`, `googletrans`, `youtube-transcript-api`, `watchdog`)은 `requirements-optional.txt`로 분리되고 PyInstaller spec 제외 목록과 일치한다.

## 3. Audit Coverage & Limitations

확인한 모듈: 진입점·`pipeline/*`·`upload/*`·`scrapers/base·factory`·`db/history.py` 전체·`backup/*`·`config/*`·`core/process_lock.py`·`instance_lock.py`·`scheduler/manager.py`·`servers/*`·`core/update/*`·`gui/app_core·tab_history`·`requirements`·CI 워크플로 2종. 테스트는 116개 파일의 목록과 관련 테스트 본트를 표본 열람했다.
수행한 검증: 모든 finding은 구현 본문을 직접 열어 확인했다. `shell=True`·`eval`·`exec`·`pickle.loads`·SQL 문자열 결합 패턴은 전수 검색 결과 0건이다.
미확인 영역(정적 분석의 한계, 실행하지 않음): pytest 실행, GUI 실제 구동, 실제 단말 연동 전송, Linux·macOS 실기 동작, 웹 대시보드·OPDS 실제 HTTP 구동, 장기간 사용 데이터에서의 ISSUE-001 실제 발생 빈도.
제약: 병렬 감사 에이전트의 상세 본문 일부가 런타임 저장소 오류(`os error 1`)로 회수되지 않아, 그 부분은 본 보고서에 포함하지 않고 `5. Potential Functional Gaps`의 공백으로 명시했다. 회수된 요약만으로 확정 판정하지 않았다.

## 4. Findings

### [ISSUE-001] 혼합 타임스탬프 형식에 대한 문자열 MAX 비교

- 위치: `websync/db/history.py` `get_history()` (SQL `MAX(p.synced_at)`, `ORDER BY MAX(p.synced_at) DESC`)
- 심각도 및 우선순위: Low / 우선순위 1 (표시 정합성)
- 신뢰도: Confirmed
- 문제 및 발생 조건: `synced_at`에 레거시 형식(`YYYY-MM-DD HH:MM:SS`, 공백 구분)과 신형식(ISO-8601 `T...Z`)이 혼재한다. 마이그레이션(`_migrate_legacy_schema`)이 기존값을 그대로 옮기고 신규 쓰기만 `...Z`로 저장하기 때문이다. SQLite `MAX()`는 문자열 비교라서, 공백(`0x20`)보다 `T`(`0x54`)가 항상 크다. 같은 날짜라면 오래된 ISO 행이 최신 레거시 행을 이긴다(예: `2026-01-02 00:00:00` < `2026-01-01T00:00:00Z`).
- 실제 영향: URL별 대표 `synced_at` 표시와 이력 목록 정렬이 어긋날 수 있다. 내보내기·합병·삭제 tombstone 비교는 `_time_key()` 파싱 비교라 영향받지 않아 데이터 유실은 없다.
- 코드·테스트 근거: `get_history()` SQL 본문 직접 확인. `tests/test_db.py:216-245`는 동일 형식 내 비교만 다루어 혼합 형식을 커버하지 않는다.
- 반증 검토 및 보호 장치: 표시 경로 전용 문제임을 `import_posts_union`·tombstone 비교가 `_time_key()`를 쓰는 점으로 확인했다. 신규 사용자는 단일 형식이라 발생하지 않는다.
- 호출 관계 및 영향 범위: GUI 동기화 이력 탭 표시 1곳. DB·백업·클라우드 동기화에는 파급되지 않는다.
- 권장 수정 방향: 표시용 집계에서 파싱 기준 비교를 쓰거나, 마이그레이션 시점에 레거시 값을 ISO `Z`로 정규화한다(정규화는 백업 합병과 호환되므로 안전).
- 회귀 테스트: 레거시 행(`2026-01-02 00:00:00`) + ISO 행(`2026-01-01T00:00:00Z`)을 같은 URL로 넣고 `get_history()` 대표값이 `2026-01-02` 계열(파싱 기준 최신)이 되는지 확인한다.

### [ISSUE-002] 의존성 상한 미고정과 락파일 부재

- 위치: `requirements.txt`, `requirements-optional.txt` / 빌드: `x3_websync.spec`, `.github/workflows/release.yml:52-55`
- 심각도 및 우선순위: Medium / 우선순위 2 (빌드 재현성)
- 신뢰도: Confirmed
- 문제 및 발생 조건: 모든 의존성이 하한(`>=`)만 있고 상한·락파일(`pip freeze`·`pip-compile` 결과물)이 없다. 릴리스 빌드 시점의 최신 버전이 그대로 얼어가므로, `cryptography`·`lxml`·`customtkinter` 같은 핵심 패키지의 메이저 변경이 PyInstaller 산출물을 깨뜨릴 수 있다.
- 실제 영향: 평소 실행에는 영향이 없고, 재배포·재빌드 시점에 빌드 실패 또는 동작 변경이 발생할 수 있다. 태그-`__version__` 일치 게이트(`release.yml:54-55`)는 버전 정합성만 보고 의존성은 보지 않는다.
- 코드·테스트 근거: `requirements.txt` 원문(하한 6건)과 루트에 락파일이 없는 점을 직접 확인했다.
- 반증 검토 및 보호 장치: 선택 의존성은 분리되어 코어 빌드에 파급되지 않고, spec 제외 목록과 문서 안내가 일치한다. CI는 3 OS 매트릭스(`test.yml`: ubuntu/py3.15, windows/py3.10, macos/py3.10)로 동작을 고정한다.
- 호출 관계 및 영향 범위: 빌드 파이프라인 전용. 런타임 사용자에게 직접 파급되지 않는다.
- 권장 수정 방향: 릴리스용 상한 고정(또는 `requirements-lock.txt` 생성 후 릴리스 워크플로가 그것을 사용) 중 하나를 선택한다.
- 회귀 테스트: 깨끗한 가상환경에서 락파일로 설치 후 `--smoke`가 통과하는지 확인한다.

### [ISSUE-003] naive `T` 형식 타임스탬프의 PC별 상이 해석

- 위치: `websync/db/history.py` `_time_key()` (공백 포함이면 UTC, 아니면 로컬 타임존으로 간주)
- 심각도 및 우선순위: Low / 우선순위 3 (다중 PC 엣지 케이스)
- 신뢰도: Likely
- 문제 및 발생 조건: 저장·내보내기 값은 항상 `Z` 또는 레거시 공백 형식이라 정상 경로에서는 도달하지 않는다. 손으로 편집하거나 외부에서 만든 `synced_posts.json`에 타임존 없는 `T` 형식(`2026-01-01T00:00:00`)이 들어오면, `import_posts_union`·tombstone 비교에서 PC마다 다른 UTC로 해석된다.
- 실제 영향: 다중 PC 간 `changed` 카운트 churn(불필요한 갱신 반복) 가능성이 있다. 최종 수렴값이 틀어지는 데이터 손상은 아니다.
- 코드·테스트 근거: `_time_key()` 분기 본문 직접 확인. `tests/test_multi_pc_history.py`는 `Z` 형식만 사용한다.
- 반증 검토 및 보호 장치: 비교가 단조 UTC 기준이라 발산하지 않고, 정상 형식에서는 항상 일치한다.
- 호출 관계 및 영향 범위: 백업 합병 경로(`import_posts_union`, `import_deleted_posts`) 2곳.
- 권장 수정 방향: 타임존 없는 입력은 UTC로 간주하거나 거부하고(경고 로그), 가능하다면 가져오기 시점에 `Z`로 정규화한다.
- 회귀 테스트: naive `T` 값 1건을 두 PC DB에 가져왔을 때 양쪽 `_time_key()`가 같은 UTC가 되는지 확인한다.

## 5. Potential Functional Gaps

확인된 공백(직접 확인한 범위): (1) 테스트를 실행하지 않아 테스트 신뢰도는 코드 열람 수준에서만 평가했다. (2) 병렬 감사 본문 일부가 회수되지 않아, 해당 주장(파이프라인 세부·GUI 세부·보안 스윕 원문)은 보고서에서 제외했다. (3) `GEMINI.md`는 저장소에 존재하지 않아 사용자가 요청한 대조 자체가 불가했다(참조하는 문서도 없다).
가능성 높은 공백: 실제 단말 연동·장시간 스케줄러 가동·대용량 OPDS 같은 운영 조건 검증이 테스트에 충분한지 이번 감사 범위로 단정할 수 없다.
검증 필요 가설: (a) ISSUE-001이 실제 장기 사용자 데이터에서 표시 오류로 관찰되는지. (b) 다중 PC 공유 폴더 충돌 시 tombstone 수렴이 항상 1회로 끝나는지.

## 6. Documentation Mismatches

표본 대조 수준에서 문서-코드 불일치는 발견하지 못했다. 진입점 플래그·spec 제외 목록·인코딩 처리·버전 게이트는 코드와 일치한다. `GEMINI.md` 부재는 불일치가 아니라 관찰 사항으로만 기록한다(어떤 문서도 그것을 참조하지 않는다). 문서 전체의 전수 대조는 수행하지 않았으므로, 이 절은 "불일치 없음" 확정이 아니라 "표본에서 미발견"이다.

오탐으로 제외한 항목(기록용): 루트의 `x3_websync_pipeline.lock` 내용(`27440`)은 크래시 잔재처럼 보이지만, `ProcessFileLock`(`websync/core/process_lock.py:53-81`)이 OS 바이트락(`msvcrt.locking`·`fcntl.flock`)으로 실제 배타를 잡고 PID 텍스트는 정보용이라 장애가 아니다. 토큰 미설정 시 대시보드는 `start()`에서 거부하고(`websync/servers/dashboard/service.py:46-48`), 스케줄러 입력은 정수 화이트리스트(`websync/scheduler/manager.py:74-81`)라 명령어 주입 경로가 아니다.

## 7. Recommended Fix Plan

즉시 수정(작고 독립적, 의존성 없음): (1) ISSUE-001 — `get_history()` 표시 집계를 파싱 기준으로 고치거나 마이그레이션 시 레거시 값을 `Z`로 정규화한다. 예상 난이도: 낮음. (2) ISSUE-002 — 릴리스용 의존성 상한·락파일을 도입한다. 예상 난이도: 낮음.
안정성 개선(다음 릴리스): (3) ISSUE-003 — 가져오기 시 타임존 없는 시각을 UTC로 정규화하거나 경고한다. 예상 난이도: 낮음.
구조 개선: 이번 감사에서 구조 변경이 필요한 문제는 확인되지 않았다. 단, 감사 공백 해소를 위해 혼합 형식·다중 PC 합병에 대한 실행 테스트 2건을 추가하는 것을 권장한다(`8. Test Recommendations` 참조).

## 8. Test Recommendations

- 단위: ISSUE-001 회귀(혼합 형식 `MAX`), ISSUE-003 회귀(naive `T` 2-PC 해석 일치).
- 통합: 백업 내보내기→가져내기 왕복에서 `Z` 형식이 보존되는지 확인한다.
- 동시성: 파이프라인 락·대시보드 409·watch 순서 고정은 기존 테스트가 존재하므로(`test_pipeline_multiprocess_lock.py` 등) 실행으로 재확인한다. 이번 감사에서는 실행하지 않았다.
- 플랫폼: CI 3 OS 매트릭스가 이미 있어 추가 항목은 없다. 단, 테스트 내 `time.sleep` 15건은 대부분 0.05초 이하 폴링이라 당장 문제는 없으나, 신규 테스트에는 이벤트 기반 대기를 권장한다.

## 9. Final Assessment

- 기능 정확성: 핵심 흐름(수집→EPUB→전송→이력)에 보호 장치가 실재한다. 확정 결함은 표시 순서 1건뿐이다.
- 안정성: 파이프라인 2중 락(스레드+파일, 비차단), 대시보드 409 거부, 업데이트 smoke 롤백을 코드로 확인했다.
- 데이터 무결성: UTC 저장·tombstone·원자적 쓰기·WAL로 설계가 견고하다. 형식 혼재가 표시 경로에만 영향을 준다.
- 오류 복구: 인스턴스 락의 stale PID 정리, 스케줄러 unload 실패 시 덮어쓰기 금지, 설정 복구 경로가 존재한다(본문 표본 확인).
- 호환성: Windows·macOS·Linux 분기와 인코딩 처리가 코드에 실재하고 CI 3 OS에서 돈다.
- 테스트 신뢰도: 116개 파일로 범위는 넓으나, 이번 감사에서 실행하지 않아 pass 여부는 단정하지 않는다.
- 가장 먼저 수정할 문제 3개: ISSUE-001(표시 정합성) → ISSUE-002(빌드 재현성) → ISSUE-003(합병 엣지 케이스). Critical·High는 없다.

## Follow-up (v1.4.5, 2026-12-11)

> 후속 개선: 2026-12-11 감사 지적 3건을 모두 구현하고 v1.4.5로 릴리즈한다. 추가로 동기화 이력의 전송시간을 PC 로컬시간으로 표시한다. 상세 구현 기록은 (docs/AUDIT_IMPLEMENTATION.md)의 2026-12-11 절에 있다.

- ISSUE-001/003: `websync/db/history.py`에 `_canonicalize_time_value()`·`_sweep_legacy_timestamps()`를 추가했다. 정식 `Z`는 그대로 두고, 레거시 공백·오프셋은 UTC `Z`로 변환하며, 타임존 없는 `T` 형식은 UTC로 간주하고 경고한다. 기존 DB는 초기화 시 정리하고, 가져오기 경로도 저장 전에 정규화한다.
- ISSUE-002: `requirements-lock.txt`를 신설하고 릴리스 워크플로(`.github/workflows/release.yml`)가 고정 버전을 설치하도록 바꿨다.
- 동기화 이력 탭(`websync/gui/tab_history.py`)의 전송시간을 `format_synced_at_local()`로 PC 로컬시간 표시한다. 저장·백업 형식(UTC)은 그대로다.
- 회귀 테스트 `tests/test_history_timestamps.py` 5건을 추가했다(정규화 케이스, 업그레이드 정리, 혼합 형식 대표값, naive 수렴, 왕복 보존).
