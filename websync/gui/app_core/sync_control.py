from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import messagebox

from websync.i18n import t
from websync.pipeline.statuses import (
    BACKUP_PULL_FAILED,
    BACKUP_PUSH_FAILED,
    CANCELLED,
    COMPLETED,
    DB_ERROR,
    EMPTY_FETCH,
    ERRORS,
    FAILED,
    NO_NEW,
    NO_SITES,
    NO_TARGETS,
)


class AppSyncControlMixin:
    def _make_background_thread(self, target, *, kwargs=None, name=None, daemon=True):
        """Create a tracked GUI worker that unregisters itself on completion."""
        holder = {}

        def tracked_target():
            try:
                target(**(kwargs or {}))
            finally:
                thread = holder.get("thread")
                lock = getattr(self, "_background_threads_lock", None)
                threads = getattr(self, "_background_threads", None)
                if thread is not None and lock is not None and threads is not None:
                    with lock:
                        threads.discard(thread)

        worker = threading.Thread(target=tracked_target, name=name, daemon=daemon)
        holder["thread"] = worker
        with self._background_threads_lock:
            self._background_threads.add(worker)
        return worker

    def _start_background_task(self, target, *, kwargs=None, name=None, daemon=True):
        if getattr(self, "_closing", False):
            raise RuntimeError("Application is shutting down")
        worker = self._make_background_thread(
            target, kwargs=kwargs, name=name, daemon=daemon
        )
        worker.start()
        return worker

    def _start_pipeline_ui_task(self, task, *, name, on_success):
        """Run a pipeline worker and always restore the GUI after it finishes."""
        if getattr(self, "_closing", False):
            return None

        def run():
            error = None
            try:
                task()
            except Exception as exc:
                error = str(exc)
                self.service.logger.exception(t("pipeline.bg_sync_fail_log", error=exc))
            finally:
                callback = (
                    on_success
                    if error is None
                    else lambda message=error: self._pipeline_failed_ui(message)
                )
                try:
                    if not getattr(self, "_closing", False):
                        self.root.after(0, callback)
                except (tk.TclError, RuntimeError):
                    pass  # The window has already closed.

        worker = self._make_background_thread(run, name=name)
        self.service.attach_pipeline_thread(worker)
        worker.start()
        return worker

    def _pipeline_failed_ui(self, error: str) -> None:
        try:
            if not self.root.winfo_exists():
                return
            self._set_sync_ui_busy(False)
            self._reset_progress()
            message = t("pipeline.bg_sync_fail", error=error)
            self._set_status(t("gui.bottom.status_failed"), "error")
            self._log_message(message)
            messagebox.showerror(t("dialog.error"), message, parent=self.root)
        except tk.TclError:
            return

    def _wait_for_background_tasks(self, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + max(0.0, timeout)
        current = threading.current_thread()
        while True:
            with self._background_threads_lock:
                workers = [
                    worker
                    for worker in self._background_threads
                    if worker is not current and worker.is_alive()
                ]
            if not workers:
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            workers[0].join(min(0.2, remaining))

    def _set_status(self, text: str, kind: str = "idle") -> None:
        """하단 상태 줄 갱신 (busy / ok / warn / error / idle)."""
        bar = getattr(self, "bottom_bar", None)
        if bar is not None and hasattr(bar, "set_status"):
            bar.set_status(text, kind)

    def _reset_progress(self) -> None:
        bar = getattr(self, "bottom_bar", None)
        if bar is None:
            return
        if hasattr(bar, "reset_progress"):
            bar.reset_progress()
            return
        progress = getattr(bar, "progress_bar", None)
        if hasattr(progress, "set"):
            progress.set(0)
        elif progress is not None:
            progress["value"] = 0

    def _request_sync_cancel(self):
        if hasattr(self, "service") and self.service:
            self.service.request_cancel()
            self._log_message(t("gui.app.cancel_requested"))
            self._set_status(t("gui.bottom.status_cancelling"), "warn")

    def _has_enabled_sites(self) -> bool:
        sites = (self.service.config or {}).get("sites") or []
        return any(s.get("enabled", True) for s in sites if isinstance(s, dict))

    def _ensure_sites_ready(self) -> bool:
        """활성 소스가 없으면 안내하고 소스 추가로 유도한다."""
        if self._has_enabled_sites():
            return True
        has_any = bool((self.service.config or {}).get("sites"))
        key = "gui.app.no_enabled_sites" if has_any else "gui.app.no_sites_yet"
        self._show_tab(0)
        if messagebox.askyesno(t("dialog.info"), t(key), parent=self.root):
            if has_any:
                self.tab_sync.focus_site_list()
            else:
                self.tab_sync._add_site_popup()
        return False

    def _show_tab(self, index: int) -> None:
        try:
            names = list(getattr(self.tabview, "_name_list", []))
            if 0 <= index < len(names):
                self.tabview.set(names[index])
        except Exception:
            pass

    def _run_immediate_sync(self):
        if not self._ensure_sites_ready():
            return
        if not self._save_ui_settings():
            return
        self._set_sync_ui_busy(True)
        self._reset_progress()
        self._set_status(t("gui.bottom.status_syncing"), "busy")
        self._log_message(t("gui.app.sync_requested"))

        def run():
            self.service.run_sync_pipeline(
                log_callback=self._make_log_callback(),
                progress_callback=self._make_progress_callback(),
            )

        self._start_pipeline_ui_task(
            run, name="sync-pipeline", on_success=self._sync_finished_ui
        )

    def _describe_last_result(self) -> tuple[str, str]:
        """마지막 파이프라인 결과를 (상태 문구, 종류)로 변환."""
        try:
            result = self.service.get_last_pipeline_result() or {}
        except Exception:
            result = {}
        status = result.get("status") or ""
        stamp = time.strftime("%H:%M")
        if status == NO_NEW:
            return t("gui.bottom.result_no_new", time=stamp), "ok"
        if status == COMPLETED:
            if result.get("success"):
                return t("gui.bottom.result_ok", time=stamp), "ok"
            return t("gui.bottom.result_partial", time=stamp), "warn"
        if status == CANCELLED:
            return t("gui.bottom.result_cancelled", time=stamp), "warn"
        if status == NO_TARGETS:
            return t("gui.bottom.result_no_targets"), "error"
        if status == NO_SITES:
            return t("gui.bottom.result_no_sites"), "warn"
        if status in (
            ERRORS,
            EMPTY_FETCH,
            DB_ERROR,
            BACKUP_PULL_FAILED,
            BACKUP_PUSH_FAILED,
            FAILED,
        ):
            return t("gui.bottom.result_error", time=stamp), "error"
        return t("gui.bottom.result_done", time=stamp), "ok"

    def _failed_sync_dialog_text(self, result: dict) -> str | None:
        """실패 안내 대화상자 본문. 안내가 필요 없으면 None (Tk 없이 테스트 가능)."""
        result = result or {}
        failed = [s for s in (result.get("failed_sites") or []) if str(s).strip()]
        status = result.get("status") or ""
        site_errors = 0
        try:
            site_errors = int(result.get("site_errors") or 0)
        except (TypeError, ValueError):
            site_errors = 0
        needs_dialog = bool(failed) or status in (
            ERRORS,
            DB_ERROR,
            FAILED,
        )
        if not needs_dialog and not (
            status == COMPLETED
            and result.get("success") is False
            and site_errors > 0
        ):
            return None
        parts = []
        if failed:
            sites = "\n".join(f"• {s}" for s in failed)
            parts.append(t("gui.sync.failed_list", sites=sites))
        parts.append(t("gui.sync.failed_hint"))
        parts.append(t("gui.sync.failed_retry"))
        return "\n\n".join(parts)

    def _sync_finished_ui(self):
        try:
            if not self.root.winfo_exists():
                return
            self._reset_progress()
            self._set_sync_ui_busy(False)
            self._log_message(t("gui.app.sync_finished"))
            text, kind = self._describe_last_result()
            self._set_status(text, kind)
            self.tab_history._refresh_history()
            try:
                result = self.service.get_last_pipeline_result() or {}
            except Exception:
                result = {}
            dialog_text = self._failed_sites_dialog_text(result)
            if dialog_text and messagebox.askyesno(
                t("gui.sync.failed_title"), dialog_text, parent=self.root
            ):
                self._run_immediate_sync()
        except tk.TclError:
            return

    # ------------------------------------------------------------------
    # 종료 처리
    # ------------------------------------------------------------------

    def _on_close(self, after_drain=None):
        """종료 drain. after_drain은 drain 완료 후 Tk destroy 직전에 메인 스레드에서 호출된다."""
        if getattr(self, "_closing", False):
            return
        self._closing = True
        self._set_status(t("gui.app.shutdown_waiting"), "warn")
        self.service.prepare_shutdown()
        finished = threading.Event()

        def drain():
            try:
                for attr in ("_opds_server", "_web_dashboard", "_calibre_watcher"):
                    component = getattr(self, attr, None)
                    if component:
                        try:
                            component.stop()
                        except Exception:
                            self.service.logger.exception(
                                "Shutdown component failed: %s", attr
                            )
                try:
                    self.tab_settings._stop_watch_worker(wait_timeout=0)
                except Exception:
                    self.service.logger.exception("Watch shutdown failed")
                # Keep Tk alive so workers can finish their queued UI callbacks.
                while not self.service.shutdown_pipeline(timeout=0.25):
                    pass
                while True:
                    self._wait_for_background_tasks(timeout=0.25)
                    with self._background_threads_lock:
                        if not any(t.is_alive() for t in self._background_threads):
                            break
                self.service.flush_backup_push()
            finally:
                finished.set()

        def poll():
            if finished.is_set():
                if after_drain is not None:
                    try:
                        after_drain()
                    except Exception as error:
                        self.service.logger.exception("Post-shutdown action failed")
                        try:
                            messagebox.showerror(t("dialog.error"), str(error))
                        except Exception:
                            pass
                self.root.destroy()
            else:
                self._set_status(t("gui.app.shutdown_waiting"), "warn")
                self.root.after(50, poll)

        self._close_thread = threading.Thread(
            target=drain, name="app-shutdown", daemon=False
        )
        self._close_thread.start()
        self.root.after(50, poll)

    def run(self):
        self.root.mainloop()
