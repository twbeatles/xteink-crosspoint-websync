import argparse
import os
import sys
from datetime import datetime


# 윈도우 pythonw.exe 구동 시 sys.stdout / sys.stderr 가 None 이 되는 현상 대처
class NullWriter:
    def write(self, s):
        pass

    def flush(self):
        pass


if sys.stdout is None:
    sys.stdout = NullWriter()
if sys.stderr is None:
    sys.stderr = NullWriter()

# 윈도우 콘솔 UnicodeEncodeError 방지를 위한 UTF-8 설정
if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

from websync.core.frozen_cleanup import register_frozen_cleanup

# 종료 훅은 LIFO로 실행되므로 다른 모듈보다 먼저 등록해 맨 마지막에 실행되게 한다.
register_frozen_cleanup()

from websync import __version__
from websync.cli.update_apply import handle_apply_update as _handle_apply_update
from websync.config.exceptions import ConfigLoadError
from websync.config.manager import ConfigManager
from websync.core.instance_lock import (
    acquire_instance_lock,
    release_instance_lock,
)
from websync.core.logger import get_logger
from websync.core.smoke import SMOKE_MODULES, run_smoke_check  # noqa: F401 # re-export (tests/test_updater_cli.py imports from x3_websync)
from websync.gui.app import SyncAppGui
from websync.pipeline.service import SyncService


def _staging_block_target(args) -> str | None:
    """스테이징 복사본 직접 실행이면 안내할 원본 경로를, 아니면 None을 반환."""
    if not getattr(sys, "frozen", False):
        return None
    if getattr(args, "apply_update", False):
        return None
    try:
        from websync.core.update.installer import (
            find_update_target_for_staging,
            is_running_from_staging,
        )
    except Exception:
        return None
    try:
        if not is_running_from_staging():
            return None
        target = find_update_target_for_staging()
        if target is not None:
            return str(target)
        return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
    except Exception:
        return None


def main():
    from websync.i18n import detect_system_language, init_from_config, init_i18n, t

    init_i18n(detect_system_language())
    parser = argparse.ArgumentParser(description=t("cli.description"))
    parser.add_argument(
        "--sync",
        action="store_true",
        help=t("cli.help.sync"),
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help=t("cli.help.smoke"),
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"Xteink X3 WebSync v{__version__}",
    )
    parser.add_argument(
        "--check-update",
        action="store_true",
        help=t("cli.help.check_update"),
    )
    # 업데이터 헬퍼 전용 인자
    parser.add_argument(
        "--recover-config", metavar="JSON", help=t("cli.help.recover_config")
    )
    parser.add_argument("--apply-update", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--update-target", help=argparse.SUPPRESS)
    parser.add_argument("--update-staged", help=argparse.SUPPRESS)
    parser.add_argument("--update-backup", help=argparse.SUPPRESS)
    parser.add_argument(
        "--update-parent-pid", type=int, default=0, help=argparse.SUPPRESS
    )
    parser.add_argument("--update-expected-sha256", help=argparse.SUPPRESS)
    parser.add_argument("--update-expected-size", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--update-result-file", help=argparse.SUPPRESS)

    args = parser.parse_args()

    # 0. 스테이징 복사본 직접 실행 가드 (frozen 전용)
    blocked_target = _staging_block_target(args)
    if blocked_target is not None:
        try:
            import tkinter as _tk
            from tkinter import messagebox as _mb

            from websync.gui.dpi import enable_dpi_awareness

            enable_dpi_awareness()
            _root = _tk.Tk()
            _root.withdraw()
            _mb.showerror(
                t("cli.staging_exe_blocked_title"),
                t("cli.staging_exe_blocked", target=blocked_target),
            )
            _root.destroy()
        except Exception:
            pass
        print(t("cli.staging_exe_blocked", target=blocked_target))
        sys.exit(1)

    # 1. 스모크 체크
    if args.smoke:
        sys.exit(run_smoke_check())

    # 2. 업데이터 헬퍼 실행
    if args.apply_update:
        sys.exit(_handle_apply_update(args))

    # 3. 업데이트 확인 CLI
    if args.check_update:
        from websync.core.update_service import UpdateService

        service = UpdateService()
        try:
            manifest = service.check_for_update()
            if manifest:
                print(
                    t(
                        "cli.update_available",
                        version=manifest.version,
                        current=__version__,
                    )
                )
                print(t("cli.update_url", url=manifest.artifact_url))
                sys.exit(0)
            else:
                print(t("cli.up_to_date", version=__version__))
                sys.exit(0)
        except Exception as exc:
            print(t("cli.update_check_failed", error=exc))
            sys.exit(1)

    # GUI만 단일 인스턴스 락 — --sync는 프로세스 파일 락(SyncService)으로 직렬화
    gui_lock_acquired = False
    if not args.sync:
        if not acquire_instance_lock():
            print(t("cli.gui_already_running", now=datetime.now()))
            sys.exit(1)
        gui_lock_acquired = True

    try:
        logger = get_logger()
        logger.info("=" * 60)
        logger.info(
            f"X3 WebSync 시작 (PID: {os.getpid()}, mode={'sync' if args.sync else 'gui'})"
        )

        try:
            config_manager = ConfigManager()
            if args.recover_config:
                preserved = config_manager.restore_config(args.recover_config)
                print(t("config.recovery_done", path=preserved or ""))
                sys.exit(0)
            try:
                loaded_config = config_manager.load_config()
            except ConfigLoadError as error:
                if args.sync:
                    raise
                from websync.gui.config_recovery import offer_config_recovery

                if not offer_config_recovery(config_manager, error):
                    sys.exit(1)
                loaded_config = config_manager.load_config()
            init_from_config(loaded_config)
            service = SyncService(config_manager)
        except Exception as e:
            print(t("cli.config_load_failed", now=datetime.now(), error=e))
            sys.exit(1)

        if args.sync:
            print(t("cli.sync_start", now=datetime.now()))
            success = service.run_sync_pipeline(origin="cli")
            print(t("cli.sync_end", now=datetime.now(), result=success))
            sys.exit(0 if success else 1)
        else:
            app = SyncAppGui(service)
            app.run()
    finally:
        if gui_lock_acquired:
            release_instance_lock()


if __name__ == "__main__":
    main()
