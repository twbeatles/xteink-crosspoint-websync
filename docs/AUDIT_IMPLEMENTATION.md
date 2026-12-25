# Audit Implementation

최신 후속 기록: [2026-12-20 후속 구현](#2026-12-20-후속-구현). 이전 기록: [2026-12-11](#2026-12-11-후속-구현), [2026-11-29](#2026-11-29-후속-구현), [2026-11-05](#2026-11-05-후속-구현), [2026-11-02](#2026-11-02-후속-구현), [2026-10-21](#2026-10-21-후속-구현), [2026-10-15](#2026-10-15-후속-구현). 이전 기록의 CI·릴리즈 결과를 현재 검증 결과로 재사용하지 않는다.

## 2026-11-05 후속 구현

기준 `32eb535`의 [감사 문서](../PROJECT_AUDIT.md) 후속이다. 감사 본문은 당시 기록으로 유지한다.

### 권고별 처리

| 권고 | 결과 | 구현·검증 |
|---|---|---|
| ISSUE-001·Phase 1/3 저장 정책 | 수정 | `publish_local_download`가 미승인 교체를 원자적으로 거부한다. 기본 False, GUI가 명시적 정책 전달. 파일시스템 미지원은 안전한 실패. 응답 close와 디렉터리 실패의 DeviceClientError 변환도 보강 |
| ISSUE-001 테스트 | 추가 | `test_audit_20261105.py`: 계획 후/스트림 중/게시 직전 경쟁 파일, 별도 프로세스 생성, 명시적 교체, 디렉터리 오류·부분 파일 정리. 기존 GUI 확인·취소 테스트 유지 |
| ISSUE-002·OS/config 상태 구분 | 수정 | unload nonzero는 job 부재 확인 시만 멱등 성공, 다른 실패에는 plist 유지. 변경 등록도 unload 실패 시 원본 유지. 상태 조회는 실제 launchctl 사용. GUI는 config 저장 실패를 별도로 표시하고 원래 config dict를 미리 변경하지 않음 |
| ISSUE-002 테스트 | 추가 | 실패/알 수 없는 상태·성공·이미 부재·기존 plist 보존·GUI OS/config 결과 조합. `test_scheduler_native.py`는 임시 UUID label을 등록·실행·변경·해제하며 macOS CI에서 opt-in |
| ISSUE-003·경로 검증 | 수정 | percent를 별도 shell 인용 세그먼트로 보호하여 원래 백슬래시와 혼동 방지. 제어문자는 crontab 쓰기 전 실패 처리 |
| ISSUE-003 테스트 | 추가 | Cronie 전처리 후 shlex argv 검증, POSIX shell에서 생성 명령으로 합성 sync를 실행. 사용자 crontab을 사용하지 않음 |
| macOS/optional CI | 추가 | 기존 Linux/Python 3.15·Windows/Python 3.10 작업 유지. macOS/Python 3.10에 optional requirements와 전체 suite·native launchd 계약 추가. 원격 실행 결과는 아직 확인하지 않음 |
| 번역·취소·종료 지연 | 보강 | 기사당 30초 예산, Google 진행 중 task 취소·client 정리, LibreTranslate 노드 사이/응답 후 확인·남은 예산 timeout. 실패 시 전체 원문 반환. 종료 대기 상태 안내 추가. 동기 I/O 강제 중단·전체 job의 절대 시간 상한은 제공하지 않음 |
| 복구·stale writer 회귀 | 보강 | restore가 현재/복구본보다 큰 revision 부여. 복구 전 revision의 CAS 거부, 기존 bak 보존 테스트 |
| 장기 자원 보존(추정) | 관측·운영 기준 추가 | 읽기 전용 `scripts/storage_report.py`, Watch `get_stats()`, DEVELOPER의 조사 기준. DB/replica/tombstone/완료 캐시는 자동 삭제하지 않아 중복 방지 계약 보존. 메모리/디스크 고갈이 입증된 것으로 주장하지 않음 |
| README/CLAUDE/AGENTS 불일치 | 갱신 | 절대적 중복 방지 표현 완화, 다운로드 완료 경쟁·OS/config 결과·번역 예산·CI 범위 설명. CLAUDE와 AGENTS 본문 일치 유지 |
| receipt·실기기/실서비스 검증 | 설계·외부 검증으로 분리 | 현행 CrossPoint API에는 확인된 idempotent commit/receipt 계약이 없다. 기존 중앙 조정 설계를 보완하고 응답 유실/commit 전 종료의 수락 조건·구현 전제 명시. 파일 존재/길이를 receipt로 오인하거나 가짜 exactly-once 구현을 추가하지 않음 |

### §8 테스트 권고 대조

- 전체/선택/합본·비대칭 기기 이력·부분 실패 재시도: 기존 `test_pipeline_http_integration.py`, 특히 `test_same_name_digest_asymmetric_history_partial_failure_and_retry`; `test_device_article_groups.py` 유지.
- 공유 JSON 손상·동시 병합·commit 실패: 기존 `test_backup_interleavings.py`, `test_backup_crash_consistency.py`, `test_backup_service.py` 유지.
- 종료·신규 작업 거부·pending 복구: 기존 `test_job_lifecycle.py`, `test_watch_retry.py`, 새 번역 pending-request 취소·정리 회귀.
- HTTP 인증·body 제한·동시 수락·탈출: 기존 `test_dashboard_request_contract.py`, `test_crosspoint_http_contract.py`, OPDS 테스트 유지.
- 업데이트 hash/size·이동 실패·rollback·재기동 결과: 기존 `test_update_installer.py`, `test_update_swap_regression.py` 유지. 새 production 모듈은 없으며 기존 local_path hiddenimport로 helper가 패키징된다.
- native macOS/POSIX 실행은 플랫폼 조건부다. 실기기·브라우저·라이브 API와 원격 receipt 의미는 [검증 절차](AUDIT_VALIDATION.md)에 따라 별도 확인한다.

### 실제 검증 근거

- Windows/Python 3.15.2에서 변경 중 집중 검사: **109 passed, 1 skipped**, 이후 번역·설정 복구·종료 계약 **91 passed, 1 skipped**. 이 수치는 각 실행 당시의 파일 기준이다.
- 첫 전체 실행: **766 passed, 1 failed, 30 skipped**. 실패는 후속 개선 날짜 줄이 아직 없던 문서 검사 1건이며 기능 실패는 없었다. 이후 날짜·구현 근거 링크를 작성했다.
- 최종 전체 실행: `python -m pytest -q -p no:cacheprovider --tb=short -ra -W error::RuntimeWarning` **769 passed, 30 skipped**, 90.90초. skip은 라이브 프리셋 27건·POSIX directory descriptor 1건·새 POSIX shell 1건·opt-in macOS launchd 1건이다. 외부 langsmith DeprecationWarning 13건은 남아 있다.
- `basedpyright websync/`: **0 errors, 0 warnings**.
- `python scripts/verify_isolated_build.py`: **exit 0**, `Isolated frozen build and --smoke passed` (PyInstaller 6.22.3). 임시 소스·dist·state만 사용했다.
- 실기기·macOS/Linux native OS·원격 CI·실서비스 검사는 이 Windows 작업 환경에서 실행하지 않았다. CI 설정 추가는 그 성공 증거가 아니다.

2026-10-13 — PROJECT_AUDIT.md 후속 구현 및 검증 기록.

## 완료한 수정

| 감사 항목 | 구현 | 검증 |
|---|---|---|
| ISSUE-001 / 백업 변경 유실 | 최신 config transaction 안에서 사이트·삭제 표식 병합. 반환된 snapshot 게시. push/pull 진행 중 include_history 변경은 검증된 component set 유지 | test_backup_config_concurrency.py: 독립 writer의 추가/편집/삭제/재등록 및 옵션 변경 |
| ISSUE-004 / 테스트 격리 | import 전 X3_WEBSYNC_STORAGE_ROOT 주입, 테스트별 DB/log/output/sidecar/lock 격리. Python 파일·SQLite URI·dir_fd 접근 guard. service/builder 의존성 주입 | test_storage_isolation.py: synthetic sentinel, subprocess, URI/Windows 확장 경로 및 POSIX descriptor 보호 |
| ISSUE-002 / 번역 | googletrans>=4.0.2,<5 async adapter. HTML별 client/event loop 수명 관리, auto source, await와 close. 기존 async host에서는 별도 worker loop | test_translator.py, test_googletrans_contract.py: async stub 및 설치된 4.0.2의 fake HTTP transport |
| ISSUE-003 / 취소 | 성공적으로 수락된 작업만 새 취소 scope로 시작. busy 요청은 현재 취소 유지. preview/selected/EPUB-only 공통 락, 예외 결과 상태 갱신 | test_job_lifecycle.py, 기존 selected/preview/service 테스트 |
| 종료·재실행 | 새 작업 수락 중지 → 서버/Watch 정지 → 자기 워커·commit 대기 → backup flush → Tk destroy. GUI thread는 after polling으로 유지하며 다른 CLI process의 락을 기다리지 않음 | 느린 worker barrier + 실제 SQLite commit 후 root destroy; async 예외/락 해제 |
| 대시보드 HTTP | HTTP/1.1 + 정확한 Content-Length, 모든 POST의 bounded body 소비, malformed request 거부. bounded graceful close, Windows exclusive bind. mutation 자동 재시도 제거 | body 없음/JSON 반복 POST callback 횟수, 401/409/cancel, malformed length, 기존 HTTP/OPDS 계약 |
| 대시보드 사용자 기능 | 취소 버튼, 상태 기반 버튼 활성화, 상태·로그 5초 polling, fetch timeout 및 응답 불확실성 안내 | template/API 계약. 실제 브라우저 도구는 연결된 browser가 없어 미실행 |
| 오프라인 이미지 | include_images 기사에 PNG/JPEG/GIF를 EPUB item으로 포함. 상대 URL 해석, SHA-256 content dedup, image/book/count budget, private-host 제한. 실패 시 alt text | per-site/digest ZIP manifest·asset·XHTML 확인, unsupported/oversize/private image 거부 |
| 클라우드 복제본 충돌 | .websync-replicas의 설치별 snapshot과 canonical JSON 병합. URL별 최신 변경·삭제 표식, 이력 resend/tombstone 정리. 다른 PC에 복사된 config의 writer ID 재생성 | 서로 다른 local replicas의 canonical overwrite 후 데이터 수렴, corrupted snapshot fail-closed, symlink boundary |
| 파일명 문서 불일치 | 기기 전송 이름은 ASCII 문자와 원래 basename hash 사용. EPUB title은 원래 언어 유지 | 날짜·확장자·ASCII·한글 원본 사이의 고유성 |
| 플랫폼·배포 | Linux/Windows/macOS × Python 3.10/3.15 계약 CI, optional translation CI, isolated frozen build script/job, 새 모듈 hiddenimports | Windows에서 actual frozen build 및 --smoke 통과. Linux/Windows/macOS × Python 3.10/3.15 CI 계약 모두 통과 |

## 사용자 계약

- 한 번 수락된 동기화·선택 전송·미리보기·EPUB 생성은 같은 파이프라인 락을 사용한다. 취소 후 새 작업은 독립적으로 실행된다.
- 종료 요청은 진행 중 HTTP 요청 자체를 강제로 끊지 않는다. 현재 작업이 정리되고 성공 이력이 기록될 때까지 창과 Tk event loop를 유지한다. Watch에서 아직 전송하지 못한 파일은 pending_files에 남아 재시작 시 다시 처리한다.
- 정상 종료는 처리 중 워커의 DB commit과 backup flush를 기다린다. 강제 process kill/전원 손실 또는 기기가 전송을 완료한 뒤 응답을 잃은 경우는 분산 transaction으로 보장하지 않으며, 실패/불확실 상태에서는 재전송될 수 있다. 사용자 이력을 추정해서 성공 처리하지 않는다.
- 이미지 포함은 기존 사이트별 옵션으로 활성화한다. 지원 raster 형식은 PNG/JPEG/GIF, 이미지당 4MiB, book 전체 24MiB, URL 수 32개다. 새 이미지 fetch 시작 budget은 30초이며 진행 중 요청은 HTTP timeout/retry 정책에 따라 마친다. 원격 srcset은 제거한다. 이미지 포함을 끈 기사는 scraper가 이미지 태그를 제거한다.
- EpubBuilder를 직접 호출하는 개발자는 article에 include_images=True와 URL을 제공해야 offline packaging을 요청할 수 있다. Pillow는 표지 생성용 선택 의존성이고 raster embedding에는 필요하지 않다.
- 일반 OneDrive/Dropbox/Google Drive 로컬 복제 폴더의 파일 락은 PC 사이의 전역 전송 락이 아니다. 설치별 snapshot은 동시 게시의 변경 보존·사후 수렴을 제공한다. **같은 reader로 자동 전송하는 PC는 하나만 활성화하고 다른 PC는 전송 전 공유 동기화 완료를 기다린다.** 여러 PC의 동시/offline 전송을 정확히 한 번으로 보장하려면 별도 server CAS/lease가 필요하며 이번 구현에서 제공한다고 주장하지 않는다.
- canonical sites.json/synced_posts.json은 유지한다. 공유 폴더의 .websync-replicas도 함께 동기화해야 한다. 설치별 UUID는 local config에 저장되고 PC 이름은 local config에만 남는다. 단일 설치의 snapshot을 갱신하며 128개를 넘는 snapshot은 fail-closed한다. 이전 설치 snapshot을 제거할 때는 모든 기록이 canonical 정본에 반영된 뒤에만 사용자가 정리한다.
- 잘못된 replica JSON/경로는 local config/DB mutation 전에 거부한다. include_history를 끄면 새로운 이력을 export하지 않으며 이미 공유된 이전 이력을 삭제하지 않는다.
- 테스트 보호 장치는 Python 파일/SQLite I/O 경계이며 OS sandbox가 아니다. 임의 외부 실행 파일에 대한 격리를 보장하지 않는다. native integration은 disposable runner 또는 별도 sandbox에서 수행한다.

## 테스트 권고 대응표

| 보고서 권고 | 확인하는 파일/흐름 |
|---|---|
| Unit / 번역, input validation | test_translator, test_googletrans_contract, test_config_validator, test_scraper_limits |
| Integration / config concurrency, backup 실패 | test_backup_config_concurrency, test_backup_service, test_backup_crash_consistency, test_backup_atomic_io |
| End-to-End / scrape→EPUB→HTTP→history | test_pipeline_http_integration, test_pipeline_failure_recovery, test_epub_structural_contract |
| Cancellation / close / restart | test_job_lifecycle, test_gui_user_journey, test_service, test_selected_sync, test_watch_calibre |
| Concurrency / multiprocess / multiple readers | test_pipeline_multiprocess_lock, test_config_manager, test_multi_pc_history, test_multi_pc_pipeline, test_backup_interleavings |
| Cloud replica delay/corruption | test_cloud_replica_recovery |
| DB migration / rollback / deletion / resend | test_db, test_history_state_machine, test_backup_service |
| HTTP transport / auth / traversal / file failures | test_dashboard_request_contract, test_http_server_lifecycle, test_opds_security_contract, test_crosspoint_http_contract, test_crosspoint_upload_failure_matrix, test_device_client_branches |
| Content encoding/markup / offline image | test_scraper_sanitization, test_scraper_metamorphic, test_epub_offline_images, test_epub_structural_contract |
| Paths / native adapter quoting / Calibre | test_device_path_properties, test_scheduler, test_calibre, test_paths |
| updater signature/hash/cancel/rollback / frozen | test_update_manifest, test_update_installer, test_update_service, test_updater_cli, test_release_frozen_contract, scripts/verify_isolated_build.py |

기존 테스트와 새 회귀 테스트를 함께 사용한다. 실제 사이트·기기·네이티브 GUI 정상성을 mock/loopback 통과만으로 보장하지 않는다.

## 실행 가능한 검증

```powershell
python -m pytest tests/ -q --tb=short
python -m pytest tests/test_translator.py tests/test_googletrans_contract.py -q -W error::RuntimeWarning
python scripts/verify_isolated_build.py
```

coverage 실행 시 COVERAGE_FILE을 임시 경로로 지정한다. 사용자 config.json/sync_history.db가 있는 root에서 smoke를 실행할 때도 X3_WEBSYNC_STORAGE_ROOT를 임시 경로로 지정해 테스트 데이터를 분리한다.

## 실제 검증 결과

- 전체 suite: **528 passed, 1 skipped**, exit 0, Windows / Python 3.15.0, 74.88초. 한국어 문구와 문서 UTF-8 회귀를 포함한다.
- 분기 포함 전체 coverage: **55%** (직전 522개 테스트 실행에서 측정). 실제 native GUI와 외부 서비스 검증을 의미하지 않는다.
- 마지막 pull 옵션 경합 추가 후 backup/multi-PC 묶음: **41 passed**.
- 무재시도 HTTP/OPDS 묶음: **19 passed**.
- 실제 frozen EXE를 임시 source/work/dist에서 빌드하고 --smoke exit 0 확인. 사용자 dist나 config/DB를 사용하지 않는다.
- 코드 commit 774ddcd의 [GitHub Actions](https://github.com/twbeatles/xteink-crosspoint-websync/actions/runs/38354390596)는 **12개 job 모두 성공**: unit-linux, contract-linux, integration-windows, coverage, OS/Python 조합 6개, optional-translation, frozen-smoke.
- Linux/Windows/macOS × Python 3.10/3.15의 계약은 실제 CI runner에서 실행했다. native scheduler 등록·GUI 실사용·실기기 검증은 별개다.
- 실제 config.json, config.json.bak, sync_history.db SHA256은 수정 시작 전 값과 모두 동일하다. 감사 이전 이력 상태를 추정 복구하지 않았다.
- 브라우저 inventory가 비어 있어 실제 UI 조작은 미실행. 로컬 mock 서버는 정지했다.
- PowerShell 파이프에서 새 한국어 문구가 물음표로 바뀐 부분을 UTF-8로 다시 저장하고, ko/en 렌더링 문구 회귀를 추가했다.
- ISSUE-001/002/003/004 수정 완료. 테스트 권고는 기존 계약과 새 회귀의 대응표로 정리했고 외부 확인은 아래 별도로 남긴다.

## 외부 확인 항목

- 실제 X3/X4 EPUB 표시, Korean EPUB title와 ASCII 파일명, offline raster 이미지, 파일 API의 완료/덮어쓰기 의미.
- 실제 cloud client의 동기화/충돌 파일 정책. snapshot 디렉터리가 숨김 폴더라는 이유로 제외되지 않는지 확인.
- macOS/Linux native scheduler/notification 및 네이티브 GUI close; CI matrix는 계약을 검사하지만 실사용 환경을 대체하지 않는다.
- 실제 Calibre 서재, 외부 scraper 사이트, YouTube, AI 및 번역 provider 네트워크. 이번 로컬 검증은 synthetic 데이터와 mock transport/loopback만 사용.
- 실제 브라우저 login/start/cancel/polling. browser inventory가 비어 있어 자동 UI 조작은 실행하지 못함.

코드·테스트·문서·CI 개선은 위 범위에서 처리했다. 외부 확인 항목은 실행 환경이 필요하며 통과했다고 기록하지 않는다.

검증한 최신 EXE: build/verified-audit-utf8-20261013/x3_websync.exe. 사용자 데이터가 있는 기존 dist는 변경하지 않았다.

## v1.3.2 배포 준비

이 문서의 12개 작업 결과는 감사 개선 당시의 실제 검증 기록이다. 이후 일반 CI는 Linux / Python 3.15 전체 테스트와 Windows / Python 3.10 핵심 계약, 총 2개 작업으로 줄였다. Linux 작업에서 googletrans 4.0.2 계약을 함께 실행한다. Windows 전체 테스트와 frozen EXE 빌드·smoke 및 서명 매니페스트 생성은 릴리즈 태그 워크플로에서 수행한다. macOS 정기 매트릭스와 coverage 작업은 제거했으며, 과거 통과 결과는 위 기록에 남긴다.

[v1.3.2 릴리즈 노트](releases/v1.3.2.md)에 사용자에게 영향이 있는 변경 사항과 클라우드 동시 전송의 범위를 정리했다.

## v1.3.2 게시 검증

- `a47b498`의 간소화된 [Tests CI](https://github.com/twbeatles/xteink-crosspoint-websync/actions/runs/38360935777): Linux 전체 테스트와 Windows 핵심 계약 **2개 작업 모두 성공**.
- 로컬 Windows / Python 3.15 전체 테스트: **528 passed, 1 skipped**. 별도 임시 source/work/dist에서 `v1.3.2` EXE 빌드와 `--smoke` 성공.
- 태그 `v1.3.2`의 [Release CI](https://github.com/twbeatles/xteink-crosspoint-websync/actions/runs/38361105350): Windows 전체 테스트, 키 검증, PyInstaller 빌드·smoke, 릴리즈 및 `updates/latest.json` 게시 단계 모두 성공.
- 당시 최신이었던 [GitHub Release v1.3.2](https://github.com/twbeatles/xteink-crosspoint-websync/releases/tag/v1.3.2)의 게시 EXE 크기는 **28,046,709 bytes**, SHA-256은 `4876c91ab71723ea83f19bb09b7382376c1cf99001967d843acb025e3f694928`이다.
- `updates/latest.json`은 `84c71cf`에서 자동 갱신됐다. 내장 공개키로 Ed25519 서명을 검증했고 매니페스트의 버전·URL·크기·해시가 게시된 EXE 메타데이터와 일치한다. 매니페스트 자체의 SHA-256도 게시 자산과 동일한 `d1a164b9656535c4eeea2f202ac4c15521d810ef82af28f40bfcae92a228eb0a`이다.

로컬에서 빌드한 EXE는 릴리즈 러너에서 빌드한 EXE와 바이트 단위 재현성을 주장하지 않는다. 위 공개 해시는 릴리즈 러너가 게시한 자산의 값이다.

## v1.3.5 release verification

- Main CI for commit `9ea781a` passed both full Linux tests and Windows platform contracts: [workflow run](https://github.com/twbeatles/xteink-crosspoint-websync/actions/runs/38695822701).
- The `v1.3.5` Release workflow passed Windows tests, signing-key verification, PyInstaller build, frozen `--smoke`, GitHub Release publication, and `updates/latest.json` publication: [workflow run](https://github.com/twbeatles/xteink-crosspoint-websync/actions/runs/38696028311).
- [GitHub Release v1.3.5](https://github.com/twbeatles/xteink-crosspoint-websync/releases/tag/v1.3.5) contains `xteink-crosspoint-websync-v1.3.5.exe` (**28,072,679 bytes**, SHA-256 `dcfd0f6e64812665f6b1a9e989db70e078d807e34884505fd5952469833caefa`) and `latest.json` (SHA-256 `3ed0576507b72ad6922547d80578973d23da926874f451d1ec163821f1f57238`).
- The auto-published main manifest at commit `2db59da` was verified locally with the embedded Ed25519 public key; its version, URL, size, and artifact hash match the published release asset.

## 2026-10-15 후속 구현

대상은 [2026-10-15 감사](../PROJECT_AUDIT.md)다. Spec Kit 없이 진행했다. 사용자 승인 범위는 로컬 앱 수정·명시적 복구·재시도·테스트 완료 및 중앙 서버 확장의 설계·검증 절차다. 서버 코드를 추가하거나 실제 기기·사용자 설정·DB를 변경하지 않았다. 아래 완료는 이 범위의 구현 완료이며 모든 외부 환경 검증을 끝냈다는 의미가 아니다.

### 구현 결과

- **ISSUE-001:** 사이트 import를 전체 사전 검증한다. 타입 안전한 구조화 오류 `field/code/message` 및 기존 문자열 API를 제공하고 config load/save/RMW·backup 입력 경계도 보호한다. 실패한 import는 bytes·revision·`.bak`을 변경하지 않는다. GUI 기동 복구와 `--recover-config JSON`은 명시적으로 정상 전체 설정을 선택하고 원본 `.rejected.<id>.json` 및 기존 `.bak`을 보존한다. 과거 의미적 warning은 기동 불가 구조 오류와 구분한다.
- **ISSUE-002:** 로마자 prefix와 별도로 변환 전 원본 basename hash를 계산한다. 배치 내 결과 전송명은 대소문자 무시 비교로 사전 검사한다. 기존 ASCII 이름 동작은 유지한다. 비ASCII 새 전송명과 옛 기기 파일은 공존할 수 있고 자동 이관·삭제는 없다. 유한 hash의 모든 가능한 입력에 대한 무충돌을 보장하지 않는다.
- **ISSUE-003:** 소스 URL 기반 ID를 이름과 분리해 전체 합본·preview·선택·EPUB-only로 전달한다. 이름 변경에는 ID가 유지되고 URL 변경에는 바뀐다. 현재 config의 소스별 번역 옵션을 적용하고 이름만 가진 옛 선택이 모호하면 미리보기를 다시 실행하도록 요구한다. 실제 EPUB ZIP·HTTP·SQLite 통합 회귀를 추가했다.
- **Watch:** `pending_jobs`에 내용 fingerprint·대상·성공 대상을 영속화하며 `pending_files`도 호환한다. 2초부터 최대 300초까지 지수 backoff로 새 이벤트 없이 재시도한다. 같은 내용/대상 폴더의 성공은 제외하고 내용 변경·새 대상·폴더 변경은 새 전송으로 처리한다. 중지·파일 안정화·중복 이벤트·저장 실패·missing 파일 복귀·재기동을 다룬다. 서버/기기 receipt가 없어 HTTP 완료/응답 유실 경계의 exactly-once는 보장하지 않는다.
- **배포·문서:** config_recovery/sources/retry hiddenimports를 명시하고 README 양 언어·CLAUDE·사용자/개발 가이드와 선택 의존성 주석을 갱신했다. 기존 감사 본문·과거 실행 기록은 보존하고 현재 상태 링크를 붙였다. 경량 EXE의 optional 의존성 제외 정책은 유지한다.

### 감사 권고 전체 대조표

| 감사 항목 | 상태와 구현/근거 | 검증 또는 후속 절차 |
|---|---|---|
| Phase 1.1 / ISSUE-001 / Unit·Integration·Regression 설정 입력 | 구현 완료: validator, ConfigManager의 저장 전 검사·전체 거부 | `test_config_input_recovery.py`: null/배열/숫자/CSS/limit/URL, 혼합 import, bytes·bak·revision·다시 load, save/RMW/load 경계 |
| Phase 1.2 / ISSUE-002 / 파일명 Unit·Integration | 구현 완료: 원본 hash·배치 preflight·호환 정책 | `test_uploader_sanitize.py`: 로마자 충돌/악센트 쌍·ASCII 호환·같은 basename·casefold; `test_upload_batch_preflight.py`, `test_crosspoint_http_contract.py`, `test_crosspoint_upload_failure_matrix.py`: fake 파일 API·payload·실패. 실기기 두 파일 보존/대체 의미는 외부 절차 |
| Phase 2.1 / ISSUE-003 / 합본 E2E | 구현 완료: URL ID·표시 이름 분리 | `test_pipeline_http_integration.py`: 같은 이름 두 feed의 두 ZIP 본문·HTTP 전송·실제 DB·no_new, 비대칭 이력·부분 실패·재시도 |
| Phase 2.2 / Phase 3.2 / 구조화 validation | 구현 완료: `ValidationIssue(field, code, message)`와 문자열 호환, backup의 검증 경계 | `test_config_input_recovery.py`, `test_config_validator.py`, 기존 `test_backup_service.py` |
| Phase 2.3 / Watch Gap / retry Unit·Integration | 구현 완료: durable 부분 성공·재시도·stability·종료 | `test_watch_retry.py`, `test_watch_calibre.py`: 이벤트 없는 복구·부분 성공·중복·중지/재시작·내용/폴더/대상 변경·actual observer handler |
| Phase 2.4 / native·device·cloud 검증 | 로컬 frozen 검사 완료, 외부 절차 문서화 | `scripts/verify_isolated_build.py`; 실제 X3/X4·클라우드 client·native scheduler/GUI는 [opt-in 절차](AUDIT_VALIDATION.md)로 분리. 이번 실행 성공 주장 없음 |
| Phase 3.1 / stable source model | 구현 완료: `pipeline/sources.py`·preview metadata·현재 번역 설정 | `test_selected_sync.py`: 모호한 legacy 거부·rename/URL 대소문자; `test_pipeline_http_integration.py`: selected/EPUB-only·merge mode·소스별 번역 |
| Phase 3.3 / fixture와 외부 검증 분리 | 문서화 완료, 기존 tooling 재사용 | `AUDIT_VALIDATION.md`, `scripts/validate_korean_scrapers.py`, `scripts/verify_isolated_build.py`; 외부 검증 전용 중복 도구·dependency 설치 없음 |
| Gap: 설정 복구 UX | 구현 완료: GUI 선택/취소·CLI 복구 | `test_config_input_recovery.py`: 잘못된 복구 불변·bak 보존·GUI 정리·CLI 성공/실패 |
| Gap: PC 간 정확히 한 번 전송 | 승인 범위의 설계 완료, 서버/firmware 미구현 | `AUDIT_VALIDATION.md`: lease/CAS/fencing/outbox·artifact ID·기기 receipt, 두 client/partition/crash 검증 수락 조건 |
| Gap: 응답 유실 뒤 원격 완료 조정 | 로컬 실패/불확실 처리 유지, 프로토콜 설계 완료 | `test_pipeline_failure_recovery.py`, `test_crosspoint_upload_failure_matrix.py`; true exactly-once는 원격 receipt 없이는 불가. 설계의 commit 경계 재현 절차 |
| Gap: 외부 서비스 장기 호환성(추정) | 실제 장애로 분류하지 않음, opt-in live 절차 완료 | 기존 live scraper validator와 provider/Calibre 테스트 계정 절차; 실제 외부 호출 미실행 |
| 문서 불일치 1: basename hash | 구현과 현재 문서 정합화 완료 | README/README.ko/CLAUDE/가이드의 원본 hash·전환 정책, 기존 감사 당시 설명은 역사로 유지 |
| 문서 불일치 2: 구조·이미지 정책 | CLAUDE 본문 수정 완료 | romanize/original hash와 `include_images` 조건 설명. 사용자 제공 untracked AGENTS.md는 수정하지 않음 |
| 문서 불일치 3: googletrans 주석 | 수정 완료 | requirements.txt 주석을 optional의 `>=4.0.2,<5`와 일치시킴. 구버전 의존성 설치 없음 |
| Concurrency: 설정 | 기존 lock/revision 및 새 사전 검증으로 실패 원자성 보호 | `test_config_manager.py`, `test_backup_config_concurrency.py`, `test_config_input_recovery.py`. 정상 writer 간 경합과 잘못된 입력의 무변경은 각각 자동 검증 |
| Concurrency: 작업 수락·취소 | 기존 보호·회귀 유지 | `test_pipeline_multiprocess_lock.py`, `test_job_lifecycle.py`, `test_dashboard_request_contract.py`: 중복 수락 거부·busy가 취소 보존·다음 작업 정상 |
| Integration: HTTP 후 DB 실패·worker 예외 | 기존 failure 결과·lock 해제 계약 유지 | `test_pipeline_failure_recovery.py`, `test_crosspoint_upload_failure_matrix.py`; 원격 결과 추정 성공 기록 금지, 중복 가능성 문서화 |
| E2E: 느린 작업 중 종료 | 기존 drain 유지 + Watch 중지 보완 | `test_gui_user_journey.py`, `test_job_lifecycle.py`, `test_watch_retry.py`: commit 대기·미완료 보존. 실제 native 창 조작은 별도 절차 |
| Integration: 공유 JSON/replica/tombstone | 기존 fail-closed·수렴 검증 유지 | `test_cloud_replica_recovery.py`, `test_backup_interleavings.py`, `test_backup_service.py`, `test_history_state_machine.py`; 실제 cloud client는 별도 |
| Platform Windows / Linux/macOS | adapter·경로 계약 유지, frozen 실검증 | `test_scheduler.py`, `test_paths.py`, `test_release_frozen_contract.py`; 실제 native 등록/해제는 disposable 계정 절차 |
| Native X3/X4 E2E | 외부 검증 절차 완료, 실기기 미실행 | 빈 테스트 폴더에서 충돌 쌍·날짜 합본·이미지·다운로드 hash·overwrite 결과 기록 |
| Browser E2E | HTTP/template 계약 유지, synthetic Chromium 실검증 | `test_dashboard_request_contract.py`, `test_http_server_lifecycle.py`; login→sync→poll→409→cancel·응답 유실 복구의 결과는 아래 기록 |

각 행의 테스트는 범위 대응 근거다. mock/loopback 통과를 실제 기기·클라우드·native E2E 성공으로 치환하지 않는다. 기존 테스트의 넓은 계약과 이번에 새로 재현한 경계 사례를 구분한다.

### 실제 검증 근거

- Phase 1 commit `d7140b5`: 설정 입력/복구와 파일명 보호.
- Phase 2 commit `645e55c3250239f08035f5d7bff0c099a74f9c6a`: 소스 identity/합본·선택과 durable Watch. 로컬 전체 suite **620 passed, 1 skipped**, 100.47초. 이 수치는 Phase 2 완료 당시 결과다.
- 최종 spec의 새 hiddenimports를 포함해 `python scripts/verify_isolated_build.py` **exit 0**, `Isolated frozen build and --smoke passed`. 임시 source/work/dist/state에서 실제 frozen EXE를 빌드·실행했으며 기존 사용자 dist를 사용하지 않았다.
- 설치된 Chromium을 Playwright headless로 실행한 synthetic loopback dashboard 검사 **exit 0**: 미인증 API 401, 잘못된 토큰 거부, login→sync→5초 polling→cancel, 중복 409, 서버가 수락한 POST의 응답을 의도적으로 버린 뒤 불확실성 안내·상태 회복·cancel. start callback 2회, cancel 2회, poll 6회, JS page error 0. CUA 연결은 사용할 수 없었고 headless-shell은 환경의 SIGILL로 실행되지 않았으나 설치된 전체 Chromium 실행은 성공했다. 최초 harness의 logger 정리 실패(exit 1)는 정리 코드를 바로잡아 재실행 exit 0으로 확인했다. 브라우저·서버·thread·logger를 종료하고 해당 임시 폴더만 정리했다. 실제 기기·외부 서비스·native Tk GUI 검증은 아니다.
- 최종 현재 소스·문서·spec 회귀 검사: `python -m pytest -q -o faulthandler_timeout=60` **exit 0, 620 passed, 1 skipped**, 85.76초. storage guard와 session cleanup도 통과했다. synthetic HTTP 연결 reset의 stderr 출력은 있었으나 실패 테스트는 없었다. 결과 문서 반영 후 문서 UTF-8·frozen 계약 대상 검사도 **10 passed**, 3.39초이며 `git diff --check`는 오류가 없다.
- Phase 2 `645e55c`의 [일반 Tests CI](https://github.com/twbeatles/xteink-crosspoint-websync/actions/runs/38693576454)는 Linux 전체·Windows 계약 두 작업이 성공했다. 이 원격 결과는 해당 commit 기준이며 최종 문서 commit CI나 모든 native 환경 검증을 대신하지 않는다.
- 별도 검토 담당자가 현재 문서·spec·의존성 설명과 코드 계약을 교차 검토했다. native 스케줄러의 빈 소스 실행은 동기화 성공이 아닌 `no_sites`/exit 1로 정정했고, 현재 shell 환경변수의 스케줄러 상속을 가정하지 않도록 테스트 사본·로그 확인 절차를 명시했다. 외부 검증과 서버 설계를 완료 구현과 구분했다.

### 남은 운영 검증과 지원 한계

[별도 검증 절차](AUDIT_VALIDATION.md)는 실기기 overwrite/receipt 의미, cloud 지연·숨김 replica 동기화, native OS 등록/GUI, 외부 scraper·provider·Calibre, 실제 브라우저 흐름을 구체적인 입력·기대 결과로 정리한다. 중앙 서버 설계는 lease만으로 exactly-once를 주장하지 않으며 firmware/gateway fencing과 idempotent commit·receipt가 필요함을 명시한다. 이 운영·설계 범위는 사용자 승인에 부합하며 이번 로컬 코드 완료의 누락 버그 목록이 아니다.

## 2026-10-21 후속 구현

[PROJECT_AUDIT.md](../PROJECT_AUDIT.md)(2026-10-21, 기준 `5caebe4`)의 권고를 구현했다. 감사 문서의 이슈 설명은 감사 당시 기록으로 유지한다.

### 감사 권고 대조표

| 권고 | 상태 | 변경 | 회귀 테스트 |
|---|---|---|---|
| ISSUE-001: 같은 날 다른 PC·출력 폴더의 원격 파일명 충돌 | 수정 | `epub/builder.py` `_batch_digest`로 파일명·identifier에 기사 집합 hash8 추가 (사이트별·합본) | `test_cross_run_filenames.py`: 출력 폴더별 이름 상이, 같은 집합 결정성, 날짜 파서 호환, 공유 이력 두 서비스 → 대체형 fake 기기에 두 책 보존(per_site·daily_digest). 수정 전 코드에서 4건 실패 확인 |
| ISSUE-002: 업데이트 적용의 drain 우회 | 수정 | `UpdateService.launch_update`, `_on_close(after_drain=)`, 작업 중 적용 거부(`busy_title/busy_body`) | `test_updater_gui.py`(drain 뒤 헬퍼, 작업 중 거부, 종료 없는 launch), `test_job_lifecycle.py`(flush → after_drain → destroy 순서, 콜백 실패 시에도 destroy) |
| ISSUE-003: 선택 전송 취소·예외 시 push 누락 | 수정 | `pipeline/selected_sync.py` 본문 분리, 완료 또는 기록 있음 → push, 취소 상태 보존 | `test_selected_sync.py`: 취소 후 push 1회, push 실패에도 `cancelled` 유지, 기록 없는 취소는 push 없음, 예외 후 push 뒤 재발생·락 해제 |
| ISSUE-004: 경고만 있는 설정의 복구 거부 | 수정 | `restore_config`는 구조 오류만 거부, 경고는 로그 | `test_config_input_recovery.py::test_recovery_accepts_config_with_only_semantic_warnings`, 기존 구조 오류 거부 테스트 유지 |
| Likely Gap: 충돌 병합의 최상위 키 덮어쓰기 | 수정 | `_merge_config_on_conflict`: Watch 상태·공유 폴더 비편집 키·기기 채택 ID는 디스크, alias·tombstone은 합집합 | `test_config_conflict_merge.py` 6건. 수정 전 코드에서 4건 실패 확인 |
| 추정: `schtasks /TR` 261자 | 보완 | 등록 전 길이 검사, `SchedulerManager.last_error`를 GUI에 표시 | `test_scheduler.py`: 긴 경로는 schtasks 미호출·사유 기록, 짧은 경로는 정상 호출 |
| Confirmed Gap: `romanize.py` dead code | 제거 | 모듈 삭제, 관련 테스트 단언 정리 | `test_uploader_sanitize.py` |
| 문서 불일치 1~4 | 수정 | CLAUDE.md(파일명 표·알림·이슈표·후속 계약), README/README.ko, USER_GUIDE, DEVELOPER(테스트 이름·hash 설명), uploader 주석 | — (사용자 제공 untracked AGENTS.md는 이전 방침대로 수정하지 않음) |
| 추정: 한글 전송명과 펌웨어 호환 | 미실행 | 실기기 필요 | `AUDIT_VALIDATION.md` 실기기 절차 |
| Phase 3: 원격 전송 receipt 모델 | 미구현(설계 검토) | 펌웨어의 조회·idempotency 지원이 전제 | — |

### 실제 검증 근거

- 로컬 전체 suite(Windows, Python 3.15.0): `python -B -m pytest tests/ -q --tb=short -ra -p no:cacheprovider -W error::RuntimeWarning` **674 passed, 1 skipped**, 103.00초 (skip: POSIX directory descriptors). 변경 전 기준선은 651 passed / 1 skipped.
- 새 회귀 테스트가 결함을 실제로 잡는지 확인하려고 수정 전 코드로 되돌려 실행했다: `test_cross_run_filenames.py` 4건 실패, `test_config_conflict_merge.py` 4건 실패. 수정 코드로 복원 후 모두 통과.
- `git diff --check` 오류 없음. v1.3.8 버전으로 `python scripts/verify_isolated_build.py` **exit 0** (`Isolated frozen build and --smoke passed`, 41.5초) — 임시 폴더에서 실제 frozen EXE를 빌드·실행했으며 사용자 dist·데이터는 쓰지 않았다. 실기기·native 스케줄러 등록은 실행하지 않았다.

## 2026-11-02 후속 구현

[PROJECT_AUDIT.md](../PROJECT_AUDIT.md)(2026-11-02, 기준 `7560567`, v1.4.0)의 권고를 구현했다. 감사 문서의 이슈 설명은 감사 당시 기록으로 유지한다.

### 감사 권고 대조표

| 권고 | 상태 | 변경 | 회귀 테스트 |
|---|---|---|---|
| ISSUE-001: 다운로드가 같은 이름의 PC 파일을 경고 없이 덮어씀 | 수정 | 새 `upload/local_path.py`(`safe_local_filename`, `plan_local_downloads`, `find_local_conflicts`). `_download_selected`는 충돌 시 예/아니요/취소를 묻고 기본(아니요)은 `이름 (1).ext`로 저장, 취소는 다운로드 없음. 로그에 덮어쓰기·새 이름 개수 기록. `warn_overwrite` 문구에 다운로드는 항상 확인함을 명시 | `test_device_download_conflicts.py` 17건: 기본 답은 기존 bytes 보존, 명시적 덮어쓰기, 취소 시 작업 미시작, 충돌 없으면 질문 없음, 배치 내 같은 이름 구분 |
| 추정: 기기 파일명의 Windows 특수 형식(`C:x`, ADS, `CON`) | 수정 | 위 모듈이 basename만 쓰고 `<>:"/\|?*`·제어 문자를 `_`로, 예약어 앞에 `_`, 끝 점·공백 제거 | 같은 파일의 `safe_local_filename` 매개변수 10건. Windows CI 계약 목록에 추가 |
| ISSUE-002: 스케줄 등록 실패 사유 미표시 | 수정 | `SchedulerManager._fail`: 도구·종료 코드·stderr(없으면 stdout) 300자 요약을 `last_error`와 logger에 기록. 등록·해제 3개 플랫폼 모두 적용, GUI 해제 실패에도 표시. Windows 출력은 `GetOEMCP` 코드 페이지 + `errors="replace"`(기존 `cp949` 고정 제거) | `test_scheduler.py`: schtasks stderr·예외, launchctl bytes stderr |
| 추정: `crontab -l` 읽기 실패 시 사용자 줄 삭제 | 수정 | `_read_crontab`: `no crontab`만 빈 crontab, 그 외 실패는 쓰지 않고 사유 기록 (등록·해제 공통) | `test_scheduler.py`: permission denied면 `crontab -` 미호출, `no crontab`이면 새 블록 생성 |
| ISSUE-003: OPDS 요약 제목 정리식이 일치하지 않음 | 수정 | 새 `epub/filenames.py`의 `display_title`을 OPDS가 사용(`뉴스 (2026-11-02)`) | `test_epub_filenames.py`: 신·구·합본·시각·전송 hash 형식 6건, 실제 OPDS 서버 카탈로그 응답 |
| Phase 3: 파일명 규칙 한 곳으로 | 수정 | `batch_digest`·`epub_basename`·`safe_site_component`·`DIGEST_PREFIX`를 `epub/filenames.py`로 이동, 빌더가 사용(`builder._batch_digest`는 같은 함수의 별칭). `sync_epub.py` 주석 갱신 | `test_epub_filenames.py::test_builder_names_follow_shared_format`(빌더 이름 → 표시 제목·날짜 파서), 기존 `test_cross_run_filenames.py` |
| Likely Gap: 요약·번역 중 취소 반응 지연 | 수정 | `sync_pipeline.py`, `selected_sync.py`의 번역·요약 기사 루프 안에서 취소 확인 → `status=cancelled`(업로드·이력 전) | `test_cancel_during_enrichment.py`: 전체·선택 동기화 모두 10개(5개) 중 2개 요약 후 중단, 업로드 0, 이력 0 |
| 추정: `load_config` 보강 저장이 revision을 올리지 않음 | 수정 | `load_config`의 보강 저장을 `bump_revision=True`로 | `test_cancel_during_enrichment.py::test_load_config_normalize_save_bumps_revision`: 다른 프로세스가 부여한 기기 ID를 이전 revision writer가 덮지 못함 |
| Likely Gap: 헬퍼 기동 실패 후 처리 | 확인 | 동작 변경 없음 (drain 후 오류 표시 → 종료, 재기동 시 잔재 정리) | 기존 `test_job_lifecycle.py::test_gui_close_destroys_even_if_after_drain_fails` |
| 문서 불일치 1~3 | 수정 | AGENTS.md를 CLAUDE.md와 같은 내용으로 갱신(원본은 작업자 임시 폴더에 백업), CLAUDE.md 2026-11-02 계약 절, DEVELOPER(파일명 규칙 정본), USER_GUIDE(다운로드 충돌), `sync_epub.py` 주석 | — |
| 새 모듈 패키징 | 수정 | `x3_websync.spec` hiddenimports에 `websync.upload.local_path`, `websync.epub.filenames` | 격리 frozen 빌드 `--smoke` 통과(아래) |
| Phase 3: 원격 전송 receipt 모델 | 미구현(설계 검토) | 펌웨어의 조회·idempotency 지원이 전제 | — |

### 실제 검증 근거

- 로컬 전체 suite(Windows, Python 3.15.1): `python -m pytest tests/ -q --tb=short -ra -p no:cacheprovider -W error::RuntimeWarning` **737 passed, 28 skipped**, 99.88초. skip은 네트워크 라이브 프리셋 27건(`WEBSYNC_LIVE_CONTRACTS=1` 필요)과 POSIX directory descriptor 1건. 변경 전 기준선은 703 passed / 28 skipped.
- 새 revision 테스트가 결함을 잡는지 확인하려고 `load_config` 수정만 되돌려 실행했다: 1건 실패. 수정 코드로 복원 후 통과.
- `git diff --check` 오류 없음. `basedpyright websync/` 0 errors. 변경 전부터 있던 `sync_pipeline.py`·`selected_sync.py`의 `upload_results` 재선언(`reportRedeclaration`)은 두 번째 타입 주석을 빼 재할당으로 바꿔 해소했다(동작 변화 없음).
- v1.4.0 소스로 `python scripts/verify_isolated_build.py` **exit 0** (`Isolated frozen build and --smoke passed`, PyInstaller 6.22.3) — 새 hiddenimports 포함, 임시 폴더에서 빌드·실행했으며 사용자 dist·데이터는 쓰지 않았다.
- 실행하지 않은 것: 실기기 다운로드, native 스케줄러(schtasks/launchd/crontab) 실제 등록, macOS·Linux 환경.

## 2026-11-29 후속 구현

[PROJECT_AUDIT.md](../PROJECT_AUDIT.md) 2026-11-29 감사의 ISSUE-001/002/003과 Phase 2/3을 v1.4.3에 반영했다.

### 감사 권고 대조표

| 권고 | 상태 | 변경 | 회귀 테스트 |
|---|---|---|---|
| ISSUE-001: 빌드 실패 시 부분 zip 잔존 + OPDS 노출 | 수정 | `EpubBuilder.build`·`build_digest`가 실패 시 부분 파일을 best-effort로 삭제 후 예외 전파. 파일명 형식 불변 | `test_epub_build_atomicity.py` 3건(수정 전 2건 실패로 결함 확인) |
| ISSUE-002: 종료·취소 시 공유폴더 push 생략 → 다중 PC 중복 | 수정 | 기록(marked)>0 상태에서 예외 탈출 시 `maybe_backup_push` best-effort 1회 후 원 예외 재발생. 정상 경로는 `_push_after_full_sync` 헬퍼로 선택 동기화와 대칭화, `cancelled` 상태 보존 | `test_pipeline_cancel_push.py` 3건(수정 전 2건 실패로 결함 확인) |
| ISSUE-003: digest 모드 거짓 실패 보고 | 수정 | `overall_ok = digest_success`로 분리, 사이트 오류는 `failed_sites`·partial 토스트로 보존. per_site 불변. 기존 계약 테스트의 daily_digest 기대값을 신 계약으로 갱신 | `test_digest_verdict.py` 2건 + `test_source_to_device.py` 갱신 |
| Phase 2: 업로더 오류 병합·서버 정지·번역 검증·문서 | 수정 | 스레드별 오류 지역 병합, 서버 인플라이트 추적 로그, 미지원 `translate_to` 사이트 단위 스킵, DEVELOPER/AGENTS/CLAUDE 1줄 보강 | `test_uploader.py` 3건, `test_translator.py` 4건 추가(수정 전 실패 확인) |
| Phase 3: 상태 상수·진단 접근자·pyright | 수정 | `pipeline/statuses.py` 신설, 스레드 안전 접근자, pyright `reportArgumentType`를 `epub`·`upload` 스코프에 추가해 0 errors. repo 전체 확대는 94건으로 폭발해 보류 | `test_pipeline_statuses.py` 5건 |
| 감사서 한글 로그 리터럴 1건 | 수정 | `epub.partial_remove_failed` 카탈로그 키(ko/en) 신설, `test_i18n_no_hangul_literals` 통과 | `test_i18n_no_hangul_literals.py` |

### 실제 검증 근거

- 로컬 영향 영역: 위 회귀 테스트 + 기존 관련 테스트(`test_service`, `test_selected_sync`, `test_pipeline_digest`, `test_job_lifecycle`, `test_dashboard_request_contract` 등) 전부 passed, `ruff check` clean, 스코프 pyright 0 errors.
- Release 실패(2026-11-29): `test_documentation_encoding.py::test_audit_completion_record_is_filled_and_readable` 1건 — 새 감사서가 `> 후속 개선:` 날짜 줄 계약을 빠뜨린 것이 원인. 본 문서에 2026-11-29 절을 추가하고 감사서에 날짜 줄을 복원해 해소. 계약에 따르면 릴리즈 판정은 GitHub Actions 전체 suite passed로 확인한다.
- 실행하지 않은 것: 실기기 전송·수신, 라이브 수집(`WEBSYNC_LIVE_CONTRACTS=1`), macOS·Linux 네이티브 스케줄러 실등록.

## 2026-12-11 후속 구현

[PROJECT_AUDIT.md](../PROJECT_AUDIT.md) 2026-12-11 감사의 ISSUE-001/002/003을 v1.4.5에 반영하고, 동기화 이력 전송시간을 PC 로컬시간으로 표시한다.

### 감사 권고 대조표

| 권고 | 상태 | 변경 | 회귀 테스트 |
|---|---|---|---|
| ISSUE-001: 혼합 형식 문자열 MAX 비교 | 수정 | `_canonicalize_time_value()`로 UTC ISO `Z` 정규화. 정식 `Z`는 보존, 레거시 공백·오프셋은 변환. 기존 DB는 초기화 시 1회 정리(`_sweep_legacy_timestamps`), 가져오기 경로도 저장 전 정규화 | `tests/test_history_timestamps.py` 5건(정규화 케이스, 업그레이드 정리, 혼합 형식 대표값, naive 수렴, 왕복 보존) |
| ISSUE-002: 의존성 상한 미고정 | 수정 | `requirements-lock.txt` 신설(릴리스 환경 실측 고정). 릴리스 워크플로가 락파일을 설치하도록 변경, `requirements.txt`에 안내 주석 | 릴리스 워크플로 전체 suite로 확인(로컬은 `pip install` 없이 버전 표기만 대조) |
| ISSUE-003: naive T 형식 PC별 상이 해석 | 수정 | 타임존 없는 `T` 형식은 UTC로 간주하고 경고 로그. `_time_key()` 비교 의미는 불변(이미 UTC/로컬 분기 유지, 저장값이 정식이라 도달 불가) | `test_naive_t_import_converges_across_pcs` |
| 이력 전송시간 로컬 표시 | 추가 | `format_synced_at_local()`로 GUI 표시만 변환. 저장·백업 형식(UTC) 불변 | 기존 GUI 테스트 통과로 확인 |

### 실제 검증 근거

- 로컬 전체 suite(Windows, Python 3.15): `python -m pytest tests/ -q -p no:cacheprovider` **825 passed, 30 skipped**, 1건 실패는 감사서 제목줄 계약(`# Project Audit` 시작, `> 후속 개선:` 날짜 줄, 본 문서 링크) 미준수 1건으로 기능 실패가 아니다. 계약에 맞춰 감사서를 고치고 본 문서에 2026-12-11 절을 추가했다.
- 관련 영역 재실행: history·백업·가져오기 48 passed, 백업·클라우드·가져오기 40 passed 1 skipped, 파이프라인·GUI 23 passed. `ruff check`·`ruff format --check` clean.
- 계약에 따르면 릴리즈 판정은 GitHub Actions 전체 suite passed로 확인한다.
- 실행하지 않은 것: 실기기 전송·수신, 라이브 수집(`WEBSYNC_LIVE_CONTRACTS=1`), macOS·Linux 네이티브 스케줄러 실등록.

## 2026-12-20 후속 구현

[PROJECT_AUDIT.md](../PROJECT_AUDIT.md) 2026-12-20 감사의 ISSUE-001~006과 제안 5건을 같은 작업트리에서 반영했다.

### 감사 권고 대조표

| 권고 | 상태 | 변경·회귀 테스트 |
|---|---|---|
| ISSUE-001: 손상 재시도 저장소가 재전송 전체를 실패시킴 | 수정 | `read()` 손상·버전 불일치를 `.corrupt.<id>.json` 보존 후 빈 목록으로 시작. `tests/test_news_retry_store.py` 6건 신설(격리 전 손상 판정 → 격리 후 빈 요약, 보존 파일, 복구 동작) |
| ISSUE-002: OPML 중복 판정과 소스 식별의 대소문자 불일치 | 수정 | `classify_import_rows`로 정확 중복·대소문자 변형 분리 집계, 검토 화면에 변형 건수 별도 안내(ko/en `pipeline.opml_case_variants`), `source_id` 정책 주석. `tests/test_opml.py` 1건 추가 |
| ISSUE-003: 비문자열 스크래퍼 타입 AttributeError | 수정 | `get_scraper` 진입부 문자열 검사 후 기존 `ValueError`로 통일. `tests/test_scraper_factory.py` 1건 추가 |
| ISSUE-004: 대시보드 로그 전체 읽기 | 수정 | 뒤에서 청크 단위로 끝 100줄만 읽는 `tail_text` 도입, `/api/log` 교체. `tests/test_dashboard_log_mtime.py` 2건 추가 |
| ISSUE-005: 이력 일괄 조회 명시적 BEGIN | 수정 | 읽기 전용 스냅샷의 BEGIN 제거(주석 명시). `tests/test_db.py` 1200건 전수 동등성 1건 추가 |
| ISSUE-006: 미리보기 일회성 업로더 생성 | 수정 | `SyncService.build_uploader_from_config` 신설, 본 파이프라인·미리보기 공유(지연 import로 순환 방지). `tests/test_preview.py` 1건 추가 |
| 설정 저장 allow_nan 통일 | 수정 | `_save_config_unlocked`에 `allow_nan=False`(복구 경로와 통일). `tests/test_config_input_recovery.py` 1건 추가 |
| 서버 stop 진행 중 요청 명시 | 테스트로 고정 | 대시보드·OPDS 모두 in-flight 추적+정지 시 기록이 이미 구현돼 있었음. `tests/test_http_server_lifecycle.py` 1건 추가 |
| pyright 단계적 활성화 | 수정 | `reportAssignmentType`·`reportReturnType`·`reportAttributeAccessIssue`를 `epub`·`upload` 스코프에 추가해 0 errors 유지(`sys._MEIPASS` 접근 1건을 `getattr`로 수정) |
| README 버전·잔재·mobile 정리 | 수정 | 빠른 시작 v1.5.0 갱신, DEVELOPER.md 잔재 삭제 절차 보강, 무시 대상 빈 `websync/mobile/` 제거 |

### 실제 검증 근거

- 로컬 전체 suite(Windows, Python 3.15, CI와 같은 `-W error::RuntimeWarning`): 최종 **853 passed, 34 skipped**. 직전 실행은 852 passed에 감사서 후속줄 계약(`# Project Audit` 시작, `> 후속 개선:` 날짜 줄, 본 문서 링크) 미준수 1건이었으며, 본 절과 감사서 §10을 추가한 뒤 최종 실행으로 해소했다.
- 관련 영역 재실행: 재시도 저장소 6 passed, OPML·팩토리·i18n 11 passed, 미리보기 8 passed, DB 18 passed, 설정 53 passed, 대시보드 20 passed, 서버 수명주기 5 passed. `ruff check`(변경 파일)·`pyright`(0 errors)·`x3_websync.py --smoke` 통과.
- 계약에 따르면 릴리즈 판정은 GitHub Actions 전체 suite passed로 확인한다.
- 실행하지 않은 것: 실기기 전송·수신, 라이브 수집(`WEBSYNC_LIVE_CONTRACTS=1`), macOS·Linux 네이티브 스케줄러 실등록, frozen EXE 빌드.

## 2026-12-25 후속 구현

[PROJECT_AUDIT.md](../PROJECT_AUDIT.md) 2026-12-25 감사의 §7 권고 전체(ISSUE-001~004, tail_text 상한, 문서 갱신, CI 게이트)를 같은 작업트리에서 반영했다.

### 감사 권고 대조표

| 권고 | 상태 | 변경·회귀 테스트 |
|---|---|---|
| ISSUE-001: 이미지 예산 초과 skip 경고 | 수정 | `ImageAssets.embed`가 예산 초과분을 집계해 warning 1건 기록(동작 유지). `tests/test_epub_offline_images.py` 1건 신설(네트워크 없이 alt 유지+warning 확인) |
| ISSUE-002: 파일명 길이 상한 + 대화상자 검증 | 수정 | `safe_site_component` 80자 상한(`MAX_SITE_COMPONENT_LEN`), `validate_site_issues` 길이 검사(`validator.site_name_too_long`, ko/en) — 저장 대화상자는 기존 검증 호출로 자동 적용. `tests/test_epub_filenames.py`·`tests/test_config_validator.py` 각 1건 추가 |
| ISSUE-003: 업로드 타임아웃 상한 | 수정 | `_calc_timeout`·`device_client` 단건 경로 모두 `min(computed, 300)`(`X3Uploader.UPLOAD_TIMEOUT_MAX_SECONDS`). `tests/test_uploader.py`·`tests/test_device_client.py` 각 1건 추가 |
| ISSUE-004: 로컬 교체 재시도 공용화 | 수정 | `core/atomic_fs.py` 신설(`replace_with_retry`), `backup/atomic_io` 위임, 설정 저장·복구·OPML 내보내기 3곳 적용, spec hiddenimports 추가. `tests/test_atomic_replace_retry.py` 4건 신설, `tests/test_backup_atomic_io.py` 2곳 seam 참조만 이동(단언 동일) |
| tail_text 장문 줄 상한 | 수정 | `MAX_LOG_LINE_CHARS`(64KB) 초과 줄 절단+`…[truncated]` 표시. `tests/test_dashboard_log_mtime.py` 1건 추가 |
| CLAUDE.md·AGENTS.md 구조도 | 수정 | §2 트리 누락 19개 모듈 반영 + §3-12 추가 모듈표 신설(두 파일 동일) |
| 취소 정책 문서화 | 수정 | `docs/DEVELOPER.md` §3 취소 행에 협력 취소+300초 상한 명시, 이미지 예산 행 추가 |
| CI 정적 검사 게이트 | 수정 | `test.yml`에 `lint` 잡 추가(`ruff check`+`pyright`, 핀 고정), Windows 계약 목록에 `test_atomic_replace_retry.py` 추가 |

### 실제 검증 근거

- 로컬 전체 suite(Windows, Python 3.15, CI와 같은 `-W error::RuntimeWarning`): 최종 **905 passed, 34 skipped**. 직전 실행은 감사서 후속줄 계약(`# Project Audit` 시작, `> 후속 개선:` 날짜 줄, 본 문서 링크) 미준수 1건이었으며, 감사서 §10을 추가한 뒤 최종 실행으로 해소했다.
- 관련 영역 재실행: 이미지·파일명·검증기·i18n 41 passed, 업로더·기기 클라이언트 46 passed, 원자 교체·백업·설정·OPML 70 passed, 대시보드 로그·서버 26 passed.
- `ruff check`(전체)·`pyright`(0 errors)·`x3_websync.py --smoke` 통과. `ruff format --check`는 repo 게이트가 아니며 기존 코드도 미준수라 적용하지 않았다.
- 실행하지 않은 것: 실기기 전송·수신, 실시간 수집(`WEBSYNC_LIVE_CONTRACTS=1`), macOS·Linux 네이티브 스케줄러 등록, frozen EXE 빌드·실행, macOS 알림 경로.

## 2026-12-25 후속 구현 (2차)

같은 날짜 1차 구현(§7 전체) 이후 추가 탐색에서 확정한 3건을 반영했다.

### 추가 권고 대조표

| 권고 | 상태 | 변경·회귀 테스트 |
|---|---|---|
| 최종 POST 도중 취소의 완료 오보고 | 수정 | 판정 시점 취소 플래그가 살아 있으면 전송분 이력은 유지하고 중단(`cancelled`, False)으로 보고(per_site·daily_digest 공통). `tests/test_pipeline_cancel_push.py` 1건 추가(구버전 코드에서 실패 확인 후 수정본 통과) |
| PC 다운로드 덮어쓰기 교체 재시도 | 수정 | `publish_local_download(overwrite=True)`에 `replace_with_retry` 적용. `tests/test_atomic_replace_retry.py` 1건 추가 |
| 전부 기호인 사이트 이름의 빈 파일명 | 수정 | `safe_site_component` 빈 결과 시 `"site"` 폴백(표시명 `site (날짜)`). `tests/test_epub_filenames.py` 1건 추가 |
| DEVELOPER.md §1 모듈 표 | 수정 | `atomic_fs`·`filenames/images`·`local_path`·재시도 큐 반영 |

### 실제 검증 근거

- 로컬 전체 suite(Windows, Python 3.15, CI와 같은 `-W error::RuntimeWarning`): 최종 **908 passed, 34 skipped**. 신규 취소 테스트는 구버전 코드에서 실패함을 먼저 확인했다.
- `ruff check`(전체)·`pyright`(0 errors)·`x3_websync.py --smoke` 통과.
- 실행하지 않은 것: 실기기 전송·수신, 실시간 수집(`WEBSYNC_LIVE_CONTRACTS=1`), macOS·Linux 네이티브 스케줄러 등록, frozen EXE 실기기 실행, macOS 알림 경로.
