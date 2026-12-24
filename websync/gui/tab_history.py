"""동기화 이력 탭 컴포넌트 (CustomTkinter 기반)"""

from __future__ import annotations

import hashlib
from tkinter import filedialog, messagebox

import customtkinter as ctk

from websync.backup.atomic_io import read_json_safe, write_json_atomic
from websync.backup.format import (
    build_history_payload,
    extract_deleted_posts,
    extract_posts,
)
from websync.db.history import SyncHistoryDbError, format_synced_at_local
from websync.gui.widgets import (
    COLOR_DANGER,
    COLOR_SECONDARY_FG,
    CardFrame,
    Tooltip,
    create_scrolled_tree,
    get_font,
    make_button,
)
from websync.i18n import t


class HistoryTab(ctk.CTkFrame):
    """동기화 이력 조회를 담당하는 탭 패널"""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.service = app.service
        self.db = app.service.db

        self._history_url_by_iid: dict[str, str] = {}
        self._build_ui()

    def _build_ui(self):
        # 목록이 남은 높이를 모두 쓴다 (탭 전체를 스크롤하면 목록과 이중 스크롤이 된다)
        card = CardFrame(
            self, title=t("gui.history.card_title"), subtitle=t("gui.history.card_sub")
        )
        card.pack(fill="both", expand=True, padx=8, pady=6)

        self.history_count_label = ctk.CTkLabel(
            card.header_right,
            text="",
            font=get_font(12, "bold"),
            text_color=COLOR_SECONDARY_FG,
        )
        self.history_count_label.pack(side="right")

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=12, pady=(0, 2))

        make_button(
            btn_row,
            t("gui.history.refresh"),
            self._refresh_history,
            kind="secondary",
            width=90,
        ).pack(side="left", padx=(0, 4))
        self.delete_btn = make_button(
            btn_row,
            t("gui.history.delete_selected"),
            self._delete_history_entry,
            kind="secondary",
            width=165,
            state="disabled",
        )
        self.delete_btn.pack(side="left", padx=4)
        Tooltip(self.delete_btn, t("gui.history.delete_tip"))

        make_button(
            btn_row,
            t("gui.history.clear_all"),
            self._clear_all_history,
            kind="secondary",
            width=100,
            text_color=COLOR_DANGER,
        ).pack(side="right", padx=(16, 0))
        make_button(
            btn_row,
            t("gui.history.export_json"),
            self._export_history_json,
            kind="secondary",
            width=110,
        ).pack(side="right", padx=4)
        make_button(
            btn_row,
            t("gui.history.import_json"),
            self._import_history_json,
            kind="secondary",
            width=110,
        ).pack(side="right", padx=4)

        h_columns = ("site", "title", "device", "synced_at", "url")
        self.hist_tree = create_scrolled_tree(
            card,
            h_columns,
            height=6,
            selectmode="extended",
            empty_text=t("gui.history.empty"),
        )
        self.hist_tree.heading("site", text=t("gui.history.col_site"))
        self.hist_tree.heading("title", text=t("gui.history.col_title"))
        self.hist_tree.heading("device", text=t("gui.history.col_device"))
        self.hist_tree.heading("synced_at", text=t("gui.history.col_synced_at"))
        self.hist_tree.heading("url", text="URL")
        self.hist_tree.column("site", width=100, minwidth=80, anchor="w")
        self.hist_tree.column("title", width=230, minwidth=140, anchor="w")
        self.hist_tree.column("device", width=100, minwidth=80, anchor="w")
        self.hist_tree.column(
            "synced_at", width=150, minwidth=130, anchor="w", stretch=False
        )
        self.hist_tree.column("url", width=110, minwidth=100, anchor="w")
        self.hist_tree.bind("<Double-1>", self._on_history_double_click)
        self.hist_tree.bind("<Delete>", lambda _e: self._delete_history_entry())
        self.hist_tree.bind(
            "<<TreeviewSelect>>", lambda _e: self._update_delete_state()
        )

    def _update_delete_state(self) -> None:
        self.delete_btn.configure(
            state="normal" if self.hist_tree.selection() else "disabled"
        )

    def _device_names(self) -> dict[str, str]:
        """이력 키(안정 ID·별칭·주소) → 등록된 기기 이름."""
        config = self.service.config
        names: dict[str, str] = {}
        for target in self.app._make_uploader()._build_target_list():
            for key in (target.get("ip"), target.get("id"), target.get("history_key")):
                if key:
                    names[key] = target["name"]
        primary = names.get(config.get("x3_primary_device_id") or "")
        if primary:
            for alias in config.get("x3_primary_device_alias_ids") or []:
                names.setdefault(alias, primary)
        for dev in config.get("x3_devices") or []:
            for alias in dev.get("alias_ids") or []:
                names.setdefault(alias, dev.get("name") or alias)
        return names

    @staticmethod
    def _describe_devices(raw: str, names: dict[str, str]) -> str:
        """쉼표로 이은 이력 키를 이름으로 바꾸고 중복을 없앤다."""
        labels = [names.get(k, k) for k in (raw or "").split(",") if k]
        return ", ".join(dict.fromkeys(labels))

    def _on_history_double_click(self, _event=None):
        selected = self.hist_tree.selection()
        if not selected:
            return
        url = self._history_url_by_iid.get(selected[0], "")
        if not url:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(url)
        self.app._set_status(t("gui.history.url_copied"), "ok")
        self.app._log_message(
            t(
                "gui.history.log_url_copied",
                url=url[:80],
                ellipsis="..." if len(url) > 80 else "",
            )
        )

    def _refresh_history(self):
        for item in self.hist_tree.get_children():
            self.hist_tree.delete(item)
        self._history_url_by_iid.clear()
        try:
            rows = self.db.get_history(limit=200)
            count = self.db.get_count()
        except SyncHistoryDbError as e:
            messagebox.showerror(t("gui.history.load_fail_title"), str(e))
            self.history_count_label.configure(text=t("gui.history.load_fail"))
            return
        names = self._device_names()
        for row in rows:
            url = row[0]
            site_name = row[1] if len(row) > 1 else ""
            title = row[2] if len(row) > 2 else ""
            synced_at = format_synced_at_local(row[3] if len(row) > 3 else "")
            devices = row[4] if len(row) > 4 else ""
            iid = hashlib.sha256((url or "").encode("utf-8")).hexdigest()[:24]
            self._history_url_by_iid[iid] = url
            self.hist_tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    site_name or "",
                    title or "",
                    self._describe_devices(devices, names),
                    synced_at or "",
                    url or "",
                ),
            )
        self.history_count_label.configure(text=t("gui.history.count", count=count))
        self._update_delete_state()

    def _delete_history_entry(self):
        selected = self.hist_tree.selection()
        if not selected:
            messagebox.showwarning(t("dialog.warning"), t("gui.history.select_delete"))
            return
        if not messagebox.askyesno(
            t("dialog.confirm"), t("gui.history.delete_confirm", count=len(selected))
        ):
            return
        try:
            for iid in selected:
                url = self._history_url_by_iid.get(iid, iid)
                self.db.delete_entry(url)
        except SyncHistoryDbError as e:
            messagebox.showerror(t("gui.history.delete_fail_title"), str(e))
            self.app._log_message(t("gui.history.log_delete_fail", error=e))
            return
        self._refresh_history()
        self.app._log_message(t("gui.history.log_deleted", count=len(selected)))
        self.service.schedule_backup_push()

    def _clear_all_history(self):
        if not messagebox.askyesno(
            t("gui.history.clear_confirm_title"), t("gui.history.clear_confirm")
        ):
            return
        try:
            self.db.clear_all()
        except SyncHistoryDbError as e:
            messagebox.showerror(t("gui.history.clear_fail_title"), str(e))
            self.app._log_message(t("gui.history.log_clear_fail", error=e))
            return
        self._refresh_history()
        self.app._log_message(t("gui.history.log_cleared"))
        self.service.schedule_backup_push()

    def _export_history_json(self):
        file_path = filedialog.asksaveasfilename(
            title=t("gui.history.export_title"),
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="synced_posts.json",
        )
        if not file_path:
            return
        try:
            posts = self.db.export_all_posts()
            deleted_posts = self.db.export_deleted_posts()
            write_json_atomic(
                file_path, build_history_payload(posts, deleted_posts=deleted_posts)
            )
            messagebox.showinfo(
                t("dialog.info"), t("gui.history.export_ok", count=len(posts))
            )
            self.app._log_message(
                t("gui.history.log_export", count=len(posts), path=file_path)
            )
        except Exception as e:
            messagebox.showerror(t("gui.history.export_fail_title"), str(e))

    def _import_history_json(self):
        file_path = filedialog.askopenfilename(
            title=t("gui.history.import_title"),
            filetypes=[("JSON", "*.json")],
        )
        if not file_path:
            return
        try:
            payload = read_json_safe(file_path)
            posts, _ = extract_posts(payload)
            deleted_posts = extract_deleted_posts(payload)
            if not posts and not deleted_posts:
                messagebox.showwarning(
                    t("gui.history.import_bad_title"),
                    t("gui.history.import_bad"),
                )
                return
            changed = self.db.import_deleted_posts(deleted_posts)
            changed += self.db.import_posts_union(posts)
            self._refresh_history()
            self.service.schedule_backup_push()
            messagebox.showinfo(
                t("dialog.info"),
                t("gui.history.import_ok", count=len(posts), changed=changed),
            )
            self.app._log_message(
                t("gui.history.log_import", changed=changed, path=file_path)
            )
        except Exception as e:
            messagebox.showerror(t("gui.history.import_fail_title"), str(e))
