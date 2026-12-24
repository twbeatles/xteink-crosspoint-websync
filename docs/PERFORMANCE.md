# 성능 분석 및 최적화 기록

측정 기준: Windows, Python 3.15, 오프라인 대표 워크로드(기사 300건·이력 4000행·기기 2대).
실행 조건과 결론이 바뀌면 이 문서부터 갱신한다.

## 1. 측정 방법과 한계

- fast-anything 네이티브 워커가 win32-arm64에 없어(`fast_doctor`에서 `worker: null` 확인)
  MCP 스캔 대신 표준 라이브러리 `cProfile`로 같은 워크로드를 측정했다.
- 네트워크는 제외했다. 실실행의 벽시계는 스크래핑·업로드 I/O가 지배하고,
  그 구간은 재시도·타임아웃 설계 영역이라 CPU 최적화와 분리해 판단한다.
- 호출관계는 CodeGraph로 확인했다:
  `sync_pipeline` 배치 루프 → `history_checks`/`group_articles_by_pending_targets` →
  `EpubBuilder.build` → `sanitize_body_html`.

## 2. 베이스라인 (최적화 전)

| 구간 | 누적 시간 | 비중 | 비고 |
|------|-----------|------|------|
| `sanitize_body_html` 전체 | 약 1.62초 | 약 82% | 기사당 BeautifulSoup 파싱·순회·직렬화 |
| 그중 HTML 파싱(`html.parser`) | 약 0.65초 | 약 33% | `feed`·`goahead`·`parse_starttag` |
| 그중 직렬화(`str(soup)`) | 약 0.39초 | 약 19% | `decode`·`_format_tag` |
| `ebooklib.write_epub` | 약 0.23초 | 약 12% | 챕터당 lxml 재파싱 포함 |
| 이력 배치 조회·그룹핑 | 40위권 밖 | 1% 미만 | 이미 배치화됨 |
| 합계 | 약 1.99초 | 100% | 기사 300건 기준, 기사당 약 6.6ms |

실규모(수십 건)에서는 CPU가 0.5초 안에 끝나므로 사용자가 체감하는 병목이 아니다.
진짜 벽시계 병목은 사이트별 순차 스크래핑과 기기별 업로드(25초 + 5초/MB 타임아웃)다.

## 3. 전환 후보 분석 (이득 순)

### 채택: 배치당 이력 스냅샷 3회 → 2회

사이트·합본 배치마다 `needs_sync_many` 1회 + `history_checks` 2회(그룹핑용·기록용)였다.
읽기와 업로드 사이에 이력 DB 쓰기가 없으므로 같은 배치는 스냅샷 하나로 충분하다.
`sync_pipeline.py`(개별·합본)와 `selected_sync.py`(개별·합본)의
기록용 재조회를 배치 스냅샷 재사용으로 바꿨다.
`INSERT OR REPLACE`가 멱등이라 다중 배치의 경계에서도 결과가 같다.
`test_per_site_batch_reads_history_snapshot_twice`로 횟수를 고정했다.
이득은 작지만(스냅샷 1회분) 락 점유까지 줄어들어 공짜에 가깝다.

### 기각: 파서 교체 (html.parser → lxml)

동일 입력으로 시간·출력 동등성을 비교했다. 큰 XML 1건은 17.00ms → 0.48ms였으나
작은 문서에서는 비슷하거나 느렸고(0.29ms → 0.41ms 등), 출력이 전부 달랐다.
불일치 1건이라도 EPUB 구조 계약을 깨뜨릴 수 있어 기대 이득이 불확실한 채로
동작 변경을 감수할 수 없다.

### 기각: sanitize 단일 패스 재작성

현재 4회 순회(드롭 태그·주석·html/body 래퍼·전체 속성 정제)를 1회로 합치면
순회분의 약 25%를 줄일 수 있다. 그러나 파싱 자체가 더 크고,
정제기는 보안 계약(script·이벤트·javascript: URL 제거)이라 재작성 위험이 이득을 넘는다.
실규모 절감액이 수십 ms라 손대지 않는다.

### 기각: 언어 전환 (일부 네이티브화)

CPU 구간이 전체 실행의 작은 조각이고 네트워크가 지배하므로,
네이티브 확장은 배포 복잡도(PyInstaller 동봉·서명·선택 의존성 정책)와 맞바꿀 이득이 없다.
`lxml`·`ebooklib` 안의 무거운 파싱은 이미 C로 돈다.

### 보류: 사이트별 스크래핑 병렬화 (벽시계 최대 이득 후보)

사이트 루프는 예외가 사이트 단위로 격리돼 있어 병렬화 요건을 갖췄다.
다만 로그 순서·진행률 콜백·취소 시점·외부 서버 부하가 달라지므로
별도 설계(순서 보장 로그, 사이트별 속도 제한, 취소 전파 계약) 없이는 손대지 않는다.
도입한다면 먼저 사이트 수·평균 수집 시간의 실측부터 한다.

## 4. 반영 목록

- `websync/pipeline/sync_pipeline.py`: 개별·합본 배치의 기록용 스냅샷을 배치 스냅샷 재사용으로 통일.
- `websync/pipeline/selected_sync.py`: 동일.
- `tests/test_pipeline_http_integration.py`: `test_per_site_batch_reads_history_snapshot_twice` 추가.
- 이전 최적화(일괄 조회·BEGIN 제거·대시보드 tail 읽기)는 각 테스트로 고정돼 있다.

## 5. 검증

- `tests/test_pipeline_http_integration.py`·`test_selected_sync.py`·
  `test_multi_pc_pipeline.py`·`test_multi_pc_history.py`·`test_digest_verdict.py` 44 passed.
- 최종 게이트: 전체 스위트 **854 passed, 34 skipped** (CI와 같은 `-W error::RuntimeWarning`),
  `ruff check`·`pyright`(0 errors)·`x3_websync.py --smoke` 통과.
