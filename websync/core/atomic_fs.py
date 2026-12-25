"""원자적 파일 교체를 위한 짧은 재시도 포함 replace (Windows 잠금 대응)."""

from __future__ import annotations

import os
import time

# Windows 는 대상 파일을 다른 핸들(읽기·백신·클라우드 동기화·동시 교체)이 잡고 있으면
# os.replace 를 ACCESS_DENIED(5) / SHARING_VIOLATION(32)으로 거부한다. 대기 합계 약 1.1초.
_LOCK_WINERRORS = (5, 32)
_REPLACE_ATTEMPTS = 10


def replace_with_retry(
    src: str | os.PathLike,
    dst: str | os.PathLike,
    *,
    attempts: int = _REPLACE_ATTEMPTS,
) -> None:
    """일시 파일 잠금(Windows WinError 5/32)에 대비해 교체를 재시도합니다."""
    total = max(1, attempts)
    delay = 0.01
    for attempt in range(1, total + 1):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            locked = getattr(exc, "winerror", None) in _LOCK_WINERRORS
            if not locked or attempt == total:
                raise
        time.sleep(delay)
        delay = min(delay * 2, 0.2)
