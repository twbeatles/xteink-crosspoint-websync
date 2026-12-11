# Project Audit

> 종류: 기능 구현·런타임 안정성 중심 One-Shot 감사 (코드 수정 없음)
> 감사일: 2026-11-29 · 감사 범위: `x3_websync.py` 진입점부터 스크래핑 → EPUB → 업로드 → 이력/공유폴더 → 서버/스케줄러/업데이터 전 흐름
> 방법: CodeGraph 호출관계 분석 + 파일 직접 열람 + 기존 테스트 실행(`--smoke` 포함)
> 기존 `PROJECT_AUDIT.md`(2026-10/11 누적 감사 기록)는 이번 감사로 대체된다. 과거 감사에서 지적된 항목의 수정 여부(락, CAS, OPDS normcase, 백업 tombstone 등)는 본문에서 재확인한다.

## 1. Executive Summary

전체적으로 프로젝트는 안정화 단계에 있다. 과거 감사(2026-10-13 ~ 2026-11-05)에서 지적된 고위험 영역 — 파이프라인 락, config CAS revision, 공유폴더 tombstone 병합, OPDS 경로 탈출, 스케줄러 오작동 방지, 업데이트 원자 교체 — 은 이번 감사에서 코드로 재확인되었고 대부분 방어 로직이 실제로 동작한다. 실행한 기존 테스트 162건(`test_db`·`test_config_manager`·`test_backup_service`·`test_epub_filenames`·`test_epub_sanitize`·`test_scheduler`·`test_device_client` 95건 + `test_uploader`·`test_pipeline_failure_recovery`·`test_multi_pc_history`·`test_dashboard_request_contract`·`test_update_installer`·`test_update_swap_regression` 67건, 전부 통과)과 `--smoke`(성공)도 이를 뒷받침한다.

데이터 파괴(Critical)에 해당하는 확정 문제는 발견하지 못했다. SQLite 이력은 PK `(url, device_ip)` + 트랜잭션 + WAL + 스레드 락으로 보호되고, config는 원자적 교체 + CAS revision + 구조 검증으로 보호되며, 공유폴더 쓰기는 읽기-검증-후-쓰기 순서와 tombstone으로 보호된다.

가장 중요한 문제 3개 (모두 Confirmed, 모두 Medium):

1. **[ISSUE-001] EPUB 빌드 실패 시 부분 zip 잔존 + OPDS가 그대로 서빙** — `EpubBuilder.build`는 `write_epub` 실패를 예외로 알리지만 깨진 파일을 지우지 않고, 같은 기사 집합 재빌드는 같은 파일명을 쓰려다 `time_suffix` 신파일로 빠져나가 깨진 파일이 `output/`에 남는다. OPDS는 `output/`의 `*.epub`을 그대로 목록화하므로 깨진 책이 기기에 노출된다.
2. **[ISSUE-002] 종료/취소 drain(기본 5초)이 인플라이트 I/O 타임아웃보다 짧아 백업 push가 생략될 수 있음** — 진행 중 POST는 강제 종료하지 않는 설계와 합치면, GUI 종료 시 "전송 성공·이력 기록 완료·공유폴더 push 생략" 상태가 생기고 다른 PC가 같은 기사를 재전송(중복 전송)한다. 데이터 손실은 아니지만 다중 PC 시나리오의 핵심 보장(약속)과 직접 충돌한다.
3. **[ISSUE-003] daily_digest 모드에서 부분 성공 후에도 실패로 보고·exit 1** — 다이제스트가 실제로 기기에 전달되고 이력까지 기록됐는데도 다른 사이트의 스크래핑 오류 1건이 있으면 전체 `success=False` + 실패 토스트 + CLI exit 1이 된다. 스케줄러 재실행 신호를 오작동시키고 사용자에게 거짓 실패를 보여준다.

데이터 손상/유실 가능성: 직접적인 유실 경로는 확인되지 않았다. 현실적인 최악은 "중복 전송"(ISSUE-002)과 "깨진 EPUB 노출"(ISSUE-001)이다. 응답 유실 시 원격 전송 확정(receipt) 문제는 과거 감사 결론대로 여전히 설계 검토 범위이며 구현하지 않은 것이 맞다(섹션 5).

가장 먼저 수정해야 할 영역: `websync/epub/builder.py`의 실패 원자성(ISSUE-001) → `websync/pipeline/service.py` 종료 drain(ISSUE-002) → 다이제스트 결과 판정(ISSUE-003) 순이다.

## 2. Project Understanding

### 프로젝트 목적

Xteink X3/X4(CrossPoint 펌웨어) e-ink 리더기용 뉴스·콘텐츠 수집 → EPUB 빌드 → 무선 전송 자동화 데스크톱 앱. SQLite로 기기별 전송 이력을 추적해 증분 동기화하고, Calibre 서재·기기 파일 관리·OPDS/대시보드 서버·공유폴더 다중 PC 동기화를 제공한다.

### 주요 entrypoint

- `x3_websync.py::main` — `--sync`(헤드리스 파이프라인) / `--smoke` / `--apply-update`(헬퍼) / `--check-update` / `--recover-config` / GUI 분기. GUI는 named mutex + 파일 락 단일 인스턴스, `--sync`는 파이프라인 프로세스 파일 락으로 직렬화.

### 핵심 모듈

| 모듈 | 역할 |
|------|------|
| `websync/pipeline/service.py` (SyncService) | 락·설정·백업 훅·위임 파사드 |
| `websync/pipeline/sync_pipeline.py` | 사이트 루프 본체 (스크랩→필터→번역/요약→빌드→업로드→이력) |
| `websync/pipeline/selected_sync.py`·`preview.py`·`epub_only.py` | 선택 동기화·미리보기·전송 없는 EPUB 생성 |
| `websync/scrapers/` (13종 + factory) | 수집. `base.fetch_url`이 https 강제·리다이렉트 SSRF 가드·16MB 상한·재시도 제공 |
| `websync/epub/builder.py` + `filenames.py`·`sanitize.py`·`css.py`·`cover.py` | 빌드 파사드. 파일명 정본은 `filenames.py` |
| `websync/upload/uploader.py`·`device_client.py`·`local_path.py` | 업로드(재시도)·기기 REST·다운로드 원자 게시 |
| `websync/db/history.py` | SQLite 기기별 이력 PK `(url, device_ip)` + `deleted_posts` tombstone |
| `websync/config/manager.py` + `validator.py` | config CRUD, 원자 저장, `_config_revision` CAS, 구조 검증 |
| `websync/backup/service.py` | 공유폴더(sites/history) pull/push, tombstone·replica 병합 |
| `websync/scheduler/manager.py` | schtasks/launchd/crontab |
| `websync/servers/dashboard/`·`servers/opds.py` | 대시보드(토큰+세션)·OPDS 카탈로그 |
| `websync/core/update/` | Ed25519 서명 릴리즈 검증·스테이징·원자 교체·rollback |
| `websync/watch/` | Calibre 폴더 감시 + durable 재시도 큐 |
| `websync/gui/` | CustomTkinter 5탭 + 하단 바, 워커 스레드 + `root.after` 콜백 |

### 데이터 저장 방식

- `config.json` — 설정 정본 (원자 교체 + `.bak`, revision CAS)
- `sync_history.db` — 로컬 전송 이력 캐시 (WAL, `timeout=10.0`, 클래스 공용 스레드 락). 클라우드에 직접 두지 않는다
- 공유폴더 `sites.json`·`synced_posts.json` — 다중 PC 정본 (tombstone 포함)
- `output/` — 생성 EPUB, `logs/` — 일별 로그

### 외부 의존성

필수: `requests`·`beautifulsoup4`·`lxml`·`ebooklib`·`customtkinter`·`cryptography`. 선택(`requirements-optional.txt`): Pillow(표지)·`googletrans`(번역)·`youtube-transcript-api`·`watchdog`. 경량 EXE는 선택 의존성을 제외한다(`x3_websync.spec` excludes 확인).

### 핵심 실행 흐름

`Entry Point → Handler → Core Logic → DB/File/API → Result`

```
x3_websync.py --sync / GUI 동기화 버튼
  → SyncService.run_sync_pipeline() [threading.Lock + ProcessFileLock 비차단 획득]
    → maybe_backup_pull() [실패 시 status=backup_pull_failed 즉시 종료, 전송 전]
    → _run_sync_pipeline_locked()
        config deepcopy 스냅샷 → 사이트별:
          ScraperFactory.get_scraper(type).fetch_articles(site)
          → article_sync_key 정규화 → db.needs_sync(url, keys, key_aliases)
          → (번역/요약, 취소점 포함) → EpubBuilder.build()
          → uploader.upload_to_targets(only_ips=pending)  # 미전송 기기만
          → db.mark_synced_many(성공분만)
    → maybe_backup_push() [실패 시 status=backup_push_failed, success=False]
```

업데이트 흐름: `UpdateService.check_for_update → download_and_stage(sha256 검증) → launch_update(헬퍼) → _on_close drain → apply_staged_update(이동식 교체→--smoke→실패 시 rollback)`.

## 3. Audit Coverage & Limitations

### 실제 확인한 주요 모듈

진입점·파이프라인·이력 DB·config·백업·업로더·기기 클라이언트·EPUB 빌더/파일명/정화·스크래퍼 베이스·스케줄러·업데이터(installer/service)·대시보드 핸들러/서버/세션·OPDS·호스트/원격경로 정규화·번역기·프로세스/인스턴스 락·Calibre·watch 재시도·소스 식별·빌드 스펙·CI 워크플로를 직접 열람했다.

### CodeGraph로 분석한 호출 관계

`mcp__codegraph.codegraph_explore` 5회 (`.codegraph/` 인덱스 존재 확인 후 사용):

1. `SyncService run_sync_pipeline upload_to_targets needs_sync mark_synced entry point flow` — 파이프라인 파사드·업로드·이력 블라스트 래디우스(28~55 callers) 확인
2. `ConfigManager load_config save_config restore_config validation revision CAS backup push pull` — 설정 CAS·백업 pull/push 호출 경로 확인
3. `X3Uploader _sanitize_filename _calc_timeout _upload_to_ip X3DeviceClient download rename move delete local_path publish_local_download` — 업로드 재시도·다운로드 원자 게시 확인
4. `run_sync_pipeline_locked selected_sync preview epub_only article_keys backup _pull_unlocked _push_unlocked` — per_site/digest 분기·선택 동기화 push 계약 확인
5. `SchedulerManager schtasks launchctl crontab UpdateService apply_staged_update installer dashboard handler auth token OPDS server` + `EpubBuilder build batch_digest epub_basename sanitize fetch_url is_allowed_fetch_url CalibreWrapper calibredb notifier ToastNotifier` + `dashboard handler do_GET do_POST auth token DashboardHTTPServer process_lock ProcessFileLock instance_lock watch retry pending_jobs calibre` — 스케줄러·업데이터·서버 인증·락·감시 호출 관계 확인

### 실행한 테스트

- `pytest --collect-only -q`: 823건 수집 확인
- `test_db·test_config_manager·test_backup_service·test_epub_filenames·test_epub_sanitize·test_scheduler·test_device_client`: 95건 통과
- `test_uploader·test_pipeline_failure_recovery·test_multi_pc_history·test_dashboard_request_contract·test_update_installer·test_update_swap_regression`: 67건 통과
- `python x3_websync.py --smoke`: `Xteink X3 WebSync v1.4.2 smoke check OK`
- (참고: PowerShell 래퍼가 pytest의 stderr 경고(`pytest-asyncio` deprecation)를 NativeCommandError로 감싸 exit 1을 보고했으나, 테스트 결과 자체는 전원 통과다.)

### 확인하지 못한 환경/외부 서비스

실기기(CrossPoint HTTP API) 전송·수신, 실제 RSS/블로그 라이브 수집(`WEBSYNC_LIVE_CONTRACTS=1` 미실행), Windows `schtasks`·macOS `launchctl` 실등록(리눅스 감사 환경), PyInstaller frozen EXE 빌드·실행, 네이버/유튜브 등 외부 API 장애 양상을 재현하지 않았다.

### CodeGraph·분석상의 한계

CodeGraph 결과는 정적 호출 그래프이며, Tk 콜백·스레드 경계·런타임 config 값에 따른 분기는 과소표시될 수 있다. 동시성 판단은 코드 검사 + 기존 동시성 테스트(`test_backup_interleavings`·`test_pipeline_multiprocess_lock` 등 수집 확인, 미실행) + 타임아웃 수치 대조에 근거하며, 레이스 재현 실행은 하지 않았다. 아래 이슈는 모두 반증(상위 caller 검증·락·트랜잭션·도달 가능성)을 시도한 뒤 남긴 것이다. 반증되어 기각한 후보:

- 대시보드 `/api/sync` 블로킹 우려 → 기각. `settings_tab/servers.py:78`이 `begin_sync_pipeline_async`(락 선점 후 즉시 반환)를 콜백으로 넘기고, 핸들러도 기동 전후 2회 busy 검사를 한다.
- OPDS 경로 탈출(`../../`) → 기각. `_serve_file`이 `realpath`+`normcase`+prefix 비교 후 서빙한다.
- 스크래퍼 SSRF(공개 URL→사설망 리다이렉트) → 기각. `fetch_url`이 리다이렉트 체인을 따라가며 사설/로컬ileURL을 차단한다(명시적 사설 URL은 사용자 확인 전제 허용).
- 크론탭 읽기 실패 시 사용자 크론 삭제 → 기각. `_read_crontab`이 실패를 `None`으로 구분하고 `_register_linux`가 `None`이면 쓰지 않는다.
- 업데이트 중간 실패로 실행 불능 → 기각. `apply_staged_update`가 이동식 교체 + `--smoke` + 백업 rollback을 수행하고, 중단된 교체도 백업에서 복구한다.

## 4. High-Risk Issues

### [ISSUE-001] EPUB 빌드 실패 시 부분 파일이 output에 남고 OPDS가 그대로 서빙한다

- **위치:** [builder.py](websync/epub/builder.py) `EpubBuilder.build` (실패 주석 포함), 서빙 측 [opds.py](websync/servers/opds.py) `OPDSHandler._serve_file`·`_serve_catalog`
- **우선순위:** Medium
- **신뢰도:** Confirmed
- **문제:** `epub.write_epub`이 내부 예외를 삼키고 `False`를 반환하면 코드가 `RuntimeError`를 던지지만, 그 시점에 이미 기록된 부분 zip을 삭제하지 않는다(코드 주석이 "부분 zip을 남긴다"고 명시). 같은 기사 집합을 재빌드하면 파일명이 결정적이므로(`filenames.batch_digest`) 같은 경로에 쓰려다 `os.path.exists` 분기로 시각 suffix 신파일이 만들어지고, 깨진旧 파일은 `output/`에 영구 잔존한다. OPDS 카탈로그는 `output/`의 `*.epub`을 선별 없이 노출하므로 깨진 책이 기기 다운로드 목록에 뜬다.
- **발생 조건:** 디스크 여유 부족·권한 오류·ebooklib 내부 오류 등 `write_epub` 실패 전반. 재현 난이도는 낮다(쓰기 실패 주입).
- **영향:** 깨진 EPUB이 정상 목록에 섞여 기기에서 열기 실패. 동일 집합 재동기화 때마다 잔해 파일이 1개씩 증가해 `output/` 팽창.
- **근거:** `build()` 163~167행의 실패 처리에는 `os.remove`가 없고, 96~100행의 존재 분기는 "같은 집합 재빌드"를 신파일로 우회한다. `_serve_catalog`는 파일 유효성 검사를 하지 않는다.
- **반증 확인:** "호출자가 정리하겠지"를 의심했으나, `sync_pipeline.py`의 per_site/digest 양쪽 호출부 모두 `build()` 예외를 사이트 오류로만 기록하고 파일을 지우지 않는다. OPDS 측 유효성 검사도 없다. 막는 장치가 없다.
- **호출/영향 범위:** `build` caller 26곳(`sync_pipeline`·`selected_sync`·`epub_only` 파생 `build_digest` 포함). 영향은 `output/` 전체 + OPDS 소비자(기기).
- **권장 수정 방향:** `build()`에서 `write_epub` 실패(및 `build` 중 예외) 시 목표 경로의 부분 파일을 `try/except OSError: pass`로 삭제하고, 임시 경로에 쓴 뒤 원자 이동하는 방식을 검토. OPDS `_serve_catalog`는 당장 유효성 검사를 넣기보다 빌드 원자성이 정답이다.
- **필요한 회귀 테스트:** `write_epub`이 `False`를 반환하도록 몽키패치한 뒤 (a) 예외 발생, (b) 목표 경로에 파일이 남지 않음, (c) 같은 입력 재빌드가 suffix 없이 같은 파일명으로 성공함을 assert하는 unit 테스트. OPDS에 깨진 zip을 두고 목록 노출 여부를 확인하는 계약 테스트는 선택.

### [ISSUE-002] 종료·취소 drain이 인플라이트 HTTP보다 짧아 백업 push가 생략되고 다중 PC에서 중복 전송이 발생한다

- **위치:** [service.py](websync/pipeline/service.py) `shutdown_pipeline(timeout=5.0)`·`prepare_shutdown`, [sync_pipeline.py](websync/pipeline/sync_pipeline.py) 협력 취소, [uploader.py](websync/upload/uploader.py) `_upload_to_ip` ("진행 중 POST는 강제 종료하지 않는다")
- **우선순위:** Medium
- **신뢰도:** Confirmed
- **문제:** 파이프라인 취소·종료는 협력적이다. 진행 중 업로드 POST는 끝까지 기다리고(타임아웃 `25초 + 5초/MB`), 번역도 기사당 30초 예산, 요약 HTTP도 타임아웃까지 대기한다. 그런데 종료 대기는 기본 5초(`shutdown_pipeline`)라서, 대용량 EPUB 업로드·연속 번역 중 종료하면 워커가 락을 쥔 채 살아있는 상태에서 GUI가 먼저 닫힐 수 있다. 더 직접적인 문제는 `_run_pipeline_body` 순서다: 사이트 전송·`mark_synced_many`(로컬 DB 기록)까지 끝낸 뒤 `maybe_backup_push`가 돌아가는데, 이 사이 취소·종료가 끼면 "이 기기 전송 성공 + 로컬 이력 있음 + 공유폴더 미반영" 상태가 된다. 다음에 다른 PC가 pull해도 해당 이력이 없어 같은 기사를 같은 기기에 다시 보낸다.
- **발생 조건:** 대용량 EPUB(표지·이미지 포함) 전송 중 종료, 번역·요약이 켜진 장문 기사 처리 중 종료. 모두 정상 사용 범위다.
- **영향:** 데이터 손실은 없다(로컬 이력은 있으므로 같은 PC 재실행은 안전). 그러나 공유폴더 다중 PC 운용의 핵심 약속("다른 PC가 재전송하지 않음")이 깨져 기기에 중복 책이 쌓인다. 프로세스 파일 락은 OS가 프로세스 종료 시 해제하므로 데드락은 아니다.
- **근거:** `shutdown_pipeline` 123~136행의 5초 상한 vs `_calc_timeout`의 수십 초, `Translator.ARTICLE_TIMEOUT=30.0`, `CalibreWatcher` 안정성 대기. `_run_pipeline_body`에서 push는 전송·마킹 이후이며, `selected_sync._push_after_selected_sync`와 달리 본 파이프라인에는 "기록이 있으면 push 시도 후 종료" 같은 보완이 없다(선택 동기화는 예외 시에도 marked>0이면 push 시도 — 본 파이프라인과 비대칭).
- **반증 확인:** GUI가 `_on_close(after_drain=...)` drain을 탄다는 과거 감사 기록을 확인했으나, drain 자체가 `shutdown_pipeline` 타임아웃에 묶여 있으면 긴 POST 앞에서는 보장되지 않는다. DB 트랜잭션은 커밋 단위로 안전하므로 손상이 아닌 중복으로 귀결됨을 확인했다.
- **호출/영향 범위:** `shutdown_pipeline` caller는 GUI 종료 경로. 영향은 공유폴더 운용 PC 전체(중복은 수신 기기에도 가시적).
- **권장 수정 방향:** (a) 종료 시 `maybe_backup_push`를 best-effort로 1회 시도하는 경로 추가(선택 동기화의 `_push_after_selected_sync`와 대칭), (b) drain 타임아웃을 인플라이트 업로드 타임아웃과 연동하거나 진행 중 POST가 있을 때 사용자에게 "전송 중 — 종료하면 다른 PC에서 중복될 수 있음"을 명시, (c) 가능하면 취소 시점 이후 성공분만이라도 push 후 종료.
- **필요한 회귀 테스트:** 전송 성공→push 전 취소 주입(fixture로 `maybe_backup_push` 호출 여부 기록) 시나리오에서, 종료 후 로컬 DB에는 있고 공유 history에는 없는 상태가 되면 테스트가 실패하도록(수정 후에는 push 시도 흔적이 남도록) 하는 integration 테스트. 대용량 파일 POST 중 `shutdown_pipeline` 반환 후 워커 생존 여부를 assert하는 concurrency 테스트.

### [ISSUE-003] daily_digest 모드에서 다이제스트 전송 성공 후에도 사이트 오류 1건이면 전체 실패로 보고한다

- **위치:** [sync_pipeline.py](websync/pipeline/sync_pipeline.py) 480~510행 (`overall_ok = digest_success and site_errors == 0`)
- **우선순위:** Medium
- **신뢰도:** Confirmed
- **문제:** 합본 모드에서 다이제스트 EPUB이 모든 대상 기기에 전달되고 `mark_synced_many`까지 완료(`digest_success=True`)했더라도, 수집 단계에서 어느 사이트 1곳이라도 예외가 발생했으면(`site_errors>0`) 최종 `success=False`·실패 토스트·`--sync` exit 1이 된다. 책은 이미 기기에 있고 재실행해도 신규 기사가 없어 `no_new → True`가 되므로, 실패 신호는 복구 불가능한 거짓 실패다. 스케줄러·모니터링이 이를 오류로 집계한다.
- **발생 조건:** 합본 모드 + 2개 이상 사이트 중 1곳 일시 장애(흔함). 스크래퍼 예외는 사이트별로 격리되어 다이제스트는 정상 진행되므로 자주 만날 수 있는 조합이다.
- **영향:** 거짓 실패 신호 + exit 1. 직접 데이터 영향은 없으나, 사용자가 "실패했으니 다시 실행"을 반복하거나 스케줄 경보에 무감각해져 진짜 실패를 놓친다.
- **근거:** 481~483행 판정식과 493~510행 토스트 분기. per_site 모드(557행, `success_count == actual AND site_errors == 0`)도 동일하게 엄격하지만, per_site는 실패 사이트 기사가 전송되지 않았으므로 실패 보고가 정당하다. 반면 digest는 실패 사이트 기사가 다이제스트에 애초에 포함되지 않은 채 성공했으므로 의미가 다르다.
- **반증 확인:** "`site_errors`는 어차피 있어야 한다"를 검토했으나, `failed_sites` 목록이 결과에 이미 보존되므로 정보 손실 없이 `digest_success`만을 기준으로 성공 판정하고 사이트 오류는 `partial` 성격으로 격하할 수 있다. `digest_partial` 플래그와 partial 토스트가 이미 존재해 판정만 바꾸면 된다.
- **호출/영향 범위:** 합본 모드 사용자 + `--sync` exit 코드 소비자(스케줄러). 결과 dict 소비자(`get_last_pipeline_result`→대시보드 `/api/status`)도 동일 신호를 받는다.
- **권장 수정 방향:** digest 모드에서 `overall_ok = digest_success and not digest_attempted_fail` 형태로, 다이제스트 자체 성패를 1순위, `site_errors`는 `failed_sites`와 함께 부분 성공(`digest_partial=True` 취급)으로 표현. CLI exit 정책과 토스트 문구를 이에 맞춘다.
- **필요한 회귀 테스트:** 2사이트 중 1곳 스크래퍼 예외 + 다이제스트 업로드 성공 fixture에서 (a) `digest_success=True`, (b) `failed_sites`에 예외 사이트 포함, (c) 반환 `True` + partial 성격 토스트/상태임을 assert. per_site 모드 동일 조건에서는 `False` 유지 assert(대조).

## 5. Potential Functional Gaps

- **Likely Gap — 업로드 결과 딕셔너리 스레드 경합.** `X3Uploader.upload_to_targets`는 호출 시작 시 `self.last_errors = {}`로 리셋하고 워커 스레드들이 같은 dict에 쓴다. CPython GIL 덕에 단일 키 대입은 원자적이라 크래시는 없지만, 같은 `SyncService.uploader` 객체를 두 경로가 동시에 쓰는 순간(예: 대시보드 수동 동기화 + 스케줄 `--sync`는 프로세스 락으로 막히나, GUI 내부 스레드 2개가 같은 uploader를 공유하면) 리셋-쓰기 경합으로 오류 메시지가 유실될 수 있다. 파이프라인은 `upload_results` 반환값을 쓰므로 전송 판정 자체는 안전하고, 유실되는 것은 진단 메시지뿐이다. → 스레드별 지역 dict로 모아 마지막에 병합하는 구조로 정리 권장.
- **Likely Gap — 서버 정지의 조용한 비동기 잔여.** `OPDSHServer`·`DashboardHTTPServer` 모두 `daemon_threads=False` + `stop()`의 스레드 join 2초인데, 대용량 EPUB 스트리밍 중 `stop()`하면 리스닝 소켓은 닫히지만 진행 중 요청 스레드는 계속 살아 `is_running=False` 이후에도 바이트가 흐른다. 크래시는 아니나 "정지됨" 표시와 실제가 어긋난다. → `stop()` 후 진행 중 요청 추적 또는 join 타임아웃 명시 권장.
- **추정 — 기기 측 동일 경로 업로드 의미 미확인.** 같은 파일명 재전송 시 덮어쓰기인지 중복 생성인지가 코드로 확정되지 않는다(펌웨어 동작). ISSUE-002의 중복 전송과 결합되면 기기 내 중복 파일로 가시화될 수 있다. 과거 감사도 `docs/AUDIT_VALIDATION.md` 실기기 절차로 미뤄 두었다. 코드로 고칠 수 없고 실측이 필요하다.
- **추정 — 전송 receipt(응답 유실) 미보장.** 업로드 POST 성공 응답이 유실되면 재전송된다. Watch 재시도 큐 주석도 "exactly-once를 보장하지 않는다"고 명시한다. 설계상 수용된 것으로 보이며 구현 요구가 아니다. 기록용으로 남긴다.
- **Confirmed Gap — 작업 루트에 무시 대상 런타임 잔재 방치.** `sync_history.db`(20KB)·`x3_websync_pipeline.lock`이 작업 디렉터리에 존재한다. `.gitignore`로 커밋은 차단되지만(`*.db*`·`*.lock`), 감사·테스트 실행 시 실제 사용자 경로(`PROJECT_ROOT`)와 뒤섞일 수 있다. 테스트는 임시 저장소를 강제하는 가드가 있으나, 사람이 루트에서 `--sync`를 돌리면 이 파일들이 오염된다. → README/DEVELOPER에 "루트 직접 실행 금지, stray db/lock 삭제 절차" 한 줄 추가 또는 기동 시 경고 권장.
- **Confirmed Gap — 정적 타입 게이트가 사실상 비활성화.** `pyrightconfig.json`이 `report*` 전부를 `none`으로 끄고 있어 통과가 trivial하다. `ruff.toml`은 E4/E7/E9/F/I/B만 본다. 타입 회귀를 막는 능력은 없고 린트 최소선만 있다. → `basic` 모드에서 의미 있는 규칙부터 단계적 활성화 권장(Phase 3).

## 6. Documentation Mismatches

정면 불일치는 없다. 대조한 항목:

- README "13종 스크래퍼" = `SCRAPER_TYPES` 13개·`factory._scrapers` 13개 일치.
- AGENTS/CLAUDE의 CI 구성 서술(리눅스 전체·윈도우 핵심 계약·macOS 전체+optional, frozen은 릴리즈 검사) = `.github/workflows/test.yml` 3잡과 일치.
- AGENTS의 spec hiddenimports 요구(`local_path`·`filenames`·`sources`·`retry`·`config_recovery`) = `x3_websync.spec` 74~152행에 전부 존재.
- README "설정·이력·output·logs는 exe 폴더" = `paths.py` frozen 분기 전제와 일치(소스 실행 시 PROJECT_ROOT).
- AGENTS 스케줄러 261자·OEM 디코딩·crontab 보존 서술 = `scheduler/manager.py` 구현과 일치.

사소한 어긋남 1건: AGENTS 10항 표의 "레거시 `*` … 동기화 시작 시 첫 대상 IP로 이관"은 현재 코드(`remap_legacy_star_to_device`가 첫 history key로 이관)와 일치하나, 다중 기기에서 첫 기기가 아닌 기기의 `*` 행은 삭제·유지 선택이 아니라 "그대로 두어 재전송"이 되는데 문서가 이를 명시하지 않는다. 동작은 올바르며(미수신 기기에 재전송이 맞다) 문서 한 줄 보강이면 된다.

## 7. Recommended Fix Plan

### Phase 1 — Immediate

1. ISSUE-001: `EpubBuilder.build` 실패 원자성 — 부분 파일 삭제 + (선택) 임시경로 빌드 후 이동. 회귀 테스트 포함.
2. ISSUE-002: 종료·취소 시 전송 성공분의 공유폴더 push best-effort 보장 — 선택 동기화 `_push_after_selected_sync`와 대칭되는 본 파이프라인 경로 추가 + drain 타임아웃 정책 명시.
3. ISSUE-003: digest 모드 성공 판정 분리 — `digest_success` 기준 + `site_errors`는 partial/failed_sites로. CLI exit·토스트·대시보드 상태 일관화.

### Phase 2 — Stability

4. 업로더 진단 딕셔너리 스레드 지역화, 서버 `stop()` 잔여 요청 명시, stray db/lock 정리 절차 문서화.
5. 입력 검증 보강: `translate_to` 자유 입력의 허용 언어코드 검증(현재는 사이트 실패로만 수습), 기기 주소 정규화 결과의 최소 유효성(빈 호스트는 이미 거부됨) 로깅.
6. 실기기 검증(`docs/AUDIT_VALIDATION.md` 절차): 동일 경로 재전송 의미·한글 파일명 표시 — ISSUE-002와 결합된 가시적 중복의 최종 확인.

### Phase 3 — Structural

7. pyright 규칙 단계적 활성화 + 번역/요약 경로의 취소·예산 단위 테스트(기사 루프 취소는 구현済, 경계 조건 테스트 추가).
8. 파이프라인 결과 타입 정리: per_site/digest/selected/epub_only의 status 문자열을 상수화하고 대시보드·GUI·CLI가 공유(현재 문자열 분산).
9. `last_errors`·`last_result` 등 진단 상태의 스레드 안전 접근자 도입.

실제 코드는 수정하지 않았다.

## 8. Test Recommendations

- **ISSUE-001 Unit:** `ebooklib.write_epub` 몽키패치(`False` 반환) → `build()`가 `RuntimeError` + 목표 경로 파일 부재 + 동일 입력 재빌드 시 suffix 없는 동일 파일명 성공. 기대: 3 assert 모두 통과.
- **ISSUE-001 Integration:** 깨진 zip을 `output/`에 두고 OPDS 카탈로그 요청 시 목록에서 제외되거나(정책 선택) 최소한 다운로드 시 5xx가 아닌 취급이 문서화됨. 기대: 정책대로 동작.
- **ISSUE-002 Integration:** FakeCrosspointServer + 대용량 EPUB(타임아웃 유도 지연) 중 `shutdown_pipeline` 호출 → 로컬 DB marked 있음 + 공유 history 미반영 상태 재현 후, 수정 뒤에는 push 시도 흔적(`maybe_backup_push` 호출 기록) 존재. 기대: 수정 전 실패(재현), 수정 후 통과.
- **ISSUE-002 Concurrency:** 10MB+ 파일 POST 중 취소 → `upload_to_targets`가 모든 future를 회수하고 `results`가 전원 `False` + `last_errors`에 cancel 기록. 기대: hang 없음, 60초 내 반환.
- **ISSUE-003 E2E:** 2사이트(1곳 스크래퍼 예외 주입) digest 모드 → 반환 `True`, `failed_sites=[예외 사이트]`, 토스트 partial. per_site 동일 조건 → `False` 유지(대조군).
- **Unit — history:** `remap_legacy_star_to_device` 다중 기기: `*` 행이 첫 키로만 이관되고 다른 키 조회는 여전히 미동기화로 남음. 기대: 다른 기기 재전송 대상 유지.
- **Unit — config:** CAS 충돌 시 `ConfigConflictError` + 디스크 값 보존, `restore_config` 후旧 revision writer 저장 거부. 기대: 기존 테스트 보강선에서 통과(수행済 영역의 경계 케이스 추가).
- **Platform-specific:** Windows `schtasks /TR` 261자 초과 경로의 사전 거부 + `last_error` 표시(단위, Windows CI), Linux crontab 읽기 실패 시 기존 크론 보존(수행済 `test_scheduler` 영역 — 경계 케이스 유지), macOS unload 실패 시 plist 보존(수행済 `test_audit_20261105` 영역).
- **Regression:** 전체 823건 + `--smoke`를 수정 PR마다 실행. frozen EXE 검증은 릴리즈 전 `scripts/verify_isolated_build.py`·`verify_update_swap.py`.

## 9. Final Assessment

| 영역 | 평가 | 근거 |
|------|------|------|
| Functional Correctness | Acceptable | 핵심 흐름(수집→중복제거→빌드→미전송 기기만 전송→성공분만 마킹)은 정확. ISSUE-003 같은 보고 판정 오류가 있으나 전송 자체는 올바름 |
| Runtime Stability | Acceptable | 락·재시도·협력 취소·서버 라이프사이클이 갖춰짐. ISSUE-002의 drain 한계가 감점 요인 |
| Data Integrity | Good | PK+트랜잭션+WAL, config 원자 저장+CAS+구조 검증, 공유폴더 tombstone 병합. 확정 손상 경로 없음 |
| Error Resilience | Acceptable | 사이트별 격리·DB 오류 중단·백업 실패 명시·업데이트 rollback. 빌드 실패 잔재(ISSUE-001)가 감점 |
| Cross-platform Robustness | Acceptable | schtasks/launchd/crontab 분기·OEM 디코딩·normcase·frozen 경로 분기가 실장됨. 실기기·실스케줄러 미검증으로 Good 유보 |
| Test Confidence | Good | 823건 수집·핵심 162건 직접 실행 통과·contract/회귀 테스트가 실제 보호망 역할 중 |

**실제로 먼저 수정할 문제 3개:** ISSUE-001(깨진 EPUB 잔존·서빙) → ISSUE-002(종료 시 push 생략·다중 PC 중복) → ISSUE-003(다이제스트 거짓 실패 보고).

## 10. Follow-up (v1.4.3, 2026-11-29)

> 후속 개선: 2026-11-29 감사 지적 전체 수정 + v1.4.3 릴리즈. 항목별 대조표와 검증 근거는 (docs/AUDIT_IMPLEMENTATION.md)에 기록한다.

위 3건을 포함한 감사 제안 전체를 같은 작업트리에서 수정 완료했다. 커밋 없이 두지 않고 v1.4.3으로 릴리즈한다.

- ISSUE-001: `EpubBuilder.build`/`build_digest` 실패 원자성 + `tests/test_epub_build_atomicity.py`.
- ISSUE-002: 취소·예외 탈출 시 best-effort push + `_push_after_full_sync` + `tests/test_pipeline_cancel_push.py`.
- ISSUE-003: digest 판정 분리 + `tests/test_digest_verdict.py`. 기존 계약 테스트 `test_source_to_device.py`의 daily_digest 기대값을 의도된 신 계약(`True` + 부분 정보)으로 갱신.
- Phase 2: 업로더 오류 병합, 서버 인플라이트 추적, `translate_to` 검증, 문서 1줄 보강.
- Phase 3: `pipeline/statuses.py` 상수 중앙화, 진단 상태 접근자, pyright `reportArgumentType`를 `epub`·`upload` 스코프에 추가해 0 errors. repo 전체 확대는 94건으로 폭발해 보류.
- 감사서 원문에 있던 한글 로그 리터럴 1건(`builder.py` 부분 삭제 경고)은 i18n 가드(`test_i18n_no_hangul_literals`)에 걸려 `epub.partial_remove_failed` 카탈로그 키(ko/en)로 이동했다.

## 11. Follow-up (v1.4.4, 2026-12-06)

> 후속 개선: 13종 스크래퍼 전수 코드 검증 + 실사이트 스모크(8종 성공, `naver_post`는 종료 예외 정상) 후 진단 공백 3건을 수정하고 v1.4.4로 릴리즈한다.

- `YoutubeScraper._fetch_transcript`: 선택 의존성 미설치·자막 실패 진단이 죽은 코드라 조용히 빈 문자열을 반환하던 문제를 수정했다. 미설치면 `missing_api` 안내 후 즉시 종료하고, 실패하면 영상 ID와 원인을 출력한다(`tests/test_youtube_scraper.py` 3건 추가).
- `SubstackScraper`: 속성 필터가 `href`만 남겨 `include_images=true` 때 이미지가 깨지던 문제를 수정했다. `src`도 유지하고 `javascript:` URL은 하류 sanitize가 제거한다(`tests/test_substack_scraper.py` 신설).
- `epub/sanitize.py`: 도달 불가능한 `xlink:href` 분기를 제거했다. `:` 포함 속성은 한 단계 앞에서 삭제되므로 `href`·`src`만 검사한다(기존 `tests/test_epub_sanitize.py` 통과).
- `TistoryScraper` 컨테이너 선택·zero_body 경로에 `tests/test_tistory_scraper.py`를 신설했다. `tistory.zero_body` 메시지의 `scraper.zero_body` 부분일치 판정과 `naver.py`의 `_DETAIL_MAX_WORKERS=3` 상수는 코드 대조로 확인했고 변경하지 않았다.
- `youtube-transcript-api`는 당일 최신(1.2.6, 1.x `fetch` 표면)과 래퍼 호환을 실측했으므로 의존성 상한을 두지 않았다.
- 라이브 미확인 범위: `naver`·`naver_cafe`(라이브 대상 부재, 픽스처 테스트로 커버), `youtube`(의존성 미설치 환경), `css`(사용자 선택자 의존).

## 12. 2026-12-11 후속 감사 및 조치 (v1.4.5)

> 후속 개선: 2026-12-11 기능·런타임 후속 감사 3건을 모두 구현하고 v1.4.5로 릴리즈한다. 상세 구현 기록은 (docs/AUDIT_IMPLEMENTATION.md)의 2026-12-11 절에 있다.

이 장의 ISSUE 번호는 2026-12-11 감사 기준이며, 상위 감사(§4)의 번호와 무관하다. 감사 방식은 읽기 전용 정적 감사로 제품 코드를 수정하지 않았고, CodeGraph CLI는 스니펫 수준만 반환되어 `search`+`read_file` 직접 열람으로 대체했으며, pytest 실행·운영 데이터 접근·패키지 설치는 하지 않았다. Critical·High finding은 없다.

### [ISSUE-001 (2026-12-11)] 혼합 타임스탬프 형식에 대한 문자열 MAX 비교 — Low / Confirmed

- 위치: `websync/db/history.py` `get_history()` (`MAX(p.synced_at)`, `ORDER BY MAX(p.synced_at) DESC`)
- 문제: `synced_at`에 레거시 공백 형식과 ISO `T...Z`가 혼재한다. SQLite `MAX()`는 문자열 비교라 공백(`0x20`)보다 `T`(`0x54`)가 항상 크다. 예: `2026-01-02 00:00:00` < `2026-01-01T00:00:00Z`라서 오래된 ISO 행이 최신으로 표시될 수 있다.
- 영향: URL별 대표값 표시·목록 정렬만 어긋난다. 내보내기·합병·tombstone은 `_time_key()` 파싱 비교라 데이터 유실은 없다.
- 조치: `_canonicalize_time_value()`로 UTC ISO `Z` 정규화(정식 `Z` 보존, 레거시 공백·오프셋 변환). 기존 DB는 초기화 시 1회 정리(`_sweep_legacy_timestamps`), 가져오기 경로도 저장 전 정규화한다.
- 회귀: `test_mixed_formats_get_history_picks_latest_instant`, `test_upgrade_sweep_normalizes_legacy_rows`, `test_export_import_roundtrip_preserves_canonical_strings`.

### [ISSUE-002 (2026-12-11)] 의존성 상한 미고정과 락파일 부재 — Medium / Confirmed

- 위치: `requirements.txt`, `requirements-optional.txt` / 빌드: `.github/workflows/release.yml`
- 문제: 하한(`>=`)만 있고 상한·락파일이 없어 재배포 시점의 최신 버전이 그대로 얼어 빌드를 깨뜨릴 수 있다.
- 조치: `requirements-lock.txt`를 신설(릴리스 환경 실측 고정)하고 릴리스 워크플로가 락파일을 설치하도록 변경했다. `requirements.txt`에는 안내 주석을 달았다.

### [ISSUE-003 (2026-12-11)] naive `T` 형식 타임스탬프의 PC별 상이 해석 — Low / Likely

- 위치: `websync/db/history.py` `_time_key()` (공백 포함이면 UTC, 아니면 로컬 타임존 간주)
- 문제: 손 편집·외부 JSON의 타임존 없는 `T` 형식이 PC마다 다른 UTC로 해석되어 다중 PC 간 `changed` churn이 가능하다. 정상 경로(저장·내보내기 `Z`)에서는 도달하지 않는다.
- 조치: 가져오기 시점에 타임존 없는 입력은 UTC로 간주하고 경고를 남긴 뒤 `Z`로 정규화한다. `_time_key()` 자체는 바꾸지 않았다.
- 회귀: `test_naive_t_import_converges_across_pcs`, `test_canonicalize_time_value_cases`.

### 기타 (감사 후속)

- 동기화 이력 탭의 전송시간을 `format_synced_at_local()`(`websync/gui/tab_history.py`, `websync/db/history.py`)으로 PC 로컬시간 표시한다. 저장·백업 형식(UTC)은 그대로다.
- 오탐 제외: 루트 `x3_websync_pipeline.lock` 잔재(`27440`)는 OS 바이트락(`ProcessFileLock`) 앞에서는 무의미하다. 토큰 미설정 시 대시보드 `start()` 거부, 스케줄러 정수 화이트리스트를 코드로 확인했다.
- 미확인 공백: pytest 실행·GUI 실구동·실단말 연동·Linux·macOS 실기·웹 실구동·장기 데이터에서의 발생 빈도는 정적 감사 범위를 벗어난다. 병렬 감사 상세 본문 일부는 런타임 저장소 오류로 회수되지 않아 보고서에 포함하지 않았다.
