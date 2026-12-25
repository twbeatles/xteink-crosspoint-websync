# 개발자 가이드

일반 사용법은 [USER_GUIDE.md](USER_GUIDE.md), 저장소 개요는 루트 [README.md](../README.md)를 보세요.  
이 문서는 **코드 구조·테스트·빌드** 등 개발 시 참고 내용입니다.

아키텍처·기능 확장 로드맵의 더 긴 설명은 루트 `CLAUDE.md`를 참고하세요.

---

## 1. 모듈 구성

```
xteink-crosspoint-websync/
├── x3_websync.py              # 진입점 (CLI/GUI 분기; 락/스모크는 core/)
├── websync/                  # 메인 패키지
│   ├── core/                 # paths, article, logger, process_lock, instance_lock, smoke, frozen_cleanup, atomic_fs, update/
│   ├── cli/                  # --apply-update 헬퍼
│   ├── i18n/                 # t(), OS 언어 감지, locales/ko.json·en.json
│   ├── config/               # ConfigManager, validator
│   ├── db/                   # SyncHistoryDb
│   ├── scrapers/             # 스크래퍼 + factory + 한국 프리셋
│   ├── epub/                 # builder + css/cover/sanitize + themes/ + filenames/images
│   ├── upload/               # uploader, device_ids, device_client, host, remote_path, local_path
│   ├── pipeline/             # service 파사드 + sync/preview/selected
│   ├── backup/               # 공유 정본 + device_registry (기기 ID↔주소)
│   ├── integrations/         # Calibre, ToastNotifier
│   ├── scheduler/            # schtasks / launchd / crontab
│   ├── servers/              # OPDS + web dashboard
│   ├── watch/                # Calibre 폴더 감시 + 영속 재시도 큐
│   └── gui/                  # app_core, sync_tab, device_files, settings_tab …
├── tests/                    # pytest
├── scripts/                  # 마이그레이션·실사이트 검증 등
└── docs/                     # 사용자·개발 문서
```

| 패키지 | 역할 |
|--------|------|
| `x3_websync.py` | 진입점 — GUI / `--sync` / `--smoke`(핵심 모듈 import + i18n 카탈로그) |
| `websync.core` | 경로, 로깅, 프로세스 락, GUI 인스턴스 락, 스모크, one-file 종료 정리(`frozen_cleanup`), 원자 교체 재시도(`atomic_fs`), 기사 URL 유틸, `update/` |
| `websync.cli` | `--apply-update` 헬퍼 (`update_apply`) |
| `websync.i18n` | UI 언어 감지(`auto`/`ko`/`en`)와 JSON 카탈로그 `t()` |
| `websync.config` | `config.json` CRUD, 검증, secrets 마스킹 유틸 |
| `websync.pipeline` | 동기화·프리뷰·선택 전송 오케스트레이션 (`upload_results` 공통 헬퍼), `epub_only` — 선택 기사로 EPUB만 생성(전송·이력 없음) |
| `websync.scrapers` | 사이트별 수집기 + `ScraperFactory` + 프리셋 |
| `websync.epub` | EPUB 빌드 (테마·표지·정제·파일명·이미지 예산) |
| `websync.upload` | 무선 업로드, 기기 파일 API, PC 다운로드(`local_path`) |
| `websync.db` | 전송 이력 SQLite |
| `websync.backup` | OneDrive 등 폴더 미러 (sites/이력) |
| `websync.gui` | CustomTkinter GUI. 첫 Tk 창 전에 `dpi.enable_dpi_awareness()`를 호출하고, tk/ttk 위젯은 `widgets.tk_font()`·`scaled_px()`로 배율을 맞춘다 |
| `websync.scheduler` | OS 스케줄 등록 |
| `websync.servers` | OPDS · 웹 대시보드 |
| `websync.watch` | Calibre 폴더 감시 + 영속 재시도 큐 |

---

## 2. 스크래퍼 타입

현재 등록 타입은 `websync/scrapers/types.py` 의 `SCRAPER_TYPES` 가 단일 기준입니다.  
GUI·validator·factory 가 이 목록을 공유합니다.

| 타입 | 모듈 | 비고 |
|------|------|------|
| `css` | `css.py` | 사용자 CSS 선택자 (`link_selector`, 상세 본문 폴백, 폴백 통계) |
| (도우미) | `selector_assistant/` | 페이지 분석·선택자 추천·RSS 프로브·사설 URL 감지 (GUI 비의존) |
| (GUI) | `gui/sync_tab/selector_wizard.py` | 소스 추가 창의 접이식 분석/테스트/미리보기 패널 (스레드 안전, "자동 감지"가 분석 호출) |
| `rss` | `rss.py` | RSS/Atom |
| `velog` | `velog.py` | 프로필 URL → Velog RSS |
| `naver` | `naver.py` | 네이버 블로그 |
| `tistory` | `tistory.py` | 티스토리 RSS + 본문 |
| `brunch` | `brunch.py` | 브런치 API + 본문 |
| `newneek` | `newneek.py` | 뉴닉 사이트맵 + `__NEXT_DATA__` |
| `youtube` | `youtube.py` | 자막 (선택 의존성·미설치/실패 진단 내장) |
| `substack` | `substack.py` | Substack |
| `naver_cafe` | `naver_cafe.py` | 공개 카페 |
| `naver_post` | `naver_post.py` | **서비스 종료** (명확한 예외) |
| `soonsal` | `soonsal.py` | 순살브리핑 |
| `moneyletter` | `moneyletter.py` | 어피티 머니레터 |

한국 추천 프리셋: `websync/scrapers/presets.py` — 각 항목은 `category`(`PRESET_CATEGORIES`: tech/blog/life/global)를 가지며, 사이트 추가 대화상자는 카테고리 → 프리셋 2단계로 고른다(`presets_for_category`). `category`가 없는 항목(직접 입력·CSS 직접설정)은 항상 보인다. 정치 성향이 있는 뉴스 매체는 프리셋에 넣지 않는다(`test_presets_exclude_political_news_outlets`). 요약만 주는 피드는 `preset.note.summary_feed` 노트를 붙인다.  
프리셋 EPUB 계약: `tests/test_preset_epub_pipeline.py`가 Medium·WordPress·Atom·요약형 피드 픽스처(`tests/fixtures/scrapers/rss/*_shape.xml`)를 `RssScraper`→`EpubBuilder`로 끝까지 검사한다. `WEBSYNC_LIVE_CONTRACTS=1 python -m pytest tests/test_preset_epub_pipeline.py -k live`는 모든 RSS 프리셋의 실제 피드를 받아 EPUB 구조와 본문 길이(전문 제공 800자 이상)를 확인한다. 새 프리셋을 추가하면 라이브로 한 번 돌려 보세요.  
새 스크래퍼 추가 절차는 `CLAUDE.md` §6 참고.

### 실사이트 스모크 검증

외부 네트워크 필요. **CI 기본 스위트에는 넣지 마세요.**

```bash
python scripts/validate_korean_scrapers.py
python scripts/validate_korean_scrapers.py --only naver,tistory,brunch,velog,newneek
python scripts/validate_korean_scrapers.py --include-optional --json output/scraper_validation.json
```

픽스처 기반 회귀 테스트(네트워크 없음):

```bash
python -m pytest tests/test_scraper_fixtures.py tests/test_brunch_scraper.py -q
```

---

## 3. 실행·설정 동작 요약

| 항목 | 동작 |
|------|------|
| X3 주소 | IP 또는 `crosspoint.local` |
| 다중 기기 | GUI 등록, IP·표시 이름 중복 불가 |
| 기기 파일 | File Transfer 모드; `device_files.default_upload_path` 가 뉴스/Calibre 업로드에도 적용 |
| 동기화 이력 | URL + `device_ip` 단위, 성공 기기만 기록 |
| 부분 재시도 | 미수신 기기만 재업로드 |
| GUI ↔ `--sync` | 프로세스 파일 락으로 직렬화 |
| 프리뷰/선택 동기화 | 동일 파이프라인 락 사용(`service._try_acquire_pipeline_locks`). 백업 pull → 처리 순서로 정본 일치 |
| EPUB만 만들기 | `SyncService.build_selected_epubs` → `pipeline/epub_only.py`. 현재 병합 방식·테마·표지로 빌드만 하고 업로드·`mark_synced` 없음. 번역·AI 요약 생략. 다른 파이프라인과 같은 thread/process 락을 사용하며 GUI도 `_sync_busy` 로 실행을 제어 |
| GUI 첫 실행 흐름 | 켜진 소스가 없으면 "시작하기" 체크리스트 표시, 동기화·프리뷰는 `_ensure_sites_ready()` 로 소스 추가/켜기 안내 후 중단 |
| GUI EPUB 옵션 | 글꼴·크기·줄 간격·표지·테마·사용자 CSS·병합 방식은 `gui/sync_tab/epub_options.py` 한 카드. 범위 밖 값은 `parse_font_size`/`parse_line_height` 로 보정 후 입력칸에 반영. 설정 로드 시에는 저장하지 않음 |
| 웹 대시보드 동기화 | `begin_sync_pipeline_async` — 락 선점 후 수락/거부를 즉시 반환 (`POST /api/sync` → 202/409). 취소는 `POST /api/cancel` → `request_cancel()` |
| 동기화 취소 | GUI **취소** 또는 `SyncService.request_cancel()` — 사이트 경계와 기기별 업로드 배치 시작 전에 중단 (`status=cancelled`). 진행 중 POST는 강제 종료하지 않고 타임아웃까지 대기하며, 파일 크기 기반 타임아웃은 300초 상한 (`X3Uploader.UPLOAD_TIMEOUT_MAX_SECONDS`) |
| GUI 워커 복구 | `_start_pipeline_ui_task` — 동기화·프리뷰·선택 동기화 워커 예외 시에도 버튼·진행률을 복구하고 오류 대화상자 표시. `_save_ui_settings()`가 False(검증·저장 실패)면 동기화·예약·전송을 시작하지 않으며 실행 중 설정도 바꾸지 않음 |
| 프로세스 락 경로 | `PROJECT_ROOT/x3_websync_pipeline.lock` (휴대용 다중 설치가 서로 막히지 않음) |
| 스크래핑 URL | `fetch_url` 은 http(s)만 허용, 본문 16MB 상한. 잘못된 스킴 사이트는 파이프라인에서 스킵 |
| 번역 | 전역 `translation.enabled` 가 꺼져 있으면 사이트 `translate_to` 도 무시 |
| 웹/OPDS 서버 | `ThreadingHTTPServer` 기반 — 동시 요청 블로킹 없음 |
| daily_digest 합본 | 합본 전용 카운터(`digest_success`/`digest_partial`)로 판정; per_site 카운터와 분리 |
| 기기 0대 | 파이프라인 시작 시 `no_targets` 로 실패 (무의미한 스크래핑 방지) |
| 레거시 이력 `*` | 동기화 시작 시 기본 기기로 `remap_legacy_star_to_device` |
| config 충돌 | GUI `_safe_save_config` 는 revision CAS + 병합 재시도(최대 3회) |
| AI 요약·번역 실패 | 주입된 `service.logger` 로 warning 노출(조용한 스킵 지양) |
| 이미지 예산 초과 | 책당 30초·32장·24MB 초과분은 대체 텍스트로 두고 warning 1건을 남김 (`ImageAssets.embed`) — 실패가 아니라 생략이며 진단용 |

### 보안·프라이버시

- **OPDS**: 기본 localhost 무인증. LAN 공개 시 API 키 필수 (Bearer / `X-Api-Key`). 쿼리 `?api_key=` 는 기본 비활성 (`X3_OPDS_ALLOW_QUERY_API_KEY=1` 로만 허용). OPDS/웹 서버는 `ThreadingHTTPServer` 기반으로 동시 요청을 처리한다.
- **웹 대시보드 LAN**: HTTP 평문 — 신뢰 네트워크에서만. 동기화 트리거 API는 인증 필수.
- **AI 요약·번역**: 기사 본문이 외부 API로 전송될 수 있음. 키는 `config.json` 로컬 저장(gitignore). 표시 마스킹: `websync.config.secrets.mask_secret` — 설정 탭에서는 기본 `****` 표시, “표시” 토글로만 전체 노출. 호출 실패는 주입된 `service.logger` 로 warning 출력된다.

---

## 4. 의존성

| 구분 | 내용 |
|------|------|
| 필수 | `requirements.txt` — requests, beautifulsoup4, lxml, ebooklib, customtkinter, cryptography 등 |
| 선택 | `requirements-optional.txt` — Pillow, googletrans, youtube-transcript-api, watchdog |
| 외부 | Calibre (`calibredb`) — 서재 연동 시 |

Python 3.10+ 권장.

---

## 5. 테스트

```bash
python -m pytest tests/ -q --tb=short -ra
```

주요 영역: config, db, pipeline, scrapers(픽스처), epub, uploader, servers, process_lock, backup, scheduler 등.  
정확한 수는 `pytest --collect-only -q` 로 확인합니다.

현재 일반 CI는 두 작업만 실행합니다. Linux / Python 3.15에서 전체 테스트와 설치된 googletrans 계약을 검사하고, Windows / Python 3.10에서 저장 경로·작업 종료·HTTP·백업·EPUB·스케줄러 핵심 계약을 검사합니다. 릴리즈 태그의 Windows 전체 테스트와 PyInstaller 빌드·`--smoke`는 `.github/workflows/release.yml`에서 수행합니다. coverage, macOS 매트릭스, 평상시 frozen 빌드는 자동 CI에서 실행하지 않습니다. 필요하면 위 전체 테스트와 `python scripts/verify_isolated_build.py`를 수동 실행하세요.

### 여러 PC 중복 전송 회귀 테스트 (v1.2.5)

증상: 여러 PC가 공유 폴더를 쓰면 다른 PC가 이미 보낸 글이 새 글과 섞여 다시 전송됨.
원인: 기기 ID는 PC마다 따로 생기고, v1.2.4까지는 **설정 주소 문자열이 같을 때만** 한 리더기로 묶었음. 리더기 주소는 PC·네트워크마다 다르게 적히기 쉬움(DHCP IP, `crosspoint.local`).
수정: 공유 `devices`에 `primary` 표시를 남기고 모든 PC의 기본 기기를 한 리더기로 묶음. 한 PC의 기본·추가 기기는 서로 합치지 않음.

| 테스트 | 막는 것 |
|--------|---------|
| `tests/test_multi_pc_pipeline.py` | 두 PC가 주소를 다르게 적은 상태로 **실제 `run_sync_pipeline`** 을 번갈아 실행. 각 실행의 EPUB에 새 글만 들어가는지 확인 |
| `tests/test_multi_pc_history.py` | `reconcile_config_devices`·pull/push 단위: 주소가 달라도 기본 기기 병합, 추가 기기는 주소 일치만, 이 PC의 두 리더기는 병합 금지, `primary` 표시 게시 |

기기 신원 규칙(`device_registry.py`)을 바꿀 때는 위 두 파일을 반드시 통과시키세요. 특히 "주소가 다르면 다른 기기"로 되돌리면 `test_multi_pc_pipeline.py`가 실패해야 정상입니다.

### 허메틱(격리) 규칙 — CI 재발 방지

단위 테스트는 **GitHub Actions 클린 체크아웃**에서도 동일하게 통과해야 합니다.

| 하지 말 것 | 대신 할 것 |
|-----------|-----------|
| `dist/`, `output/`, `logs/`, 로컬 `config.json`, `*.db` 등 **gitignore 경로** 필수 가정 | `tempfile` / `tests/fixtures/` 에 스키마 샘플 작성 |
| 개발 PC 에만 있는 배포 사이드카(`synced_posts.json`, `*설정백업*.json`) 읽기 | 동일 JSON 스키마를 테스트 코드·픽스처로 인라인 |

가드 테스트: `tests/test_hermetic_suite.py` — 테스트 소스가 `dist/` 등을 하드코딩하면 실패합니다.

---

## 6. Windows EXE 빌드 (PyInstaller)

```bash
pip install pyinstaller
pyinstaller --clean x3_websync.spec
```

결과: `dist/x3_websync.exe` (GUI, 콘솔 없음).

빌드 후 `dist/x3_websync.exe --smoke`를 실행하여 핵심 모듈이 frozen 환경에서 로드되는지 확인합니다. 종료 코드가 0이 아니면 배포하지 않습니다.

EXE는 실행 파일과 같은 폴더에 `config.json`, `sync_history.db`, `logs/`, `output/` 을 둡니다.

소스 체크아웃 루트에서 `--sync`를 직접 실행하면 `sync_history.db`·`x3_websync_pipeline.lock`이 작업 루트에 생깁니다. 실행 후 삭제하거나 별도 작업 폴더에서 실행하세요. 두 파일은 모두 재생성되는 작업 잔재이므로 앱이 꺼진 상태라면 언제든 삭제해도 됩니다. 다만 `sync_history.db`는 전송 이력 캐시라서 지우면 다음 동기화가 이미 보낸 기사를 다시 보낼 수 있습니다. 이력이 필요하면 지우지 말고 작업 폴더를 옮기세요.

공유 데이터 폴더(`portable_data` / 하위 호환 `backup_sync`): 사이트·이력 **정본**은 OneDrive 등 폴더의 `sites.json` + `synced_posts.json` 입니다. 두 파일은 삭제 tombstone을 포함하며, 로컬 `sync_history.db` 는 작업 캐시이므로 클라우드 경로에 직접 두지 마세요. 이력 모드 `history_mode`: `per_device` | `global_url`.

공유 JSON은 push/pull 전에 strict schema 검사를 거칩니다. 파일 없음은 초기 상태로 허용하지만 빈 파일·잘린 JSON·유효하지 않은 인코딩·필수 배열(`sites`/`posts`) 누락은 오류로 처리하여 기존 원격 파일을 덮어쓰지 않습니다. 신규 history/site/tombstone 시각은 UTC `Z` 형식이며 legacy naive 시각은 비교 시 정규화합니다. per-device EPUB 배치는 각 기기의 누락 URL 집합별로 분리됩니다.

공유 폴더 가져오기에 실패하면 전체·선택 동기화는 업로드 전에 중단합니다. 내보내기에서는 DB 이력 병합과 재조회가 성공한 뒤에만 공유 JSON을 쓰고, 실패하면 원격 파일을 그대로 두며 실패 결과를 반환합니다. 이후 개별 파일 쓰기에서 실패하면 결과의 `sites_written`·`history_written`·`manifest_written`과 오류 메시지에 부분 게시 상태를 남깁니다. 파일별 원자 교체와 병합 때문에 원인을 제거한 뒤 push를 재시도할 수 있습니다. 수동 양방향 동기화에서도 pull 실패 뒤 push를 실행하지 않습니다.

공유 JSON 저장(`backup/atomic_io.write_json_atomic`)은 Windows에서 대상 파일이 잠긴 경우(`WinError 5/32`)만 최대 10회 다시 시도하고, 그 밖의 오류는 바로 올립니다 (`tests/test_backup_atomic_io.py`).

**로컬 사이드카 이어받기** (`websync/backup/local_import.py`): 실행 폴더의 `synced_posts.json`, `sites.json`, `*설정백업*.json`(kind 없는 레거시 sites export 포함)을 앱 기동 시 `import_posts_union` / `merge_sites` 로 반영합니다.

**여러 PC · 같은 리더기** (`websync/backup/device_registry.py`, 테스트 `tests/test_multi_pc_history.py`):

이력 행의 `device_ip`는 안정 기기 ID(`dev_…`)입니다. 이 ID는 PC마다 `config.json`에서 따로 생기므로, 공유해도 다른 PC의 `needs_sync`가 그대로 두면 이미 보낸 글을 다시 보냅니다.

- `synced_posts.json`의 `devices`는 `{id, hosts, alias_ids, name, primary?}` 입니다. `primary: true`는 어느 PC의 기본 기기(`x3_ip`)가 속한 묶음입니다. `hosts`는 사용자가 설정한 주소(`x3_ip`, `x3_devices[].ip`)만 사용합니다. 기본 기기의 조회용 `crosspoint.local` 별칭을 주소로 넣지 않습니다.
- pull/push의 `reconcile_config_devices`는 **모든 PC의 기본 기기**, **같은 정규화 주소**, **같은 ID·별칭**을 한 기기로 묶습니다. 리더기 IP는 네트워크·DHCP에 따라 PC마다 다르게 적히므로 기본 기기는 주소와 관계없이 같은 리더기로 봅니다. 대표 ID는 묶인 ID 중 사전순으로 가장 작은 값이고, 나머지는 `x3_primary_device_alias_ids` / `x3_devices[].alias_ids`에 남습니다.
- `build_targets_with_keys(..., primary_alias_ids=)`의 `alias_keys`에 그 별칭이 들어가 `needs_sync`가 다른 PC의 이력 행을 맞춥니다.
- 이 PC에 등록된 기기의 공유 `hosts`는 **현재 설정 주소만** 다시 씁니다. 예전 주소를 남겨 두면 그 주소를 받은 다른 리더기까지 같은 이력으로 붙습니다. 이 PC에 없는 기기는 원격에 적힌 주소를 유지합니다.
- `devices`가 없는 구 파일은, 그 ID를 가진 PC가 pull할 때 기존 `posts`는 유지한 채 `devices`만 채웁니다 (`BackupSyncService._publish_device_registry`).
- 추가 기기(`x3_devices`)는 주소 문자열이 같을 때만 같은 기기입니다. PC마다 기본 기기가 서로 다른 리더기라면 `history_mode`로 구분할 수 없으니, 한 리더기를 기본 기기로 두고 나머지는 추가 기기로 등록합니다.

**스펙에서 제외되는 선택 기능** (`x3_websync.spec` excludes):

| 기능 | 제외 패키지 | 소스 실행 시 |
|------|-------------|--------------|
| EPUB 표지 이미지 | Pillow | optional 설치 |
| YouTube 자막 | youtube-transcript-api | 동일 |
| Calibre Watch | watchdog | 동일 |
| googletrans 번역 | googletrans | 동일 |

새 스크래퍼·GUI 서브모듈 추가 시 `x3_websync.spec` 의 `hiddenimports` 에 모듈을 넣어야 합니다.  
i18n 문자열을 추가하면 `websync/i18n/locales/ko.json` 과 `en.json` 에 **동일 키**를 넣고 `tests/test_i18n_catalogs.py`가 패리티를 검사합니다. PyInstaller `datas`에 `websync/i18n/locales/*.json`이 포함되어야 하며 `--smoke`가 `t("gui.tabs.sync")` 적재를 확인합니다.  
설정 필드만 바꿀 때는 `ConfigManager.patch_fields` / `update_config`를 쓰고, GUI 메모리 전체를 `save_config`하지 마세요 (사이트 목록 덮어쓰기 방지).  
업데이트 UI는 `websync.gui.settings_tab.updater` 입니다.

---

## Development workflow default

Follow the repository guidance in [CONTRIBUTING.md](../CONTRIBUTING.md) and this developer guide. Spec Kit is not the default workflow and is used only when the user explicitly requests it. For ordinary feature work, record the requested behavior directly and implement it with focused regression coverage.

## 7. 자동 업데이트 & 릴리즈 워크플로우

### 보안 서명 모델 (Ed25519)
- **비대칭키 서명**: 빌드된 바이너리(`xteink-x3-websync-vX.Y.Z.exe`)의 SHA-256 해시 및 메타데이터에 대해 Ed25519 개인키로 디지털 서명된 `latest.json` 매니페스트를 생성합니다.
- **공개키 내장**: `websync/core/update/constants.py`의 `UPDATE_PUBLIC_KEY_B64_DEFAULT`에 공개키가 안전하게 내장되어 있으며, 개인키는 오직 GitHub Actions Secret(`X3_UPDATE_PRIVATE_KEY_B64`)으로만 관리됩니다.
- **안전 검증 체계**:
  1. 원격 매니페스트 다운로드 시 CDN 캐시 우회(`Cache-Control: no-cache` + 타임스탬프 파라미터).
  2. Ed25519 서명, HTTPS URL, SHA-256 해시, 크기 상한(500MB), 만료일 무결성 검증.
  3. 실시간 스트리밍 해시 검증 및 다운로드 취소(`cancel_event`) 지원.
  4. 이전 버전 자동 백업(`.bak`) 및 `--smoke`(핵심 모듈 import) 실패 시 자동 롤백.
5. 교체는 **이동 방식**입니다 (`apply_staged_update`): 실행 중인 exe는 Windows에서 덮어쓰기·삭제는 막혀도 이름 변경은 되므로 `타겟 → 백업`, `staged → 타겟` 순으로 옮깁니다. 첫 이동이 실패하면 설치본은 그대로이고, 이전 시도의 낡은 백업은 덮어쓰며, 이동 사이에 중단된 경우 다음 실행이 백업에서 복구합니다. 모든 이동은 일시 잠금에 최대 약 10초 재시도합니다 (`_replace_with_retry`). (v1.3.8 이하는 복사 후 덮어쓰기라 실행 중 exe에서 WinError 5로 실패했고, 남은 백업이 이후 시도를 막았습니다.)
5-1. 헬퍼·재기동·`--smoke` 자식 프로세스는 `clean_frozen_environment()`로 PyInstaller 부트로더 환경변수(`_PYI_*`, `_MEIPASS2`)를 지우고 `PYINSTALLER_RESET_ENVIRONMENT=1`을 설정해 부모의 임시 압축해제 폴더를 재사용하지 않게 합니다.
5-2. 회귀 방지: `tests/test_update_swap_regression.py`(Windows에서는 실제 실행 중인 exe를 교체)와 릴리즈 전 수동 종단 검증 `python scripts/verify_update_swap.py --exe <빌드한 exe>`(실제 frozen exe + 실제 헬퍼, 낡은 백업 포함). 업데이트 경로를 수정하면 두 가지를 모두 실행하세요.
5-3. one-file exe는 종료 직전에 `_MEI…` 폴더의 DLL/PYD를 `%TEMP%\x3_websync_cleanup`으로 옮깁니다 (`core/frozen_cleanup.py`). 종료 뒤에도 다른 프로세스가 DLL을 매핑하고 있으면 부트로더가 폴더를 지우지 못해 "Failed to remove temporary directory" 창을 띄우고 멈추는데, 업데이트 중 `--smoke` 단계에서 멈추면 60초 제한에 걸려 정상 업데이트가 롤백될 수 있기 때문입니다. 옮긴 파일은 다음 실행이 끝날 때 지웁니다.
6. 스테이징 잔재(`.updates/update-*.exe`)는 다운로드 시작·앱 시작 시 정리되며 (`cleanup_stale_update_artifacts`), 적용 거절 시 받은 파일도 즉시 삭제합니다.
7. 이전 업데이트 결과(`last-update-result.json`)는 앱 시작 시 1회 소비되어 로그·알림으로 표시됩니다 (`SyncAppGui._check_update_startup_state`).
8. 스테이징 복사본 직접 실행은 진입점에서 차단됩니다 (`is_running_from_staging`, `--apply-update` 헬퍼 제외).

### 배포 절차 (GitHub Actions)
1. `websync/__init__.py`의 `__version__ = "X.Y.Z"`와 `docs/releases/vX.Y.Z.md` 릴리즈 노트를 업데이트하고 `main`에 커밋·푸시합니다. 릴리즈 워크플로는 같은 이름의 노트 파일을 사용합니다.
2. `main`의 Tests 워크플로에서 Linux·Windows·macOS 작업이 성공한 뒤 Git 태그를 생성해 푸시합니다.
   ```bash
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
3. GitHub Actions `.github/workflows/release.yml`이 자동으로:
   - pytest 실행 및 키 검증 (`scripts/verify_update_release_key.py`)
   - PyInstaller 윈도우 단일 바이너리 빌드 및 `--smoke` 체크
   - Ed25519 서명 매니페스트 생성 (`scripts/build_update_manifest.py`)
   - GitHub Release 생성 및 바이너리/매니페스트 업로드
   - `main` 브랜치의 `updates/latest.json` 자동 갱신 커밋 & 푸시 (`[skip ci]`)

---

## 8. 관련 문서

| 문서 | 용도 |
|------|------|
| [USER_GUIDE.md](USER_GUIDE.md) | 사용자 화면·설정 |
| [FEATURE_PROPOSALS.md](FEATURE_PROPOSALS.md) | 기능 제안 |
| [PROJECT_AUDIT.md](PROJECT_AUDIT.md) | 구버전 감사 아카이브 |
| 루트 [`PROJECT_AUDIT.md`](../PROJECT_AUDIT.md) | 최신 구현 감사 |
| `CLAUDE.md` (루트) | 전체 구조·확장 가이드 |
| `x3_websync.spec` | PyInstaller hiddenimports (스크래퍼 모듈 누락 주의) |

## 감사 후 안정성 개선 (2026-10-13)

[구현·검증 기록](AUDIT_IMPLEMENTATION.md)에 수정 항목과 테스트 범위를 정리했습니다.

- 이미지 포함 옵션은 PNG/JPEG/GIF를 EPUB 내부에 저장합니다. Pillow는 표지용 선택 의존성입니다. 실패·미지원·초과 크기 이미지는 대체 텍스트로 처리합니다.
- 새 작업 수락 시 취소 상태를 초기화합니다. GUI 종료는 자기 워커의 처리·이력 commit·백업 flush를 기다리며 Tk event loop를 유지합니다.
- 대시보드는 취소 버튼과 상태·로그 5초 갱신을 제공합니다. 요청 응답이 불확실하면 재요청 전 상태를 확인합니다.
- 공유 폴더의 .websync-replicas도 함께 동기화합니다. 설치별 snapshot은 변경 보존·사후 병합을 제공하며 PC 간 전역 전송 락이 아닙니다. 같은 reader의 자동 전송 PC는 하나만 활성화합니다.
- 기기 전송 파일명은 앱에서 지정한 원본 블로그명(한글 포함)을 그대로 유지하고 파일시스템 금지 문자만 치환합니다(`websync/upload/uploader.py`). 원래 basename hash도 함께 붙고, EPUB 제목은 원래 언어를 유지합니다. 생성 EPUB 파일명에는 기사 URL 집합 hash(8자리)가 붙어 같은 날 다른 PC·출력 폴더에서 만든 책이 기기의 같은 경로를 덮어쓰지 않습니다(규칙 정본 `epub/filenames.py` — `batch_digest`·`epub_basename`·`display_title`, OPDS 제목과 기기 정리 날짜 파서가 같은 형식을 쓴다. 회귀: `tests/test_epub_filenames.py`). 회귀 테스트: `tests/test_uploader_sanitize.py::test_sanitize_filename_keeps_original_site_name`, `tests/test_cross_run_filenames.py`.
- 테스트는 import 전 임시 저장 경로를 사용하고 실제 사용자 파일 접근을 차단합니다. 이 보호는 Python I/O 경계이며 OS sandbox가 아닙니다.
- EPUB만 만들기도 같은 파이프라인 락을 사용합니다. googletrans 지원 범위는 >=4.0.2,<5이며 async API를 await하고 client를 정리합니다.
- frozen 검증은 python scripts/verify_isolated_build.py로 사용자 데이터·dist를 사용하지 않고 수행합니다.
- 2026-10-13 당시 Linux/Windows/macOS × Python 3.10/3.15 계약 CI, optional translation 및 frozen smoke가 성공했습니다. 현재 일반 CI는 Linux 전체·Windows 계약·macOS 전체+optional 작업으로 구성하며 frozen 검증은 릴리즈에서 수행합니다. 새 작업의 실제 원격 실행 결과는 별도 확인합니다.

## 2026-10-15 감사 후속 계약

구조화 검증은 `ValidationIssue(field, code, message)`를 반환하고 기존 문자열 API도 유지합니다. import 전체를 저장 전에 검증하며 load/save/RMW·backup 경계에 구조 검사가 있습니다. `restore_config`는 검증 후 `.rejected.<id>.json`을 보존하고 기존 `.bak`은 유지합니다. CLI `--recover-config JSON`은 전송 없이 성공 0/실패 1로 종료하며 `--sync`는 GUI 복구를 열지 않습니다.

`pipeline/sources.py`는 URL 기반 소스 ID를 표시 이름과 분리합니다. preview/selected/EPUB-only에서도 이 metadata를 전달하며 번역은 현재 설정을 사용합니다. 이름만 가진 모호한 선택은 미리보기를 다시 실행하도록 요구합니다. `watch/retry.py`는 2초~300초 지수 backoff, durable `pending_jobs` fingerprint/targets/completed와 legacy `pending_files`, 파일 안정화 및 종료 중 보존을 담당합니다. 같은 파일의 성공 기기만 건너뛰고 내용/폴더 변경은 새 전송입니다.

이 모듈들과 `gui.config_recovery`를 PyInstaller hiddenimports에 명시합니다. 경량 빌드는 기존 optional 의존성 제외를 유지합니다. 전송 filename hash는 원래 basename 기준이며 기존 ASCII 동작은 유지합니다(로마자 변환과 `upload/romanize.py`는 v1.3.6 이후 제거). 자동 원격 이관·삭제나 전역 무충돌 보장은 없습니다.

[전체 완료 대조표·실행 근거](AUDIT_IMPLEMENTATION.md#2026-10-15-후속-구현), [외부/native 검증 절차·중앙 조정 서버 설계](AUDIT_VALIDATION.md)에 범위를 정리했습니다. 이 동기화·복구 검증은 production 설정·DB·실제 기기를 사용하지 않습니다.

## 동작 기반 테스트 보강 (2026-10-16)

[테스트 보강 기록](TEST_HARDENING.md)에 CodeGraph 분석 결과, 실제 RSS/CSS HTTP 수집부터 EPUB·기기 전송·SQLite commit까지의 검증, 기존 실패/복구 테스트의 보완 사항과 결함 주입 검증을 정리했습니다.

## 2026-11-05 감사 후속 계약

- `X3DeviceClient.download(..., overwrite=False)`는 최종 게시 시에도 교체를 거부한다. `publish_local_download`는 Windows rename / POSIX hard link를 사용하며 지원되지 않는 파일시스템에서 안전하지 않은 fallback은 하지 않는다. 기존 파일 교체는 명시적 `overwrite=True`만 허용한다. GUI의 사전 이름 계획은 편의 기능이며 동시성 보호는 저장 계층의 책임이다.
- macOS unload 실패는 job 부재가 확인된 경우만 멱등 성공이다. 다른 실패·상태 조회 불명확은 실패로 반환하고 plist를 보존한다. 상태는 `launchctl list <label>`로 확인한다. GUI는 OS 변경 성공과 config 저장 성공을 따로 처리한다.
- Linux `_cron_quote`는 shell 단어 인용과 cron의 percent 전처리를 함께 처리한다. `%`를 별도 인용 세그먼트로 분리하여 바로 앞의 원래 백슬래시에도 영향을 받지 않게 한다. 제어문자는 쓰기 전 거부한다. 기준: [Cronie command parser](https://github.com/cronie-crond/cronie/blob/master/src/do_command.c).
- 번역 예산은 기사당 30초다. Google 작업은 취소 후 await하여 client를 닫고, LibreTranslate는 남은 예산으로 개별 timeout을 줄이고 노드 사이/호출 후 확인한다. 원문의 일부만 번역해 반환하지 않는다. `cancel_requested`는 파이프라인의 취소 콜백이며 기본은 취소 없음이다.
- `restore_config`는 현재 config와 복구본 revision보다 큰 새 revision을 부여해 복구 전 writer의 CAS를 무효화한다. rejected·기존 bak 보존은 유지한다.
- CI는 기존 Linux 전체·Windows 계약에 macOS/Python 3.10 전체+optional 패키지 작업을 추가한다. `WEBSYNC_NATIVE_SCHEDULER=1`은 UUID 임시 label·임시 plist·합성 스크립트만 쓰는 launchd 등록/변경/해제 테스트를 켠다. 일반 로컬 실행은 skip한다. CI 설정 추가와 실제 원격 실행 성공은 별개의 검증이다.

### 장기 실행·보존량 점검

- `last_sync_result.json`은 설치별 최신 전체 동기화 요약 한 건이다. 전체 실행의 종료 결과만 덮어쓰며 공유 백업과 전송 이력에 포함되지 않는다. `/api/status`의 인증된 응답은 `recent_sync`에 이 요약을 제공한다. 서비스 초기화 전에 끝난 CLI 오류는 기존 종료 코드로 확인한다.
- 뉴스 EPUB 수동 재전송은 `experimental_news_retry`를 켠 테스트 설치에서 검증한다. `news_retry_jobs.json`은 실패 기기와 기존 EPUB을 연결하는 로컬 기록이다. 모의 서버로 성공 기기 제외, 재시작 복구, 원격 파일이 남은 응답 유실, 로컬 파일 변경 및 백업 push 실패를 검증한다. 실기기 동일 경로 동작은 별도 확인 대상이다.

`python scripts/storage_report.py --root <앱 폴더>`를 실행하면 기본 output의 EPUB, logs, SQLite 본체/WAL/SHM, `.websync-replicas`의 파일 수·크기만 출력한다. 공유 폴더에도 별도로 실행할 수 있다. 내용·키·기사 본문은 읽지 않고 파일을 삭제하지 않는다. 사용자 지정 output 폴더는 별도로 점검한다. `WatchRetryQueue.get_stats()`는 pending·finished 캐시 개수의 스냅샷을 제공한다.

운영 점검 기준은 EPUB 1 GiB 또는 10,000개, logs 100 MiB, replica 10,000개, Watch finished 캐시 10,000개 이상이면 증가 추이를 조사하는 것이다. 이는 자동 삭제 임계값이나 검증된 성능 한계가 아니다. 출력 EPUB은 OPDS 사용 여부를 확인한 뒤 사용자가 백업·정리한다. 이력 DB·replica·tombstone을 임의로 지우면 중복 방지·오프라인 PC의 삭제 전파가 깨질 수 있으므로 자동 TTL/삭제를 추가하지 않았다. Watch 캐시도 증거 없는 메모리 최적화를 위해 자동 퇴거하지 않는다. pending 작업은 종료/재시작 시 그대로 복구한다.

전체 파이프라인은 사이트 수·기사 수·기기 크기에 따라 작업량이 달라 일률적인 강제 종료 시간을 두지 않는다. 취소는 안전한 경계에서 적용하며 동기 HTTP·OS I/O의 중단은 보장하지 않는다. 느린 HTTP/번역 테스트와 종료 대기 상태로 지연을 확인한다. 엄격한 wall-clock 종료 보장이 필요하면 worker 프로세스 분리와 영속 작업 복구를 별도 설계해야 한다.

[완료 대조표](AUDIT_IMPLEMENTATION.md#2026-11-05-후속-구현)와 [외부 검증·receipt 설계](AUDIT_VALIDATION.md)를 참조한다.
