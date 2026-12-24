"""Calibre 서재 연동 탭 컴포넌트 (CustomTkinter 기반)"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from websync.gui.widgets import (
    COLOR_SECONDARY_FG,
    AppButton,
    CardFrame,
    create_scrolled_tree,
    get_font,
    make_button,
)
from websync.i18n import t
from websync.integrations.notifier import ToastNotifier


class CalibreTab(ctk.CTkFrame):
    """Calibre 서재 조회를 담당하는 탭 패널"""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.service = app.service
        self.calibre = app.calibre

        self._build_ui()

    def _build_ui(self):
        # 목록이 남은 높이를 채우고 전송 버튼은 항상 보이게 한다
        body = self

        calibre_top_card = CardFrame(
            body, title=t("gui.calibre.card_title"), subtitle=t("gui.calibre.card_sub")
        )
        calibre_top_card.pack(fill="x", padx=8, pady=6)

        grid_frame = ctk.CTkFrame(calibre_top_card, fg_color="transparent")
        grid_frame.pack(fill="x", padx=12, pady=10)
        grid_frame.columnconfigure(1, weight=1)

        ctk.CTkLabel(
            grid_frame, text=t("gui.calibre.path_label"), font=get_font(13)
        ).grid(row=0, column=0, padx=(0, 8), pady=6, sticky="w")
        self.calibre_entry = ctk.CTkEntry(grid_frame, font=get_font(12), height=34)
        self.calibre_entry.grid(row=0, column=1, padx=4, pady=6, sticky="we")

        make_button(
            grid_frame,
            t("gui.calibre.browse"),
            self._browse_calibredb,
            kind="secondary",
            width=90,
            height=34,
        ).grid(row=0, column=2, padx=4, pady=6)
        self.calibre_conn_btn = AppButton(
            grid_frame,
            text=t("gui.calibre.connect"),
            font=get_font(12, "bold"),
            height=34,
            command=self._test_and_load_calibre,
        )
        self.calibre_conn_btn.grid(row=0, column=3, padx=6, pady=6)
        self.app._bind_autosave(self.calibre_entry)

        ctk.CTkLabel(
            grid_frame, text=t("gui.calibre.lib_path_label"), font=get_font(13)
        ).grid(row=1, column=0, padx=(0, 8), pady=6, sticky="w")
        self.calibre_lib_entry = ctk.CTkEntry(grid_frame, font=get_font(12), height=34)
        self.calibre_lib_entry.grid(row=1, column=1, padx=4, pady=6, sticky="we")

        make_button(
            grid_frame,
            t("gui.calibre.folder_select"),
            self._browse_calibre_library,
            kind="secondary",
            width=90,
            height=34,
        ).grid(row=1, column=2, padx=4, pady=6)
        ctk.CTkLabel(
            grid_frame,
            text=t("gui.calibre.lib_hint"),
            font=get_font(12),
            text_color=COLOR_SECONDARY_FG,
        ).grid(row=1, column=3, padx=6, pady=6, sticky="w")
        self.app._bind_autosave(self.calibre_lib_entry)

        calibre_list_card = CardFrame(
            body, title=t("gui.calibre.list_title"), subtitle=t("gui.calibre.list_sub")
        )

        # 전송 버튼을 먼저 배치해 창이 낮아도 잘리지 않게 한다
        action_row = ctk.CTkFrame(calibre_list_card, fg_color="transparent")
        action_row.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        calibre_list_card.pack(fill="both", expand=True, padx=8, pady=6)

        c_columns = ("id", "title", "authors", "formats")
        self.calibre_tree = create_scrolled_tree(
            calibre_list_card,
            c_columns,
            height=5,
            selectmode="extended",
            empty_text=t("gui.calibre.empty"),
        )
        self.calibre_tree.heading("id", text="ID")
        self.calibre_tree.heading("title", text=t("gui.calibre.col_title"))
        self.calibre_tree.heading("authors", text=t("gui.calibre.col_authors"))
        self.calibre_tree.heading("formats", text=t("gui.calibre.col_formats"))
        self.calibre_tree.column("id", width=60, minwidth=40, anchor="e", stretch=False)
        self.calibre_tree.column("title", width=240, minwidth=120, anchor="w")
        self.calibre_tree.column("authors", width=140, minwidth=80, anchor="w")
        self.calibre_tree.column("formats", width=100, minwidth=80, anchor="w")

        self.calibre_tree.bind(
            "<<TreeviewSelect>>", lambda _e: self.update_send_state()
        )

        self.selected_label = ctk.CTkLabel(
            action_row, text="", font=get_font(12), text_color=COLOR_SECONDARY_FG
        )
        self.selected_label.pack(side="left")
        self.calibre_send_btn = make_button(
            action_row,
            t("gui.calibre.send"),
            self._send_calibre_books,
            width=200,
            height=38,
            bold=True,
        )
        self.calibre_send_btn.pack(side="right")
        self._sending = False
        self.update_send_state()

    def update_send_state(self) -> None:
        """고른 책이 있고 다른 작업이 없을 때만 전송할 수 있다."""
        count = len(self.calibre_tree.selection())
        self.selected_label.configure(
            text=t("gui.calibre.selected", count=count) if count else ""
        )
        busy = self._sending or getattr(self.app, "_sync_busy", False)
        self.calibre_send_btn.configure(
            state="normal" if count and not busy else "disabled"
        )

    def _browse_calibredb(self):
        f = filedialog.askopenfilename(
            title=t("gui.calibre.browse_exe"),
            filetypes=[("Executable", "calibredb.exe"), ("All files", "*.*")],
        )
        if f:
            self.calibre_entry.delete(0, tk.END)
            self.calibre_entry.insert(0, f)
            self.app._save_ui_settings()

    def _browse_calibre_library(self):
        d = filedialog.askdirectory(title=t("gui.calibre.browse_lib"))
        if d:
            self.calibre_lib_entry.delete(0, tk.END)
            self.calibre_lib_entry.insert(0, d)
            self.app._save_ui_settings()

    def _test_and_load_calibre(self, silent=False):
        self.app._save_ui_settings()
        self.calibre.calibre_path = self.calibre_entry.get().strip()
        self.calibre.library_path = self.calibre_lib_entry.get().strip()
        if not silent:
            self.app._log_message(t("gui.calibre.log_checking"))
            self.calibre_conn_btn.configure(state="disabled")
        if not self.calibre.test_connection():
            if not silent:
                self.app._log_message(t("gui.calibre.log_fail"))
                messagebox.showerror(
                    t("gui.calibre.fail_title"), t("gui.calibre.fail_msg")
                )
                if not self.app._sync_busy:
                    self.calibre_conn_btn.configure(state="normal")
            return

        def worker():
            books = self.calibre.list_books()
            self.master.after(0, lambda: self._show_calibre_books(books, silent))

        self.app._start_background_task(worker, name="calibre-load")

    def _show_calibre_books(self, books: list, silent: bool):
        if not self.app._sync_busy:
            self.calibre_conn_btn.configure(state="normal")
        for item in self.calibre_tree.get_children():
            self.calibre_tree.delete(item)
        self.update_send_state()
        if not books:
            if not silent:
                self.app._log_message(t("gui.calibre.log_empty"))
            return
        for bk in books:
            formats = bk.get("formats", "")
            formats_str = (
                ", ".join(formats) if isinstance(formats, list) else str(formats)
            )
            self.calibre_tree.insert(
                "",
                "end",
                iid=str(bk.get("id")),
                values=(
                    bk.get("id"),
                    bk.get("title"),
                    bk.get("authors", ""),
                    formats_str,
                ),
            )
        if not silent:
            self.app._log_message(t("gui.calibre.log_loaded", count=len(books)))
            ToastNotifier.show_toast(
                t("gui.calibre.toast_ok_title"),
                t("gui.calibre.toast_ok_msg", count=len(books)),
            )

    def _send_calibre_books(self):
        selected_items = self.calibre_tree.selection()
        if not selected_items:
            messagebox.showwarning(
                t("gui.calibre.select_missing_title"), t("gui.calibre.select_missing")
            )
            return
        if not self.app._save_ui_settings():
            return
        self._sending = True
        self.calibre_send_btn.configure(state="disabled")
        self.app._log_message(
            t("gui.calibre.log_send_start", count=len(selected_items))
        )

        def task():
            success_cnt = 0
            uploader = self.app._make_uploader()
            paths = []
            for item_id in selected_items:
                book_id = int(item_id)
                file_path = self.calibre.get_book_file_path(book_id)
                if not file_path or not os.path.exists(file_path):
                    self.master.after(
                        0,
                        lambda b=book_id: self.app._log_message(
                            t("gui.calibre.log_path_fail", book_id=b)
                        ),
                    )
                    continue
                paths.append(file_path)
            try:
                uploader.check_batch_filenames(paths)
            except ValueError as e:
                self.master.after(
                    0, lambda error=str(e): self._calibre_batch_rejected(error)
                )
                return
            for file_path in paths:
                self.master.after(
                    0,
                    lambda p=file_path: self.app._log_message(
                        t("gui.calibre.log_sending", name=os.path.basename(p))
                    ),
                )
                results = uploader.upload_to_targets(file_path)
                all_ok, any_ok, summary = self.app._summarize_upload_results(results)
                if all_ok:
                    self.master.after(
                        0,
                        lambda p=file_path, s=summary: self.app._log_message(
                            t("gui.calibre.log_ok", name=os.path.basename(p), summary=s)
                        ),
                    )
                    success_cnt += 1
                elif any_ok:
                    self.master.after(
                        0,
                        lambda p=file_path, s=summary: self.app._log_message(
                            t(
                                "gui.calibre.log_partial",
                                name=os.path.basename(p),
                                summary=s,
                            )
                        ),
                    )
                    success_cnt += 1
                else:
                    self.master.after(
                        0,
                        lambda p=file_path, s=summary: self.app._log_message(
                            t(
                                "gui.calibre.log_file_fail",
                                name=os.path.basename(p),
                                summary=s,
                            )
                        ),
                    )
            self.master.after(
                0, lambda: self._calibre_send_finished(success_cnt, len(selected_items))
            )

        self.app._start_background_task(task, name="calibre-send")

    def _calibre_batch_rejected(self, error: str):
        self._sending = False
        self.update_send_state()
        self.app._log_message(error)
        messagebox.showerror(t("dialog.error"), error)

    def _calibre_send_finished(self, success_cnt: int, total_cnt: int):
        self._sending = False
        self.update_send_state()
        self.app._log_message(
            t("gui.calibre.log_send_end", success=success_cnt, total=total_cnt)
        )
        if success_cnt > 0:
            ToastNotifier.show_toast(
                t("gui.calibre.toast_sync_title"),
                t("gui.calibre.toast_sync_msg", count=success_cnt),
            )
            messagebox.showinfo(
                t("dialog.info"), t("gui.calibre.send_ok", count=success_cnt)
            )
        else:
            messagebox.showerror(t("dialog.error"), t("gui.calibre.send_fail"))
