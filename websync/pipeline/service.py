import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

from websync.backup.atomic_io import read_json_safe, write_json_atomic
from websync.backup.portable_cfg import get_portable_cfg
from websync.backup.service import BackupSyncError, BackupSyncService
from websync.config.manager import ConfigManager
from websync.core.logger import get_logger
from websync.core.paths import PROJECT_ROOT
from websync.core.process_lock import ProcessFileLock
from websync.db.history import SyncHistoryDb
from websync.epub.builder import EpubBuilder
from websync.i18n import t
from websync.pipeline.article_keys import article_sync_key
from websync.pipeline.epub_only import build_selected_epubs as run_build_selected_epubs
from websync.pipeline.news_retry import NewsRetryStore
from websync.pipeline.preview import preview_articles as run_preview_articles
from websync.pipeline.selected_sync import (
    sync_selected_articles as run_sync_selected_articles,
)
from websync.pipeline.statuses import (
    BACKUP_PULL_FAILED,
    BACKUP_PUSH_FAILED,
    CANCELLED,
    COMPLETED,
    FAILED,
    PIPELINE_STATUSES,
    RUNNING,
)
from websync.pipeline.sync_pipeline import run_sync_pipeline_locked
from websync.upload.uploader import X3Uploader

_SYNC_COUNTERS = ("site_count", "site_errors", "success_count", "partial_count")
_SYNC_ORIGINS = ("desktop", "cli", "dashboard")


def build_uploader_from_config(config: dict) -> X3Uploader:
    """설정 dict에서 업로더를 만든다. 본 파이프라인과 미리보기가 공유한다."""
    df = config.get("device_files") or {}
    return X3Uploader(
        x3_ip=config.get("x3_ip", "crosspoint.local"),
        devices=config.get("x3_devices", []),
        remote_dir=df.get("default_upload_path", "/"),
        primary_device_id=config.get("x3_primary_device_id", "") or "",
        primary_alias_ids=config.get("x3_primary_device_alias_ids") or [],
    )


class SyncService:
    """전체 동기화 비즈니스 로직 조율을 전담하는 파사드 (SOLID: SRP/DIP)."""

    _pipeline_lock = threading.Lock()
    _process_lock = ProcessFileLock()

    def __init__(
        self,
        config_manager: ConfigManager,
        *,
        db: SyncHistoryDb | None = None,
        logger: logging.Logger | None = None,
        process_lock: ProcessFileLock | None = None,
        sidecar_root: str | None = None,
        output_dir: str | None = None,
    ):
        """Optional storage dependencies are applied before any service I/O.

        Omitted dependencies retain the installed application's defaults.
        Isolated callers should supply a config manager, database, logger,
        process lock, sidecar root and output directory in their sandbox.
        """
        self.config_manager = config_manager
        config_path = getattr(config_manager, "config_path", None)
        local_root = sidecar_root or (
            os.path.dirname(config_path) if isinstance(config_path, (str, os.PathLike))
            else PROJECT_ROOT
        )
        self._recent_sync_path = os.path.join(local_root, "last_sync_result.json")
        self._news_retry = NewsRetryStore(os.path.join(local_root, "news_retry_jobs.json"))
        self._sidecar_root = sidecar_root
        self._output_dir = output_dir
        if process_lock is not None:
            self._process_lock = process_lock
        self.config = self.config_manager.load_config()
        self.db = db if db is not None else SyncHistoryDb()
        self.logger = logger if logger is not None else get_logger()
        self.backup_sync = BackupSyncService(self.config_manager, self.db, self.logger)
        self._last_pipeline_result: dict = {}
        self._result_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._job_active = threading.Event()
        self._job_state_lock = threading.Lock()
        self._shutting_down = False
        self._backup_push_timer: threading.Timer | None = None
        self._backup_timer_lock = threading.Lock()
        self._pipeline_thread: threading.Thread | None = None
        self._apply_config_to_components()
        # dist 등과 함께 둔 synced_posts.json / *설정백업*.json 이어받기
        self._import_local_sidecars_once()

    def _import_local_sidecars_once(self) -> None:
        """실행 폴더의 레거시 JSON 이력을 로컬 DB·사이트에 합집합 반영."""
        try:
            from websync.backup.local_import import import_local_sidecars

            result = import_local_sidecars(
                self.config_manager,
                self.db,
                root=self._sidecar_root,
                logger=self.logger,
            )
            if result.get("history_changed") or result.get("sites_changed"):
                self._reload_config()
                for msg in result.get("messages") or []:
                    self.logger.info(f"[portable] {msg}")
        except Exception as e:
            self.logger.warning(t("pipeline.backup.sidecar_skip", error=e))

    def _apply_config_to_components(self):
        self.epub_builder = EpubBuilder(
            output_dir=(
                self._output_dir
                if self._output_dir is not None
                else self.config_manager.get_resolved_output_dir(self.config)
            ),
            font_family=self.config.get("font_family", "serif"),
            font_size=self.config.get("font_size", 16),
            line_height=self.config.get("line_height", 1.7),
            epub_theme=self.config.get("epub_theme", "default"),
            epub_custom_css=self.config.get("epub_custom_css", ""),
            logger=self.logger,
        )
        self.uploader = build_uploader_from_config(self.config)

    def is_pipeline_running(self) -> bool:
        if self._pipeline_lock.locked() or self._process_lock.held:
            return True
        return self._process_lock.is_held_by_other()

    def get_last_pipeline_result(self) -> dict:
        with self._result_lock:
            return dict(self._last_pipeline_result)

    def get_recent_sync_result(self) -> dict:
        """Read the last accepted full sync, including runs from another process."""
        result = read_json_safe(self._recent_sync_path)
        if not isinstance(result, dict) or result.get("version") != 1:
            return {}
        status, origin = result.get("status"), result.get("origin")
        if not isinstance(status, str) or status not in PIPELINE_STATUSES - {RUNNING}:
            return {}
        if origin not in _SYNC_ORIGINS:
            return {}
        try:
            times = {
                key: datetime.fromisoformat(result[key]).astimezone(timezone.utc).isoformat()
                for key in ("started_at", "finished_at")
            }
        except (KeyError, ValueError, TypeError, OSError, OverflowError):
            return {}
        return {
            **times,
            "origin": origin,
            "status": status,
            "success": result.get("success") is True,
            "partial": result.get("partial") is True,
            **{
                key: result[key]
                for key in _SYNC_COUNTERS
                if type(result.get(key)) is int and result[key] >= 0
            },
        }

    def _save_recent_sync_result(self, origin: str, started_at: str) -> None:
        result = self.get_last_pipeline_result()
        status = result.get("status")
        if not isinstance(status, str) or status not in PIPELINE_STATUSES - {RUNNING}:
            return
        summary = {
            "version": 1,
            "origin": origin,
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "success": result.get("success") is True,
            "partial": bool(
                result.get("partial_count")
                or result.get("digest_partial")
                or (
                    (result.get("digest_success") or result.get("success_count"))
                    and result.get("site_errors")
                )
                or 0 < result.get("success_count", 0) < result.get("actual_work_sites", 0)
            ),
            **{key: result[key] for key in _SYNC_COUNTERS if key in result},
        }
        try:
            write_json_atomic(self._recent_sync_path, summary)
        except OSError as error:
            self.logger.warning(t("pipeline.recent_save_failed", error=error))

    def set_last_pipeline_result(self, result: dict) -> None:
        """마지막 파이프라인 결과를 스레드 안전하게 교체 (내부 복사본 보관).

        파이프라인 모듈(sync_pipeline 등)은 덕타이핑 계약상
        ``service._last_pipeline_result`` 속성에 직접 대입한다.
        모든 기록 경로는 재바인딩만 하고 제자리 변경을 하지 않으므로,
        locked copy는 항상 일관된 스냅샷이다.
        """
        with self._result_lock:
            self._last_pipeline_result = dict(result)

    def request_cancel(self) -> None:
        """실행 중인 파이프라인에 취소 요청 (사이트 경계에서 중단)."""
        self._cancel_event.set()

    def attach_pipeline_thread(self, thread: threading.Thread) -> None:
        """GUI 등 외부에서 기동한 파이프라인 스레드를 종료 대기에 등록합니다."""
        self._pipeline_thread = thread

    def shutdown_pipeline(self, timeout: float = 5.0) -> bool:
        """취소를 요청하고 워커·락이 풀릴 때까지 최대 timeout 초 대기합니다."""
        self.request_cancel()
        deadline = time.monotonic() + max(0.0, float(timeout))
        thread = self._pipeline_thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=max(0.0, deadline - time.monotonic()))
        while self._job_active.is_set() and time.monotonic() < deadline:
            time.sleep(0.05)
        return not self._job_active.is_set() and not (thread and thread.is_alive())

    def prepare_shutdown(self) -> None:
        """Reject new local jobs while accepted work drains."""
        with self._job_state_lock:
            self._shutting_down = True
            self.request_cancel()

    def clear_cancel(self) -> None:
        self._cancel_event.clear()

    def is_cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    def _reload_config(self):
        """최신 설정을 리로드하고 서비스 컴포넌트에 반영"""
        self.config = self.config_manager.load_config()
        self._apply_config_to_components()

    def _backup_cfg(self) -> dict:
        from websync.backup.portable_cfg import get_portable_cfg

        if not isinstance(self.config, dict):
            self._reload_config()
        return get_portable_cfg(self.config if isinstance(self.config, dict) else {})

    def maybe_backup_pull(
        self,
        *,
        force: bool = False,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> dict:
        """시작/파이프라인 전 공유 데이터 폴더 → 로컬 캐시 가져오기."""
        self._reload_config()
        bs = self._backup_cfg()
        if not force and not (
            bs.get("enabled") and bs.get("auto_import_on_start", True)
        ):
            return {
                "ok": True,
                "skipped": True,
                "message": t("pipeline.backup.auto_import_off"),
            }
        if not self.backup_sync.is_configured() and not force:
            return {
                "ok": True,
                "skipped": True,
                "message": t("pipeline.backup.folder_unset"),
            }
        result = self.backup_sync.pull(force=force)
        self._reload_config()
        msg = result.get("message") or ""
        if msg and not result.get("skipped"):
            self.logger.info(f"[portable] pull: {msg}")
            if log_callback:
                log_callback(t("pipeline.backup.pull_log", msg=msg))
        return result

    def maybe_backup_push(
        self,
        *,
        force: bool = False,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> dict:
        """파이프라인/사이트 변경 후 로컬 → 공유 데이터 폴더 내보내기."""
        self._reload_config()
        bs = self._backup_cfg()
        if not force and not (bs.get("enabled") and bs.get("auto_export", True)):
            return {
                "ok": True,
                "skipped": True,
                "message": t("pipeline.backup.auto_export_off"),
            }
        if not self.backup_sync.is_configured() and not force:
            return {
                "ok": True,
                "skipped": True,
                "message": t("pipeline.backup.folder_unset"),
            }
        result = self.backup_sync.push(force=force)
        self._reload_config()
        msg = result.get("message") or ""
        if msg and not result.get("skipped"):
            self.logger.info(f"[portable] push: {msg}")
            if log_callback:
                log_callback(t("pipeline.backup.push_log", msg=msg))
        return result

    def schedule_backup_push(self, delay: float = 1.5) -> None:
        """사이트 저장 등 연속 변경 시 디바운스 후 push."""
        bs = self._backup_cfg()
        if not (bs.get("enabled") and bs.get("auto_export", True)):
            return
        if not self.backup_sync.is_configured():
            return

        def _fire():
            try:
                self.maybe_backup_push()
            except Exception as e:
                self.logger.warning(t("pipeline.backup.schedule_fail", error=e))

        with self._backup_timer_lock:
            if self._backup_push_timer is not None:
                try:
                    self._backup_push_timer.cancel()
                except Exception:
                    pass
            timer = threading.Timer(delay, _fire)
            timer.daemon = True
            self._backup_push_timer = timer
            timer.start()

    def flush_backup_push(self) -> None:
        """대기 중인 백업 push 타이머가 있다면 캔슬하고 즉시 동기 실행 (종료/클린업용)."""
        with self._backup_timer_lock:
            if self._backup_push_timer is not None:
                try:
                    self._backup_push_timer.cancel()
                except Exception:
                    pass
                self._backup_push_timer = None
                try:
                    self.maybe_backup_push(force=True)
                except Exception as e:
                    self.logger.warning(t("pipeline.backup.flush_fail", error=e))

    def run_backup_sync_now(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> dict:
        """수동 양방향 공유 데이터 동기화."""
        result = self.backup_sync.sync_now()
        self._reload_config()
        msg_parts = []
        pull = result.get("pull") or {}
        push = result.get("push") or {}
        if pull.get("message"):
            msg_parts.append(t("pipeline.backup.pull_part", msg=pull["message"]))
        if push.get("message"):
            msg_parts.append(t("pipeline.backup.push_part", msg=push["message"]))
        msg = " | ".join(msg_parts) if msg_parts else result.get("message", "")
        if msg:
            self.logger.info(f"[portable] sync_now: {msg}")
            if log_callback:
                log_callback(t("pipeline.backup.sync_log", msg=msg))
        return result

    @staticmethod
    def _article_sync_key(article: dict, site_name: str, base_url: str) -> str:
        return article_sync_key(article, site_name, base_url)

    def _try_acquire_pipeline_locks(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """파이프라인 스레드·프로세스 락을 비차단 획득. 실패 시 False."""
        if self._shutting_down:
            return False
        if not self._pipeline_lock.acquire(blocking=False):
            msg = t("pipeline.lock.already_running")
            self.logger.warning(msg)
            if log_callback:
                log_callback(msg)
            else:
                print(msg)
            return False

        if not self._process_lock.acquire(blocking=False):
            self._pipeline_lock.release()
            msg = t("pipeline.lock.other_process")
            self.logger.warning(msg)
            if log_callback:
                log_callback(msg)
            else:
                print(msg)
            return False
        # Only accepted work gets a fresh cancellation scope. A rejected busy
        # request must never clear the running job's cancellation.
        with self._job_state_lock:
            if self._shutting_down:
                self._process_lock.release()
                self._pipeline_lock.release()
                return False
            self.clear_cancel()
            self._job_active.set()
            self.set_last_pipeline_result({"status": RUNNING, "success": False})
        return True

    def _release_pipeline_locks(self) -> None:
        try:
            self._process_lock.release()
        finally:
            self._job_active.clear()
            self._pipeline_lock.release()

    def record_job_failure(self, error: Exception) -> None:
        self.set_last_pipeline_result(
            {
                "status": FAILED,
                "success": False,
                "message": str(error),
            }
        )

    def _run_pipeline_body(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """락 보유 전제 하에 pull → 동기화 → push 실행."""
        pull_result = self.maybe_backup_pull(log_callback=log_callback)
        if pull_result.get("ok") is False:
            self.set_last_pipeline_result(
                {
                    "status": BACKUP_PULL_FAILED,
                    "success": False,
                    "message": pull_result.get("message", ""),
                }
            )
            return False
        # marked: 이번 실행이 기록한 이력 수. 전송 성공+마킹 뒤 push 전에
        # 취소·종료·예외가 끼어도 기록분은 공유 폴더에 best-effort로 내보낸다
        # (ISSUE-002; 선택 동기화의 _push_after_selected_sync와 대칭).
        # 진행 중 POST를 강제 종료하지는 않는다.
        state = {"marked": 0}
        try:
            ok = self._run_sync_pipeline_locked(
                log_callback, progress_callback, state=state
            )
        except Exception:
            if state.get("marked", 0) > 0:
                try:
                    self.maybe_backup_push(log_callback=log_callback)
                except Exception as push_error:
                    self.logger.warning(
                        t("pipeline.backup.flush_fail", error=push_error)
                    )
            raise
        return self._push_after_full_sync(ok, log_callback)

    def _push_after_full_sync(self, ok: bool, log_callback) -> bool:
        """동기화 뒤 공유 폴더 push. 선택 동기화와 동일한 취소 보존 규칙."""
        previous = self.get_last_pipeline_result()
        # 취소 상태는 사용자가 본 결과이므로 push 실패로 덮어쓰지 않는다.
        status = (
            previous.get("status")
            if previous.get("status") == CANCELLED
            else BACKUP_PUSH_FAILED
        )
        try:
            push_result = self.maybe_backup_push(log_callback=log_callback)
        except Exception as e:
            self.logger.warning(t("pipeline.backup.flush_fail", error=e))
            self.set_last_pipeline_result(
                {
                    **previous,
                    "status": status,
                    "success": False,
                    "message": str(e),
                }
            )
            return False
        if push_result.get("ok") is False:
            self.set_last_pipeline_result(
                {
                    **previous,
                    "status": status,
                    "success": False,
                    "backup_push": push_result,
                }
            )
            return False
        return ok

    def begin_sync_pipeline_async(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """락을 선점한 뒤 백그라운드에서 파이프라인을 시작한다.

        Returns:
            True: 백그라운드 기동 수락 / False: 이미 실행 중 등으로 거부
        """
        if not self._try_acquire_pipeline_locks(log_callback):
            return False

        def _run():
            try:
                self._execute_full_sync("dashboard", log_callback, progress_callback)
            except Exception as e:
                self.logger.exception(t("pipeline.bg_sync_fail_log", error=e))
                if log_callback:
                    try:
                        log_callback(t("pipeline.bg_sync_fail", error=e))
                    except Exception:
                        pass
            finally:
                self._release_pipeline_locks()

        thread = threading.Thread(target=_run, daemon=True)
        self._pipeline_thread = thread
        try:
            thread.start()
        except Exception as error:
            self.record_job_failure(error)
            self._release_pipeline_locks()
            raise
        return True

    def run_sync_pipeline(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        *,
        origin: str = "desktop",
    ) -> bool:
        """
        동기화 파이프라인 실행 (호출 스레드에서 동기 실행).
        Returns:
            bool: True이면 성공 또는 신규 기사 없음 / False이면 오류 또는 이미 실행 중
        """
        if not self._try_acquire_pipeline_locks(log_callback):
            return False

        try:
            return self._execute_full_sync(origin, log_callback, progress_callback)
        finally:
            self._release_pipeline_locks()

    def _execute_full_sync(self, origin: str, log_callback, progress_callback) -> bool:
        started_at = datetime.now(timezone.utc).isoformat()
        try:
            ok = self._run_pipeline_body(log_callback, progress_callback)
        except Exception as error:
            self.record_job_failure(error)
            self._save_recent_sync_result(origin, started_at)
            raise
        self._save_recent_sync_result(origin, started_at)
        return ok

    def _run_sync_pipeline_locked(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        state: Optional[dict] = None,
    ) -> bool:
        return run_sync_pipeline_locked(self, log_callback, progress_callback, state)

    def remember_failed_news_epub(
        self, path, articles, batch_ips, result, targets, remote_dir, history_mode
    ) -> None:
        failed = [
            target for target in targets
            if target["ip"] in batch_ips and result.get(target["ip"]) is not True
        ]
        try:
            self._news_retry.remember(path, articles, failed, remote_dir, history_mode)
        except (OSError, ValueError) as error:
            self.logger.warning(t("pipeline.news_retry_save_failed", error=error))

    def retry_news_epubs(self, log_callback=None) -> dict | None:
        if not self._try_acquire_pipeline_locks(log_callback):
            return None
        try:
            self._reload_config()
            if not self.config.get("experimental_news_retry"):
                raise ValueError(t("pipeline.news_retry_disabled"))
            pull = self.maybe_backup_pull(log_callback=log_callback)
            if pull.get("ok") is False:
                raise BackupSyncError(pull.get("message") or t("pipeline.news_retry_pull_failed"))
            self._reload_config()
            if not self.config.get("experimental_news_retry"):
                raise ValueError(t("pipeline.news_retry_disabled"))
            mode = get_portable_cfg(self.config).get("history_mode", "per_device")
            try:
                summary = self._news_retry.retry(self, mode)
            except Exception:
                try:
                    self.maybe_backup_push(log_callback=log_callback)
                except Exception as error:
                    self.logger.warning(t("pipeline.backup.flush_fail", error=error))
                raise
            cancelled = self.is_cancel_requested()
            self.set_last_pipeline_result({
                "status": CANCELLED if cancelled else COMPLETED,
                "success": not summary["blocked"] and not cancelled,
            })
            ok = self._push_after_full_sync(
                not summary["blocked"] and not cancelled, log_callback
            )
            result = self.get_last_pipeline_result()
            return {
                **summary, "success": ok, "cancelled": cancelled,
                "backup_failed": result["status"] == BACKUP_PUSH_FAILED
                or "backup_push" in result or "message" in result,
            }
        except Exception as error:
            self.record_job_failure(error)
            raise
        finally:
            self._release_pipeline_locks()

    def preview_articles(
        self,
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        *,
        result_callback: Callable[[dict], None] | None = None,
    ) -> list[dict]:
        return run_preview_articles(
            self, log_callback, progress_callback, result_callback=result_callback
        )

    def sync_selected_articles(
        self,
        selected_articles: list[dict],
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        return run_sync_selected_articles(
            self, selected_articles, log_callback, progress_callback
        )

    def build_selected_epubs(
        self,
        selected_articles: list[dict],
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> list[str]:
        """선택 기사로 EPUB 만 생성 (전송·이력 기록 없음)."""
        return run_build_selected_epubs(
            self, selected_articles, log_callback, progress_callback
        )
