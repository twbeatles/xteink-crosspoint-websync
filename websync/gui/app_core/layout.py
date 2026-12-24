from __future__ import annotations

from tkinter import ttk

import customtkinter as ctk

from websync.gui.bottom_bar import BottomBar
from websync.gui.tab_calibre import CalibreTab
from websync.gui.tab_device_files import DeviceFilesTab
from websync.gui.tab_history import HistoryTab
from websync.gui.tab_settings import SettingsTab
from websync.gui.tab_sync import SyncTab
from websync.gui.widgets import (
    COLOR_BG,
    FONT_FAMILY,
    TK_FONT_PT,
    apply_treeview_style,
    center_window,
    enable_keyboard_access,
    fit_window_size,
    get_font,
    window_scale,
)
from websync.i18n import t


class AppLayoutMixin:
    def _preferred_window_size(self) -> tuple[int, int]:
        """디스플레이 배율/해상도에 맞는 초기 창 크기."""
        try:
            sw = int(self.root.winfo_screenwidth())
            sh = int(self.root.winfo_screenheight())
        except Exception:
            return 1020, 880
        scale = window_scale(self.root)
        width = max(940, min(1240, int(sw / scale * 0.64)))
        height = max(820, min(1040, int(sh / scale * 0.86)))
        # 낮은 화면·높은 배율에서도 하단 실행 버튼이 화면 밖으로 나가지 않게 한다
        return fit_window_size(width, height, sw, sh, scale)

    def _finalize_layout(self, width: int, height: int) -> None:
        """창 배치 후 하단 패널 최소 높이를 보장한다."""
        center_window(self.root, width, height)
        self.root.update_idletasks()

    def _setup_styles(self):
        """TTK 호환 위젯(Treeview, Entry, Combobox 등) 전역 폰트 설정."""
        style = ttk.Style()
        _font = (FONT_FAMILY, TK_FONT_PT)
        _font_bold = (FONT_FAMILY, TK_FONT_PT, "bold")
        # 전역 기본
        style.configure(".", font=_font)
        # 개별 위젯 — "." 상속이 불완전한 위젯에 명시 지정
        style.configure("TLabel", font=_font)
        style.configure("TButton", font=_font)
        style.configure("TEntry", font=_font)
        style.configure("TCheckbutton", font=_font)
        style.configure("TRadiobutton", font=_font)
        style.configure("TCombobox", font=_font)
        style.configure("TLabelframe", font=_font)
        style.configure("TLabelframe.Label", font=_font_bold)
        style.configure("Treeview", font=_font)
        style.configure("Treeview.Heading", font=_font_bold)
        style.configure("TSpinbox", font=_font)
        # Treeview (별도 함수에서 행 높이, 색상 등도 설정)
        apply_treeview_style()
        try:
            self.root.option_add("*Font", (FONT_FAMILY, TK_FONT_PT))
            self.root.option_add("*Menu*Font", (FONT_FAMILY, TK_FONT_PT))
            self.root.option_add("*Listbox*Font", (FONT_FAMILY, TK_FONT_PT))
            self.root.option_add("*TCombobox*Listbox*Font", (FONT_FAMILY, TK_FONT_PT))
        except Exception:
            pass

    def _build_ui(self):
        """CustomTkinter 기반 애플리케이션 프레임워크 구축."""
        self.main_container = ctk.CTkFrame(self.root, fg_color="transparent")
        self.main_container.pack(fill="both", expand=True, padx=12, pady=12)

        # 상단/중앙 탭 영역 (CTkTabview)
        self.tabview = ctk.CTkTabview(
            self.main_container,
            corner_radius=10,
            fg_color=COLOR_BG,
        )
        if hasattr(self.tabview, "_segmented_button"):
            self.tabview._segmented_button.configure(font=get_font(13, "bold"))

        # 하위 호환성을 위해 self.notebook 래퍼 지정
        self.notebook = self.tabview

        # 탭 생성
        tab_sync_frame = self.tabview.add(f" {t('gui.tabs.sync')} ")
        tab_calibre_frame = self.tabview.add(f" {t('gui.tabs.calibre')} ")
        tab_history_frame = self.tabview.add(f" {t('gui.tabs.history')} ")
        tab_device_frame = self.tabview.add(f" {t('gui.tabs.device')} ")
        tab_settings_frame = self.tabview.add(f" {t('gui.tabs.settings')} ")

        # 탭 컴포넌트 실체화 — 반드시 pack()으로 부모 프레임에 배치해야 보임
        self.tab_sync = SyncTab(tab_sync_frame, self)
        self.tab_sync.pack(fill="both", expand=True)

        self.tab_calibre = CalibreTab(tab_calibre_frame, self)
        self.tab_calibre.pack(fill="both", expand=True)

        self.tab_history = HistoryTab(tab_history_frame, self)
        self.tab_history.pack(fill="both", expand=True)

        self.tab_device_files = DeviceFilesTab(tab_device_frame, self)
        self.tab_device_files.pack(fill="both", expand=True)

        self.tab_settings = SettingsTab(tab_settings_frame, self)
        self.tab_settings.pack(fill="both", expand=True)

        # 하단 동기화 컨트롤 및 로그 바 (BottomBar)
        # 하단 바를 먼저 pack 해야 창이 작아져도 실행 버튼이 잘리지 않는다.
        self.bottom_container = ctk.CTkFrame(
            self.main_container, fg_color="transparent"
        )
        self.bottom_container.pack(fill="x", side="bottom")

        self.bottom_bar = BottomBar(self.bottom_container, self)
        self.bottom_bar.pack(fill="both", expand=True)

        self.tabview.pack(fill="both", expand=True, pady=(0, 8))

        self._bind_shortcuts()
        enable_keyboard_access(self.main_container)

    def _bind_shortcuts(self) -> None:
        """Ctrl+1~5: 탭 이동, F5: 현재 탭 새로고침."""
        for index in range(5):
            self.root.bind(
                f"<Control-Key-{index + 1}>",
                lambda _e, i=index: self._show_tab(i),
            )
        self.root.bind("<F5>", self._refresh_current_tab)

    def _refresh_current_tab(self, _event=None) -> None:
        names = list(getattr(self.tabview, "_name_list", []))
        try:
            index = names.index(self.tabview.get())
        except ValueError:
            return
        if index == 0:
            self.tab_sync._refresh_schedule_status()
        elif index == 1:
            if self.tab_calibre.calibre_conn_btn.cget("state") != "disabled":
                self.tab_calibre._test_and_load_calibre()
        elif index == 2:
            self.tab_history._refresh_history()
        elif index == 3:
            self.tab_device_files.refresh()
