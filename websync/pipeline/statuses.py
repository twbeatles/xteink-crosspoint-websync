"""파이프라인 결과 status 문자열 중앙 정의.

per_site/digest/선택 동기화/EPUB-only/프리뷰 파이프라인과 GUI·대시보드가
공유하는 상태 값. 값 변경은 대시보드 `/api/status` 소비자와 GUI 상태
문구 매핑에 영향을 주므로 추가 시 PIPELINE_STATUSES에도 함께 등록한다.
"""

from __future__ import annotations

RUNNING = "running"
CANCELLED = "cancelled"
COMPLETED = "completed"
FAILED = "failed"
NO_SITES = "no_sites"
NO_TARGETS = "no_targets"
NO_NEW = "no_new"
ERRORS = "errors"
EMPTY_FETCH = "empty_fetch"
DB_ERROR = "db_error"
BACKUP_PULL_FAILED = "backup_pull_failed"
BACKUP_PUSH_FAILED = "backup_push_failed"

PIPELINE_STATUSES = frozenset(
    {
        RUNNING,
        CANCELLED,
        COMPLETED,
        FAILED,
        NO_SITES,
        NO_TARGETS,
        NO_NEW,
        ERRORS,
        EMPTY_FETCH,
        DB_ERROR,
        BACKUP_PULL_FAILED,
        BACKUP_PUSH_FAILED,
    }
)

__all__ = [
    "BACKUP_PULL_FAILED",
    "BACKUP_PUSH_FAILED",
    "CANCELLED",
    "COMPLETED",
    "DB_ERROR",
    "EMPTY_FETCH",
    "ERRORS",
    "FAILED",
    "NO_NEW",
    "NO_SITES",
    "NO_TARGETS",
    "PIPELINE_STATUSES",
    "RUNNING",
]
