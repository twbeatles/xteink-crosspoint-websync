"""UI 토큰·창 크기·결과물(표지·테마·대시보드)의 가독성 계약."""

import io
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from websync.gui import widgets as w
from websync.gui.app_core.sync_control import AppSyncControlMixin
from websync.gui.tab_history import HistoryTab
from websync.pipeline.statuses import COMPLETED, ERRORS

ROOT = Path(__file__).resolve().parents[1]


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("mode", (0, 1))
@pytest.mark.parametrize(
    "name",
    ("FG", "SECONDARY_FG", "ACCENT", "SUCCESS", "DANGER", "WARNING"),
)
def test_text_tokens_meet_contrast_on_card_and_window(name, mode):
    color = getattr(w, f"COLOR_{name}")[mode]
    for surface in (w.COLOR_CARD_BG, w.COLOR_BG):
        assert _contrast(color, surface[mode]) >= 4.5


@pytest.mark.parametrize("mode", (0, 1))
def test_filled_and_neutral_button_text_contrast(mode):
    for fill in (
        w.COLOR_ACCENT_FILL,
        w.COLOR_ACCENT_FILL_HOVER,
        w.COLOR_DANGER_FILL,
        w.COLOR_DANGER_FILL_HOVER,
    ):
        assert _contrast(w.COLOR_ON_FILL[mode], fill[mode]) >= 4.5
    assert _contrast(w.COLOR_FG[mode], w.COLOR_NEUTRAL[mode]) >= 4.5
    assert _contrast(w.COLOR_MUTED_ROW[mode], w.COLOR_CARD_BG[mode]) >= 4.5


def test_gui_never_pins_a_token_to_one_mode():
    for path in (ROOT / "websync" / "gui").rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "COLOR_ACCENT_FILL[0]" in line or "COLOR_ON_FILL[0]" in line:
                continue  # 두 모드 값이 같은 채움색
            assert not re.search(r"\bCOLOR_\w+\[[01]\]", line), f"{path.name}: {line}"


def test_gui_uses_app_button_so_disabled_fill_is_neutral():
    for path in (ROOT / "websync" / "gui").rglob("*.py"):
        assert "ctk.CTkButton(" not in path.read_text(encoding="utf-8"), path.name


def test_fit_window_size_stays_inside_small_and_scaled_screens():
    assert w.fit_window_size(1100, 860, 1920, 1080) == (1100, 860)
    assert w.fit_window_size(1100, 860, 1366, 768) == (1100, 672)
    width, height = w.fit_window_size(1100, 860, 1920, 1080, 1.5)
    assert width * 1.5 <= 1920 and height * 1.5 <= 1080 - 96


# ----------------------------------------------------------------------
# 동기화 종료 처리 (오류가 난 뒤 화면이 멈추던 회귀)
# ----------------------------------------------------------------------


class _FinishApp(AppSyncControlMixin):
    def __init__(self, result):
        self.root = SimpleNamespace(winfo_exists=lambda: True)
        self.service = MagicMock()
        self.service.get_last_pipeline_result.return_value = result
        self.tab_history = MagicMock()
        self.busy = True
        self.status = None

    def _reset_progress(self):
        pass

    def _set_sync_ui_busy(self, value):
        self.busy = value

    def _log_message(self, _message):
        pass

    def _set_status(self, text, kind="info"):
        self.status = (text, kind)


def test_sync_finish_with_errors_restores_ui_and_offers_retry():
    app = _FinishApp({"status": ERRORS, "failed_sites": ["GeekNews"]})
    app._run_immediate_sync = MagicMock()
    with patch(
        "websync.gui.app_core.sync_control.messagebox.askyesno", return_value=True
    ) as ask:
        app._sync_finished_ui()
    assert app.busy is False
    assert app.status[1] == "error"
    assert "GeekNews" in ask.call_args.args[1]
    app._run_immediate_sync.assert_called_once_with()


def test_sync_finish_success_shows_no_dialog():
    app = _FinishApp({"status": COMPLETED, "success": True})
    with patch("websync.gui.app_core.sync_control.messagebox.askyesno") as ask:
        app._sync_finished_ui()
    ask.assert_not_called()
    assert app.status[1] == "ok"


def test_history_shows_device_names_once_and_keeps_unknown_ids():
    names = {"dev_a": "침실", "dev_old": "침실"}
    assert HistoryTab._describe_devices("dev_a,dev_old,dev_x", names) == "침실, dev_x"
    assert HistoryTab._describe_devices("", names) == ""


# ----------------------------------------------------------------------
# e-ink 결과물
# ----------------------------------------------------------------------


def test_cover_is_light_grayscale_and_keeps_margins():
    image_mod = pytest.importorskip("PIL.Image")
    from websync.epub.cover import make_cover_image

    data = make_cover_image("띄어쓰기없는아주긴한글사이트이름" * 6, 12, "2026-12-24")
    image = image_mod.open(io.BytesIO(data))
    assert image.mode == "L" and image.size == (600, 800)
    histogram = image.histogram()
    assert sum(histogram[230:]) > 600 * 800 * 0.6
    assert sum(histogram[:40]) > 1000
    # 양옆 여백에는 글자가 닿지 않는다
    assert image.crop((0, 0, 40, 800)).getextrema()[0] > 200
    assert image.crop((565, 0, 600, 800)).getextrema()[0] > 200


def test_cover_wrap_breaks_long_words_and_keeps_text():
    from websync.epub.cover import wrap_to_width

    assert wrap_to_width("가나 다라 마바사아자", 5, len) == ["가나 다라", "마바사아자"]
    assert wrap_to_width("abcdefg", 3, len) == ["abc", "def", "g"]
    assert wrap_to_width("", 3, len) == []


def test_builtin_epub_themes_are_grayscale():
    for path in (ROOT / "websync" / "epub" / "themes").glob("*.css"):
        css = path.read_text(encoding="utf-8")
        for code in re.findall(r"#([0-9a-fA-F]{6})\b", css):
            channels = [int(code[i : i + 2], 16) for i in (0, 2, 4)]
            assert max(channels) - min(channels) <= 8, f"{path.name}: #{code}"


# ----------------------------------------------------------------------
# 웹 대시보드
# ----------------------------------------------------------------------


def test_dashboard_pages_are_labelled_and_submit_as_a_form():
    from websync.servers.dashboard.templates_loader import dashboard_html, login_html

    login = login_html()
    assert "<form" in login and 'type="submit"' in login
    assert 'for="token"' in login and 'role="alert"' in login
    dashboard = dashboard_html()
    assert 'role="status"' in dashboard
    assert "JSON.stringify(d" not in dashboard
    for html in (login, dashboard):
        assert "{{" not in html
        assert "prefers-color-scheme: dark" in html
        # 번역문이 스크립트 문자열을 깨뜨리지 않도록 숨김 요소로만 넘긴다
        assert "i18n" not in html
        used = set(re.findall(r"text\('([a-z_]+)'\)", html))
        assert used <= set(re.findall(r'data-key="([a-z_]+)"', html))
        assert not re.search(r">(dashboard|gui|dialog)\.[a-z_.]+<", html)


def test_locale_catalogs_have_the_same_keys_and_placeholders():
    def flatten(node, prefix=""):
        for key, value in node.items():
            if isinstance(value, dict):
                yield from flatten(value, f"{prefix}{key}.")
            else:
                yield f"{prefix}{key}", sorted(re.findall(r"\{(\w+)[^}]*\}", str(value)))

    base = ROOT / "websync" / "i18n" / "locales"
    ko, en = (
        dict(flatten(json.loads((base / f"{lang}.json").read_text(encoding="utf-8"))))
        for lang in ("ko", "en")
    )
    assert ko == en
