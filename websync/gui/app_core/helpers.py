from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox

from websync.backup.format import merge_sites
from websync.config.exceptions import ConfigConflictError, ConfigSaveError
from websync.core.logger import get_log_dir
from websync.i18n import t
from websync.upload.uploader import X3Uploader

# GUI 저장은 watch_dir만 편집한다. 나머지는 Watch 토글·워커가 RMW로 저장한다.
_WATCH_BACKGROUND_KEYS = ("enabled", "pending_files", "pending_jobs")
# 공유 폴더 설정 중 GUI가 직접 편집하는 키 (settings_tab/backup_sync.py)
_USER_PORTABLE_KEYS = (
    "enabled",
    "folder",
    "include_history",
    "auto_export",
    "auto_import_on_start",
    "history_mode",
)


def _union_ids(*groups, exclude: str = "") -> list[str]:
    out: list[str] = []
    for group in groups:
        for item in group if isinstance(group, list) else []:
            text = str(item).strip() if item is not None else ""
            if text and text != exclude and text not in out:
                out.append(text)
    return out


def _merge_device_identities(disk_devices, mem_devices: list) -> list:
    """기기 구성(추가·삭제·이름·주소)은 메모리, 채택된 안정 ID와 alias는 디스크 기준."""
    import copy

    disk_list = (
        [d for d in disk_devices if isinstance(d, dict)]
        if isinstance(disk_devices, list)
        else []
    )
    merged = []
    for dev in mem_devices:
        if not isinstance(dev, dict):
            continue
        result = copy.deepcopy(dev)
        mem_id = (dev.get("id") or "").strip()
        match = next(
            (
                d
                for d in disk_list
                if mem_id
                and (
                    (d.get("id") or "").strip() == mem_id
                    or mem_id in _union_ids(d.get("alias_ids"))
                )
            ),
            None,
        )
        if match is not None:
            disk_id = (match.get("id") or "").strip() or mem_id
            result["id"] = disk_id
            result["alias_ids"] = _union_ids(
                match.get("alias_ids"), dev.get("alias_ids"), [mem_id], exclude=disk_id
            )
        merged.append(result)
    return merged


class AppHelpersMixin:
    def _bind_autosave(self, widget: tk.Misc) -> None:
        widget.bind("<FocusOut>", lambda _e: self._save_ui_settings())

    def _set_sync_ui_busy(self, busy: bool) -> None:
        busy = busy or getattr(self, "_closing", False)
        self._sync_busy = busy
        state = "disabled" if busy else "normal"

        # 각 탭의 활성 버튼 상태 제어
        if hasattr(self.bottom_bar, "set_busy"):
            self.bottom_bar.set_busy(busy)
        else:
            self.bottom_bar.sync_now_btn.configure(state=state)
            self.bottom_bar.preview_btn.configure(state=state)
        self.tab_sync.direct_upload_btn.configure(state=state)
        self.tab_sync._set_test_buttons(state)
        self.tab_calibre.calibre_send_btn.configure(state=state)
        self.tab_calibre.calibre_conn_btn.configure(state=state)
        if not busy:
            self.tab_calibre.update_send_state()

    def _log_message(self, message: str):
        try:
            if not getattr(self, "root", None) or not self.root.winfo_exists():
                return
            self.bottom_bar.log_txt.configure(state="normal")
            self.bottom_bar.log_txt.insert(tk.END, message + "\n")
            self.bottom_bar.log_txt.see(tk.END)
            self.bottom_bar.log_txt.configure(state="disabled")
        except tk.TclError:
            return

    def _update_progress(self, current: int, total: int):
        try:
            if not getattr(self, "root", None) or not self.root.winfo_exists():
                return
            bar = self.bottom_bar.progress_bar
            if total > 0:
                bar.set(min(1.0, max(0.0, current / total)))
                if self._sync_busy and current < total:
                    self._set_status(
                        t(
                            "gui.bottom.status_progress",
                            current=current + 1,
                            total=total,
                        ),
                        "busy",
                    )
            else:
                bar.set(0)
        except tk.TclError:
            return

    def _open_url(self, url: str):
        if url:
            try:
                import webbrowser

                webbrowser.open(url)
            except Exception:
                pass

    def _make_log_callback(self):
        return lambda msg: self.root.after(0, lambda m=msg: self._log_message(m))

    def _make_progress_callback(self):
        return lambda cur, tot: self.root.after(
            0, lambda c=cur, t=tot: self._update_progress(c, t)
        )

    def _make_uploader(self) -> X3Uploader:
        config = self.service.config
        df = config.get("device_files") or {}
        return X3Uploader(
            config.get("x3_ip", "").strip() or self.tab_sync.ip_entry.get().strip(),
            config.get("x3_devices", []),
            remote_dir=df.get("default_upload_path", "/"),
            primary_device_id=config.get("x3_primary_device_id", "") or "",
            primary_alias_ids=config.get("x3_primary_device_alias_ids") or [],
        )

    def _ip_display_name(self, ip: str) -> str:
        for d in self._make_uploader()._build_target_list():
            if d["ip"] == ip:
                return d.get("name") or ip
        return ip

    def _summarize_upload_results(self, results: dict) -> tuple[bool, bool, str]:
        if not results:
            return False, False, t("gui.app.no_devices")
        ok_labels = [
            f"{self._ip_display_name(ip)}({ip})" for ip, ok in results.items() if ok
        ]
        fail_labels = [
            f"{self._ip_display_name(ip)}({ip})" for ip, ok in results.items() if not ok
        ]
        parts = []
        if ok_labels:
            parts.append(t("gui.app.upload_ok", labels=", ".join(ok_labels)))
        if fail_labels:
            parts.append(t("gui.app.upload_fail", labels=", ".join(fail_labels)))
        return all(results.values()), bool(ok_labels), " | ".join(parts)

    def _safe_save_config(
        self, config: dict, *, parent=None, reload: bool = False
    ) -> bool:
        """설정을 저장합니다. revision CAS로 동시 갱신(백업 pull 등)과 충돌을 감지·재시도합니다."""
        if getattr(self, "_closing", False):
            return False
        max_conflict_retries = 3
        try:
            # 치명적 검증 오류 시 저장 거부
            errors = self.service.config_manager.get_validation_errors(config)
            fatal = [e for e in errors if self._is_fatal_config_error(e)]
            if fatal:
                msg = t(
                    "gui.app.validation_fail_body",
                    errors="\n".join(f"• {e}" for e in fatal[:8]),
                )
                messagebox.showerror(
                    t("gui.app.validation_fail_title"), msg, parent=parent
                )
                self._log_message(t("gui.app.log_validation_fail", error=fatal[0]))
                return False

            working = config
            last_conflict: Exception | None = None
            for attempt in range(max_conflict_retries + 1):
                expected = working.get("_config_revision")
                try:
                    expected_i = int(expected) if expected is not None else None
                except (TypeError, ValueError):
                    expected_i = None

                try:
                    self.service.config_manager.save_config(
                        working, expected_revision=expected_i
                    )
                    if working is not config:
                        config.clear()
                        config.update(working)
                    if attempt > 0:
                        self._log_message(t("gui.app.conflict_merged"))
                    last_conflict = None
                    break
                except ConfigConflictError as e:
                    last_conflict = e
                    if attempt >= max_conflict_retries:
                        break
                    disk = e.disk_config or self.service.config_manager.load_config()
                    merged = self._merge_config_on_conflict(disk, working)
                    try:
                        disk_rev = int(disk.get("_config_revision") or 0)
                    except (TypeError, ValueError):
                        disk_rev = 0
                    merged["_config_revision"] = disk_rev
                    working = merged

            if last_conflict is not None:
                raise last_conflict

            # 항상 service.config 를 디스크와 맞춤 (stale 참조 방지)
            self.service._reload_config()
            if config is not self.service.config:
                config["_config_revision"] = self.service.config.get("_config_revision")
            return True
        except ConfigConflictError as e:
            messagebox.showerror(
                t("gui.app.save_fail_title"),
                t("gui.app.save_conflict_body"),
                parent=parent,
            )
            self._log_message(t("gui.app.log_conflict_exceeded", error=e))
            return False
        except ConfigSaveError as e:
            messagebox.showerror(t("gui.app.save_fail_title"), str(e), parent=parent)
            self._log_message(t("gui.app.log_save_fail", error=e))
            return False
        except Exception as e:
            messagebox.showerror(t("gui.app.save_fail_title"), str(e), parent=parent)
            self._log_message(t("gui.app.log_save_fail", error=e))
            return False

    _FATAL_VALIDATOR_KEYS = (
        "validator.url_empty",
        "validator.url_scheme",
        "validator.invalid_type",
        "validator.port_range",
        "validator.port_not_int",
        "validator.merge_mode",
        "validator.theme",
        "validator.limit_range",
        "validator.limit_not_int",
        "validator.font_size_range",
        "validator.font_size_not_int",
        "validator.line_height_range",
        "validator.line_height_not_float",
        "validator.ui_language",
    )

    @staticmethod
    def _is_fatal_config_error(err: str) -> bool:
        """저장을 막을 검증 오류 (경고성 제외)."""
        from websync.i18n.catalog import load_catalog

        if any(
            m in err
            for m in (
                "epub_merge_mode",
                "epub_theme",
                "limit:",
                "font_size:",
                "line_height:",
                "ui_language",
            )
        ):
            return True
        for catalog in (load_catalog("ko"), load_catalog("en")):
            for key in AppHelpersMixin._FATAL_VALIDATOR_KEYS:
                msg = catalog.get(key, "")
                prefix = msg.split("{")[0].strip()
                if prefix and prefix in err:
                    return True
        return False

    @staticmethod
    def _merge_config_on_conflict(disk: dict, memory: dict) -> dict:
        """충돌 시: 디스크 기반 + 메모리 top-level 덮어쓰기, sites는 URL 합집합(메모리 우선).

        GUI가 편집하지 않고 백그라운드 writer(Watch 워커, 공유 폴더 pull/push, 기기 ID 채택)가
        쓰는 필드는 디스크 값을 유지한다. 메모리 사본이 오래되어도 그 변경을 되돌리지 않는다.
        """
        import copy

        from websync.backup.format import apply_site_tombstones, merge_site_tombstones
        from websync.backup.portable_cfg import (
            LEGACY_KEY,
            PORTABLE_KEY,
            apply_portable_cfg,
            get_portable_cfg,
        )

        out = copy.deepcopy(disk)
        for key, val in memory.items():
            if key in (
                "sites",
                "_config_revision",
                PORTABLE_KEY,
                LEGACY_KEY,
                "calibre_watch",
                "x3_primary_device_id",
                "x3_primary_device_alias_ids",
            ):
                continue
            out[key] = copy.deepcopy(val)

        disk_watch = (
            disk.get("calibre_watch")
            if isinstance(disk.get("calibre_watch"), dict)
            else {}
        )
        mem_watch = memory.get("calibre_watch")
        if isinstance(mem_watch, dict):
            watch = copy.deepcopy(mem_watch)
            for key in _WATCH_BACKGROUND_KEYS:
                if key in disk_watch:
                    watch[key] = copy.deepcopy(disk_watch[key])
            out["calibre_watch"] = watch

        # 기기 신원: 디스크의 채택 결과를 유지하고, 메모리가 알던 ID는 alias로 보존한다.
        disk_primary = (disk.get("x3_primary_device_id") or "").strip()
        mem_primary = (memory.get("x3_primary_device_id") or "").strip()
        out["x3_primary_device_id"] = disk_primary or mem_primary
        out["x3_primary_device_alias_ids"] = _union_ids(
            disk.get("x3_primary_device_alias_ids"),
            memory.get("x3_primary_device_alias_ids"),
            [mem_primary],
            exclude=out["x3_primary_device_id"],
        )
        if isinstance(memory.get("x3_devices"), list):
            out["x3_devices"] = _merge_device_identities(
                disk.get("x3_devices"), memory["x3_devices"]
            )

        mem_sites = memory.get("sites") if isinstance(memory.get("sites"), list) else []
        disk_sites = out.get("sites") if isinstance(out.get("sites"), list) else []
        # memory wins same URL
        out["sites"] = merge_sites(disk_sites, mem_sites, remote_wins_same_url=True)

        # 공유 폴더: 사용자가 편집하는 키만 메모리 값, 나머지(push 시각 등)는 디스크 값.
        mem_portable = get_portable_cfg(memory)
        disk_portable = get_portable_cfg(disk)
        tombstones = merge_site_tombstones(
            disk_portable.get("deleted_sites", []),
            mem_portable.get("deleted_sites", []),
        )
        out["sites"], deleted = apply_site_tombstones(out["sites"], tombstones)
        apply_portable_cfg(
            out,
            {
                **{
                    key: mem_portable[key]
                    for key in _USER_PORTABLE_KEYS
                    if key in mem_portable
                },
                "deleted_sites": deleted,
            },
        )
        return out

    def _get_log_for_web(self) -> str:
        try:
            content = self.bottom_bar.log_txt.get("1.0", "end-1c")
            if content.strip():
                lines = content.splitlines()
                return "\n".join(lines[-100:])
        except Exception:
            pass
        log_dir = get_log_dir()
        if os.path.isdir(log_dir):
            files = sorted(os.listdir(log_dir), reverse=True)
            if files:
                try:
                    with open(
                        os.path.join(log_dir, files[0]), "r", encoding="utf-8"
                    ) as f:
                        return "".join(f.readlines()[-100:])
                except Exception:
                    pass
        return ""

    # ------------------------------------------------------------------
    # 설정 동기화 및 윈도우 컨트롤
    # ------------------------------------------------------------------
