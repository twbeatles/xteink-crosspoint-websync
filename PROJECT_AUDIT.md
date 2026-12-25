# Project Audit — 기능 구현·런타임 안정성 (코드 수정 없음)

> 종류: 기능 구현·런타임 안정성 중심 One-Shot 감사. 제품 코드는 수정하지 않았다.
> 감사일: 2026-12-25 · 감사 범위: 진입점부터 수집 → EPUB → 업로드 → 이력/공유폴더 → 서버/스케줄러/업데이터 → GUI 전 흐름
> 대상 버전: v1.6.1 (`8205e5e`). 이전 감사(2026-12-20 보고서, v1.5.0 대상)의 지적 6건은 §3에서 재확인한 뒤 대체한다.
> 방법: 문서·설정·빌드 파일 열람, CodeGraph 호출관계 분석 6회, 소스 직접 열람, 기존 테스트 실행, 격리된 임시 경로 재현 1회(프로브 4건).
> 운영 데이터를 건드리지 않았고 감사에 불필요한 패키지를 설치하지 않았다.

## 1. Executive Summary

전체 상태는 안정화 단계이며 Critical에 해당하는 확정 문제는 없다.
SQLite 이력은 PK `(url, device_ip)`와 트랜잭션·WAL·스레드 락으로 보호되고,
설정은 원자 교체·CAS revision·구조 검증으로 보호되며,
공유폴더 쓰기는 읽기-검증-후-쓰기 순서와 tombstone으로 보호된다.
2026-12-20 감사의 6건(손상 재시도 저장소, OPML 대소문자, 팩토리 오류, 로그 tail 읽기, 일괄 조회 BEGIN, 미리보기 업로더)은
현재 코드에서 수정된 채로 재확인됐다(§3).

이번 감사(v1.6.1 대상)에서 새로 확정한 문제는 4건이며 모두 Low다.
데이터 유실·파괴 경로는 없고, 최악의 현실 영향은 "이미지가 조용히 빠진 EPUB 1건",
"극단적으로 긴 사이트 이름 1건의 빌드 실패", "대용량 파일 전송 중 취소 무응답",
"일시 파일 잠금 시 저장 실패 후 안전 중단" 수준이다.

데이터 손상 가능성: 직접적인 유실·파괴 경로는 확인되지 않았다.
실패 지점은 pull 실패 시 전송 전 중단, push 실패 시 명시적 실패, 사이트별 예외 격리,
원자 교체(fsinc 포함)로 fail-closed 되게 설계되어 있다.
응답 유실 시 재전송(duplicate)은 설계상 수용된 것으로 보이며 receipt 미보장은 구현 요구가 아니다.

가장 먼저 수정할 문제 3개:

1. [ISSUE-001](#issue-001-이미지-예산30초-소진-시-경고-없이-대체-텍스트로-조용히-탈락한다) — 예산 초과 skip에 경고 1줄 (Low)
2. [ISSUE-002](#issue-002-사이트-이름-길이-무제한으로-긴-파일명이-해당-사이트-빌드를-실패시킨다) — 파일명 길이 상한 (Low)
3. [ISSUE-003](#issue-003-업로드-타임아웃에-상한이-없어-대용량-파일에서-취소가-장시간-무응답이다) — 타임아웃 상한 (Low)

## 2. Project Understanding

### 목적

Xteink X3/X4(CrossPoint 펌웨어) e-ink 리더기용 뉴스·콘텐츠 수집 → EPUB 빌드 → 무선 전송 자동화 데스크톱 앱이다.
SQLite로 기기별 전송 이력을 추적해 증분 동기화하고, Calibre 서재·기기 파일 관리·OPDS/대시보드 서버·
공유폴더 다중 PC 동기화를 제공한다. v1.6.0에서 공유 JSON 원자 저장 재시도, v1.6.1에서 frozen 정리·HiDPI 대응이 추가됐다.

### 구조

| 모듈 | 역할 |
|------|------|
| [x3_websync.py](/C:/twbeatles-repos/xteink-x3-websync/x3_websync.py) | 진입점. `--sync`·`--smoke`·`--check-update`·`--recover-config`·`--apply-update`·GUI 분기, frozen 스테이징 가드 |
| [pipeline/service.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/service.py) | SyncService 파사드. 스레드+프로세스 락, 백업 pull/push, 파이프라인 5종 위임 |
| [pipeline/sync_pipeline.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sync_pipeline.py) | 전체 동기화 본체. per_site/daily_digest 분리 판정, 사이트별 예외 격리 |
| [pipeline/selected_sync.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/selected_sync.py) | 선택 동기화. 취소 보존 push 규칙, 기록분 best-effort push |
| [pipeline/preview.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/preview.py) | 미리보기. 수집만 수행하고 DB 오류를 분리 보고, 서비스와 같은 업로더 구성 사용 |
| [pipeline/epub_only.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/epub_only.py) | 선택 기사 EPUB만 생성. 전송·이력 없음, 번역/요약 미적용, 파이프라인 락 공유 |
| [pipeline/news_retry.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/news_retry.py) | 실험적 뉴스 EPUB 재전송 저장소. 손상 시 격리 후 빈 시작 |
| [pipeline/sources.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sources.py) | 피드 URL 기반 소스 식별. 표시 이름과 분리 |
| [pipeline/upload_results.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/upload_results.py) | 성공분 mark 엔트리 수집 헬퍼(멱등 REPLACE, 스냅샷 기반 skip) |
| [scrapers/](/C:/twbeatles-repos/xteink-x3-websync/websync/scrapers/factory.py) | 13종 수집기 + 팩토리. `fetch_url`이 https 강제·리다이렉트 SSRF 가드·16MB 상한·재시도 제공 |
| [epub/](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/builder.py) | 빌드 파사드. 부분 파일 삭제 후 실패 보고, 파일명 정본은 `filenames.py` |
| [epub/images.py](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/images.py) | 이미지 에셋. 책당 24MB·장당 4MB·32장·30초 예산, 실패분 대체 텍스트 |
| [upload/](/C:/twbeatles-repos/xteink-x3-websync/websync/upload/uploader.py) | 병렬 업로드·429/5xx·타임아웃 재시도. 기기 파일 API는 `device_client.py` |
| [upload/local_path.py](/C:/twbeatles-repos/xteink-x3-websync/websync/upload/local_path.py) | PC 저장명 정리·충돌 계획·원자 게시(승인 없는 replace 없음) |
| [db/history.py](/C:/twbeatles-repos/xteink-x3-websync/websync/db/history.py) | SQLite 기기별 이력 + 삭제 tombstone, 일괄 스냅샷 조회 |
| [config/manager.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/manager.py) | 설정 CRUD·원자 저장·CAS revision·명시적 복구 |
| [config/validator.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/validator.py) | 구조 오류(거부) vs 의미 경고(로드 유지) 분리, 비유한수 구조 거부 |
| [config/opml.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/opml.py) | OPML 교환. 크기·깊이·개수 상한, XXE 방어 파서, 대소문자 변형 분리 집계 |
| [backup/service.py](/C:/twbeatles-repos/xteink-x3-websync/websync/backup/service.py) | 공유폴더 정본 pull/push·tombstone·replica 병합, CAS 충돌 시 안전 실패 |
| [scheduler/manager.py](/C:/twbeatles-repos/xteink-x3-websync/websync/scheduler/manager.py) | schtasks/launchd/crontab. 읽기 실패 시 덮어쓰기 금지, Windows TR 261자 사전 거부 |
| [servers/](/C:/twbeatles-repos/xteink-x3-websync/websync/servers/dashboard/handler.py) | OPDS 카탈로그·인증 대시보드. 로그 tail 읽기, POST 64KB 상한 |
| [core/update/](/C:/twbeatles-repos/xteink-x3-websync/websync/core/update/installer.py) | Ed25519 서명 검증·스트리밍 해시 검증·이동식 교체·rollback |
| [core/frozen_cleanup.py](/C:/twbeatles-repos/xteink-x3-websync/websync/core/frozen_cleanup.py) | one-file 종료 시 DLL trash 이동, 다음 실행 끝자락에 정리 |
| [watch/](/C:/twbeatles-repos/xteink-x3-websync/websync/watch/retry.py) | Calibre 폴더 감시 + 영속 재시도 큐(2초~300초 backoff) |
| [gui/](/C:/twbeatles-repos/xteink-x3-websync/websync/gui/sync_tab/schedule.py) | CustomTkinter 5탭. 워커 스레드 + `root.after` 콜백, 종료 drain |

### 저장 방식

- `config.json` — 설정 정본. 원자 교체 + `.bak` + revision CAS
- `sync_history.db` — 로컬 전송 이력 캐시. WAL, `timeout=10.0`, 클래스 공용 스레드 락
- 공유폴더 `sites.json`·`synced_posts.json` — 다중 PC 정본. tombstone 포함
- `last_sync_result.json` — 설치별 최근 전체 동기화 결과 1건. 공유 백업에 포함하지 않음
- `news_retry_jobs.json` — 실험적 재전송 작업. 최근 7일·최대 20건, 손상 시 격리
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

진입점·파이프라인 5종(전체·선택·미리보기·EPUB만·재시도)·업로드 결과 헬퍼·이력 DB·설정 관리·검증·시크릿·OPML·백업·업로더·
기기 클라이언트·로컬 다운로드·EPUB 빌더/파일명/이미지/정제/CSS·스크래퍼 베이스·팩토리·소스 식별·스케줄러·
대시보드 핸들러/세션·OPDS·프로세스 락·frozen 정리·업데이터(매니페스트·설치·서비스)·번역/요약·Watch 재시도·
알림·Calibre·사이트 대화상자를 직접 열람했다.

### CodeGraph 분석

`mcp__codegraph.codegraph_explore` 6회로 파이프라인·설정·백업·이력·업로드·EPUB·스크래퍼·서버·스케줄러·업데이터·Watch의
호출 관계와 영향 범위를 확인했고, 생략된 분기는 직접 열람으로 보완했다.
CodeGraph 결과는 정적 호출 그래프이며 Tk 콜백·스레드 경계·런타임 config 분기는 과소표시될 수 있다.

### 수행한 테스트

- `pytest tests/ --collect-only -q`: 929건 수집
- `python x3_websync.py --smoke`: `Xteink X3 WebSync v1.6.1 smoke check OK`
- 핵심 영역 75건 통과: `test_db`·`test_config_manager`·`test_backup_service`·`test_epub_filenames`·`test_epub_build_atomicity`·`test_pipeline_cancel_push`·`test_news_retry_store`·`test_scraper_factory`·`test_opml`·`test_dashboard_log_mtime`
- 계약 영역 53건 통과 + 1건 스킵: `test_gui_tokens`·`test_hidpi_and_frozen_cleanup`·`test_backup_atomic_io`·`test_storage_isolation`
- 재시도·시크릿·정제·업로더 59건 통과: `test_news_retry_store`·`test_secrets`·`test_epub_sanitize`·`test_epub_structural_contract`·`test_uploader`·`test_device_download_conflicts`·`test_backup_crash_consistency`
- 격리 재현 스크립트(임시 경로만 사용, 운영 데이터 미접촉, 네트워크 미사용): 이미지 예산 초과·긴 파일명·단일 장문 로그·타임아웃 산식 4건
- 참고: PowerShell 래퍼가 pytest의 stderr 경고(`pytest-asyncio` deprecation)를 NativeCommandError로 감싸 종료 코드 1을 보고했으나 테스트 결과 자체는 전부 통과다.

### 미확인 영역

실기기(CrossPoint HTTP API) 전송·수신, 실제 RSS/블로그 라이브 수집(`WEBSYNC_LIVE_CONTRACTS=1` 미실행),
Windows `schtasks`·macOS `launchctl` 실등록(감사 환경은 Windows지만 실등록은 미수행),
PyInstaller frozen EXE 빌드·실행, Linux·macOS 실기, GUI 실제 조작, macOS 알림 경로를 재현하지 않았다.

### 이전 감사 지적 재확인

2026-12-20 감사의 6건은 v1.6.1 코드에서 수정된 채로 존재함을 재확인했다:

- 손상 재시도 저장소 자가 격리: [news_retry.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/news_retry.py) 60~92행(`_quarantine` 후 빈 시작)
- OPML 대소문자 변형 분리: [opml.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/opml.py) 82~110행(`classify_import_rows`)
- 팩토리 비문자열 타입 방어: [factory.py](/C:/twbeatles-repos/xteink-x3-websync/websync/scrapers/factory.py) 41~47행(`isinstance` 검사 후 `ValueError`)
- 대시보드 로그 tail 읽기: [handler.py](/C:/twbeatles-repos/xteink-x3-websync/websync/servers/dashboard/handler.py) 26~41행(뒤에서 청크 읽기)
- 일괄 조회 BEGIN 제거: [history.py](/C:/twbeatles-repos/xteink-x3-websync/websync/db/history.py) 238~257행(주석 포함)
- 미리보기 업로더 공유 구성: [preview.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/preview.py) 80~84행(`build_uploader_from_config`)

## 4. Findings

### [ISSUE-001] 이미지 예산(30초) 소진 시 경고 없이 대체 텍스트로 조용히 탈락한다

- 위치: [images.py](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/images.py) `ImageAssets.embed` 68~90행, 예산 [images.py](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/images.py) 27행(`deadline = monotonic + 30`)
- 심각도 및 우선순위: Low / P3 (이미지 포함 옵션을 켠 heavy 사이트에서만 체감, 책 자체는 정상 생성)
- 신뢰도: Confirmed
- 문제 및 발생 조건: `embed`는 캐시 미적중·이미지 32장 초과·30초 경과 시 다운로드 시도 없이 `cache[url] = None`으로 두고 `alt` 텍스트로 교체한다(76~79행). 다운로드 실패 경로(81~83행)는 `logger.warning`을 남기지만, 예산 초과 skip 경로는 로그가 전혀 없다. 이미지 많은 글에서 "왜 사진이 빠졌나"를 로그로 설명할 방법이 없다.
- 실제 영향: 진단 가능성 저하. 전송·이력·EPUB 구조는 정상이라 데이터 위험은 없다.
- 코드·테스트 근거: 격리 재현에서 deadline을 과거로 두고 `embed`를 실행하면 네트워크 없이 `<p>대체텍스트</p>`로 교체되고 경고 로그가 0건임을 확인했다. 기존 테스트(`test_epub_offline_images.py`)는 다운로드 실패·크기 상한을 다루고 예산 초과 skip의 로그는 다루지 않는다.
- 반증 검토 및 보호 장치: "조용한 열화도 설계 아닌가"를 검토했으나, 같은 함수의 다운로드 실패는 경고를 남기므로 정책이 일관되지 않다. 30초 예산 자체는 합리적이다.
- 호출 관계 및 영향 범위: `EpubBuilder.build` → `ImageAssets.embed` (챕터별). 미리보기·선택·EPUB만 경로에는 영향 없고, 전송 전 진단에만 영향 준다.
- 권장 수정 방향: skip 분기에 `logger.warning` 1줄 + 건수 집계(예: "이미지 N장 예산 초과로 생략")를 남긴다. 동작은 그대로 둔다.
- 회귀 테스트: deadline 경과 상태에서 `embed`가 alt 대체를 유지하면서 warning 1건 이상을 기록함을 assert한다(네트워크 없이 가능).

### [ISSUE-002] 사이트 이름 길이 무제한으로 긴 파일명이 해당 사이트 빌드를 실패시킨다

- 위치: 파일명 생성 [filenames.py](/C:/twbeatles-repos/xteink-x3-websync/websync/epub/filenames.py) `safe_site_component` 44~47행, 입력 [site_dialog.py](/C:/twbeatles-repos/xteink-x3-websync/websync/gui/sync_tab/site_dialog.py) 379행(`name_entry.get().strip()`, 길이 상한 없음)
- 심각도 및 우선순위: Low / P3 (단일 사이트 격리 실패, 크래시 없음)
- 신뢰도: Confirmed
- 문제 및 발생 조건: 사이트 이름은 GUI 한 줄 입력(붙여넣기로 임의 길이 가능)이나 수동 편집된 `config.json`으로 들어오고, `safe_site_component`는 문자 종류만 걸러 길이를 자르지 않는다. 240자 이름이면 `epub_basename` 결과 265자로 Windows 파일명 255자 상한을 넘겨 쓰기에 실패한다. 격리 재현에서 240자 입력 → 파일명 265자를 산식으로 확인했다.
- 실제 영향: 해당 사이트의 빌드가 예외 → 사이트 오류로 격리되고 로그에 남는다. 파이프라인 전체가 죽지 않고, 다른 사이트·이력·전송은 정상이다. 사용자는 "왜 이 사이트만 매번 실패하나"를 파일명 문제로 알기 어렵다.
- 코드·테스트 근거: 파일명 길이 산식 실행 확인. 실패 경로는 [sync_pipeline.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sync_pipeline.py) 293행 `build` → 377~381행 포괄 `except` → `site_errors` 격리로 코드 확인했다. `test_epub_filenames.py`는 형식·충돌 회피를 다루고 길이 상한은 다루지 않는다.
- 반증 검토 및 보호 장치: 검증기(`validator.py` 167행)는 빈 이름만 거부하고 길이는 보지 않으므로 막지 못한다. `batch_digest`의 hash는 고유성을 유지하므로, 앞부분을 잘라도 충돌 위험은 늘지 않는다.
- 호출 관계 및 영향 범위: 전체·선택·EPUB만 빌드 3경로가 같은 `epub_basename`을 쓴다. OPDS 표시명(`display_title`)은 긴 이름도 처리하므로 카탈로그에는 영향 없다.
- 권장 수정 방향: `safe_site_component`에 길이 상한(예: 80자)을 두고, 사이트 대화상자 저장 시 길이 검증을 추가한다. 기존 긴 이름은 잘린 뒤 hash로 구분되므로 마이그레이션 불필요하다.
- 회귀 테스트: 240자 이름으로 `epub_basename` 길이가 255자 이하임을 assert하고, 잘린 서로 다른 이름 쌍의 파일명이 다름을 assert한다.

### [ISSUE-003] 업로드 타임아웃에 상한이 없어 대용량 파일에서 취소가 장시간 무응답이다

- 위치: [uploader.py](/C:/twbeatles-repos/xteink-x3-websync/websync/upload/uploader.py) `_calc_timeout` 103~109행(`25초 + 크기MB × 5초`, 상한 없음)
- 심각도 및 우선순위: Low / P3 (수백 MB Calibre/PDF 전송 시에만 체감)
- 신뢰도: Confirmed
- 문제 및 발생 조건: 타임아웃 산식을 실행하면 100MB → 525초, 500MB → 2525초가 된다. 진행 중 POST는 강제 종료하지 않는 협력 취소 설계([uploader.py](/C:/twbeatles-repos/xteink-x3-websync/websync/upload/uploader.py) 131~133행·158~162행)라서, 느리거나 멈춘 기기에 대용량 파일을 보내는 동안 취소 버튼이 수십 분 무응답으로 보인다. 재시도(기본 1회)마다 같은 타임아웃이 적용된다.
- 실제 영향: 작업자 대기·취소 지연. 실패 판정·이력 기록 자체는 정확하므로 데이터 위험은 없다.
- 코드·테스트 근거: 산식 실행 확인. `test_uploader.py`·`test_crosspoint_upload_failure_matrix.py`는 재시도·상태코드를 다루고 상한은 다루지 않는다.
- 반증 검토 및 보호 장치: 크기 비례 타임아웃은 작은 EPUB(수 MB → 30~60초)에는 적절하다. 문제는 꼬리(대용량)뿐이다. `device_client.py`의 단건 업로드도 같은 산식(437~440행)을 쓴다.
- 호출 관계 및 영향 범위: 파이프라인 EPUB 전송·Calibre 탭·기기 파일 탭 업로드가 같은 산식을 쓴다. 수정은 1곳이면 3경로에 함께 적용된다.
- 권장 수정 방향: 상한을 둔다(예: `min(computed, 300)`). 느린 기기·대용량 파일의 장기 전송 정책은 별도 문서로 남긴다.
- 회귀 테스트: 500MB 가정 크기에서 `_calc_timeout`이 상한 이하임을 assert하고, 소형 파일(1MB)의 기존값(30초)이 유지됨을 assert한다.

### [ISSUE-004] 설정 저장·복구·OPML 내보내기가 일시 파일 잠금을 재시도하지 않는다

- 위치: 저장 [manager.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/manager.py) `_save_config_unlocked` 478행(`os.replace` 직접), 복구 [manager.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/manager.py) 225행, 내보내기 [opml.py](/C:/twbeatles-repos/xteink-x3-websync/websync/config/opml.py) 143행(`temporary.replace`)
- 심각도 및 우선순위: Low / P3 (실패해도 안전하게 중단, 손상 없음)
- 신뢰도: Likely
- 문제 및 발생 조건: Windows에서 백신·클라우드 동기화 등이 대상 파일을 잠시 잡으면 `os.replace`가 `PermissionError`(WinError 5/32)로 실패한다. 공유 JSON 저장([atomic_io.py](/C:/twbeatles-repos/xteink-x3-websync/websync/backup/atomic_io.py) 24~35행)은 v1.6.0에서 약 1.1초 재시도를 갖췄지만, 로컬 쓰기 3곳은 그대로다. GUI 설정 저장은 오류 대화상자로 끝나고, 공유 pull의 CAS 충돌 폴백 저장(`_save_config_unlocked` 호출)은 `pull_failed` → 동기화 중단으로 이어진다. 재현은 일시 잠금을 인위로 걸어야 해서 실행하지 않았다.
- 실제 영향: 일시적 실패 1회가 동기화 1회를 중단시킨다(다음 예약·수동 실행 시 정상). tmp 정리·원본 보존이 되므로 손상은 없다.
- 코드·테스트 근거: 3곳의 직접 교체와 공유 경로의 재시도 헬퍼를 코드로 대조했다. `test_backup_atomic_io.py`는 공유 경로의 재시도만 다루고 로컬 3곳은 다루지 않는다.
- 반증 검토 및 보호 장치: 프로세스 파일 락(`ProcessFileLock`)은 자사 프로세스 간만 직렬화하고 외부 잠금은 막지 못하므로 이 이슈와 직교한다. 실패는 항상 예외로 surfacing 되어 조용한 손상이 되지 않는다.
- 호출 관계 및 영향 범위: GUI 설정 저장·명시적 복구·OPML 내보내기·공유 pull 폴백. 파이프라인 본전송 경로에는 영향 없다.
- 권장 수정 방향: `_replace_with_retry`를 `backup.atomic_io`에서 공용화하거나 동등한 짧은 재시도를 3곳에 적용한다. 복구 경로는 원본 보존 순서(현행 유지)를 바꾸지 않는다.
- 회귀 테스트: `os.replace` 첫 호출에서 `PermissionError(winerror=32)`를 1회 던지는 픽스처에서 저장·복구·내보내기가 성공함을 assert한다(Windows CI 포함).

## 5. Potential Functional Gaps

확인된 공백(Confirmed), 가능성 높은 공백(Likely), 검증 필요 가설(Speculative)을 구분한다.

- Confirmed Gap — 작업 루트에 무시 대상 런타임 잔재가 남아 있다.
  `sync_history.db`(20KB, 2026-09-06)와 `x3_websync_pipeline.lock`(7B)이 작업 루트에 존재한다.
  `.gitignore`로 커밋은 차단되지만(`*.db*`·`*.lock`), 사람이 소스 체크아웃 루트에서 `--sync`를 돌리면
  이 파일들이 실제 사용자 데이터와 뒤섞인다. 이전 감사에서 지적됐으나 해소되지 않았다.
  `websync/mobile/` 빈 디렉터리는 이번에 제거된 채로 확인됐다.
- Likely Gap — 정적 검사가 CI 게이트에 없다.
  [pyrightconfig.json](/C:/twbeatles-repos/xteink-x3-websync/pyrightconfig.json)은 `epub`·`upload` 스코어에 한해 엄격 검사를 켜고
  [ruff.toml](/C:/twbeatles-repos/xteink-x3-websync/ruff.toml)은 단계적 롤아웃 중이지만,
  [test.yml](/C:/twbeatles-repos/xteink-x3-websync/.github/workflows/test.yml) 3잡은 pytest만 실행한다.
  린트·타입 회귀가 릴리즈 전에 걸러진다는 보장이 없다.
- Likely Gap — 단일 장문 줄에는 로그 tail 읽기도 전체를 메모리에 올린다.
  [handler.py](/C:/twbeatles-repos/xteink-x3-websync/websync/servers/dashboard/handler.py) 26~41행은 청크 단위로 읽지만
  개행 없는 한 줄이 거대하면 그 줄 전체를 메모리에 올린다(격리 재현에서 200KB 단일 줄 전체 반환 확인).
  다만 로그에는 기사 본문 통째 기록이 없고(제목·개수·오류만 기록), URL은 80자로 잘리므로
  실질 도달 규모는 수십 KB 이하로 보이며 무시 가능하다. 잔여 제한으로만 기록한다.
- Speculative — macOS 토스트의 개행 처리 미확인.
  [notifier.py](/C:/twbeatles-repos/xteink-x3-websync/websync/integrations/notifier.py)는 macOS에서 큰따옴표·역슬래시만 이스케이프하고
  개행은 그대로 AppleScript 문자열에 넣는다([notifier.py](/C:/twbeatles-repos/xteink-x3-websync/websync/integrations/notifier.py) 46~58행).
  개행이 들어간 알림(예: 예외 텍스트를 그대로 넘기는 [sync_pipeline.py](/C:/twbeatles-repos/xteink-x3-websync/websync/pipeline/sync_pipeline.py) 375행 `str(e)` 경로)은
  osascript 구문 오류로 조용히 유실될 수 있다. 감사 환경이 Windows라 실행하지 않았고,
  실제 예외 메시지는 대체로 한 줄이라 도달 빈도는 낮아 보인다. 가설로만 기록한다.
- Speculative — 기기 측 동일 경로 업로드 의미 미확인.
  같은 파일명 재전송이 덮어쓰기인지 중복 생성인지는 펌웨어 동작이라 코드로 확정되지 않는다.
  실기기 검증 절차(`docs/AUDIT_VALIDATION.md`)가 필요하다.
- Speculative — 전송 receipt(응답 유실) 미보장.
  업로드 POST 성공 응답이 유실되면 재전송된다. Watch 재시도 주석도 exactly-once를 부정한다.
  설계상 수용된 것으로 보이며 구현 요구가 아니다. 기록용으로 남긴다.

## 6. Documentation Mismatches

정면 불일치(버전·파일명 안내 오류)는 없다. 구조도 노후 1건이 있다.

- [CLAUDE.md](/C:/twbeatles-repos/xteink-x3-websync/CLAUDE.md)·[AGENTS.md](/C:/twbeatles-repos/xteink-x3-websync/AGENTS.md) §2·§3의 모듈 목록이 v1.6.1 코드보다 뒤처져 있다.
  2026-10~11 후속 구현에서 추가된 `pipeline/news_retry.py`·`pipeline/sources.py`·`pipeline/upload_results.py`·`pipeline/statuses.py`,
  `config/validator.py`·`config/exceptions.py`·`config/secrets.py`·`config/opml.py`,
  `backup/replicas.py`, `upload/local_path.py`, `watch/retry.py`,
  `servers/dashboard/` 하위 모듈(handler/http_server/session/templates_loader/service)과
  `servers/http_lifecycle.py`, `epub/images.py`·`epub/filenames.py`가 구조도에 없다.
- 대조 결과 일치한 항목: "13종 스크래퍼" = `SCRAPER_TYPES` 13개 실측 일치(실행 확인).
  spec hiddenimports에 신규 모듈(`news_retry`·`sources`·`retry`·`config_recovery`·`local_path`·`filenames`·`opml` 등)이 전부 존재한다(실행 확인).
  [README.md](/C:/twbeatles-repos/xteink-x3-websync/README.md) 71행·[README.ko.md](/C:/twbeatles-repos/xteink-x3-websync/README.ko.md) 73행의 빠른 시작 파일명이 v1.6.1로 현행이다.
  CI 구성 서술(Linux 전체·Windows 핵심 계약·macOS 전체+optional)은 `test.yml` 3잡과 일치한다.

## 7. Recommended Fix Plan

제품 코드는 이번 감사에서 수정하지 않았다. 아래는 순서와 의존성 기준 제안이다.

### 즉시 수정 (작고 독립적)

1. ISSUE-001: 예산 초과 skip에 경고 + 건수 집계. 의존성 없음. 난이도 낮음.
2. ISSUE-002: `safe_site_component` 길이 상한(예: 80자) + 사이트 대화상자 길이 검증. 의존성 없음. 난이도 낮음.
3. ISSUE-003: `_calc_timeout` 상한(예: 300초, `device_client` 단건 경로 포함). 의존성 없음. 난이도 낮음.

### 안정성 개선 (다음 릴리즈)

4. ISSUE-004: 로컬 3곳 교체에 짧은 재시도 적용(`_replace_with_retry` 공용화). 난이도 낮음.
5. CLAUDE.md·AGENTS.md 구조도에 누락 모듈 반영(§6 목록). 의존성 없음. 난이도 낮음.
6. 정적 검사 게이트 추가(pyright 스코어·ruff를 CI에, 실패 시 블록 여부는 단계적). 난이도 낮음.

### 구조 개선 (후순위)

7. 대용량 전송의 취소 응답성 정책 문서화(POST 강제 종료는 하지 않으므로, 상한·진행 표시의 조합). 난이도 중간.
8. 단일 장문 줄 tail 읽기 상한(줄 단위 절단 + 잘림 표시). 실질 영향이 작으므로 후순위. 난이도 낮음.

## 8. Test Recommendations

- 단위 — ISSUE-001: deadline 경과 `embed`의 alt 유지 + warning 기록(네트워크 불필요).
- 단위 — ISSUE-002: 240자 이름의 파일명 255자 이하 + 잘린 이름 쌍의 서로 다른 파일명.
- 단위 — ISSUE-003: 가정 크기 500MB에서 상한 이하 + 1MB에서 기존값(30초) 유지.
- 단위 — ISSUE-004: `os.replace` 1회 `PermissionError(winerror=32)` 픽스처에서 저장·복구·내보내기 성공(Windows CI 포함).
- 통합 — 미리보기·전체 동기화의 기사 집합 동등성(기기 추가·주소 변경 설정)은 이미 존재하며 유지한다.
- 통합 — FakeCrosspointServer 기반 뉴스 재시도 4시나리오(성공·응답 유실·파일 변경·백업 실패)는 이미 존재하며 유지한다.
- 동시성 — 대용량 POST 중 `shutdown_pipeline` 반환 후 워커 생존 assert(기존 `test_pipeline_cancel_push` 영역 확장).
- 플랫폼별 — Windows `schtasks /TR` 261자 초과 사전 거부(단위), Linux 크론 읽기 실패 시 기존 크론 보존,
  macOS unload 실패 시 plist 보존(기존 영역의 경계 케이스 유지).
- 회귀 — 전체 929건 + `--smoke`를 수정 PR마다 실행. frozen 검증은 릴리즈 전
  `scripts/verify_isolated_build.py`·`scripts/verify_update_swap.py`.
- 미수행 — 실기기·실사이트 라이브(`WEBSYNC_LIVE_CONTRACTS=1`)·frozen EXE·스케줄러 실등록은
  이번 감사에서 실행하지 않았으므로 릴리즈 전 별도 검증이 필요하다.

## 9. Final Assessment

| 영역 | 평가 | 근거 |
|------|------|------|
| 기능 정확성 | 양호 | 수집→중복제거→빌드→미전송 기기만 전송→성공분만 기록이 정확하다. 이번 4건은 진단 품질·입력 상한·대기 시간에 국한된다 |
| 런타임 안정성 | 양호 | 락·재시도·협력 취소·서버 라이프사이클·종료 drain이 갖춰져 있다. 이전 감사의 drain·판정 수정이 유지됨을 재확인했다 |
| 데이터 무결성 | 양호 | PK+트랜잭션+WAL, 원자 저장+CAS+구조 검증, tombstone 병합. 확정 손상 경로 없음 |
| 오류 복구 | 양호 | 사이트별 격리·DB 오류 중단·백업 실패 명시·업데이트 rollback이 있다. 손상 저장소 자가 격리가 유지됨을 재확인했다 |
| 호환성 | 보통 | schtasks/launchd/crontab 분기·OEM 디코딩·normcase·frozen 경로 분기가 실장됐다. 실기기·실스케줄러는 미검증이라 상향 유보 |
| 테스트 신뢰도 | 양호 | 929건 수집·핵심 187건 직접 실행 통과·contract/회귀 테스트가 실제 보호망 역할을 한다 |

실제로 먼저 수정할 문제 3개: ISSUE-001(이미지 예산 경고) → ISSUE-002(파일명 길이 상한) →
ISSUE-003(타임아웃 상한) 순이다.

## 10. Follow-up (2026-12-25)

> 후속 개선: 2026-12-25 구현에서 §7 권고 전체(ISSUE-001~004, tail_text 상한, 문서 갱신, CI 게이트)를 같은 작업트리에서 반영했다. 항목별 대조표와 검증 근거는 (docs/AUDIT_IMPLEMENTATION.md)에 기록한다.
