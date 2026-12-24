"""기기 SD 카드 파일 관리 탭 (CustomTkinter 기반)"""

from __future__ import annotations

import tkinter as tk

import customtkinter as ctk

from websync.gui.device_files.actions import DeviceFilesActionsMixin
from websync.gui.device_files.browser import DeviceFilesBrowserMixin
from websync.gui.device_files.cleanup import DeviceFilesCleanupMixin
from websync.gui.device_files.settings import DeviceFilesSettingsMixin
from websync.gui.widgets import (
    COLOR_DANGER,
    COLOR_SECONDARY_FG,
    CardFrame,
    Tooltip,
    create_scrollable_frame,
    create_scrolled_tree,
    get_font,
    make_button,
)
from websync.i18n import t


class DeviceFilesTab(
    DeviceFilesSettingsMixin,
    DeviceFilesBrowserMixin,
    DeviceFilesActionsMixin,
    DeviceFilesCleanupMixin,
    ctk.CTkFrame,
):
    """등록된 X3 기기의 파일 목록·삭제·이름변경·이동·업로드·정리."""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.service = app.service

        self._current_path = "/"
        self._items_by_iid: dict[str, dict] = {}
        self._busy = False
        self._device_choices: list[tuple[str, str]] = []  # (label, ip)
        self._all_items: list[dict] = []

        self._build_ui()

    def _build_ui(self):
        body = create_scrollable_frame(self)
        self._build_device_card(body)
        self._build_browser_card(body)
        self._build_cleanup_card(body)
        self._build_settings_card(body)

        # 작업 중에는 모두 잠근다. 끝나면 _update_action_buttons 가 선택에 맞춰 되돌린다.
        self._action_buttons = (
            self.refresh_btn,
            self.up_btn,
            self.delete_btn,
            self.mkdir_btn,
            self.rename_btn,
            self.move_btn,
            self.download_btn,
            self.upload_btn,
            self.select_old_btn,
            self.cleanup_old_btn,
        )
        self._update_action_buttons()

    def _build_device_card(self, body):
        card = CardFrame(body)
        card.pack(fill="x", padx=8, pady=6)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(10, 2))

        ctk.CTkLabel(row, text=t("gui.device.device_label"), font=get_font(13)).pack(
            side="left", padx=(0, 6)
        )
        self.device_cb = ctk.CTkOptionMenu(
            row,
            font=get_font(12),
            dropdown_font=get_font(12),
            width=230,
            height=32,
            command=lambda _v: self._on_device_changed(),
        )
        self.device_cb.pack(side="left", padx=4)
        self.refresh_btn = make_button(
            row, t("gui.device.refresh"), self.refresh, width=110, bold=True
        )
        self.refresh_btn.pack(side="left", padx=6)
        self.status_label = ctk.CTkLabel(
            row,
            text=t("gui.device.disconnected"),
            font=get_font(12, "bold"),
            text_color=COLOR_SECONDARY_FG,
        )
        self.status_label.pack(side="left", padx=8)

        ctk.CTkLabel(
            card,
            text=t("gui.device.hint"),
            font=get_font(12),
            text_color=COLOR_SECONDARY_FG,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 10))

    def _build_browser_card(self, body):
        card = CardFrame(body, title=t("gui.device.browser_title"))
        card.pack(fill="x", padx=8, pady=6)

        path_row = ctk.CTkFrame(card, fg_color="transparent")
        path_row.pack(fill="x", padx=12, pady=(0, 6))
        self.up_btn = make_button(
            path_row,
            t("gui.device.parent"),
            self._go_parent,
            kind="secondary",
            width=90,
            height=34,
        )
        self.up_btn.pack(side="left", padx=(0, 6))
        self.path_var = tk.StringVar(value="/")
        self.path_entry = ctk.CTkEntry(
            path_row, textvariable=self.path_var, font=get_font(12), height=34
        )
        self.path_entry.pack(side="left", fill="x", expand=True)
        self.path_entry.bind("<Return>", lambda _e: self._go_to_path())
        Tooltip(self.path_entry, t("gui.device.current_path"))
        make_button(
            path_row,
            t("gui.device.go"),
            self._go_to_path,
            kind="secondary",
            width=60,
            height=34,
        ).pack(side="left", padx=(6, 0))

        # 목록에 대한 동작은 목록 바로 위에 둔다
        tools = ctk.CTkFrame(card, fg_color="transparent")
        tools.pack(fill="x", padx=12, pady=(0, 6))
        self.upload_btn = make_button(
            tools, t("gui.device.upload"), self._upload_to_current, width=100, bold=True
        )
        self.upload_btn.pack(side="left", padx=(0, 4))
        self.download_btn = make_button(
            tools,
            t("gui.device.download"),
            self._download_selected,
            kind="secondary",
            width=110,
        )
        self.download_btn.pack(side="left", padx=4)
        self.rename_btn = make_button(
            tools,
            t("gui.device.rename"),
            self._rename_selected,
            kind="secondary",
            width=85,
        )
        self.rename_btn.pack(side="left", padx=4)
        self.move_btn = make_button(
            tools,
            t("gui.device.move"),
            self._move_selected,
            kind="secondary",
            width=70,
        )
        self.move_btn.pack(side="left", padx=4)
        self.mkdir_btn = make_button(
            tools, t("gui.device.mkdir"), self._mkdir, kind="secondary", width=85
        )
        self.mkdir_btn.pack(side="left", padx=4)
        self.delete_btn = make_button(
            tools,
            t("gui.device.delete"),
            self._delete_selected,
            kind="secondary",
            width=90,
            text_color=COLOR_DANGER,
        )
        self.delete_btn.pack(side="right")

        filter_row = ctk.CTkFrame(card, fg_color="transparent")
        filter_row.pack(fill="x", padx=12)
        self.filter_var = tk.StringVar()
        ctk.CTkLabel(filter_row, text=t("gui.device.filter"), font=get_font(13)).pack(
            side="left", padx=(0, 6)
        )
        filter_entry = ctk.CTkEntry(
            filter_row,
            textvariable=self.filter_var,
            font=get_font(12),
            width=200,
            height=32,
        )
        filter_entry.pack(side="left")
        filter_entry.bind("<KeyRelease>", lambda _e: self._apply_filter_to_tree())
        self.epub_only_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            filter_row,
            text=t("gui.device.epub_only"),
            font=get_font(12),
            variable=self.epub_only_var,
            command=self._apply_filter_to_tree,
        ).pack(side="left", padx=12)
        self.summary_label = ctk.CTkLabel(
            filter_row, text="", font=get_font(12), text_color=COLOR_SECONDARY_FG
        )
        self.summary_label.pack(side="right")

        self.file_tree = create_scrolled_tree(
            card,
            ("kind", "name", "size"),
            height=9,
            selectmode="extended",
            empty_text=t("gui.device.empty_unloaded"),
        )
        self.file_tree.heading("kind", text=t("gui.device.col_kind"))
        self.file_tree.heading("name", text=t("gui.device.col_name"))
        self.file_tree.heading("size", text=t("gui.device.col_size"))
        self.file_tree.column("kind", width=80, minwidth=60, anchor="w", stretch=False)
        self.file_tree.column("name", width=480, minwidth=160, anchor="w")
        self.file_tree.column("size", width=100, minwidth=80, anchor="e", stretch=False)
        self.file_tree.bind("<Double-1>", self._on_double_click)
        self.file_tree.bind("<Return>", self._on_double_click)
        self.file_tree.bind("<BackSpace>", lambda _e: self._run_if_idle(self._go_parent))
        self.file_tree.bind(
            "<Delete>", lambda _e: self._run_if_idle(self._delete_selected)
        )
        self.file_tree.bind("<F2>", lambda _e: self._run_if_idle(self._rename_selected))
        self.file_tree.bind(
            "<<TreeviewSelect>>", lambda _e: self._update_action_buttons()
        )
        ctk.CTkLabel(
            card,
            text=t("gui.device.keys_hint"),
            font=get_font(12),
            text_color=COLOR_SECONDARY_FG,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 10))

    def _build_cleanup_card(self, body):
        card = CardFrame(body, title=t("gui.device.cleanup_title"))
        card.pack(fill="x", padx=8, pady=6)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkLabel(row, text=t("gui.device.old_epub"), font=get_font(13)).pack(
            side="left", padx=(0, 4)
        )
        self.cleanup_days_var = tk.StringVar(value="14")
        self.cleanup_days_sp = ctk.CTkEntry(
            row,
            font=get_font(12),
            width=55,
            height=32,
            textvariable=self.cleanup_days_var,
        )
        self.cleanup_days_sp.pack(side="left", padx=4)
        ctk.CTkLabel(row, text=t("gui.device.days_suffix"), font=get_font(13)).pack(
            side="left", padx=(2, 10)
        )
        self.select_old_btn = make_button(
            row,
            t("gui.device.select_old"),
            self._select_old_sync_epubs,
            kind="secondary",
            width=95,
        )
        self.select_old_btn.pack(side="left", padx=4)
        self.cleanup_old_btn = make_button(
            row,
            t("gui.device.cleanup_old"),
            self._cleanup_old_sync_epubs,
            kind="secondary",
            width=140,
            text_color=COLOR_DANGER,
        )
        self.cleanup_old_btn.pack(side="left", padx=4)

    def _build_settings_card(self, body):
        card = CardFrame(body, title=t("gui.device.settings_title"))
        card.pack(fill="x", padx=8, pady=6)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkLabel(row, text=t("gui.device.upload_path"), font=get_font(13)).grid(
            row=0, column=0, sticky="w", padx=(0, 6), pady=4
        )
        self.upload_path_var = tk.StringVar(value="/")
        self.upload_path_entry = ctk.CTkEntry(
            row,
            textvariable=self.upload_path_var,
            font=get_font(12),
            width=240,
            height=32,
        )
        self.upload_path_entry.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        make_button(
            row,
            t("gui.device.use_current"),
            self._set_upload_path_current,
            kind="secondary",
            width=90,
        ).grid(row=0, column=2, padx=3, pady=4)
        make_button(
            row,
            t("gui.device.save"),
            self._save_device_files_settings,
            kind="secondary",
            width=65,
        ).grid(row=0, column=3, padx=3, pady=4)
        self.warn_overwrite_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            row,
            text=t("gui.device.warn_overwrite"),
            font=get_font(12),
            variable=self.warn_overwrite_var,
            command=self._save_device_files_settings,
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))

    def _run_if_idle(self, action) -> None:
        if not self._busy:
            action()

    def _update_action_buttons(self) -> None:
        """선택한 항목에 할 수 있는 동작만 켠다 (폴더는 이름 변경·이동·다운로드 불가)."""
        if self._busy:
            return
        items = self._selected_items()
        files = [i for i in items if not i.get("isDirectory")]
        for btn, enabled in (
            (self.delete_btn, bool(items)),
            (self.download_btn, bool(files)),
            (self.move_btn, bool(files)),
            (self.rename_btn, len(items) == 1 and len(files) == 1),
            (self.select_old_btn, bool(self._all_items)),
            (self.cleanup_old_btn, bool(self._all_items)),
        ):
            btn.configure(state="normal" if enabled else "disabled")
