from __future__ import annotations

import copy
import sys
from tkinter import messagebox

from websync.db.history import format_synced_at_local
from websync.i18n import t
from websync.pipeline.statuses import (
    BACKUP_PULL_FAILED,
    BACKUP_PUSH_FAILED,
    CANCELLED,
    DB_ERROR,
    NO_NEW,
)


class SyncScheduleMixin:
    def _retry_stored_news(self):
        title = t("pipeline.news_retry_button")
        if self.app._sync_busy or self.service.is_pipeline_running():
            self.app._set_status(t("pipeline.news_retry_busy"), "warn")
            return
        if not messagebox.askyesno(
            title, t("pipeline.news_retry_confirm"), default=messagebox.NO
        ):
            return
        result = None

        def run():
            nonlocal result
            result = self.service.retry_news_epubs(self.app._make_log_callback())

        def done():
            self.app._set_sync_ui_busy(False)
            if result is None:
                self.app._set_status(t("pipeline.news_retry_busy"), "warn")
                return
            text = t("pipeline.news_retry_summary", **result)
            if result["blocked"]:
                text += "\n" + t("pipeline.news_retry_blocked")
            if result["backup_failed"]:
                text += "\n" + t("pipeline.news_retry_backup")
            if result["cancelled"]:
                text += "\n" + t("pipeline.cancelled")
            kind = "ok" if result["success"] else "warn"
            self.app._set_status(text.splitlines()[0], kind)
            notify = messagebox.showinfo if kind == "ok" else messagebox.showwarning
            notify(title, text, parent=self.app.root)

        self.app._set_sync_ui_busy(True)
        self.app._set_status(t("gui.bottom.status_syncing"), "busy")
        self.app._start_pipeline_ui_task(run, name="news-retry", on_success=done)

    def _register_schedule(self):
        if not self.app._save_ui_settings():
            return
        h, m = self.hour_cb.get(), self.min_cb.get()
        if self.scheduler.register_daily_task(h, m):
            config = copy.deepcopy(self.service.config)
            config["schedule"]["enabled"] = True
            if self.app._safe_save_config(config):
                messagebox.showinfo(
                    t("gui.schedule.title"),
                    t("gui.schedule.registered", hour=h, minute=m),
                )
            else:
                messagebox.showwarning(
                    t("gui.schedule.title"), t("gui.schedule.state_save_failed")
                )
        else:
            detail = getattr(self.scheduler, "last_error", "")
            message = t("gui.schedule.register_failed")
            messagebox.showerror(
                t("gui.schedule.title"), f"{message}\n\n{detail}" if detail else message
            )
        self._refresh_schedule_status()

    def _unregister_schedule(self):
        if self.scheduler.unregister_task():
            config = copy.deepcopy(self.service.config)
            config["schedule"]["enabled"] = False
            if self.app._safe_save_config(config):
                messagebox.showinfo(
                    t("gui.schedule.title"), t("gui.schedule.unregistered")
                )
            else:
                messagebox.showwarning(
                    t("gui.schedule.title"), t("gui.schedule.state_save_failed")
                )
        else:
            detail = getattr(self.scheduler, "last_error", "")
            message = t("gui.schedule.unregister_failed")
            messagebox.showwarning(
                t("gui.schedule.title"), f"{message}\n\n{detail}" if detail else message
            )
        self._refresh_schedule_status()

    def _refresh_schedule_status(self):
        request = getattr(self, "_schedule_status_request", 0) + 1
        self._schedule_status_request = request
        config = dict(self.service.config.get("schedule", {}))
        self.sched_status_label.configure(text=t("gui.schedule.checking"))

        def refresh():
            if sys.platform == "win32":
                state, time = self.scheduler.get_windows_task_details()
                status = t(f"scheduler.{state}")
                expected = f"{config.get('hour', '07')}:{config.get('minute', '00')}"
                if time:
                    status = t("gui.schedule.os_time", status=status, time=time)
                if state != "status_unknown" and (
                    bool(config.get("enabled")) != (state == "registered_waiting")
                    or (state == "registered_waiting" and time != expected)
                    or state == "registered_other_trigger"
                ):
                    status += "\n" + t("gui.schedule.settings_mismatch")
            else:
                status = self.scheduler.get_task_status()

            def apply():
                if request == self._schedule_status_request:
                    self.sched_status_label.configure(
                        text=t("gui.schedule.status", status=status)
                    )

            self.app.root.after(0, apply)

        self.app._start_background_task(refresh, name="schedule-status")

    def _refresh_recent_sync(self):
        if self.recent_sync_label.winfo_viewable():
            summary = self.service.get_recent_sync_result()
            text = t("gui.schedule.recent_none")
            if summary:
                status = summary["status"]
                label = {
                    NO_NEW: "no_new",
                    CANCELLED: "cancelled",
                    DB_ERROR: "history_failed",
                    BACKUP_PULL_FAILED: "backup_pull_failed",
                    BACKUP_PUSH_FAILED: "backup_push_failed",
                }.get(status)
                if label is None:
                    label = (
                        "partial" if summary["partial"]
                        else "completed" if summary["success"] else "failed"
                    )
                text = t(
                    "gui.schedule.recent_result",
                    time=format_synced_at_local(summary["finished_at"]),
                    origin=t(f"gui.schedule.origin_{summary['origin']}"),
                    result=t(f"gui.schedule.recent_{label}"),
                )
                if summary["partial"] and label != "partial":
                    text += " · " + t("gui.schedule.recent_partial")
            if self.service.is_pipeline_running():
                text = t("gui.schedule.active") + "\n" + text
            self.recent_sync_label.configure(text=text)
        self.after(4000, self._refresh_recent_sync)
    # ------------------------------------------------------------------
