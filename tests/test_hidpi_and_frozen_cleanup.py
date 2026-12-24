"""고배율 글자 크기와 one-file 임시 폴더 정리 회귀 테스트."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from websync.core import frozen_cleanup as fc
from websync.gui import widgets as w

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("scale", (1.0, 1.5, 2.0))
def test_tk_fonts_and_rows_follow_display_scale(monkeypatch, scale):
    monkeypatch.setattr(w, "ui_scale", lambda: scale)
    assert w.tk_font() == (w.FONT_FAMILY, -round(13 * scale))
    assert w.tk_font(weight="bold")[-1] == "bold"
    assert w._row_height() == round(30 * scale)


def test_gui_has_no_unscaled_tk_font_tuples():
    for path in (ROOT / "websync" / "gui").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "TK_FONT_PT" not in text, path.name
        assert "font=(FONT_FAMILY" not in text, path.name
        assert 'font=("Malgun' not in text, path.name


@pytest.mark.parametrize(
    "path, create",
    (
        ("websync/gui/app_core/app.py", "self.root = ScaledRoot()"),
        ("websync/gui/config_recovery.py", "root = tk.Tk()"),
        ("x3_websync.py", "_root = _tk.Tk()"),
    ),
)
def test_dpi_awareness_is_enabled_before_first_tk_window(path, create):
    text = (ROOT / path).read_text(encoding="utf-8")
    assert 0 < text.index(" enable_dpi_awareness()") < text.index(create)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPI API")
def test_tk_reports_the_same_dpi_as_the_monitor():
    code = (
        "from websync.gui.dpi import enable_dpi_awareness as e; e()\n"
        "from websync.gui.widgets import ScaledRoot, window_scale\n"
        "r = ScaledRoot(); r.withdraw()\n"
        "print(abs(r.winfo_fpixels('1i') / 96 - window_scale(r)) < 0.05)"
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if "TclError" in done.stderr:
        pytest.skip("display not available")
    assert done.stdout.strip() == "True", done.stderr


def test_relocate_moves_every_binary_and_leaves_other_files(tmp_path):
    bundle, trash = tmp_path / "_MEI1", tmp_path / "trash"
    (bundle / "sub").mkdir(parents=True)
    for name in ("a.dll", "sub/a.dll", "sub/b.PYD", "sub/data.json"):
        (bundle / name).write_bytes(b"x")
    assert fc.relocate_binaries(bundle, trash) == 3
    assert [p.name for p in bundle.rglob("*") if p.is_file()] == ["data.json"]
    assert len([p for p in trash.rglob("*") if p.is_file()]) == 3


@pytest.mark.skipif(sys.platform != "win32", reason="Windows image mapping")
def test_relocate_works_while_a_dll_is_loaded(tmp_path):
    import _ctypes
    import ctypes
    import shutil

    bundle, trash = tmp_path / "_MEI1", tmp_path / "trash"
    bundle.mkdir()
    dll = bundle / "held.dll"
    shutil.copy2(os.path.join(os.environ["SystemRoot"], "System32", "version.dll"), dll)
    handle = ctypes.WinDLL(str(dll))._handle
    try:
        with pytest.raises(OSError):
            dll.unlink()
        assert fc.relocate_binaries(bundle, trash) == 1
        bundle.rmdir()  # 부트로더가 하는 일: 이제 폴더를 지울 수 있다
    finally:
        _ctypes.FreeLibrary(handle)


def test_purge_removes_old_entries_and_keeps_recent_and_foreign_files(tmp_path):
    old, recent, loose = tmp_path / "old", tmp_path / "recent", tmp_path / "note.txt"
    old.mkdir()
    (old / "a.dll").write_bytes(b"x")
    recent.mkdir()
    loose.write_text("keep")
    now = recent.stat().st_mtime + 5
    os.utime(old, (now - 3600, now - 3600))
    fc.purge_trash(tmp_path, now=now)
    assert not old.exists() and recent.exists() and loose.exists()


def test_cleanup_is_not_registered_for_source_runs():
    assert fc.register_frozen_cleanup() is False


def test_cleanup_is_registered_before_other_app_imports():
    text = (ROOT / "x3_websync.py").read_text(encoding="utf-8")
    first = text.index("\nregister_frozen_cleanup()")
    assert first < text.index("from websync import __version__")
