"""one-file 종료 정리: DLL이 잠겨 PyInstaller 임시 폴더가 남는 문제를 막는다.

Windows가 종료된 앱의 DLL을 한동안 이미지로 매핑해 두면(백신 검사, ARM64의 x64 변환)
부트로더가 `_MEI…` 폴더를 지우지 못하고 "Failed to remove temporary directory" 창을
띄운다. 매핑된 파일은 지울 수 없지만 옮길 수는 있으므로, 종료 직전에 같은 볼륨의
정리용 폴더로 옮긴다. 옮긴 파일은 다음 실행이 끝날 때 지운다.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

TRASH_DIR_NAME = "x3_websync_cleanup"
# 방금 만든 폴더는 아직 종료 중인 다른 인스턴스의 것일 수 있다.
TRASH_MIN_AGE_SECONDS = 60


def purge_trash(trash_root: Path, *, now: float | None = None) -> None:
    """이전 실행이 옮겨 둔 파일을 지운다. 아직 잠긴 파일은 다음 실행으로 미룬다."""
    current = time.time() if now is None else now
    try:
        entries = list(trash_root.iterdir())
    except OSError:
        return
    for entry in entries:
        try:
            if entry.is_symlink() or not entry.is_dir():
                continue
            if current - entry.stat().st_mtime < TRASH_MIN_AGE_SECONDS:
                continue
        except OSError:
            continue
        shutil.rmtree(entry, ignore_errors=True)


def relocate_binaries(bundle_dir: Path, trash_root: Path) -> int:
    """번들 폴더의 DLL/PYD를 trash_root 아래로 옮기고 개수를 반환한다."""
    destination = trash_root / uuid.uuid4().hex
    moved = 0
    for folder, _subdirs, names in os.walk(bundle_dir):
        for name in names:
            if not name.lower().endswith((".dll", ".pyd")):
                continue
            try:
                destination.mkdir(parents=True, exist_ok=True)
                os.replace(os.path.join(folder, name), destination / f"{moved}_{name}")
                moved += 1
            except OSError:
                continue  # 옮기지 못한 파일은 부트로더의 재시도에 맡긴다
    return moved


def _release_bundle_dir(bundle_dir: str) -> None:
    try:
        trash_root = Path(tempfile.gettempdir()) / TRASH_DIR_NAME
        purge_trash(trash_root)
        relocate_binaries(Path(bundle_dir), trash_root)
    except Exception:
        pass  # 정리 실패가 종료 코드를 바꾸면 안 된다


def register_frozen_cleanup() -> bool:
    """Windows one-file 빌드에서만 종료 훅을 건다. atexit은 LIFO라 가장 먼저 등록해야 한다."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle or not os.path.basename(bundle).startswith("_MEI"):
        return False
    atexit.register(_release_bundle_dir, bundle)
    return True
