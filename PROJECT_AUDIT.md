# Project Audit — 기능 구현·런타임 안정성 (코드 수정 없음)

> 종류: 기능 구현·런타임 안정성 중심 One-Shot 감사. 제품 코드는 수정하지 않았다.
> 감사일: 2026-12-20 · 감사 범위: 진입점부터 수집 → EPUB → 업로드 → 이력/공유폴더 → 서버/스케줄러/업데이터 → GUI 전 흐름
> 대상 버전: v1.5.0 (`a56de2f`). 이전 감사(2026-11-29 보고서, v1.4.3~v1.4.5 후속 기록)는 본문 §4 앞에서 재확인한 뒤 대체한다.
> 방법: 문서·설정·빌드 파일 열람, CodeGraph 호출관계 분석 5회, 소스 직접 열람, 기존 테스트 실행, 격리된 임시 경로 재현 1회.
> 운영 데이터를 건드리지 않았고 패키지를 설치하지 않았다.

## 1. Executive Summary

전체 상태는 안정화 단계이며 Critical에 해당하는 확정 문제는 없다.
SQLite 이력은 PK `(url, device_ip)`와 트랜잭션·WAL·스레드 락으로 보호되고,
설정은 원자 교체·CAS revision·구조 검증으로 보호되며,
공유폴더 쓰기는 읽기-검증-후-쓰기 순서와 tombstone으로 보호된다.
2026-11-29 감사의 Medium 3건(EPUB 부분 파일 잔존, 종료 시 백업 push 생략, 다이제스트 거짓 실패)은
현재 코드에서 수정된 채로 확인됐다.

이번 감사(v1.5.0 대상)에서 새로 확정한 문제는 6건이며 모두 Low 5건·Medium 1건이다.
데이터 파괴 경로는 없고, 최악의 현실 영향은 "실험적 재전송 작업이 손상 파일 때문에 매번 실패"와
"가져오기·검증 경계의 사소한 불일치" 수준이다.

데이터 손상 가능성: 직접적인 유실·파괴 경로는 확인되지 않았다.
응답 유실 시 재전송(duplicate)은 설계상 수용된 것으로 보이며 receipt 미보장은 구현 요구가 아니다.

가장 먼저 수정할 문제 3개:

1. [ISSUE-001](#issue-001-손상된-news_retry-저장소가-재전송-작업을-매번-실패시킨다) — 손상된 실험 저장소의 자가 격리 (Medium)
2. [ISSUE-002](#issue-002-opml-가져오기-중복-판정과-파이프라인-소스-식별이-대소문자-기준이-다르다) — 대소문자 정책 통일 (Low)
3. [ISSUE-003](#issue-003-알-수-없는-스크래퍼-타입이-attributeerror로-터진다) — 팩토리 오류 명확화 (Low)

## 2. Project Understanding

### 목적

Xteink X3/X4(CrossPoint 펌웨어) e-ink 리더기용 뉴스·콘텐츠 수집 → EPUB 빌드 → 무선 전송 자동화 데스크톱 앱이다.
SQLite로 기기별 전송 이력을 추적해 증분 동기화하고, Calibre 서재·기기 파일 관리·OPDS/대시보드 서버·
공유폴더 다중 PC 동기화를 제공한다. v1.5.0에서 미리보기 판정, 최근 동기화 결과 저장, OPML 교환,
일괄 이력 조회, 실험적 뉴스 EPUB 재전송이 추가됐다.

### 구조

| 모듈 | 역할 |
|------|------|
| [x3_websync.py](/C:/twbeatles-repos/xteink-x3-websync/x3_websync.py) | 진입점. `--sync`·`--smoke`·`--check-update`·`--recover-config`·`--apply-update`·GUI 분기 |
| [pipeline/service.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/service.py) | SyncService 파사드. 락·설정·백업 훅·위임 |
| [pipeline/sync_pipeline.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sync_pipeline.py) | 전체 동기화 본체. per_site/daily_digest 분기 |
| [pipeline/selected_sync.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/selected_sync.py) | 선택 동기화. 취소 보존 push 규칙 보유 |
| [pipeline/preview.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/preview.py) | 미리보기. 수집만 수행하고 DB 오류를 분리 보고 |
| [pipeline/news_retry.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/news_retry.py) | 실험적 뉴스 EPUB 재전송 저장소 (기본 꺼짐) |
| [pipeline/sources.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sources.py) | 피드 URL 기반 소스 식별. 표시 이름과 분리 |
| [scrapers/](/C:/twbeatles-repos/xteink-x3-websync/websync/scrapers/factory.py) | 13종 수집기 + 팩토리. `fetch_url`이 https 강제·리다이렉트 SSRF 가드·16MB 상한·재시도 제공 |
| [epub/](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/builder.py) | 빌드 파사드. 파일명 정본은 `filenames.py` |
| [upload/](/C:/twbeatles-repos/xteink-x3-websync/websync/upload/uploader.py) | 병렬 업로드·재시도. 기기 파일 API는 `device_client.py` |
| [db/history.py](/C:/twbeatles-repos/xteink-x3-websync/websync/db/history.py) | SQLite 기기별 이력 + 삭제 tombstone |
| [config/manager.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/manager.py) | 설정 CRUD·원자 저장·CAS revision·명시적 복구 |
| [backup/service.py](/C:/twbeatles-repos/xteink-x3-websync/websync/backup/service.py) | 공유폴더 정본 pull/push·tombstone·replica 병합 |
| [scheduler/manager.py](/C:/twbeatles-repos/xteink-x3-websync/websync/scheduler/manager.py) | schtasks/launchd/crontab. Windows 작업 XML 상태 조회 포함 |
| [servers/](/C:/twbeatles-repos/xteink-x3-websync/websync/servers/dashboard/handler.py) | OPDS 카탈로그·인증 대시보드 |
| [core/update/](/C:/twbeatles-repos/xteink-x3-websync/websync/core/update/installer.py) | Ed25519 서명 검증·스테이징·이동식 교체·rollback |
| [watch/](/C:/twbeatles-repos/xteink-x3-websync/websync/watch/retry.py) | Calibre 폴더 감시 + 영속 재시도 큐 |
| [gui/](/C:/twbeatles-repos/xteink-x3-websync/websync/gui/sync_tab/schedule.py) | CustomTkinter 5탭. 워커 스레드 + `root.after` 콜백 |

### 저장 방식

- `config.json` — 설정 정본. 원자 교체 + `.bak` + revision CAS
- `sync_history.db` — 로컬 전송 이력 캐시. WAL, `timeout=10.0`, 클래스 공용 스레드 락
- 공유폴더 `sites.json`·`synced_posts.json` — 다중 PC 정본. tombstone 포함
- `last_sync_result.json` — 설치별 최근 전체 동기화 결과 1건. 공유 백업에 포함하지 않음
- `news_retry_jobs.json` — 실험적 재전송 작업. 최근 7일·최대 20건
- `output/` — 생성 EPUB, `logs/` — 일별 로그

### 외부 의존성

필수: `requests`·`beautifulsoup4`·`lxml`·`ebooklib`·`customtkinter`·`cryptography`.
선택(`requirements-optional.txt`): Pillow·`googletrans`·`youtube-transcript-api`·`watchdog`.
릴리스는 [requirements-lock.txt](/C:/twbeatles-repos/xteink-x3-websync/requirements-lock.txt) 고정 버전을 설치한다.
경량 EXE는 선택 의존성을 제외한다.

### 실행 흐름

```
GUI 동기화 버튼 / --sync / 대시보드 POST /api/sync
  → SyncService._try_acquire_pipeline_locks (스레드 락 + 프로세스 파일 락, 비차단)
    → maybe_backup_pull (실패 시 전송 전 중단)
    → _run_pipeline_body (전송 성공분 mark_synced_many, state["marked"] 누적)
      → per_site: 스크랩 → needs_sync_many → 번역/요약(취소점 포함)
        → EpubBuilder.build → upload_to_targets(only_ips) → 성공분만 기록
      → daily_digest: 동일하되 합본 build_digest, digest_success 기준으로 판정
    → _push_after_full_sync (기록이 있으면 best-effort push, 취소 상태는 보존)
```

## 3. Audit Coverage & Limitations

### 확인한 모듈

진입점·파이프라인 5종(전체·선택·미리보기·EPUB만·재시도)·이력 DB·설정 관리·검증·OPML·백업·업로더·
기기 클라이언트·로컬 다운로드·EPUB 빌더/파일명·스크래퍼 베이스·팩토리·소스 식별·스케줄러·
대시보드 핸들러·OPDS·프로세스 락·빌드 스펙·CI 워크플로·GUI 스케줄/사이트 믹스인을 직접 열람했다.

### CodeGraph 분석

`mcp__codegraph.codegraph_explore` 5회로 파이프라인·설정·백업·업로드·스케줄러·업데이터·서버의
호출 관계와 영향 범위를 확인했고, 생략된 분기는 직접 열람으로 보완했다.
CodeGraph 결과는 정적 호출 그래프이며 Tk 콜백·스레드 경계·런타임 config 분기는 과소표시될 수 있다.

### 수행한 테스트

- `pytest --collect-only -q`: 873건 수집
- `python x3_websync.py --smoke`: `Xteink X3 WebSync v1.5.0 smoke check OK`
- `test_preview`·`test_sync_result_summary`·`test_opml`·`test_db`·`test_pipeline_cancel_push`: 33건 통과
- `test_db`·`test_config_manager`·`test_backup_service`·`test_epub_filenames`·`test_epub_build_atomicity`·`test_scheduler`: 71건 통과
- 격리 재현 스크립트(임시 경로만 사용, 운영 데이터 미접촉): 손상 재시도 저장소 읽기, 소스 ID 대소문자,
  `get_scraper(None)` 동작 확인
- 참고: PowerShell 래퍼가 pytest의 stderr 경고(`pytest-asyncio` deprecation)를
  NativeCommandError로 감싸 종료 코드 1을 보고했으나 테스트 결과 자체는 전부 통과다.

### 미확인 영역

실기기(CrossPoint HTTP API) 전송·수신, 실제 RSS/블로그 라이브 수집(`WEBSYNC_LIVE_CONTRACTS=1` 미실행),
Windows `schtasks`·macOS `launchctl` 실등록(감사 환경은 Windows지만 스케줄러 실등록은 미수행),
PyInstaller frozen EXE 빌드·실행, Linux·macOS 실기, GUI 실제 조작을 재현하지 않았다.

### 이전 감사 지적 재확인

- EPUB 실패 원자성(부분 파일 삭제): [builder.py](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/builder.py) 28~34행·172~181행에 존재 확인.
- 취소·예외 시 best-effort push: [service.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/service.py) 453~471행·473~505행에 존재 확인.
- 다이제스트 판정 분리: [sync_pipeline.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sync_pipeline.py) 516~548행에 존재 확인.
- 업로더 진단 dict 스레드 지역화: [uploader.py](/C:/twbeatles-repos/xteink-x3-websync/websync/upload/uploader.py) 300~301행·365~366행에 존재 확인.
- 타임스탬프 UTC 정규화·릴리스 락파일: [history.py](/C:/twbeatles-repos/xteink-x3-websync/websync/db/history.py) 148~203행,
  [requirements-lock.txt](/C:/twbeatles-repos/xteink-x3-websync/requirements-lock.txt)에 존재 확인.
- v1.4.4 스크래퍼 진단 3건은 이번에 코드를 다시 열람하지 않아 재확인하지 않았다.

## 4. Findings

### [ISSUE-001] 손상된 news_retry 저장소가 재전송 작업을 매번 실패시킨다

- 위치: [news_retry.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/news_retry.py) `NewsRetryStore.read` 52~62행, 호출자 [service.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/service.py) `retry_news_epubs` 594~634행
- 심각도 및 우선순위: Medium / P3 (실험 기능이며 기본 꺼짐이라 노출 범위가 좁다)
- 신뢰도: Confirmed
- 문제 및 발생 조건: `news_retry_jobs.json`이 비어 있거나·잘리거나·버전이 다르면 `read()`가
  `JsonReadError`·`ValueError`를 던진다. `retry()`는 이를 잡지 않고, `retry_news_epubs`는
  push 시도 후 `record_job_failure`하고 예외를 다시 던진다. GUI 재시도 버튼도 같은 경로라
  저장소가 고쳐질 때까지 재전송 작업 전체가 매번 실패한다. 디스크가 가득 찼을 때의 부분 쓰기,
  클라우드 동기화 폴더에 둘 경우의 잘린 파일 등 현실적인 손상 경로가 있다.
- 실제 영향: 실험 기능을 켠 사용자에서 재전송이 영구 불능이 된다. 전송 이력·EPUB 자체는 안전하고,
  파일을 지우면 복구되지만 그 절차가 화면·로그에 안내되지 않는다.
- 코드·테스트 근거: 52~62행의 엄격 검증과 호출자의 그대로-던지기 구조. 격리 재현 결과는
  `corrupt-read -> JsonReadError`, `bad-version -> ValueError`다.
  기존 테스트(`test_pipeline_http_integration.py` 129~181행)는 정상 저장소만 다루고 손상 저장소를 다루지 않는다.
- 반증 검토 및 보호 장치: "공유 백업처럼 읽기-검증-후-쓰기라 괜찮지 않나"를 검토했으나,
  이 저장소는 검증 실패 시 호출자 상태를 바꾸지 않는 대신 작업 전체를 중단시킨다.
  Watch 재시도(`watch/retry.py`)의 `valid_pending_job`은 손상 항목을 빈 상태로 취급해 계속 진행하므로
  대조적으로 이쪽만 엄격하다. 손상 시 예외가 GUI 워커 오류 대화상자로 수습되어 크래시는 아니다.
- 호출 관계 및 영향 범위: `retry_news_epubs` → `NewsRetryStore.retry` → `read`.
  영향은 뉴스 탭 재시도 버튼 1경로로 한정된다. 일반 동기화·선택 동기화는 이 파일을 읽지 않는다.
- 권장 수정 방향: `read()` 손상 시 파일을 `.corrupt.<id>.json`으로 보존하고 빈 목록으로 시작한 뒤
  경고를 남긴다(백업 공유 JSON의 손상 처리와 같은 정책). 버전 불일치도 동일하게 취급한다.
- 회귀 테스트: 손상·버전 불일치 파일을 둔 뒤 `retry_news_epubs`가 실패 대신 빈 요약으로 끝나고,
  보존 파일이 생기며, 이후 정상 `remember`·`retry`가 동작함을 assert한다.

### [ISSUE-002] OPML 가져오기 중복 판정과 파이프라인 소스 식별이 대소문자 기준이 다르다

- 위치: 가져오기 [sites.py](/C:/twbeatles-repos/xteink-x3-websync/websync/gui/sync_tab/sites.py) 333~343행,
  식별 [sources.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sources.py) 15~18행
- 심각도 및 우선순위: Low / P3
- 신뢰도: Confirmed
- 문제 및 발생 조건: OPML 검토 화면은 `site["url"].lower()`로 기존 소스와 비교해 중복을 건너뛴다.
  반면 파이프라인 소스 ID는 `hashlib.sha256(url 원문)`이라 경로 대소문자만 다른 두 URL은 서로 다른 소스다.
  `https://x.example/Feed`를 가진 사용자가 `https://x.example/feed`를 OPML로 가져오면
  "중복"으로 건너뛰어지지만, 파이프라인 관점에서는 별개 피드라 절대 합쳐지지 않는다.
- 실제 영향: 드문 주소 쌍에서만 발생하고, 건너뛰기는 안전한 쪽(미등록)으로 기울어 데이터 위험은 없다.
  다만 "왜 안 들어오나" 혼란과, 반대로 소문자 충돌로 스킵된 피드가 실은 별개 소스일 수 있다는 점이 남는다.
- 코드·테스트 근거: 격리 재현에서 `source_id` 대소문자 변형 비교가 다름(False)을 확인했다.
  `test_opml.py`는 중복·깨진 XML을 다루지만 대소문자 변형 케이스는 없다.
- 반증 검토 및 보호 장치: `merge_imported_sites`도 소문자로 비교해 정책이 일관되므로 우발적 중복 등록은 막힌다.
  피드 URL 대소문자를 보존하는 정책(개선 계획 B1) 자체는 의도된 것이다. 문제는 두 정책의 충돌이다.
- 호출 관계 및 영향 범위: OPML 검토 → `merge_imported_sites` → 설정 저장. 파이프라인 소스 그룹핑·이력 키에는 영향 없고 가져오기 UX에만 영향 준다.
- 권장 수정 방향: 대소문자만 다른 URL을 중복이 아니라 별도 후보로 보여주고 그룹명에 차이를 표시하거나,
  반대로 소스 ID도 호스트 소문자·경로 원문 같은 명시 규칙으로 문서화한다. 어느 쪽이든 한곳에 주석으로 남긴다.
- 회귀 테스트: 대소문자만 다른 피드 쌍을 OPML로 가져올 때의 후보 수와 저장 후 `source_id`가 서로 다름을 assert한다.

### [ISSUE-003] 알 수 없는 스크래퍼 타입이 AttributeError로 터진다

- 위치: [factory.py](/C:/twbeatles-repos/xteink-x3-websync/websync/scrapers/factory.py) 41~45행
- 심각도 및 우선순위: Low / P3
- 신뢰도: Confirmed
- 문제 및 발생 조건: `get_scraper`가 `scraper_type.lower()`를 먼저 호출한다.
  `type`이 `None`·숫자 등 문자열이 아니면 `AttributeError`가 나고, 의도된 `ValueError` 안내가 나가지 않는다.
  설정 검증은 구조 문제를 경고로만 남기고 로드는 진행되므로, 수동 편집된 `config.json`의
  `"type": null`이 파이프라인까지 도달할 수 있다. GUI 사이트 대화상자는 타입을 제한하므로 GUI 경로에서는 도달하지 않는다.
- 실제 영향: 해당 사이트가 `site_errors`로 격리되고 로그에 내부 오류 문자열이 남는다.
  파이프라인 전체가 죽지는 않으므로 영향은 진단 품질 저하에 그친다.
- 코드·테스트 근거: 격리 재현에서 `get_scraper(None)` → `AttributeError`를 확인했다.
  호출자([sync_pipeline.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sync_pipeline.py) 191~378행,
  [preview.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/preview.py) 121~167행)는
  포괄 `except`로 사이트 오류로 수습하므로 크래시는 아니다.
- 반증 검토 및 보호 장치: `_shape_issues`가 비문자열 타입을 구조 문제로 잡지만 거부하지 않으므로 막지 못한다.
  정상 설정에서는 도달하지 않는다.
- 호출 관계 및 영향 범위: 전체·미리보기 수집 경로. 수정은 팩토리 1곳이면 양쪽이 함께 개선된다.
- 권장 수정 방향: `lower()` 호출 전에 문자열 검사를 넣고 기존 `ValueError(t("factory.unsupported", ...))`로 통일한다.
- 회귀 테스트: `get_scraper(None)`·`get_scraper(123)`이 `ValueError`임을 assert한다.

### [ISSUE-004] 대시보드 로그 API가 최신 로그 파일 전체를 메모리에 읽는다

- 위치: [handler.py](/C:/twbeatles-repos/xteink-x3-websync/websync/servers/dashboard/handler.py) 104~132행
- 심각도 및 우선순위: Low / P3
- 신뢰도: Likely
- 문제 및 발생 조건: `/api/log`가 최신 로그 파일의 전 행을 `readlines()`로 읽은 뒤 하위 100줄만 반환한다.
  일별 로그가 비대해지면(장문 번역·요약 로그, 대량 사이트) 요청마다 수십 MB를 읽는다.
  `MAX_POST_BYTES` 같은 요청 측 상한은 있으나 응답 측 상한은 없다.
- 실제 영향: 로컬 LAN 대시보드의 일시적 메모리·지연 증가. 인증이 필요하므로 외부 남용 경로는 막혀 있다.
  현재 로그 규모에서는 체감되지 않을 가능성이 크다.
- 코드·테스트 근거: 123~129행의 전량 읽기 구조. `test_dashboard_request_contract.py`는 계약을 다루고
  대용량 로그 케이스는 없다.
- 반증 검토 및 보호 장치: 인증 필요 + 100줄 슬라이스로 응답 크기는 제한된다. 서버는 스레드 기반이라
  한 요청이 블로킹해도 다른 요청은 처리된다.
- 호출 관계 및 영향 범위: 대시보드 5초 자동 갱신 폴링이 이 경로를 때리므로, 로그가 클수록 매번 반복 비용이 든다.
- 권장 수정 방향: 뒤에서부터 청크 단위로 읽어 100줄을 모으는 방식으로 바꾼다(표준 tail 읽기).
- 회귀 테스트: 수만 줄 로그 픽스처에서 `/api/log`가 하위 100줄과 같은 내용을 반환하고 메모리 상한(예: 파일 크기 대비 작은 상수)을 넘지 않음을 assert한다.

### [ISSUE-005] 이력 일괄 조회가 읽기 전용 스냅샷에 명시적 BEGIN을 건다

- 위치: [history.py](/C:/twbeatles-repos/xteink-x3-websync/websync/db/history.py) 238~256행
- 심각도 및 우선순위: Low / P3
- 신뢰도: Likely
- 문제 및 발생 조건: `synced_keys_for_urls`가 SELECT 전용인데 `conn.execute("BEGIN")`을 먼저 수행한다.
  이 함수는 클래스 공용 `_db_lock` 안에서 돌며 500건씩 나눠 조회하므로, 기사·기기 조합이 클 때
  락 보유 시간이 길어진다. 같은 락을 쓰는 기록 경로(`mark_synced_many`)와 이력 탭 조회가 대기한다.
- 실제 영향: 현재 규모에서는 측정되지 않았고, v1.5.0 일괄화로 단건 조회 대비 총량은 줄었다.
  문제는 악화가 아니라 불필요한 트랜잭션 + 긴 락 보유의 조합이다.
- 코드·테스트 근거: 248행의 BEGIN과 244행의 락 범위. 쓰기가 없는 SELECT에 BEGIN이 필요하지 않다.
- 반증 검토 및 보호 장치: `_connect`가 종료 시 commit하므로 BEGIN이 남아도 데이터 오손은 없다.
  SQLite 읽기 잠금은 짧고 WAL 모드라 크래시로 번지지 않는다.
- 호출 관계 및 영향 범위: 전체·선택·미리보기의 모든 미전송 판정. 영향은 대기 시간에 한정된다.
- 권장 수정 방향: BEGIN 제거, 또는 스냅샷 일관성이 필요하면 `BEGIN IMMEDIATE`가 아니라
  읽기 일관 목적을 주석으로 남기고 락 범위를 재검토한다.
- 회귀 테스트: 500건 초과 URL 픽스처에서 기존 판정과 동일 결과를 assert하는 동등성 테스트(성능 단언 없이).

### [ISSUE-006] 미리보기가 서비스 업로더를 재사용하지 않고 일회성 인스턴스를 만든다

- 위치: [preview.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/preview.py) 80~88행
- 심각도 및 우선순위: Low / P3
- 신뢰도: Confirmed
- 문제 및 발생 조건: 미리보기가 `service.uploader` 대신 같은 설정값으로 `X3Uploader`를 새로 만든다.
  대상 목록 구성(`_build_target_list`) 로직이 두 경로에 중복되어, 한쪽만 바뀌면 미리보기의
  미전송 판정과 실제 전송 대상이 어긋날 수 있다. 현재는 같은 입력이라 결과는 같다.
- 실제 영향: 현재 동작 불일치는 없다. 미래 변경 시의 드리프트 위험이다.
- 코드·테스트 근거: 82~88행의 직접 생성 코드. `test_preview.py`는 판정 동등성을 다루지만
  업로더 공유 여부는 다루지 않는다.
- 반증 검토 및 보호 장치: 입력값이 동일하므로 오늘의 미리보기 결과는 정확하다.
  미리보기는 업로드를 하지 않아 취소 콜백·재시도 설정 차이의 영향도 없다.
- 호출 관계 및 영향 범위: 미리보기 1경로. 수정해도 전송 경로는 그대로다.
- 권장 수정 방향: 서비스에 대상 목록 구성 헬퍼를 두고 미리보기·본 파이프라인이 공유한다.
- 회귀 테스트: 기기 추가·주소 변경 설정에서 미리보기 노출 기사 집합과 전체 동기화 전송 기사 집합이 같음을 assert한다.

## 5. Potential Functional Gaps

확인된 공백(Confirmed), 가능성 높은 공백(Likely), 검증 필요 가설(Speculative)을 구분한다.

- Confirmed Gap — 작업 루트에 무시 대상 런타임 잔재가 남아 있다.
  `sync_history.db`·`x3_websync_pipeline.lock`이 작업 루트에 존재한다.
  `.gitignore`로 커밋은 차단되지만(`*.db*`·`*.lock`), 사람이 루트에서 `--sync`를 돌리면
  이 파일들이 실제 사용자 데이터와 뒤섞일 수 있다. 이전 감사에서 지적됐으나 해소되지 않았다.
  `websync/mobile/` 아래에 소스 없는 `__pycache__` 잔재도 있다(무시 규칙이라 커밋되지는 않음).
- Confirmed Gap — 정적 타입 게이트가 사실상 비활성이다.
  [pyrightconfig.json](/C:/twbeatles-repos/xteink-x3-websync/pyrightconfig.json)이
  `report*`를 전부 `none`으로 끄고 있어 통과가 당연하다.
  [ruff.toml](/C:/twbeatles-repos/xteink-x3-websync/ruff.toml)은 E4/E7/E9/F/I/B만 본다.
- Likely Gap — 설정 저장(`_save_config_unlocked`)이 `allow_nan` 없이 직렬화한다.
  명시적 복구 경로는 `allow_nan=False`를 쓰는데 일반 저장은 쓰지 않는다.
  검증이 NaN을 구조 문제로 잡지만 거부하지 않으므로, 수동 편집으로 들어온 NaN이
  그대로 파일에 기록될 수 있다. Python `json`은 읽지만 엄격한 파서는 실패한다.
- Likely Gap — 서버 정지의 조용한 비동기 잔여.
  OPDS·대시보드 서버가 `daemon_threads=False`로 진행 중 요청을 끝까지 처리하므로,
  `stop()` 후에도 스트리밍 바이트가 잠시 흐를 수 있다. 크래시는 아니나 "정지됨" 표시와 실제가 어긋난다.
- Speculative — 기기 측 동일 경로 업로드 의미 미확인.
  같은 파일명 재전송이 덮어쓰기인지 중복 생성인지는 펌웨어 동작이라 코드로 확정되지 않는다.
  실기기 검증 절차(`docs/AUDIT_VALIDATION.md`)가 필요하다.
- Speculative — 전송 receipt(응답 유실) 미보장.
  업로드 POST 성공 응답이 유실되면 재전송된다. Watch 재시도 주석도 exactly-once를 부정한다.
  설계상 수용된 것으로 보이며 구현 요구가 아니다. 기록용으로 남긴다.

## 6. Documentation Mismatches

정면 불일치는 1건, 사소한 어긋남 2건이다.

- [README.md](/C:/twbeatles-repos/xteink-x3-websync/README.md) 71행의 빠른 시작이
  `xteink-crosspoint-websync-v1.4.5.exe`를 안내하지만 현재 버전은 v1.5.0이다.
  다운로드 파일명 안내가 한 버전 뒤처져 있다.
- 작업 루트 잔재(§5 첫 항목): README·DEVELOPER가 "소스 체크아웃 루트에서 `--sync`를 직접 실행하면
  `sync_history.db`·락이 생긴다"고 경고하지만, 잔재 정리 절차(삭제해도 되는지, 언제 지우는지)는 없다.
- AGENTS.md·CLAUDE.md 구조도에 `websync/mobile/`이 없는데, 실제로는 소스 없는 빈 디렉터리
  (+ `__pycache__` 잔재)만 있다. 기능 공백이 아니라 위생 문제이며, 디렉터리 제거로 해소된다.

대조 결과 일치한 항목: "13종 스크래퍼" = `SCRAPER_TYPES` 13개·`factory._scrapers` 13개 일치.
spec hiddenimports 요구(`local_path`·`filenames`·`sources`·`retry`·`config_recovery`·`news_retry`·`opml`)는
[x3_websync.spec](/C:/twbeatles-repos/xteink-x3-websync/x3_websync.spec)에 전부 존재한다.
CI 구성 서술(Linux 전체·Windows 핵심 계약·macOS 전체+optional)은 `.github/workflows/test.yml` 3잡과 일치한다.

## 7. Recommended Fix Plan

제품 코드는 이번 감사에서 수정하지 않았다. 아래는 순서와 의존성 기준 제안이다.

### 즉시 수정 (작고 독립적)

1. ISSUE-001: 손상 저장소 자가 격리(보존 후 빈 시작 + 경고). 의존성 없음. 난이도 낮음.
2. ISSUE-003: 팩토리 비문자열 타입 방어. 의존성 없음. 난이도 낮음.
3. README 빠른 시작 파일명을 v1.5.0으로 갱신. 의존성 없음. 난이도 낮음.

### 안정성 개선 (다음 릴리즈)

4. ISSUE-002: OPML 대소문자 정책 통일 또는 화면 안내. `merge_imported_sites`와 함께 수정. 난이도 낮음.
5. ISSUE-006: 미리보기·본 파이프라인 대상 목록 헬퍼 공유. 난이도 낮음.
6. ISSUE-005: 일괄 조회 BEGIN 제거 + 동등성 테스트. 난이도 낮음.
7. `_save_config_unlocked`에 `allow_nan=False` 추가(복구 경로와 통일). 난이도 낮음.
8. 루트 잔재 정리 절차 문서화 + `mobile/` 빈 디렉터리 제거. 난이도 낮음.

### 구조 개선 (후순위)

9. ISSUE-004: 대시보드 로그 tail 읽기. 폴링 부하와 함께 본다. 난이도 중간.
10. 서버 `stop()` 후 진행 중 요청 추적·명시. 난이도 중간.
11. pyright 규칙 단계적 활성화(`epub`·`upload` 스코어의 `reportArgumentType` 추가 이후 중단됨). 난이도 중간.

## 8. Test Recommendations

- 단위 — ISSUE-001: 손상·버전 불일치 저장소에서 빈 요약 + 보존 파일 + 이후 정상 동작.
- 단위 — ISSUE-003: `get_scraper(None)`·`get_scraper(123)` → `ValueError`.
- 단위 — ISSUE-002: 대소문자 변형 피드 쌍의 OPML 후보 수와 `source_id` 분리.
- 단위 — ISSUE-005: 500건 초과 픽스처의 판정 동등성. `remap_legacy_star_to_device` 다중 기기 경계 유지.
- 통합 — 대시보드 `/api/log` 대용량 픽스처의 하위 100줄 동등성.
- 통합 — 미리보기·전체 동기화의 기사 집합 동등성(기기 추가·주소 변경 설정).
- 통합 — FakeCrosspointServer 기반 뉴스 재시도 4시나리오(성공·응답 유실·파일 변경·백업 실패)는 이미 존재하며 유지한다.
- 동시성 — 대용량 POST 중 `shutdown_pipeline` 반환 후 워커 생존 assert(기존 `test_pipeline_cancel_push` 영역 확장).
- 플랫폼별 — Windows `schtasks /TR` 261자 초과 사전 거부(단위), Linux 크론 읽기 실패 시 기존 크론 보존,
  macOS unload 실패 시 plist 보존(기존 영역의 경계 케이스 유지).
- 회귀 — 전체 873건 + `--smoke`를 수정 PR마다 실행. frozen 검증은 릴리즈 전
  `scripts/verify_isolated_build.py`·`scripts/verify_update_swap.py`.
- 미수행 — 실기기·실사이트 라이브(`WEBSYNC_LIVE_CONTRACTS=1`)·frozen EXE·스케줄러 실등록은
  이번 감사에서 실행하지 않았으므로 릴리즈 전 별도 검증이 필요하다.

## 9. Final Assessment

| 영역 | 평가 | 근거 |
|------|------|------|
| 기능 정확성 | 양호 | 수집→중복제거→빌드→미전송 기기만 전송→성공분만 기록이 정확하다. 이번 6건은 진단 품질·가져오기 UX·실험 기능에 국한된다 |
| 런타임 안정성 | 양호 | 락·재시도·협력 취소·서버 라이프사이클이 갖춰져 있다. 이전 감사의 drain·판정 문제가 수정된 채로 확인됐다 |
| 데이터 무결성 | 양호 | PK+트랜잭션+WAL, 원자 저장+CAS+구조 검증, tombstone 병합. 확정 손상 경로 없음 |
| 오류 복구 | 보통 | 사이트별 격리·DB 오류 중단·백업 실패 명시·업데이트 rollback이 있다. ISSUE-001의 손상 저장소 자가 복구만 빠져 있다 |
| 호환성 | 보통 | schtasks/launchd/crontab 분기·OEM 디코딩·normcase·frozen 경로 분기가 실장됐다. 실기기·실스케줄러는 미검증이라 상향 유보 |
| 테스트 신뢰도 | 양호 | 873건 수집·핵심 104건 직접 실행 통과·contract/회귀 테스트가 실제 보호망 역할을 한다 |

실제로 먼저 수정할 문제 3개: ISSUE-001(손상 저장소 자가 격리) → ISSUE-002(OPML 대소문자 정책) →
ISSUE-003(팩토리 오류 명확화) 순이다.

## 10. Follow-up (2026-12-20)

> 후속 개선: 2026-12-20 감사 지적 전체를 같은 작업트리에서 수정했다. 항목별 대조표와 검증 근거는 (docs/AUDIT_IMPLEMENTATION.md)에 기록한다.

위 6건과 감사 제안 5건을 모두 구현하고 회귀 테스트를 추가했다. 제품 동작 변경은 권고 범위로 한정한다.

- ISSUE-001: 손상된 저장소를 `.corrupt.<id>.json`으로 보존하고 빈 목록으로 시작한다. `tests/test_news_retry_store.py` 6건 신설.
- ISSUE-002: `classify_import_rows`로 정확 중복·대소문자 변형을 분리 집계하고 검토 화면에 변형 건수를 별도 안내한다. `sources.source_id`에 정책 주석. `tests/test_opml.py` 1건 추가.
- ISSUE-003: `ScraperFactory.get_scraper`가 비문자열 타입을 `ValueError`로 안내한다. `tests/test_scraper_factory.py` 1건 추가.
- ISSUE-004: `/api/log`가 뒤에서 청크 단위로 끝 100줄만 읽는 `tail_text`를 쓴다. `tests/test_dashboard_log_mtime.py` 2건 추가.
- ISSUE-005: `synced_keys_for_urls`의 읽기 전용 BEGIN을 제거한다. `tests/test_db.py`에 1200건 전수 동등성 1건 추가.
- ISSUE-006: `SyncService.build_uploader_from_config`를 본 파이프라인과 미리보기가 공유한다. `tests/test_preview.py` 1건 추가.
- 설정 저장 `allow_nan=False` 통일. `tests/test_config_input_recovery.py` 1건 추가.
- 서버 stop 진행 중 요청 기록은 이미 구현돼 있었고 `tests/test_http_server_lifecycle.py` 1건으로 고정했다.
- pyright `reportAssignmentType`·`reportReturnType`·`reportAttributeAccessIssue`를 `epub`·`upload` 스코프에 추가해 0 errors를 유지한다(`sys._MEIPASS` 접근 1건을 `getattr`로 수정).
- README 빠른 시작 파일명을 v1.5.0으로 갱신하고, DEVELOPER.md 잔재 정리 절차를 보강하고, 무시 대상이던 빈 `websync/mobile/` 디렉터리를 제거했다.
