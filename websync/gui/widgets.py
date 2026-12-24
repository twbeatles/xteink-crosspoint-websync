"""공통 CustomTkinter 위젯, 테마 색상 상수 및 헬퍼 함수."""

from __future__ import annotations

import tkinter as tk
import weakref
from tkinter import ttk

import customtkinter as ctk

# CustomTkinter 기본 설정
ctk.set_appearance_mode("System")  # "System", "Dark", "Light"
ctk.set_default_color_theme("blue")  # "blue", "green", "dark-blue"
try:
    from customtkinter.windows.widgets.theme.theme_manager import (
        ThemeManager as _ThemeManager,
    )

    _ThemeManager.theme["CTkFont"]["family"] = "Malgun Gothic"
except Exception:
    pass

FONT_FAMILY = "Malgun Gothic"
# tk/ttk 위젯 본문 크기 (배율 100% 기준 픽셀, CTk 본문과 같은 단위)
TK_FONT_PX = 13


def ui_scale() -> float:
    """현재 화면 배율. CTk 위젯과 같은 값을 써서 tk/ttk 위젯도 함께 커지게 한다."""
    root = getattr(tk, "_default_root", None)
    return window_scale(root) if root is not None else 1.0


def scaled_px(value: float) -> int:
    """배율 100% 기준 픽셀을 물리 픽셀로 바꾼다 (tk/ttk 위젯용)."""
    return round(value * ui_scale())


def tk_font(size: int = TK_FONT_PX, weight: str = "normal") -> tuple:
    """tk/ttk 위젯용 맑은 고딕. 음수 크기는 픽셀이라 Tk의 DPI 추정값에 영향받지 않는다."""
    font = (FONT_FAMILY, -scaled_px(size))
    return (*font, weight) if weight != "normal" else font


def get_font(size: int = 12, weight: str = "normal") -> ctk.CTkFont:
    """맑은 고딕 기반 CustomTkinter 폰트 생성 헬퍼."""
    return ctk.CTkFont(family=FONT_FAMILY, size=size, weight=weight)


def get_dropdown_font(size: int = 12) -> ctk.CTkFont:
    """드롭다운 목록용 맑은 고딕 폰트 (본문과 동일 패밀리로 고정)."""
    return ctk.CTkFont(family=FONT_FAMILY, size=size)


def make_option_menu(
    master, *, font_size: int = 12, dropdown_size: int | None = None, **kwargs
) -> ctk.CTkOptionMenu:
    """맑은 고딕 고정 CTkOptionMenu (버튼·드롭다운 목록 모두 적용)."""
    kwargs.setdefault("font", get_font(font_size))
    kwargs.setdefault("dropdown_font", get_dropdown_font(dropdown_size or font_size))
    return ctk.CTkOptionMenu(master, **kwargs)


def make_combobox(
    master, *, font_size: int = 12, dropdown_size: int | None = None, **kwargs
) -> ctk.CTkComboBox:
    """맑은 고딕 고정 CTkComboBox (입력칸·드롭다운 목록 모두 적용)."""
    kwargs.setdefault("font", get_font(font_size))
    kwargs.setdefault("dropdown_font", get_dropdown_font(dropdown_size or font_size))
    return ctk.CTkComboBox(master, **kwargs)


def apply_global_fonts(root: tk.Misc | None = None) -> None:
    """tkinter/ttk 전역 폰트를 맑은 고딕으로 고정한다."""
    try:
        from customtkinter.windows.widgets.theme.theme_manager import (
            ThemeManager as _TM,
        )

        _TM.theme["CTkFont"]["family"] = FONT_FAMILY
    except Exception:
        pass
    import tkinter.font as tkfont

    for fname in (
        "TkDefaultFont",
        "TkTextFont",
        "TkMenuFont",
        "TkHeadingFont",
        "TkCaptionFont",
        "TkSmallCaptionFont",
        "TkIconFont",
        "TkTooltipFont",
        "TkFixedFont",
    ):
        try:
            tkfont.nametofont(fname).configure(family=FONT_FAMILY)
        except Exception:
            continue
    target = root
    if target is None:
        try:
            target = tk._default_root
        except Exception:
            target = None
    if target is not None:
        try:
            target.option_add("*Font", tk_font())
            target.option_add("*Menu*Font", tk_font())
            target.option_add("*Listbox*Font", tk_font())
            target.option_add("*TCombobox*Listbox*Font", tk_font())
        except Exception:
            pass
    try:
        style = ttk.Style()
        _font = tk_font()
        _font_bold = tk_font(weight="bold")
        style.configure(".", font=_font)
        style.configure("TLabel", font=_font)
        style.configure("TButton", font=_font)
        style.configure("TEntry", font=_font)
        style.configure("TCheckbutton", font=_font)
        style.configure("TRadiobutton", font=_font)
        style.configure("TCombobox", font=_font)
        style.configure("TSpinbox", font=_font)
        style.configure("TLabelframe", font=_font)
        style.configure("TLabelframe.Label", font=_font_bold)
        style.configure("Treeview", font=_font, rowheight=_row_height())
        style.configure("Treeview.Heading", font=_font_bold)
    except Exception:
        pass


# 테마 색상 정의 (Light, Dark 튜플). 위젯에는 항상 튜플째 넘긴다 — [0]만 쓰면 다크 모드에서
# 라이트 색이 남는다. 글자색은 카드·창 배경에서 4.5:1 이상을 유지한다 (tests/test_gui_tokens.py).
COLOR_BG = ("#f1f3f5", "#1a1d20")  # 메인 창 배경
COLOR_CARD_BG = ("#ffffff", "#24282d")  # 카드 및 서브 패널 배경
COLOR_CARD_BORDER = ("#dee2e6", "#343a40")  # 카드 테두리
COLOR_FG = ("#212529", "#f8f9fa")  # 주 텍스트
COLOR_SECONDARY_FG = ("#5c636a", "#adb5bd")  # 보조 텍스트
COLOR_ACCENT = ("#0b5ed7", "#6ea8fe")  # 포인트 파랑 (글자·테두리·링크)
COLOR_SUCCESS = ("#146c43", "#20c997")  # 성공/초록
COLOR_DANGER = ("#b02a37", "#ea868f")  # 에러/빨강
COLOR_WARNING = ("#984c0c", "#ffa94d")  # 경고/주황
COLOR_NEUTRAL = ("#e9ecef", "#343a40")  # 보조 버튼 배경
COLOR_NEUTRAL_HOVER = ("#ced4da", "#495057")  # 보조 버튼 hover
COLOR_ACCENT_SOFT = ("#e7f1ff", "#1f2d44")  # 안내 배너 배경
COLOR_CONTROL_BORDER = ("#868e96", "#6c757d")  # 입력칸·체크박스 테두리
COLOR_DISABLED_FG = ("#868e96", "#7d858c")  # 비활성 컨트롤 글자
COLOR_MUTED_ROW = ("#6c757d", "#8f979f")  # 꺼진 소스·선택 해제한 행

# 채운 버튼 (흰 글자와 함께 쓴다)
COLOR_ON_FILL = ("#ffffff", "#ffffff")
COLOR_ACCENT_FILL = ("#0d6efd", "#0d6efd")
COLOR_ACCENT_FILL_HOVER = ("#0b5ed7", "#0b5ed7")
COLOR_DANGER_FILL = ("#c82333", "#b02a37")
COLOR_DANGER_FILL_HOVER = ("#a71d2a", "#8f222d")


def themed(color: tuple[str, str]) -> str:
    """현재 모드의 단일 색 (튜플을 받지 못하는 tk/ttk 위젯용)."""
    return color[1 if ctk.get_appearance_mode() == "Dark" else 0]


def apply_theme_tokens() -> None:
    """CTk 기본 테마를 앱 토큰으로 덮어써, 색을 지정하지 않은 위젯도 같은 색을 쓰게 한다.

    ctk.set_default_color_theme() 는 테마를 다시 읽으므로 그 뒤에 호출해야 한다.
    """
    theme = ctk.ThemeManager.theme
    fill = {"fg_color": COLOR_ACCENT_FILL, "hover_color": COLOR_ACCENT_FILL_HOVER}
    dropdown = {
        "border_color": COLOR_CONTROL_BORDER,
        "button_color": COLOR_NEUTRAL_HOVER,
        "button_hover_color": COLOR_CONTROL_BORDER,
        "text_color": COLOR_FG,
        "text_color_disabled": COLOR_DISABLED_FG,
    }
    tokens = {
        "CTk": {"fg_color": COLOR_BG},
        "CTkToplevel": {"fg_color": COLOR_BG},
        "CTkFrame": {"fg_color": COLOR_BG, "top_fg_color": COLOR_BG},
        "CTkLabel": {"text_color": COLOR_FG},
        "CTkButton": {
            **fill,
            "text_color": COLOR_ON_FILL,
            "text_color_disabled": COLOR_DISABLED_FG,
        },
        "CTkEntry": {
            "border_width": 1,
            "border_color": COLOR_CONTROL_BORDER,
            "text_color": COLOR_FG,
            "placeholder_text_color": ("#6c757d", "#adb5bd"),
        },
        "CTkCheckBox": {
            **fill,
            "border_width": 2,
            "border_color": COLOR_CONTROL_BORDER,
            "checkmark_color": COLOR_ON_FILL,
            "text_color": COLOR_FG,
        },
        "CTkRadioButton": {
            **fill,
            "border_width_unchecked": 2,
            "border_color": COLOR_CONTROL_BORDER,
            "text_color": COLOR_FG,
        },
        "CTkProgressBar": {
            "fg_color": COLOR_NEUTRAL,
            "progress_color": COLOR_ACCENT_FILL,
        },
        "CTkOptionMenu": {**dropdown, "fg_color": COLOR_NEUTRAL},
        "CTkComboBox": {**dropdown, "border_width": 1},
        "CTkSegmentedButton": {
            "fg_color": ("#dee2e6", "#2b3035"),
            "unselected_color": ("#dee2e6", "#2b3035"),
            "unselected_hover_color": COLOR_NEUTRAL_HOVER,
            "selected_color": ("#b6d4fe", "#0d6efd"),
            "selected_hover_color": ("#9ec5fe", "#0b5ed7"),
            "text_color": COLOR_FG,
        },
    }
    for name, values in tokens.items():
        section = theme.get(name)
        if isinstance(section, dict):
            for key, value in values.items():
                section[key] = list(value) if isinstance(value, tuple) else value


apply_theme_tokens()


def window_scale(window: tk.Misc) -> float:
    """CTk 창의 DPI 배율 (일반 tk 창·조회 실패는 1.0)."""
    try:
        return max(0.4, float(window._get_window_scaling()))  # type: ignore[attr-defined]
    except Exception:
        return 1.0


def fit_window_size(
    width: int,
    height: int,
    screen_w: int,
    screen_h: int,
    scale: float = 1.0,
    *,
    margin_w: int = 24,
    margin_h: int = 96,
) -> tuple[int, int]:
    """원하는 논리 크기를 화면 안에 들어오게 줄인다.

    CTk geometry() 는 논리 크기에 배율을 곱하므로 화면(물리 픽셀)을 배율로 나눠 비교한다.
    margin_h 는 작업 표시줄과 제목 표시줄 몫(물리 픽셀)이다.
    """
    scale = scale if scale > 0 else 1.0
    max_w = int((screen_w - margin_w) / scale)
    max_h = int((screen_h - margin_h * scale) / scale)
    return max(320, min(width, max_w)), max(240, min(height, max_h))


def center_window(
    window: tk.Misc, width: int | None = None, height: int | None = None
) -> None:
    """창을 화면 중앙에 배치합니다."""
    window.update_idletasks()
    w = width or window.winfo_width()
    h = height or window.winfo_height()
    # geometry 의 크기는 배율이 곱해지고 위치는 물리 픽셀 그대로다
    scale = window_scale(window) if (width and height) else 1.0
    x = max(0, int(window.winfo_screenwidth() - w * scale) // 2)
    y = max(0, int(window.winfo_screenheight() - h * scale - 48) // 2)
    if width and height:
        window.geometry(f"{width}x{height}+{x}+{y}")
    else:
        window.geometry(f"+{x}+{y}")


def setup_dialog(
    dialog: tk.Toplevel | ctk.CTkToplevel,
    root: tk.Misc,
    width: int,
    height: int,
    *,
    resizable: bool = True,
) -> None:
    """모달 다이얼로그 초기 설정."""
    dialog.transient(root)
    if hasattr(dialog, "grab_set"):
        dialog.grab_set()
    dialog.resizable(resizable, resizable)
    width, height = fit_window_size(
        width,
        height,
        dialog.winfo_screenwidth(),
        dialog.winfo_screenheight(),
        window_scale(dialog),
    )
    dialog.minsize(min(width, 460), min(height, 260))
    center_window(dialog, width, height)
    # 호출자가 위젯을 다 만든 뒤 키보드 접근을 붙인다
    dialog.after(120, lambda: enable_keyboard_access(dialog))


def bind_widget_mousewheel(widget: tk.Misc, handler) -> None:
    """마우스휠 스크롤 이벤트 재귀 바인딩."""
    widget.bind("<MouseWheel>", handler, add="+")
    for child in widget.winfo_children():
        if child.winfo_class() in (
            "Treeview",
            "Text",
            "TCombobox",
            "TSpinbox",
            "CTkTextbox",
            "CTkScrollableFrame",
        ):
            continue
        bind_widget_mousewheel(child, handler)


def bind_text_mousewheel(text_widget: tk.Text | ctk.CTkTextbox) -> None:
    """텍스트 위젯 스크롤 바인딩."""

    def _on_mousewheel(event):
        text_widget.yview_scroll(int(-1 * (event.delta / 120)), "units")
        return "break"

    text_widget.bind("<MouseWheel>", _on_mousewheel)


class CardFrame(ctk.CTkFrame):
    """현대적인 둥근 모서리와 가독성이 높은 카드 패널 컴포넌트."""

    def __init__(
        self, master, title: str | None = None, subtitle: str | None = None, **kwargs
    ):
        kwargs.setdefault("fg_color", COLOR_CARD_BG)
        kwargs.setdefault("border_color", COLOR_CARD_BORDER)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("corner_radius", 10)
        super().__init__(master, **kwargs)
        self.header_right: ctk.CTkFrame | None = None

        if title:
            title_frame = ctk.CTkFrame(self, fg_color="transparent")
            title_frame.pack(fill="x", padx=14, pady=(12, 6))
            title_lbl = ctk.CTkLabel(
                title_frame,
                text=title,
                font=get_font(16, "bold"),
                text_color=COLOR_FG,
                anchor="w",
            )
            title_lbl.pack(side="left")
            if subtitle:
                sub_lbl = ctk.CTkLabel(
                    title_frame,
                    text=subtitle,
                    font=get_font(12),
                    text_color=COLOR_SECONDARY_FG,
                    anchor="w",
                )
                sub_lbl.pack(side="left", padx=(10, 0))
            self.header_right = ctk.CTkFrame(
                title_frame, fg_color="transparent", width=1, height=1
            )
            self.header_right.pack(side="right")


class AppButton(ctk.CTkButton):
    """비활성일 때 채움색도 중립색으로 바꾸는 버튼.

    CTkButton 은 비활성 상태에서 글자색만 바꿔, 파란 버튼이 계속 눌러질 것처럼 보인다.
    """

    def _draw(self, no_color_updates=False):
        fill = self._fg_color
        if self._state != "disabled" or fill == "transparent":
            super()._draw(no_color_updates)
            return
        self._fg_color = COLOR_NEUTRAL
        try:
            super()._draw(no_color_updates)
        finally:
            self._fg_color = fill


def make_button(
    parent,
    text: str,
    command=None,
    *,
    kind: str = "primary",
    width: int = 100,
    height: int = 32,
    bold: bool = False,
    **kwargs,
) -> AppButton:
    """일관된 스타일의 버튼 (kind: primary / secondary / danger)."""
    if kind == "secondary":
        kwargs.setdefault("fg_color", COLOR_NEUTRAL)
        kwargs.setdefault("hover_color", COLOR_NEUTRAL_HOVER)
        kwargs.setdefault("text_color", COLOR_FG)
    elif kind == "danger":
        kwargs.setdefault("fg_color", COLOR_DANGER_FILL)
        kwargs.setdefault("hover_color", COLOR_DANGER_FILL_HOVER)
    return AppButton(
        parent,
        text=text,
        command=command,
        font=get_font(12, "bold" if bold else "normal"),
        width=width,
        height=height,
        corner_radius=kwargs.pop("corner_radius", 6),
        **kwargs,
    )


class Tooltip:
    """마우스를 올리면 짧은 도움말을 띄우는 가벼운 툴팁."""

    def __init__(self, widget: tk.Misc, text: str, *, delay_ms: int = 450):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._after_id: str | None = None
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        try:
            self._after_id = self.widget.after(self.delay_ms, self._show)
        except tk.TclError:
            self._after_id = None

    def _cancel(self) -> None:
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _show(self) -> None:
        self._after_id = None
        if self._tip is not None or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            tip = tk.Toplevel(self.widget)
            tip.wm_overrideredirect(True)
            tip.wm_geometry(f"+{x}+{y}")
            tk.Label(
                tip,
                text=self.text,
                justify="left",
                background="#333a40",
                foreground="#ffffff",
                padx=scaled_px(8),
                pady=scaled_px(5),
                wraplength=scaled_px(360),
                font=tk_font(),
            ).pack()
            self._tip = tip
        except tk.TclError:
            self._tip = None

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None


_MUTED_TREES: "weakref.WeakSet[ttk.Treeview]" = weakref.WeakSet()


def tag_muted_rows(tree: ttk.Treeview) -> None:
    """'muted' 태그 행을 흐리게 표시하고, 테마가 바뀌면 색도 따라가게 한다."""
    _MUTED_TREES.add(tree)
    tree.tag_configure("muted", foreground=themed(COLOR_MUTED_ROW))


def _row_height() -> int:
    """행 높이는 물리 픽셀 단위라 화면 배율을 직접 곱한다."""
    return scaled_px(30)


def apply_treeview_style(tree: ttk.Treeview | None = None) -> None:
    """ttk 위젯(Treeview·버튼·라벨 등)에 현재 테마의 토큰을 적용한다."""
    style = ttk.Style()
    style.theme_use("clam")
    card, fg = themed(COLOR_CARD_BG), themed(COLOR_FG)
    neutral, border = themed(COLOR_NEUTRAL), themed(COLOR_CARD_BORDER)
    font = tk_font()
    font_bold = tk_font(weight="bold")

    style.configure(
        ".",
        background=card,
        foreground=fg,
        font=font,
        bordercolor=border,
        lightcolor=border,
        darkcolor=border,
        troughcolor=themed(COLOR_BG),
        focuscolor=themed(COLOR_ACCENT),
    )
    style.configure("TLabelframe.Label", background=card, foreground=fg, font=font_bold)
    style.configure("TButton", background=neutral, foreground=fg, padding=(scaled_px(8), scaled_px(4)))
    style.map(
        "TButton",
        background=[("active", themed(COLOR_NEUTRAL_HOVER))],
        foreground=[("disabled", themed(COLOR_DISABLED_FG))],
    )
    style.configure("TRadiobutton", background=card, foreground=fg)
    style.map("TRadiobutton", background=[("active", neutral)])
    style.configure("TScrollbar", background=neutral, arrowcolor=fg)
    style.map("TScrollbar", background=[("active", themed(COLOR_NEUTRAL_HOVER))])

    for name in ("CTk.Treeview", "Treeview"):
        style.configure(
            name,
            background=card,
            fieldbackground=card,
            foreground=fg,
            rowheight=_row_height(),
            borderwidth=0,
            font=font,
        )
        style.map(
            name,
            background=[("selected", COLOR_ACCENT_FILL[0])],
            foreground=[("selected", COLOR_ON_FILL[0])],
        )
        style.configure(
            f"{name}.Heading",
            background=neutral,
            foreground=fg,
            relief="flat",
            font=font_bold,
            padding=(scaled_px(6), scaled_px(4)),
        )
        style.map(
            f"{name}.Heading",
            background=[("active", themed(COLOR_NEUTRAL_HOVER))],
        )
    # 테두리 없는 영역만 남긴다 (clam 기본 3D 테두리 제거)
    style.layout("CTk.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    for item in list(_MUTED_TREES):
        try:
            item.tag_configure("muted", foreground=themed(COLOR_MUTED_ROW))
        except tk.TclError:
            continue


_SCALED_TREES: "weakref.WeakSet[_AlignedTreeview]" = weakref.WeakSet()


class _AlignedTreeview(ttk.Treeview):
    """열 제목을 내용과 같은 쪽으로 정렬하고, 열 너비에 화면 배율을 곱하는 Treeview."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._column_scale = ui_scale()
        _SCALED_TREES.add(self)

    def column(self, column, option=None, **kw):
        if "anchor" in kw:
            self.heading(column, anchor=kw["anchor"])
        for key in ("width", "minwidth"):
            if key in kw:
                kw[key] = round(kw[key] * self._column_scale)
        return super().column(column, option, **kw)

    def rescale_columns(self) -> None:
        """배율이 바뀌면(모니터 이동) 사용자가 조절한 너비 비율을 유지하며 다시 맞춘다."""
        ratio = ui_scale() / self._column_scale
        if ratio == 1:
            return
        base = super()
        for name in self["columns"]:
            sizes = {
                key: round(base.column(name, key) * ratio)
                for key in ("width", "minwidth")
            }
            base.column(name, **sizes)
        self._column_scale *= ratio


class ScaledRoot(ctk.CTk):
    """배율이 다른 모니터로 옮기면 tk/ttk 글꼴·행 높이·열 너비도 함께 맞추는 메인 창."""

    def _set_scaling(self, new_widget_scaling, new_window_scaling):
        super()._set_scaling(new_widget_scaling, new_window_scaling)
        apply_global_fonts(self)
        apply_treeview_style()
        for tree in list(_SCALED_TREES):
            try:
                tree.rescale_columns()
            except tk.TclError:
                continue


def create_scrolled_tree(
    parent,
    columns,
    show: str = "headings",
    height: int = 10,
    *,
    padx: int = 10,
    pady: int = 8,
    empty_text: str = "",
    **tree_kwargs,
) -> ttk.Treeview:
    """스크롤 Treeview. 스크롤바는 넘칠 때만 보이고, 행이 없으면 empty_text 를 보여 준다."""
    wrapper = ctk.CTkFrame(
        parent,
        fg_color=COLOR_CARD_BG,
        border_width=1,
        border_color=COLOR_CARD_BORDER,
        corner_radius=0,
    )
    wrapper.pack(fill="both", expand=True, padx=padx, pady=pady)
    wrapper.grid_rowconfigure(0, weight=1)
    wrapper.grid_columnconfigure(0, weight=1)
    tree = _AlignedTreeview(
        wrapper,
        columns=columns,
        show=show,
        height=height,
        style="CTk.Treeview",
        **tree_kwargs,
    )
    apply_treeview_style(tree)
    for col in columns:
        tree.heading(col, anchor="w")

    empty = ctk.CTkLabel(
        wrapper,
        text=empty_text,
        font=get_font(13),
        text_color=COLOR_SECONDARY_FG,
        fg_color=COLOR_CARD_BG,
        justify="center",
    )

    def refresh_empty() -> None:
        try:
            if empty.cget("text") and not tree.get_children():
                empty.configure(wraplength=max(200, wrapper.winfo_width() - 80))
                empty.place(relx=0.5, rely=0.58, anchor="center")
                empty.lift()
            else:
                empty.place_forget()
        except tk.TclError:
            pass

    def set_empty_text(text: str) -> None:
        empty.configure(text=text)
        refresh_empty()

    def auto_hide(bar: ctk.CTkScrollbar):
        def update(first, last):
            if float(first) <= 0.0 and float(last) >= 1.0:
                bar.grid_remove()
            else:
                bar.grid()
            bar.set(first, last)
            # 행을 넣고 뺄 때마다 yscrollcommand 가 불리므로 빈 상태도 여기서 맞춘다
            tree.after_idle(refresh_empty)

        return update

    vsb = ctk.CTkScrollbar(wrapper, orientation="vertical", command=tree.yview)
    hsb = ctk.CTkScrollbar(wrapper, orientation="horizontal", command=tree.xview)
    tree.grid(row=0, column=0, sticky="nsew", padx=(1, 2), pady=(1, 2))
    vsb.grid(row=0, column=1, sticky="ns", padx=(0, 1), pady=1)
    hsb.grid(row=1, column=0, sticky="ew", padx=1)
    tree.configure(yscrollcommand=auto_hide(vsb), xscrollcommand=auto_hide(hsb))
    tree.set_empty_text = set_empty_text  # type: ignore[attr-defined]
    tree.after_idle(refresh_empty)
    return tree


# ----------------------------------------------------------------------
# 키보드 접근
# ----------------------------------------------------------------------


def _bind_focus_ring(widget, canvas: tk.Misc, option: str, extra: dict) -> None:
    """포커스를 받으면 테두리를 강조하고, 잃으면 원래 값으로 되돌린다."""
    saved: dict = {}

    def on_focus(_event=None):
        try:
            if not saved:
                for key in (option, *extra):
                    saved[key] = widget.cget(key)
            widget.configure(**{option: COLOR_FG, **extra})
        except (tk.TclError, ValueError):
            saved.clear()

    def on_blur(_event=None):
        try:
            if saved:
                widget.configure(**saved)
        except (tk.TclError, ValueError):
            pass
        saved.clear()

    canvas.bind("<FocusIn>", on_focus, add="+")
    canvas.bind("<FocusOut>", on_blur, add="+")


def enable_keyboard_access(container: tk.Misc) -> None:
    """CTk 버튼·체크박스·라디오·드롭다운을 Tab 으로 옮겨 다니고 Space/Enter 로 누르게 한다.

    CTk 위젯은 기본적으로 포커스를 받지 않는다. 나중에 추가된 위젯을 위해 여러 번 불러도 된다.
    """
    specs = (
        (ctk.CTkButton, "invoke", "border_color", {"border_width": 2}),
        (ctk.CTkCheckBox, "toggle", "border_color", {}),
        (ctk.CTkRadioButton, "invoke", "border_color", {}),
        (ctk.CTkOptionMenu, "_clicked", "button_color", {}),
    )
    stack: list[tk.Misc] = [container]
    while stack:
        widget = stack.pop()
        try:
            # 탭 전환 버튼은 Ctrl+숫자로 다룬다 (내부 버튼 테두리를 건드리지 않는다)
            if isinstance(widget, ctk.CTkSegmentedButton):
                continue
            stack.extend(widget.winfo_children())
        except tk.TclError:
            continue
        for cls, action, option, extra in specs:
            canvas = getattr(widget, "_canvas", None)
            if not isinstance(widget, cls) or canvas is None:
                continue
            if getattr(widget, "_ws_keyboard", False):
                break
            widget._ws_keyboard = True  # type: ignore[attr-defined]

            def focusable(_path=None, w=widget):
                # Tk 는 takefocus 값으로 "0"/"1" 을 기대한다
                try:
                    return "0" if w.cget("state") == "disabled" else "1"
                except (tk.TclError, ValueError):
                    return "0"

            canvas.configure(takefocus=canvas.register(focusable))

            def run(_event=None, w=widget, name=action):
                if w.cget("state") != "disabled":
                    getattr(w, name)()
                return "break"

            canvas.bind("<space>", run, add="+")
            canvas.bind("<Return>", run, add="+")
            _bind_focus_ring(widget, canvas, option, extra)
            break


def create_scrollable_frame(parent) -> ctk.CTkScrollableFrame:
    """CustomTkinter 세로 스크롤 가능 프레임을 생성합니다."""
    scrollable_frame = ctk.CTkScrollableFrame(
        parent, fg_color="transparent", corner_radius=0
    )
    scrollable_frame.pack(fill="both", expand=True)
    return scrollable_frame
