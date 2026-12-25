# AGENTS.md — 개발자 가이드 & 기능 확장 로드맵

> 이 파일은 `CLAUDE.md`와 같은 내용입니다. 정본은 `CLAUDE.md`이며, 수정할 때는 두 파일을 함께 맞춥니다.

> **Xteink X3 WebSync Manager** 프로젝트의 완전한 구조 분석 및 향후 기능 확장 아이디어를 정리한 내부 개발 문서입니다.  
> 새로운 기능 추가, 버그 수정, 구조 변경 시 이 문서를 먼저 참조하세요.

> Default workflow: follow this repository guidance and `CONTRIBUTING.md`. Spec Kit is opt-in only; use it only when the user explicitly requests it.

---

## 1. 프로젝트 개요

**목적**: Xteink X3 (CrossPoint 펌웨어) e-ink 리더기를 위한 통합 뉴스·콘텐츠 수집 → EPUB 빌드 → 무선 전송 자동화 GUI 툴

**핵심 가치**:
- 매일 아침 지정한 뉴스 소스(일반 웹, RSS, 네이버 블로그)를 자동 수집해 e-ink 기기에 최적화된 EPUB 전자책으로 빌드 및 전송
- 이미 보낸 기사는 SQLite DB로 중복 제거 (증분 동기화)
- Calibre 도서관과 연동해 PC 서재의 책을 무선 즉시 전송

**개발 원칙**: SOLID, 모듈 단일 책임, Python 타입 힌트 적용

---

## 2. 프로젝트 파일 구조 전체 분석

```
xteink-crosspoint-websync/
├── x3_websync.py              # 진입점 — CLI/GUI 분기 (NullWriter, main; 락/스모크는 core/)
├── x3_websync.spec            # PyInstaller 빌드 스펙
├── websync/                   # 메인 패키지 (SOLID 기반 역할별 분리)
│   ├── core/
│   │   ├── paths.py           # PROJECT_ROOT (개발: 패키지 상위, frozen: exe 디렉터리)
│   │   ├── process_lock.py    # 크로스 프로세스 파이프라인 파일 락
│   │   ├── instance_lock.py   # GUI 단일 인스턴스 락 (named mutex + 파일)
│   │   ├── smoke.py           # --smoke 핵심 모듈 import 검증
│   │   ├── frozen_cleanup.py  # one-file 종료 시 _MEI DLL 이동 (임시 폴더 경고창 방지)
│   │   ├── article.py         # 기사 URL / synthetic key 유틸
│   │   ├── atomic_fs.py       # 원자 교체 재시도 (Windows 잠금 대응)
│   │   ├── update/            # 자동 업데이트 (constants/manifest/installer/service)
│   │   ├── update_*.py        # 하위 호환 re-export → update/
│   │   └── logger.py          # 날짜별 로그 파일
│   ├── cli/
│   │   └── update_apply.py    # --apply-update 헬퍼 프로세스
│   ├── i18n/
│   │   ├── __init__.py        # t(), init_i18n, init_from_config
│   │   ├── detect.py          # OS UI 언어 (auto → ko/en)
│   │   ├── catalog.py         # JSON flatten 로드 (frozen _MEIPASS 포함)
│   │   └── locales/           # ko.json / en.json
│   ├── config/
│   │   ├── manager.py         # config.json CRUD — threading.Lock, deep merge, patch_fields
│   │   ├── validator.py       # 구조 오류(거부) vs 의미 경고 분리
│   │   ├── exceptions.py      # ConfigLoadError/SaveError/ConflictError
│   │   ├── secrets.py         # 시크릿 마스킹·redact
│   │   └── opml.py            # OPML 교환 (상한·XXE 방어·대소문자 변형 분리)
│   ├── db/
│   │   └── history.py         # SQLite 동기화 이력 — timeout=10.0
│   ├── scrapers/
│   │   ├── base.py / types.py / presets.py   # 공통·타입 상수·한국 추천 프리셋
│   │   ├── selector_assistant/    # CSS 선택자 도우미(분석·추천·RSS 프로브, GUI 비의존)
│   │   ├── css.py / rss.py / velog.py / naver.py / tistory.py / brunch.py / newneek.py
│   │   ├── youtube.py / substack.py / naver_cafe.py / naver_post.py
│   │   ├── soonsal.py / moneyletter.py / newsletter_base.py
│   │   └── factory.py         # ScraperFactory — 13종 (SCRAPER_TYPES 공유)
│   ├── epub/
│   │   ├── builder.py         # EPUB 빌더 파사드
│   │   ├── css.py / cover.py / sanitize.py  # CSS·표지·본문 정제 (SRP)
│   │   ├── filenames.py       # 파일명 정본 (hash·표시명·길이 상한)
│   │   ├── images.py          # 이미지 에셋 (예산·대체 텍스트·초과 경고)
│   │   └── themes/            # EPUB CSS 프리셋
│   ├── upload/
│   │   ├── device_ids.py      # 안정 기기 ID·alias_keys (여러 PC는 공유 devices 로 연결)
│   │   ├── host.py            # 기기 호스트 정규화
│   │   ├── remote_path.py     # 원격 경로 유틸
│   │   ├── sync_epub.py       # 동기화 EPUB 날짜 필터
│   │   ├── errors.py          # DeviceClientError
│   │   ├── local_path.py      # PC 저장명 정리·충돌 계획·원자 게시
│   │   ├── uploader.py        # 무선 업로드
│   │   └── device_client.py   # CrossPoint 파일 API 클라이언트
│   ├── pipeline/
│   │   ├── service.py         # SyncService 파사드 (락·설정·백업 훅·위임)
│   │   ├── sync_pipeline.py   # 전체 사이트 동기화 실행
│   │   ├── preview.py         # 프리뷰(스크래핑만, 파이프라인 락 공유)
│   │   ├── selected_sync.py   # 선택 기사 동기화
│   │   ├── epub_only.py       # 선택 기사로 EPUB만 생성 (전송·이력 없음, 프리뷰 "EPUB만 만들기")
│   │   ├── news_retry.py      # 실험적 뉴스 EPUB 재전송 저장소
│   │   ├── sources.py         # 피드 URL 기반 소스 식별 (표시명 분리)
│   │   ├── upload_results.py  # 성공분 mark 엔트리 수집 헬퍼
│   │   ├── statuses.py        # 파이프라인 상태 상수
│   │   ├── log_util.py        # logger+콜백 로그 함수 생성
│   │   ├── article_keys.py    # 기사 URL 키
│   │   ├── summarizer.py      # AI 요약
│   │   └── translator.py      # 번역
│   ├── backup/                # 공유 데이터 폴더 정본 (sites.json + synced_posts.json)
│   │   ├── service.py         # BackupSyncService pull/push, 기기 ID 채택·게시
│   │   ├── device_registry.py # 기본 기기(primary)·같은 설정 주소의 기기 ID를 합치고 alias_ids 유지
│   │   ├── portable_cfg.py    # portable_data ↔ backup_sync 호환
│   │   ├── local_import.py    # 실행 폴더 synced_posts·설정백업 JSON 이어받기
│   │   ├── replicas.py        # .websync-replicas 스냅샷 병합
│   │   ├── atomic_io.py / format.py  # history payload 의 devices[] 포함
│   ├── integrations/
│   │   ├── calibre.py         # calibredb.exe 래퍼
│   │   └── notifier.py        # 크로스플랫폼 토스트 알림
│   ├── scheduler/
│   │   └── manager.py         # schtasks / launchd / crontab
│   ├── servers/
│   │   ├── opds.py            # OPDS HTTP 서버
│   │   ├── web_dashboard.py   # 하위 호환 re-export → dashboard/
│   │   ├── http_lifecycle.py  # 진행 중 요청 추적·정상 종료 핸들러
│   │   └── dashboard/         # session, templates_loader, handler, http_server, service
│   ├── watch/
│   │   ├── calibre.py         # Calibre 폴더 감시 (watchdog)
│   │   └── retry.py           # 영속 재시도 큐 (2초~300초 backoff)
│   └── gui/
│       ├── widgets.py         # 공통 위젯, 테마 색상 상수, 배율(tk_font/scaled_px)
│       ├── dpi.py             # Windows DPI 인식 (첫 Tk 창보다 먼저)
│       ├── app_core/          # SyncAppGui (layout/helpers/config_sync/sync_control)
│       ├── sync_tab/          # 뉴스 동기화 탭 (시작 안내/sites/site_dialog/epub_options/connection/devices/schedule/preview/selector_wizard)
│       ├── device_files/      # 기기 파일 탭 (browser/actions/cleanup/settings)
│       ├── settings_tab/      # 고급 설정 (servers/watch/ai_translation/backup_sync; EPUB 옵션은 sync_tab/epub_options)
│       ├── tab_*.py           # 하위 호환 re-export (sync/device_files/settings)
│       ├── app.py             # 하위 호환 re-export → app_core
│       ├── config_recovery.py # 시작 설정 오류 시 명시적 복구
│       ├── portable_wizard.py # 첫 실행 공유 폴더 연결 마법사
│       ├── tab_calibre.py     # Calibre 서재 탭
│       ├── tab_history.py     # 동기화 이력 탭
│       └── bottom_bar.py      # 하단 진행도 및 로그 바

│
├── config.json                # 사용자 설정 (gitignore)
├── sync_history.db            # 전송 이력 DB (gitignore)
├── output/                    # 생성 EPUB (gitignore)
├── logs/                      # 실행 로그 (gitignore)
├── tests/                     # pytest (수집 수는 `pytest --collect-only -q`)
├── scripts/                   # migrate, build/verify update manifest & keys
├── updates/                   # latest.json (Ed25519 서명 릴리즈 매니페스트)
├── requirements.txt           # 필수 + pytest + cryptography
├── requirements-optional.txt  # Pillow, googletrans, youtube, watchdog
├── .github/workflows/
│   ├── test.yml               # CI: pytest
│   └── release.yml            # 자동 릴리즈 (PyInstaller + Ed25519 서명 배포)
├── README.md / CLAUDE.md
├── PROJECT_AUDIT.md           # 최신 기능 구현 감사 (루트)
├── docs/                      # 사용자·개발 문서
│   ├── USER_GUIDE.md          # 사용 설명서
│   ├── DEVELOPER.md           # 모듈·테스트·빌드·스크래퍼 검증
│   ├── FEATURE_PROPOSALS.md
│   └── PROJECT_AUDIT.md       # 구버전 감사 — 최신은 루트 PROJECT_AUDIT.md
├── pyrightconfig.json
└── .gitignore
```

---

## 3. 모듈별 상세 분석

### 3-1. `x3_websync.py` — 진입점

| 항목 | 내용 |
|------|------|
| 역할 | CLI `--sync` 플래그 분기 / GUI 앱 기동 |
| 보안 패치 | `NullWriter` 클래스로 pythonw.exe stdout=None 방어 |
| 다중 실행 방지 | GUI: `websync.core.instance_lock` (Windows named mutex + 락 파일 / Unix flock) |
| `--sync` 모드 | GUI 락 없이 기동 — `threading.Lock` + **프로세스 파일 락**(`PROJECT_ROOT/x3_websync_pipeline.lock`)으로 직렬화 |
| `--smoke` | `websync.core.smoke` — 핵심 모듈 import + i18n 카탈로그 적재 검증. 성공 0 / 실패 1 |
| 주의 | GUI 락은 `finally`에서 항상 해제됨 |

**호출 관계**:
```
main()
  ├── [--smoke] websync.core.smoke.run_smoke_check()
  ├── [--apply-update] websync.cli.update_apply.handle_apply_update()
  ├── [GUI만] websync.core.instance_lock.acquire_instance_lock()
  ├── ConfigManager()
  ├── SyncService(config_manager)
  └── [--sync] service.run_sync_pipeline() → sys.exit(0|1)
      [GUI]   SyncAppGui(service).run()
```

---

### 3-2. `websync/config/manager.py` — 설정 관리자

| 항목 | 내용 |
|------|------|
| 역할 | `config.json` 로드·저장, 결손 키 자동 보강 |
| 동시성 보호 | `threading.Lock()` + config 경로별 `ProcessFileLock` |
| 내부 메서드 | `_save_config_unlocked()` — writer별 고유 tmp+bak+replace, `ConfigLoadError` |
| 스키마 버전 | `config_version` (현재 3), 결손 키 자동 보강 |
| RMW 안전 | `_config_revision` CAS + `update_config(mutator)` / `patch_fields(**kwargs)` / `ConfigConflictError` |

**설정 스키마** (`config.json`):
```json
{
  "config_version": 3,
  "_config_revision": 0,
  "ui_language": "auto",
  "x3_ip": "crosspoint.local",
  "x3_primary_device_id": "",
  "x3_primary_device_alias_ids": [],
  "x3_devices": [{"name": "침실", "ip": "192.168.1.20", "id": "", "alias_ids": []}],
  "output_dir": "./output",
  "calibre_path": "C:\\Program Files\\Calibre2\\calibredb.exe",
  "calibre_library_path": "",
  "font_family": "serif",
  "font_size": 16,
  "line_height": 1.7,
  "epub_cover": true,
  "portable_data": {
    "enabled": false,
    "folder": "",
    "include_history": true,
    "auto_export": true,
    "auto_import_on_start": true,
    "history_mode": "per_device",
    "wizard_completed": false
  },
  "backup_sync": { "...": "portable_data 와 공통 필드 미러 (하위 호환)" },
  "sites": [
    {
      "name": "사이트명",
      "type": "css | rss | velog | naver | tistory | brunch | newneek | youtube | substack | …",
      "url": "https://...",
      "item_selector": ".post-item",
      "title_selector": ".post-title",
      "link_selector": "a[href]",
      "content_selector": ".post-content",
      "remove_selectors": ".ad, #comments",
      "limit": 5,
      "enabled": true,
      "include_images": false,
      "translate_to": "",
      "fetch_detail_page": false
    }
  ],
  "schedule": {"enabled": false, "hour": "07", "minute": "00"},
  "ai_summary": {"enabled": false, "provider": "openai", "api_key": ""},
  "translation": {"enabled": false, "provider": "googletrans"},
  "opds_server": {"port": 8765, "allow_lan": false, "api_key": ""},
  "web_dashboard": {"port": 8766, "allow_lan": false, "api_token": ""},
  "calibre_watch": {"enabled": false, "watch_dir": ""},
  "device_files": {
    "default_browse_path": "/",
    "default_upload_path": "/",
    "cleanup_older_days": 14,
    "warn_overwrite": true
  }
}
```

---

### 3-3. `websync/pipeline/service.py` — 동기화 파이프라인 오케스트레이터

| 항목 | 내용 |
|------|------|
| 역할 | 스크래핑 → 중복 필터 → EPUB 빌드 → 기기 업로드 전 과정 총괄 |
| 동시성 | `threading.Lock` + `ProcessFileLock` (GUI / `--sync` 프로세스 간 직렬화) |
| 중복 필터 | `needs_sync(url, target_ips)` — 기기 중 하나라도 미전송이면 포함 |
| 재전송 | `upload_to_targets(..., only_ips=pending)` — **미전송 기기만** 업로드 |
| 결과 반환 | `bool` — True: 신규 없음·전체 성공 / False: 오류·부분 실패·이미 실행 중·취소 |
| 취소 | `request_cancel()` — 사이트 경계 및 기기별 업로드 배치 전에 `status=cancelled` |
| 공유 폴더 | pull 실패 → 전송 전 `status=backup_pull_failed`; push 실패 → `status=backup_push_failed`, 결과 False |
| 종료 | `shutdown_pipeline(timeout)` — cancel 후 워커 join, GUI `_on_close`에서 호출 |
| 상태 API | `get_last_pipeline_result()` — 웹 대시보드 `/api/status` 연동 |

**파이프라인 흐름**:
```
run_sync_pipeline()
  0. thread lock + process file lock (비차단, 실패 시 return False)
  1. config 최신 리로드
  2. enabled_sites 필터링
  3. for each site:
     a. ScraperFactory.get_scraper(type).fetch_articles(site)
     b. [신규] = needs_sync(url, target_ips) 필터 (DB 오류 → SyncHistoryDbError 중단)
     c. pending_ips = 배치 내 미전송 기기
     d. (선택) 번역 / AI 요약
     e. EpubBuilder.build → upload_to_targets(only_ips=pending_ips)  # 결과 키=IP
     f. 성공 IP만 mark_synced(..., device_ip=ip)
  4. ToastNotifier.show_toast(결과)
```

---

### 3-4. `websync/scrapers/` — 콘텐츠 수집기 (팩토리 패턴)

| 클래스 | 타입 | 방식 |
|--------|------|------|
| `BaseScraper` | ABC | 추상 기반 클래스 |
| `CssSelectorScraper` | `"css"` | CSS 선택자(`item`/`title`/`link`/`content`); `fetch_detail_page` 시 상세 본문 + 폴백 |
| (도우미) | — | `selector_assistant` + GUI `selector_wizard`: 페이지 분석·RSS 권장·선택자 추천/테스트/미리보기 |
| `RssScraper` | `"rss"` | RSS/Atom XML 파싱 |
| `NaverBlogScraper` | `"naver"` | RSS 리스팅 + PostView.naver iframe 우회 |
| `VelogScraper` | `"velog"` | 프로필 URL → Velog RSS 래퍼 |
| `TistoryScraper` 등 | tistory/brunch/youtube/substack 등 | 전용 수집; 개별 스킵 통계·전량 실패 시 예외 |
| `NewneekScraper` | `"newneek"` | 사이트맵 + `__NEXT_DATA__` 본문 |
| `NaverCafeScraper` | `"naver_cafe"` | 공개 카페 clubid + article API |
| `NaverPostScraper` | `"naver_post"` | **서비스 종료** — 명확한 예외 |
| `SoonsalScraper` / `MoneyLetterScraper` | soonsal / moneyletter | 뉴스레터 아카이브 |
| `ScraperFactory` | — | `.get_scraper(type)` / `SCRAPER_TYPES` (13종) |

**NaverBlogScraper 특이사항**:
- 블로그 ID 추출: `blog.naver.com/ID`, `m.blog.naver.com/ID`, `ID.blog.me` 세 가지 주소 형식 지원
- 본문 추출: `div.se-main-container` (스마트에디터 One) 또는 `#postViewArea` (구버전)
- 서식 박멸: 모든 `style`, `class` 속성 강제 삭제 → 배경색·글자색 초기화
- 이미지 정책: `include_images=false`이면 `img` 제거. true이면 지원되는 이미지를 EPUB 내부 리소스로 포함하며 실패한 이미지는 대체 텍스트로 처리한다.

---

### 3-5. `websync/epub/builder.py` — EPUB 빌더

| 항목 | 내용 |
|------|------|
| 역할 | 기사 배열을 받아 단일 EPUB 파일 생성 |
| 의존성 | `ebooklib` (+ 선택 Pillow 표지) |
| 언어 메타 | `lang="ko"` 설정, UTF-8 인코딩 명시 |
| CSS | font/size/line-height **범위·문자 검증** 후 삽입 |
| 본문 | `script`/`style` 태그 제거 |
| 파일명 | `{site_name}_{YYYY-MM-DD}_{hash8}.epub` (합본 `Daily_Digest_{YYYY-MM-DD}_{hash8}.epub`). `hash8`은 기사 URL 집합의 SHA-256 앞 8자리라 같은 날 다른 PC·출력 폴더에서 만든 다른 책과 이름이 겹치지 않는다. 로컬에 같은 이름이 있으면 시각 suffix를 더 붙인다 |

---

### 3-6. `websync/upload/uploader.py` — 기기 무선 업로드

| 항목 | 내용 |
|------|------|
| 역할 | X3 기기의 `/upload` HTTP 엔드포인트로 파일 POST |
| 파일명 | 원래 문자(한글 포함) 유지 + 파일시스템 금지 문자만 `_` 치환 + 원본 basename MD5 6자리 (v1.3.6부터 로마자 변환 없음). 실행 간 고유성은 빌더 파일명의 기사 집합 hash가 담당. 수동 업로드 배치 내 동일 전송명은 사전 거부 |
| 결과 | `{ip: bool}` — 기기 **IP/호스트**를 키로 사용 |
| 부분 전송 | `only_ips=[...]` 로 대상 기기 제한 |
| 대상 폴더 | `remote_dir` / `upload_to_targets(..., remote_dir=)` — `device_files.default_upload_path` |
| 타임아웃 | `25초 + (파일크기_MB × 5초)` 동적 계산 |
| 연결 테스트 | `GET /` 3초 타임아웃으로 기기 생존 여부 확인 |

### 3-6b. `websync/upload/device_client.py` — 기기 파일 관리 API

| 항목 | 내용 |
|------|------|
| 역할 | CrossPoint File Transfer REST (`/api/files`, `/delete`, `/rename`, `/move`, …) |
| GUI | `gui/device_files/` — **기기 파일** 탭 |
| 정리 | 파일명 `YYYY-MM-DD` 기반 오래된 동기화 EPUB 후보 선택·일괄 삭제 |
| 설정 | `device_files`: `default_browse_path`, `default_upload_path`, `cleanup_older_days`, `warn_overwrite` |

---

### 3-7. `websync/integrations/calibre.py` — Calibre 연동

| 항목 | 내용 |
|------|------|
| 역할 | `calibredb.exe` CLI 래퍼 |
| `list_books()` | `--to-json` 플래그로 JSON 파싱 |
| `get_book_file_path()` | EPUB > PDF > MOBI > TXT 우선순위로 파일 경로 반환 |

---

### 3-8. `websync/scheduler/manager.py` — 스케줄러

| 항목 | 내용 |
|------|------|
| 역할 | Windows `schtasks`, macOS `launchd`, Linux `crontab` 기반 일간 스케줄 등록/해제 |
| 보안 | `hour/minute` 입력 정수 범위 검증, `shell=False` 인자 리스트 실행 |
| 경로 고정 | `cmd.exe /c "cd /d <project_dir> && pythonw ..."` |

---

### 3-9. `websync/integrations/notifier.py` — 알림

| 항목 | 내용 |
|------|------|
| 역할 | 크로스플랫폼 알림 — Windows BalloonTip(PowerShell) / macOS `osascript` / Linux `notify-send` |
| 보안 | 스크립트와 데이터 분리: `$args[0]`, `$args[1]`, `$args[2]` 사용 |

---

### 3-10. `websync/db/history.py` — SQLite 이력 DB

| 항목 | 내용 |
|------|------|
| 역할 | 기기별(`device_ip`) 전송 완료 포스트 URL 이력 관리 |
| 동시성 | `threading.Lock()` + `sqlite3.connect(timeout=10.0)` |
| 테이블 | `synced_posts(url, device_ip PK, site_name, title, synced_at)` — 레거시 DB는 `device_ip='*'`로 자동 마이그레이션 |
| API | `needs_sync(url, target_ips)`, `mark_synced(..., device_ip)`, `is_synced_for_device()`, `remap_legacy_star_to_device(ip)` (파이프라인 시작 시 기본 기기로 자동 이관) |
| 레거시 `*` | 마이그레이션 시 `device_ip='*'` 부여. **전 기기 완료로 취급하지 않음**. 동기화 시작 시 첫 대상 IP로 이관하며, 첫 대상이 아닌 기기의 `*` 행은 유지되어 해당 기기에서 재전송 대상으로 남는다 |
| 여러 PC | 회귀 테스트: `tests/test_multi_pc_pipeline.py`·`tests/test_multi_pc_history.py` (v1.2.5). 이력 키는 PC별 `dev_…`. 공유 `synced_posts.json`의 `devices`(id·hosts·alias_ids·primary)로 **모든 PC의 기본 기기**(주소 무관)와 **같은 설정 주소**의 추가 기기를 한 기기로 묶는다. 다른 ID는 `x3_primary_device_alias_ids` / `x3_devices[].alias_ids`에 남겨 `alias_keys`로 조회. 조회용 `crosspoint.local`을 주소 일치로 쓰지 않음. 상세는 `docs/DEVELOPER.md` |

---

### 3-11. `websync/gui/` — GUI

| 항목 | 내용 |
|------|------|
| 프레임워크 | CustomTkinter (`customtkinter`) + tkinter 다이얼로그 |
| 조립 | `app_core/` (`SyncAppGui`), 탭 패키지: `sync_tab/`, `device_files/`, `settings_tab/` |
| 테마 | System/Light/Dark (`widgets.py` COLOR_* 튜플) |
| 탭 구조 | 뉴스 동기화 / Calibre / 이력 / 기기 파일 / 고급·서버 설정 |
| 비동기 | `threading.Thread(daemon=True)` + `root.after(0, callback)` 패턴 |
| 호환 | `gui/app.py`, `tab_sync.py` 등은 re-export 유지 |
| 첫 실행 흐름 | 켜진 소스가 없으면 뉴스 동기화 탭 상단 "시작하기" 체크리스트, 동기화·미리보기 버튼은 소스 추가로 안내 (`_ensure_sites_ready`) |
| 하단 바 | 실행 버튼 + 상태 줄(`_set_status(text, kind)`) + 접이식 로그. 취소 버튼은 작업 중에만 표시 |
| 공통 위젯 | `widgets.make_button(kind=primary/secondary/danger)`, `Tooltip`, `CardFrame.header_right` 슬롯 |

### 3-12. 추가 모듈 (2026-10~12 후속 구현)

| 모듈 | 역할 |
|------|------|
| `core/atomic_fs.py` | 원자 교체 재시도 공용 헬퍼 (`replace_with_retry`, Windows 잠금 대응) |
| `config/validator.py` | 구조 오류(거부) vs 의미 경고 분리 — `ValidationIssue(field, code, message)` |
| `config/exceptions.py` | `ConfigLoadError` / `ConfigSaveError` / `ConfigConflictError` |
| `config/secrets.py` | 시크릿 마스킹·redact (`SECRET_FIELD_PATHS`) |
| `config/opml.py` | OPML 교환 (상한·XXE 방어·대소문자 변형 분리 집계) |
| `pipeline/news_retry.py` | 실험적 뉴스 EPUB 재전송 저장소 (손상 시 격리) |
| `pipeline/sources.py` | 피드 URL 기반 소스 식별 (표시 이름 분리) |
| `pipeline/upload_results.py` | 성공분 mark 엔트리 수집 헬퍼 |
| `pipeline/statuses.py` | 파이프라인 상태 상수 |
| `pipeline/log_util.py` | logger+콜백 로그 함수 생성 |
| `epub/filenames.py` | 파일명 정본 (hash·표시명·길이 상한) |
| `epub/images.py` | 이미지 에셋 (예산·대체 텍스트·초과 경고) |
| `upload/local_path.py` | PC 저장명 정리·충돌 계획·원자 게시 |
| `backup/replicas.py` | `.websync-replicas` 스냅샷 병합 |
| `watch/retry.py` | 영속 재시도 큐 (2초~300초 backoff) |
| `servers/http_lifecycle.py` | 진행 중 요청 추적·정상 종료 핸들러 |
| `servers/dashboard/service.py` | 대시보드 서버 시작/정지·진행 중 요청 기록 |
| `gui/config_recovery.py` | 시작 설정 오류 시 명시적 복구 |
| `gui/portable_wizard.py` | 첫 실행 공유 폴더 연결 마법사 |

---

## 4. 데이터 흐름 다이어그램

```
[사용자 / 윈도우 스케줄러]
           │
           ▼
   x3_websync.py (진입점)
     ┌─────┴──────┐
   GUI          --sync (백그라운드)
     │              │
     └──────┬────────┘
            │
            ▼
  SyncService.run_sync_pipeline()
            │
            ├─ ConfigManager.load_config()       ──► config.json
            │
            ├─ ScraperFactory.get_scraper(type)
            │     ├─ CssSelectorScraper          ──► 일반 웹 HTML
            │     ├─ RssScraper                  ──► RSS/Atom XML
            │     └─ NaverBlogScraper            ──► 네이버 RSS + PostView API
            │
            ├─ SyncHistoryDb.needs_sync(url, ips)──► sync_history.db (기기별 중복 제거)
            ├─ EpubBuilder.build()               ──► output/*.epub
            ├─ X3Uploader.upload_to_targets()    ──► http://{ip}/upload (미전송 기기만)
            ├─ SyncHistoryDb.mark_synced(..., device_ip)
            └─ ToastNotifier.show_toast()        ──► 크로스플랫폼 토스트 알림
```

---

## 5. 기능 확장 아이디어 (Feature Roadmap)

> **참고 (2026-07-31)**: 아래 HIGH/MEDIUM/LOW 항목의 대부분(로그 저장, 진행률, 이력 탭, 전용 스크래퍼, AI 요약, 표지, 번역, OPDS, 다중 기기, Watch, 웹 대시보드, frozen 경로·프로세스 락 등) 및 2026-07-31 감사 개선 사항(한글/비아스키 파일명 Short Hash 고유성, OPDS Windows 드라이브 대소문자 `normcase` 방어, 백업 `flush_backup_push` 종료 훅, 웹 대시보드 `mtime` 로그 정렬 등)이 **완료**되었습니다. 신규 작업 전 루트 `PROJECT_AUDIT.md`와 `docs/DEVELOPER.md`·코드 현황을 확인하세요. 아래 목록은 초기 로드맵 기록으로 유지합니다.

현재 아키텍처는 SOLID 원칙 기반으로 설계되어 있어 아래 기능들을 비교적 깔끔하게 추가할 수 있습니다.

---

### 🔴 HIGH — 핵심 UX 개선

#### A. 동기화 실행 로그 파일 저장
- **설명**: `logging` 모듈을 사용해 동기화 실행 기록을 날짜별 파일(`logs/sync_YYYY-MM-DD.log`)에 자동 저장
- **수정 모듈**: `x3_websync.py`, `service.py`
- **Why**: 스케줄러 백그라운드 구동 시 문제 발생 여부를 추후 확인 불가능 → 로그 파일 필수

#### B. 출력 폴더 바로 열기 버튼
- **설명**: GUI에 "출력 폴더 열기" 버튼 추가 → `subprocess.Popen(['explorer', output_dir])`
- **수정 모듈**: `gui.py`
- **Why**: 현재 생성된 EPUB을 확인하려면 탐색기를 직접 열어야 함

#### C. 수집 진행률 표시바 (ProgressBar)
- **설명**: 동기화 실행 중 각 사이트별 수집 상태를 `ttk.Progressbar`로 시각화
- **수정 모듈**: `gui.py`, `service.py` (콜백 시그니처 확장)

#### D. 동기화 이력 조회 탭
- **설명**: `sync_history.db`에 기록된 전송 이력을 GUI 내 테이블로 조회하고, 특정 항목을 삭제해 재전송 가능하도록 구현
- **수정 모듈**: `db_manager.py` (삭제 메서드 추가), `gui.py` (이력 탭 추가)

---

### 🟡 MEDIUM — 스크래퍼 확장

#### E. 티스토리(Tistory) 전용 스크래퍼
- **설명**: 티스토리 블로그 RSS는 본문 요약만 제공하는 경우가 많아 `CssSelectorScraper`로 커버 불가. 전용 스크래퍼로 본문 직접 접근
- **수정 모듈**: `scrapers.py` (`TistoryScraper` 추가, `ScraperFactory` 등록)
- **타입 이름**: `"tistory"`

#### F. 브런치(Brunch) 전용 스크래퍼
- **설명**: 카카오 브런치는 작가 기반 장문 콘텐츠가 많고 CSS 구조가 특수. 전용 스크래퍼로 본문, 썸네일 텍스트, 작가명 추출
- **수정 모듈**: `scrapers.py` (`BrunchScraper` 추가)
- **타입 이름**: `"brunch"`

#### G. YouTube 채널 자막 수집 스크래퍼
- **설명**: YouTube 동영상 한국어 자막(자동생성 또는 수동)을 `youtube_transcript_api`로 수집해 EPUB 변환
- **수정 모듈**: `scrapers.py` (`YoutubeScraper` 추가)
- **타입 이름**: `"youtube"`
- **의존성 추가**: `pip install youtube-transcript-api`

#### H. Substack 뉴스레터 스크래퍼
- **설명**: Substack의 RSS 피드는 전체 HTML 본문을 제공. 현재 RssScraper로 기본 작동하나, Substack 특유의 레이아웃 클렌징 전용 처리 추가
- **수정 모듈**: `scrapers.py` (`SubstackScraper` 추가 또는 RssScraper 고도화)

---

### 🟡 MEDIUM — 콘텐츠 처리 개선

#### I. 이미지 선택적 포함 옵션
- **설명**: 사이트별로 이미지 포함 여부를 GUI 옵션으로 선택 가능하게 개선. 현재는 전체 제거
- **수정 모듈**: `scrapers.py`, `config_manager.py` (스키마: `"include_images": true/false`), `gui.py`

#### J. AI 기사 요약 삽입
- **설명**: OpenAI API 또는 로컬 Ollama LLM을 사용해 각 기사의 요약문을 자동 생성 후 EPUB 챕터 첫 문단에 삽입
- **수정 모듈**: `service.py` (파이프라인에 요약 단계 삽입), 신규 `summarizer.py` 모듈
- **설정 키 추가**: `"openai_api_key"`, `"ollama_host"`

#### K. 전자책 표지(Cover) 자동 생성
- **설명**: 날짜와 사이트명이 표시된 간단한 표지 이미지를 동적으로 생성해 EPUB에 첨부
- **수정 모듈**: `builder.py`
- **의존성 추가**: `pip install Pillow`

#### L. 기사 번역 기능 (한국어 외 언어 소스)
- **설명**: 영어 등 외국어 기사 수집 시 `googletrans` 또는 DeepL API를 통해 자동 번역 후 한국어 EPUB으로 빌드
- **수정 모듈**: `service.py`, 신규 `translator.py`

---

### 🟢 LOW — 플랫폼·인프라 확장

#### M. OPDS 카탈로그 서버 내장
- **설명**: 생성된 EPUB 파일들을 OPDS 표준으로 제공하는 경량 HTTP 서버 내장 → X3 기기의 OPDS 클라이언트에서 직접 브라우징 다운로드 가능
- **수정 모듈**: 신규 `opds_server.py`, `gui.py` (서버 시작/중지 버튼)

#### N. 다중 X3 기기 동시 전송 지원
- **설명**: 현재 단일 기기 주소만 지원. 여러 기기 주소를 목록으로 관리하고 `ThreadPoolExecutor`로 동시 전송
- **수정 모듈**: `config_manager.py` (스키마: `"x3_devices": [...]`), `uploader.py`, `gui.py`

#### O. 크로스플랫폼 알림 및 스케줄러 (macOS/Linux)
- **설명**: ~~Windows 전용~~ → **구현 완료**: `notifier.py`는 Windows/macOS/Linux, `scheduler.py`는 schtasks/launchd/crontab 지원
- **수정 모듈**: `notifier.py`, `scheduler.py` (유지보수만)

#### P. Calibre 서재 자동 Watch 동기화
- **설명**: Calibre 서재 폴더를 `watchdog` 라이브러리로 감시. 새 책 추가 시 자동으로 X3 기기에 전송
- **수정 모듈**: `calibre.py`, `service.py`, 신규 `watcher.py`
- **의존성 추가**: `pip install watchdog`

#### Q. 웹 UI 대시보드
- **설명**: Tkinter GUI 외에 FastAPI 기반 웹 인터페이스 제공. 원격 브라우저에서 동기화 제어 및 로그 확인 가능
- **수정 모듈**: 신규 `web_api.py`

---

## 6. 새 스크래퍼 추가 방법 (개발 가이드)

`websync/scrapers/`에 새 스크래퍼를 추가할 때 **타입 상수 한곳**을 기준으로 맞춥니다.

```python
# 1. websync/scrapers/my_type.py — BaseScraper 상속
from websync.scrapers.base import BaseScraper, fetch_url, maybe_strip_images

class MyScraper(BaseScraper):
    def fetch_articles(self, site_config: dict) -> list:
        return [{"title": "제목", "content": "<p>본문HTML</p>", "url": "고유URL"}]

# 2. websync/scrapers/types.py — SCRAPER_TYPES 튜플에 "my_type" 추가
#    (SPECIALIZED_TYPES 는 css 제외 전용 타입 — GUI CSS 필드 비활성에 사용)

# 3. websync/scrapers/factory.py — import + _scrapers["my_type"] = MyScraper()

# 4. (선택) websync/scrapers/presets.py — 한국 추천 프리셋 항목

# 5. x3_websync.spec hiddenimports 에 websync.scrapers.my_type 추가

# 6. 픽스처 단위 테스트 + (선택) scripts/validate_korean_scrapers.py 샘플
#    GUI combobox / validator 는 SCRAPER_TYPES 를 import 하므로 별도 하드코딩 불필요
```

반환 형식 (모든 스크래퍼 공통):
```python
{
    "title": str,
    "content": str,   # HTML 문자열
    "url": str        # 중복 제거 키
}
```

사용자 문서: `docs/USER_GUIDE.md` · 개발 요약: `docs/DEVELOPER.md` · 빠른 시작: `README.md`

---

## 7. 설정 스키마 확장 가이드

새 기능에 설정 항목이 필요하면 `ConfigManager.DEFAULT_CONFIG`에 먼저 추가합니다:

```python
DEFAULT_CONFIG = {
    ...
    "new_feature_option": "default_value",  # 여기에 추가
    ...
}
```

`load_config()`의 결손 키 자동 보강 로직이 기존 사용자의 `config.json`에 새 키를 자동으로 추가해 하위 호환성을 보장합니다.

---

## 8. 의존성 목록 및 역할

| 라이브러리 | 용도 | 필수 여부 |
|-----------|------|---------|
| `requests` | HTTP 요청 (스크래핑, 기기 업로드) | 필수 |
| `beautifulsoup4` | HTML/XML 파싱 | 필수 |
| `lxml` | XML 파서 백엔드 (RSS) | 필수 |
| `ebooklib` | EPUB 파일 생성 | 필수 |
| `tkinter` | GUI (Python 표준 내장) | 필수 |
| `sqlite3` | 동기화 이력 DB (Python 표준 내장) | 필수 |
| `Calibre` | 도서 서재 연동 (외부 설치) | 선택 |
| `Pillow` | 표지 이미지 생성 | 선택 (`requirements-optional.txt`) |
| `youtube-transcript-api` | YouTube 자막 수집 | 선택 (`requirements-optional.txt`) |
| `watchdog` | Calibre 폴더 감시 | 선택 (`requirements-optional.txt`) |

---

## 9. 자주 마주치는 이슈와 해결책

| 증상 | 원인 | 해결책 |
|------|------|--------|
| 스케줄러 실행 후 동기화 안됨 | 작업 경로 유실 → config.json 못 읽음 | `websync/scheduler/manager.py`의 `cd /d` 경로 확인 |
| EXE에서 설정·이력이 사라짐 | (구버전) PROJECT_ROOT가 임시 폴더 | `paths.py` frozen → exe 디렉터리 확인; 최신 빌드 사용 |
| `동기화가 이미 실행 중` | GUI와 `--sync` 또는 이중 실행 | 정상 방어 — `process_lock` / pipeline lock 대기 후 재시도 |
| `database is locked` 오류 | 동시 동기화 실행 | `websync/db/history.py`의 `timeout=10.0` 및 Lock 확인 |
| 네이버 포스트 본문 없음 | `div.se-main-container` 미발견 | `#postViewArea` 폴백 확인, 네이버 HTML 구조 변경 여부 점검 |
| CrossPoint 기기 크래시 | (구버전) 공백·특수문자 파일명 전송. v1.3.6부터 한글은 그대로 유지 | `websync/upload/uploader.py` 세니타이징 확인. 한글 파일명이 의심되면 `docs/AUDIT_VALIDATION.md` 실기기 절차로 확인 |
| EPUB 한글 깨짐 | 인코딩 문제 | `websync/epub/builder.py`의 UTF-8 메타 선언 확인 |
| `Failed to remove temporary directory` 창 | 종료 뒤에도 Windows가 `_MEI…`의 DLL을 십수 초 이상 매핑 (v1.6.0 이하) | v1.6.1 이상 사용. `core/frozen_cleanup.py` 등록 순서 확인 |
| 고배율 화면에서 표·메뉴 글자만 작음 | Tk가 DPI 인식보다 먼저 초기화되어 96 DPI로 고정 (v1.6.0 이하) | `gui/dpi.enable_dpi_awareness()` 호출 순서와 `tk_font()` 사용 확인 |
| pythonw 실행 후 아무 일도 없음 | stdout=None 크래시 | `x3_websync.py`의 `NullWriter` 확인 |
| 동시 기동 시 config.json 저장 충돌 | Race Condition | `websync/config/manager.py`의 config 경로별 `ProcessFileLock`과 revision 확인 |
| PyInstaller 빌드 후 import 오류 | hiddenimports 누락 | `x3_websync.spec`의 `websync.*` 서브패키지 목록 확인 |
| 다른 PC에서 이미 보낸 글이 다시 전송 (새 글과 섞임) | 기기 ID가 PC마다 다르고 공유 `devices`에 `primary` 표시가 없음 (v1.2.4 이하 PC) | 모든 PC를 새 버전으로 바꾸고 한 번씩 열어 `devices`(primary)를 남긴 뒤 동기화. 기본 기기는 주소가 달라도 묶이고, 추가 기기는 같은 주소여야 함 |

---

## 10. Git 커밋 컨벤션

```
feat:      새 기능 추가
fix:       버그 수정
refactor:  코드 구조 변경 (기능 변화 없음)
security:  보안 취약점 수정
docs:      문서 수정
test:      테스트 추가/수정
chore:     빌드, 의존성, 설정 변경
```

예시:
```
feat(scrapers): Add TistoryScraper for Tistory blog support
security(notifier): Replace inline PowerShell string injection with args binding
fix(scheduler): Lock working directory using cmd /c cd /d before execution
feat(gui): Add sync history viewer tab with re-send capability
```

## 감사 후 안정성 개선 (2026-10-13)

[구현·검증 기록](docs/AUDIT_IMPLEMENTATION.md)에 수정 항목과 테스트 범위를 정리했습니다.

- 이미지 포함 옵션은 PNG/JPEG/GIF를 EPUB 내부에 저장합니다. Pillow는 표지용 선택 의존성입니다. 실패·미지원·초과 크기 이미지는 대체 텍스트로 처리합니다.
- 새 작업 수락 시 취소 상태를 초기화합니다. GUI 종료는 자기 워커의 처리·이력 commit·백업 flush를 기다리며 Tk event loop를 유지합니다.
- 대시보드는 취소 버튼과 상태·로그 5초 갱신을 제공합니다. 요청 응답이 불확실하면 재요청 전 상태를 확인합니다.
- 공유 폴더의 .websync-replicas도 함께 동기화합니다. 설치별 snapshot은 변경 보존·사후 병합을 제공하며 PC 간 전역 전송 락이 아닙니다. 같은 reader의 자동 전송 PC는 하나만 활성화합니다.
- 기기 전송 파일명은 원래 문자와 원래 basename hash를 사용하며(v1.3.6부터 로마자 변환 없음) EPUB 제목은 원래 언어를 유지합니다.
- 테스트는 import 전 임시 저장 경로를 사용하고 실제 사용자 파일 접근을 차단합니다. 이 보호는 Python I/O 경계이며 OS sandbox가 아닙니다.
- EPUB만 만들기도 같은 파이프라인 락을 사용합니다. googletrans 지원 범위는 >=4.0.2,<5이며 async API를 await하고 client를 정리합니다.
- frozen 검증은 python scripts/verify_isolated_build.py로 사용자 데이터·dist를 사용하지 않고 수행합니다.
- 2026-10-13 감사 개선 당시 Linux/Windows/macOS × Python 3.10/3.15 계약 CI, optional translation 및 frozen smoke가 성공했습니다. 현재 일반 CI는 Linux 전체·Windows 핵심 계약·macOS 전체+optional 작업으로 구성하며 frozen 빌드는 릴리즈에서 검사합니다. 설정 추가만으로 새 CI 실행의 성공을 뜻하지는 않습니다.

## 감사 후속 구현 계약 (2026-10-15)

- `config/validator.py`의 `ValidationIssue(field, code, message)`를 구조화된 검사 API로 사용한다. 기존 문자열 오류 API도 유지한다. import는 전체 항목을 먼저 검사하고 실패 시 config bytes·revision·`.bak`을 유지한다. config load/save/RMW와 공유 백업 경계에서도 구조 검사를 수행한다. 기존 의미적 warning과 기동 불가 구조 오류는 구분한다.
- `ConfigManager.restore_config(JSON)`과 GUI `config_recovery.offer_config_recovery`는 명시적으로 복구한다. CLI는 `python x3_websync.py --recover-config <정상 전체 config JSON>`이며 성공 0/실패 1, 전송 없이 종료한다. 검증 후 원본을 `.rejected.<id>.json`으로 보존하며 기존 `.bak`은 유지한다. `--sync`는 대화상자 없이 실패한다.
- `pipeline/sources.py`의 feed URL 기반 ID와 표시 이름을 구분한다. ID는 URL 대소문자 경로를 보존하고 이름 변경에는 유지된다. preview metadata를 full/selected/EPUB-only에 전달하고 번역 옵션은 현재 config에서 찾는다. 이름만 가진 옛 선택이 여러 소스에 맞으면 다시 미리보기하도록 실패시킨다.
- `watch/retry.py`는 경로별 단일 큐·2초부터 최대 300초 지수 backoff를 사용한다. `calibre_watch.pending_jobs`는 fingerprint/targets/completed, 기존 `pending_files`는 호환 목록이다. 성공은 durable 저장 후 제거하고 미완료는 재기동한다. 내용·대상 폴더 변경은 새 전송이며 같은 안정 ID의 주소 변경은 기존 성공을 유지한다. 중지는 대기·backoff를 깨우고 미완료 이벤트를 보존하지만 진행 중 HTTP는 timeout까지 걸릴 수 있다.
- 원본 basename hash는 정리 전 원래 이름으로 계산한다. v1.3.6부터 비ASCII 문자는 로마자로 바꾸지 않고 유지하며(`romanize.py` 삭제), 옛 로마자 전송명 기기 파일과 새 파일은 공존할 수 있다. 자동 이관·삭제는 없다. 배치 내 결과 이름은 사전 검사하되 유한 hash의 전역 무충돌을 주장하지 않는다.
- 새 모듈 `websync.gui.config_recovery`, `websync.pipeline.sources`, `websync.watch.retry`는 spec hiddenimports에 포함한다. 경량 EXE의 optional 기능 제외는 유지한다.

[완료 대조표](docs/AUDIT_IMPLEMENTATION.md#2026-10-15-후속-구현), [외부 검증 절차와 중앙 조정 서버 설계](docs/AUDIT_VALIDATION.md)를 참조한다. 중앙 서버 구현은 승인 범위 밖이며 lease만으로 true exactly-once를 보장하지 않는다.

## 프리셋 카테고리 · EPUB 정화 계약 (2026-10-26, v1.4.0)

- 프리셋은 `category`(tech/blog/life/global)로 나뉘고 사이트 추가 창에서 「카테고리 → 프리셋」 2단계로 고른다. 새 프리셋은 `presets.py` + `locales/ko.json`·`en.json`(`preset.<key>`, 필요하면 `preset.note.*`)을 함께 추가하고 `category`를 지정한다. 정치 성향이 있는 뉴스 매체는 넣지 않는다(테스트가 막는다). 요약만 주는 피드는 `note_key: preset.note.summary_feed`, 영어 원문은 `preset.note.english_source`.
- `epub/sanitize.py`는 `svg`·`button`·`video`·`audio`·`noscript`·입력 요소를 제거하고, 네임스페이스 태그(`<o:p>`)는 내용만 남기며, `xlink:`·`og:` 같은 접두사 속성을 지운다(`xml:lang`만 허용). 남기면 XHTML이 미선언 접두사로 XML 파싱에 실패한다(실제 Dezeen 피드에서 발견).
- 회귀: `tests/test_preset_epub_pipeline.py`(오프라인 + `WEBSYNC_LIVE_CONTRACTS=1` 라이브), `tests/test_epub_sanitize.py`.

## 감사 후속 구현 계약 (2026-10-21)

[PROJECT_AUDIT.md](PROJECT_AUDIT.md)의 2026-10-21 감사 권고를 구현했다. 상세 대조표는 [docs/AUDIT_IMPLEMENTATION.md](docs/AUDIT_IMPLEMENTATION.md#2026-10-21-후속-구현)에 있다.

- 생성 EPUB 파일명은 `{사이트}_{YYYY-MM-DD}_{hash8}.epub`, 합본은 `Daily_Digest_{YYYY-MM-DD}_{hash8}.epub`이다. `hash8`은 기사 URL 집합(정렬, URL이 없으면 제목+본문)의 SHA-256 앞 8자리다(`epub/builder.py` `_batch_digest`). 같은 집합의 재빌드는 같은 이름이고, 로컬에 같은 파일이 있으면 시각 suffix를 더한다. EPUB identifier에도 `hash8`을 넣는다. 기기 정리의 날짜 파서는 마지막 `YYYY-MM-DD`를 계속 읽는다.
- GUI의 업데이트 적용은 `UpdateService.launch_update`(종료 없음)와 `_on_close(after_drain=...)`를 사용한다. drain(Watch 이벤트 보존, 작업 대기, 백업 flush)을 마친 뒤 헬퍼를 띄우고 Tk를 destroy한다. `is_pipeline_running()`이면 적용을 거부한다. `launch_update_and_exit`는 GUI 외 호출자 호환용이다.
- 선택 전송은 정상 완료했거나 이력을 1건 이상 기록했으면 락을 풀기 전에 push한다. 취소 상태는 push 실패로 덮어쓰지 않는다. 예외로 끝나면 기록이 있을 때 push를 시도한 뒤 예외를 다시 던진다.
- `restore_config`는 구조 오류만 거부하고 의미 경고는 `load_config`처럼 로그만 남긴다.
- GUI revision 충돌 병합(`_merge_config_on_conflict`)은 백그라운드 writer 소유 필드를 디스크 값으로 유지한다: `calibre_watch.enabled/pending_files/pending_jobs`, 공유 폴더의 비편집 키(push 시각·마법사 완료 등), 기본 기기 ID, 채택된 기기 ID. alias는 합집합으로, 사이트 tombstone은 시각 기준 합집합으로 합친다. 기기 추가·삭제·이름·주소와 GUI 편집 키는 메모리 값이 이긴다.
- Windows 스케줄 등록은 `schtasks /TR`가 261자를 넘으면 실행 전에 거부하고, `SchedulerManager.last_error`의 사유를 GUI 오류창에 표시한다.
- production에서 쓰지 않던 `websync/upload/romanize.py`를 제거했다.
- v1.3.9 업데이터 수정: `apply_staged_update`는 복사 후 덮어쓰기 대신 타겟을 백업으로, staged를 타겟으로 **이동**한다(실행 중 exe도 이름 변경은 가능). 낡은 백업은 덮어쓰고, 중단된 교체는 백업에서 복구하며, 헬퍼·재기동·smoke는 `clean_frozen_environment()`를 쓴다. 회귀 방지는 `tests/test_update_swap_regression.py`(Windows CI 목록 포함)와 릴리즈 전 `scripts/verify_update_swap.py`다. v1.3.8 이하 설치본의 자동 업데이트는 이 결함 때문에 실패하므로 v1.3.9는 exe를 한 번 직접 교체해야 한다.
- 남은 범위: 실기기의 같은 경로 업로드 의미와 한글 파일명 표시는 `docs/AUDIT_VALIDATION.md` 절차로 별도 확인한다. 원격 전송 receipt 모델(응답 유실 조정)은 설계 검토 대상이며 구현하지 않았다.

## 감사 후속 구현 계약 (2026-11-02)

[PROJECT_AUDIT.md](PROJECT_AUDIT.md)의 2026-11-02 감사 권고를 구현했다. 상세 대조표는 [docs/AUDIT_IMPLEMENTATION.md](docs/AUDIT_IMPLEMENTATION.md#2026-11-02-후속-구현)에 있다.

- 기기 → PC 다운로드는 `upload/local_path.py`로 로컬 이름을 정한다. 기기가 보고한 이름은 basename만 쓰고 Windows 금지 문자(`:` 포함 — 드라이브 상대 경로·ADS 차단)와 예약어(`CON` 등)를 정리한다. 같은 이름의 PC 파일이 있으면 예/아니요/취소로 묻고 기본은 **아니요(`이름 (1).ext`로 저장)**다. 배치 안에서 같아지는 이름은 항상 구분한다.
- 스케줄러는 등록·해제 실패 시 `SchedulerManager._fail`로 도구 이름·종료 코드·stderr(없으면 stdout) 요약을 `last_error`와 로그에 남기고 GUI가 표시한다. Windows 콘솔 출력은 OEM 코드 페이지(`GetOEMCP`)로 디코딩한다. Linux는 `crontab -l` 실패가 `no crontab`일 때만 빈 crontab으로 보고, 그 밖의 읽기 실패에는 쓰지 않는다.
- 전체·선택 동기화는 번역·AI 요약의 기사 루프 안에서도 취소를 확인한다. 이 시점에는 아직 업로드·이력이 없으므로 `status=cancelled`로 끝낸다.
- `load_config`가 결손 키를 보강해 저장할 때 revision을 올린다. 새 기기 ID·토큰이 이전 revision을 가진 writer의 CAS 저장으로 덮이지 않는다.
- 생성 EPUB 파일명 규칙의 정본은 `epub/filenames.py`다(`batch_digest`, `epub_basename`, `safe_site_component`, `display_title`). 빌더와 OPDS 카탈로그 제목이 이 모듈을 쓰고, 기기 정리 날짜 파서는 같은 형식의 마지막 `YYYY-MM-DD`를 읽는다. 형식을 바꾸면 이 모듈과 `tests/test_epub_filenames.py`를 함께 고친다.
- 새 모듈 `websync.upload.local_path`, `websync.epub.filenames`는 spec hiddenimports에 포함한다.
- AGENTS.md는 CLAUDE.md와 같은 내용을 유지한다(정본은 CLAUDE.md).
- 남은 범위: 원격 전송 receipt 모델(응답 유실 조정)은 여전히 설계 검토 대상이다.

## 감사 후속 구현 계약 (2026-11-05)

- 다운로드는 `X3DeviceClient.download(..., overwrite=False)`가 기본이며 `upload/local_path.publish_local_download`에서 최종 게시도 배타적으로 수행한다. 계획 뒤 경쟁 파일이 생기면 보존하고 오류를 반환한다. 명시적 승인만 replace를 허용한다.
- macOS 예약 해제/변경은 unload 실패를 확인하고 실제 job 부재가 확인된 경우만 멱등 성공으로 처리한다. 실패 시 plist를 보존하며 상태는 launchctl에서 조회한다. GUI는 OS 변경 성공과 앱 설정 저장 성공을 구분한다.
- Linux 예약 경로는 cron percent 전처리와 shell 인용을 각각 처리하고 제어문자를 쓰기 전에 거부한다.
- 번역은 기사당 30초 예산과 취소 콜백을 적용한다. Google 비동기 작업은 취소 후 client를 정리하고 LibreTranslate는 호출 사이와 완료 후 확인한다. 종료 대기 상태를 표시하지만 동기 I/O를 강제 중단하는 절대 시간 상한은 주장하지 않는다.
- 설정 복구는 새 revision을 부여해 복구 전 writer의 CAS를 무효화한다. 기존 bak와 rejected 사본은 보존한다.
- 보존량은 `scripts/storage_report.py --root <폴더>`와 Watch `get_stats()`로 읽기 전용 점검한다. 이력·replica·tombstone·완료 캐시는 임의 자동 삭제하지 않는다. 기준과 외부 검증 범위는 `docs/DEVELOPER.md`, `docs/AUDIT_IMPLEMENTATION.md`, `docs/AUDIT_VALIDATION.md`에 기록한다.

---

## v1.5.0 동기화·구독 후속

- 미리보기는 일부 소스 실패와 취소를 표시하고 이력 DB 오류 시 선택을 막는다. 전체·선택·미리보기의 이력 판정은 SQLite 일괄 조회를 사용한다.
- 최근 전체 동기화 결과는 설치별 `last_sync_result.json`에 저장한다. GUI와 인증된 대시보드에서 조회하며 공유 백업에 포함하지 않는다. Windows 예약 상태는 OS 작업 XML을 읽고 앱 설정과 비교한다.
- 사이트 메뉴의 OPML 교환은 표준 RSS/Atom에 적용한다. 가져온 소스는 기본 비활성이고 CSS 규칙이나 이력은 기존 JSON 경로를 사용한다.
- 뉴스 EPUB 수동 재전송은 기본값이 꺼진 `experimental_news_retry` 실험 기능이다. 모의 CrossPoint 테스트와 후속 실기기 검증 범위는 [개선 계획](PROJECT_ENHANCEMENT_PLAN.md#구현-진행-기록)에 기록한다.

## UI 계약 (2026-12-24)

점검 결과와 근거는 [docs/UI_UX_PLAN.md](docs/UI_UX_PLAN.md), 회귀 테스트는 `tests/test_gui_tokens.py`에 있다.

- 색은 `gui/widgets.py`의 `COLOR_*` (라이트, 다크) 쌍을 그대로 넘긴다. `[0]`/`[1]`로 한쪽만 쓰지 않는다. 튜플을 못 받는 tk/ttk 위젯에는 `themed()`를 쓴다. 글자색은 카드·창 배경에서 4.5:1 이상이어야 한다.
- 버튼은 `make_button` 또는 `AppButton`을 쓴다(`ctk.CTkButton` 직접 사용 금지 — 비활성인데 파랗게 보인다). 채운 파랑은 화면의 주 동작에만 쓰고 보조 동작은 `kind="secondary"`로 둔다.
- 표는 `create_scrolled_tree(..., empty_text=)`로 만들고, 빈 상태에는 다음에 할 일을 적는다. 선택이 필요한 버튼은 선택 전까지 비활성으로 둔다.
- 나중에 위젯을 추가하는 화면은 `enable_keyboard_access()`를 다시 호출한다. 창 크기는 `fit_window_size()`로 화면·배율 안에 맞춘다.
- 받을 기기와 연결 상태는 하단 바가 항상 보여 준다. 연결 실패는 모달보다 그 자리의 안내 문구로 알린다.
- 버튼·제목에는 이모지를 쓰지 않는다(로그 문구는 예외). 용어는 소스·미리보기·글꼴·유형으로 통일한다.
- 표지와 내장 EPUB 테마는 흰 바탕의 무채색만 쓴다. 대시보드 번역문은 숨김 요소를 거쳐 JS에 전달하고 템플릿에 한글을 직접 쓰지 않는다.

## 공유 저장 계약 (2026-12-24, v1.6.0)

- 공유 JSON 저장(`backup/atomic_io.write_json_atomic`)은 Windows 잠금 오류(`WinError 5/32`)만 상한 있게 재시도한다. 회귀: `tests/test_backup_atomic_io.py`(Windows CI 목록 포함).

## 임시 폴더 정리 · 고배율 표시 계약 (2026-12-24, v1.6.1)

- one-file exe는 종료 시 `_MEI…` 폴더의 DLL/PYD를 `%TEMP%\x3_websync_cleanup\<id>`로 옮긴다(`core/frozen_cleanup.py`). Windows가 종료된 앱의 DLL을 십수 초 넘게 매핑해 두면 부트로더가 폴더를 못 지워 "Failed to remove temporary directory" 창을 띄우고, 업데이트 smoke 검사도 막을 수 있기 때문이다. 옮긴 파일은 60초가 지난 뒤 다음 실행이 끝날 때 지운다. `register_frozen_cleanup()`은 atexit이 LIFO라 `x3_websync.py`에서 다른 앱 모듈보다 먼저 호출한다.
- 첫 Tk 창을 만들기 전에 `gui/dpi.enable_dpi_awareness()`를 호출한다. customtkinter 6.0.0은 Tk 초기화 뒤에 켜므로 Tk가 96 DPI로 남는다. 메인 창은 `widgets.ScaledRoot`를 쓴다.
- tk/ttk 위젯 글꼴은 `tk_font()`, 픽셀 값은 `scaled_px()`를 쓴다. 포인트 크기 튜플을 직접 쓰지 않는다. `create_scrolled_tree`의 열 너비는 100% 기준 값으로 넘기면 배율이 곱해진다.
- 회귀: `tests/test_hidpi_and_frozen_cleanup.py`.

## 공통 작업 규칙

이 저장소의 개발 작업에서는 다음 규칙을 따른다.

1. 적용되는 AGENTS.md 및 README.md, CLAUDE.md, GEMINI.md, 관련 설계·빌드 문서와 설정을 읽고 프로젝트 목적과 현재 상태를 파악한다. 문서가 실제 코드와 충돌하면 코드·설정의 근거를 확인하고 불일치를 기록한다.
2. CodeGraph MCP가 사용 가능하고 인덱스가 최신이면 구조/호출 관계/영향 범위 분석에 우선 사용한다. 실제 소스·테스트로 교차 검증하고, 미설치·미지원·오래된 인덱스이면 일반 검색과 직접 열람으로 대체한다.
3. 기존 사용자 변경사항과 정상 동작하는 기능을 보존한다. 변경 전 git status와 diff를 확인하고, 큰 변경은 사용자 변경을 덮어쓰지 않는 복구 지점과 단계별 계획을 마련한다.
4. 실제 코드 근거를 바탕으로 판단하며, 확인된 사실과 추정을 구분한다. 범위 밖의 기능 변경, 불필요한 리팩토링, 무분별한 의존성 추가는 피하고 작업 목적에 맞는 최소 충분한 변경을 한다.
5. 구현 요청이라면 계획에서 멈추지 말고 가능한 범위의 구현과 회귀 테스트, 정적 검사, 필요 시 빌드까지 진행한다. 분석 전용 요청이라면 제품 코드를 변경하지 않는다.
6. 테스트 결과를 통과시키기 위해 검증을 삭제하거나 오류를 숨기지 않는다. 실패 원인을 분석하고, 기존 실패와 변경으로 새로 발생한 실패를 구분한다. 실행하지 못한 검증은 이유와 함께 남긴다.
7. 기존 API, 사용자 데이터, 환경 설정 및 플랫폼 호환성을 보존한다. 비밀정보·개인정보를 로그·문서·커밋에 노출하지 말고, 외부 서비스와 운영 데이터에 부작용을 일으키는 테스트는 피한다.
8. 커밋·푸시·릴리즈·외부 배포는 명시된 범위에서만 수행한다. 기록 재작성, 강제 푸시, 원격 브랜치·태그·릴리즈 삭제, 사용자 데이터 삭제는 대상과 영향을 제시하고 승인받은 뒤 진행한다.
9. 작업 완료 후 실제 변경사항, 검증 명령과 결과, 제한사항, 남은 문제를 간결하게 보고한다. 필요한 문서와 인수인계 정보도 현재 상태에 맞게 업데이트한다.
