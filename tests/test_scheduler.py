import shlex
import sys
from unittest.mock import MagicMock, patch

from websync.scheduler.manager import SchedulerManager

# Windows 스타일 경로 — GitHub Actions(ubuntu)에서도 호스트 OS와 무관하게 동일하게 동작해야 함
_WIN_SCRIPT = r"C:\Users\First Last\x3\x3_websync.py"
_WIN_PROJECT = r"C:\Users\First Last\x3"
_WIN_PYTHON = r"C:\Program Files\Python\python.exe"
_WIN_PYTHONW = r"C:\Program Files\Python\pythonw.exe"


def test_resolve_script_path_preserves_windows_abs_on_any_host():
    """POSIX abspath가 C:\\… 를 CWD 상대경로로 붙이지 않도록 한다 (CI 재발 방지)."""
    resolved = SchedulerManager._resolve_script_path(_WIN_SCRIPT)
    assert resolved == _WIN_SCRIPT
    assert not resolved.startswith("/")  # Linux CWD 접두 금지
    assert SchedulerManager._dirname_for_script(resolved) == _WIN_PROJECT


def test_linux_cron_quotes_paths_with_spaces(tmp_path):
    # Real I/O goes through _backup_crontab, so use isolated storage instead
    # of a hardcoded /tmp path (forbidden by the storage guard, meaningless
    # on Windows). The "my project" space keeps the quoting purpose intact.
    project = tmp_path / "my project"
    mgr = SchedulerManager(script_path=str(project / "x3_websync.py"))
    mgr.project_dir = str(project)

    with patch.object(mgr, "_register_windows"):
        with patch("sys.platform", "linux"):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0)
                mgr.register_daily_task("07", "30")

    cron_input = mock_run.call_args_list[-1].kwargs.get("input", "")
    assert shlex.quote(mgr.project_dir) in cron_input
    assert shlex.quote(mgr.script_path) in cron_input


def test_windows_tr_command_quotes_paths_with_spaces():
    """공백 포함 Windows 경로를 schtasks /tr 문자열에서 따옴표로 감싼다 (Linux CI 포함)."""
    mgr = SchedulerManager(script_path=_WIN_SCRIPT)
    assert mgr.script_path == _WIN_SCRIPT
    assert mgr.project_dir == _WIN_PROJECT
    with patch.object(sys, "executable", _WIN_PYTHON):
        with patch("os.path.exists", return_value=True):
            tr = mgr.build_windows_tr_command()
    assert f'cd /d "{_WIN_PROJECT}"' in tr
    assert f'"{_WIN_SCRIPT}"' in tr
    assert f'"{_WIN_PYTHONW}"' in tr
    assert "--sync" in tr
    # POSIX abspath가 CWD를 Windows 경로 앞에 붙인 회귀 차단
    assert tr.count(_WIN_SCRIPT) == 1


def test_macos_unloads_before_load():
    mgr = SchedulerManager(script_path="/tmp/x3_websync.py")

    with patch("sys.platform", "darwin"):
        with patch("os.path.expanduser", return_value="/tmp/LaunchAgents"):
            with patch("os.makedirs"):
                with patch("os.path.exists", return_value=True):
                    with patch("subprocess.run") as mock_run:
                        mock_run.return_value = MagicMock(returncode=0)
                        with patch("builtins.open", MagicMock()):
                            mgr.register_daily_task("08", "00")

    calls = [c.args[0] for c in mock_run.call_args_list if c.args]
    assert ["launchctl", "unload"] in [c[:2] for c in calls]
    assert ["launchctl", "load"] in [c[:2] for c in calls]


def test_xml_escape_for_macos_plist():
    assert SchedulerManager._xml_escape('a&b<c>"d"') == "a&amp;b&lt;c&gt;&quot;d&quot;"


def test_macos_plist_escapes_special_chars_in_path():
    """경로에 & 등이 있어도 plist XML이 깨지지 않도록 이스케이프한다."""
    script = "/tmp/my & project/x3_websync.py"
    mgr = SchedulerManager(script_path=script)
    written = {}

    def fake_open(path, mode="r", *a, **k):
        from io import StringIO

        if "w" in mode:
            buf = StringIO()
            written["path"] = path
            written["buf"] = buf
            # close 시 내용 보존
            orig_close = buf.close

            def close():
                written["content"] = buf.getvalue()
                orig_close()

            buf.close = close  # type: ignore[method-assign]
            return buf
        raise FileNotFoundError(path)

    with patch("sys.platform", "darwin"):
        with patch("os.path.expanduser", return_value="/tmp/LaunchAgents"):
            with patch("os.makedirs"):
                with patch("os.path.exists", return_value=False):
                    with patch("subprocess.run") as mock_run:
                        mock_run.return_value = MagicMock(returncode=0)
                        with patch("builtins.open", side_effect=fake_open):
                            mgr.register_daily_task("08", "00")

    content = written.get("content", "")
    assert "my &amp; project" in content
    assert "my & project" not in content


def test_crontab_merge_preserves_user_lines_and_idempotent():
    """ISSUE-004: 사용자 크론 줄을 보존하고 중복 등록하지 않는다."""
    mgr = SchedulerManager(script_path="/tmp/x3_websync.py")
    mgr.project_dir = "/tmp"
    custom = "*/30 * * * * /tmp/x3_websync.py --sync --custom"
    line = mgr._build_cron_line(7, 30)
    merged = mgr._merge_crontab(custom + "\n", line)
    assert custom in merged
    assert SchedulerManager.CRON_BLOCK_BEGIN in merged
    assert merged.count(line) == 1
    assert mgr._merge_crontab(merged, line) == merged


def test_crontab_unregister_removes_only_managed_block():
    """ISSUE-004: 해제 시 관리 블록만 제거하고 사용자 줄은 남긴다."""
    mgr = SchedulerManager(script_path="/tmp/x3_websync.py")
    mgr.project_dir = "/tmp"
    custom = "*/30 * * * * /usr/bin/uptime"
    existing = (
        custom
        + "\n"
        + SchedulerManager.CRON_BLOCK_BEGIN
        + "\n"
        + mgr._build_cron_line(7, 30)
        + "\n"
        + SchedulerManager.CRON_BLOCK_END
        + "\n"
    )
    cleaned = mgr._merge_crontab(existing, None)
    assert custom in cleaned
    assert SchedulerManager.CRON_BLOCK_BEGIN not in cleaned
    assert "--sync" not in cleaned


def test_crontab_register_migrates_legacy_marker():
    """ISSUE-004: 구 형식 마커(`# TASK_NAME` + 다음 줄)도 정리된다."""
    mgr = SchedulerManager(script_path="/tmp/x3_websync.py")
    mgr.project_dir = "/tmp"
    legacy = (
        "# " + SchedulerManager.TASK_NAME + "\n"
        "30 7 * * * cd /tmp && python3 /tmp/x3_websync.py --sync\n"
    )
    merged = mgr._merge_crontab(legacy, mgr._build_cron_line(7, 30))
    assert "# " + SchedulerManager.TASK_NAME + "\n" not in merged.splitlines()
    assert "python3 /tmp/x3_websync.py --sync" not in merged
    assert SchedulerManager.CRON_BLOCK_BEGIN in merged


def test_crontab_write_backs_up_existing(tmp_path):
    """ISSUE-004: 덮어쓰기 전 기존 크론탭을 logs/cron.bak에 보존한다."""
    mgr = SchedulerManager(script_path=str(tmp_path / "x3_websync.py"))
    mgr.project_dir = str(tmp_path)
    existing = "*/15 * * * * /usr/bin/uptime\n"
    captured = {}

    def fake_run(cmd, **kwargs):
        if list(cmd[:2]) == ["crontab", "-l"]:
            m = MagicMock()
            m.returncode = 0
            m.stdout = existing
            return m
        captured["input"] = kwargs.get("input")
        m = MagicMock()
        m.returncode = 0
        return m

    with patch("sys.platform", "linux"):
        with patch("subprocess.run", side_effect=fake_run):
            assert mgr.register_daily_task("07", "30") is True
    assert "/usr/bin/uptime" in captured["input"]
    bak = tmp_path / "logs" / "cron.bak"
    assert bak.read_text(encoding="utf-8") == existing


def test_windows_register_rejects_overlong_tr_before_schtasks():
    """schtasks /TR 261자 제한: 등록 시도 전에 명확한 사유와 함께 실패한다."""
    long_dir = "C:\\" + "\\".join(
        ["very_long_folder_name_" + str(i) for i in range(10)]
    )
    mgr = SchedulerManager(script_path=long_dir + r"\x3_websync.py")
    with (
        patch("sys.platform", "win32"),
        patch.object(sys, "executable", _WIN_PYTHON),
        patch("os.path.exists", return_value=True),
        patch("subprocess.run") as mock_run,
    ):
        assert mgr.register_daily_task("07", "00") is False
    mock_run.assert_not_called()
    assert str(SchedulerManager.WINDOWS_TR_MAX_LENGTH) in mgr.last_error


def test_windows_register_short_path_still_calls_schtasks():
    mgr = SchedulerManager(script_path=_WIN_SCRIPT)
    with (
        patch("sys.platform", "win32"),
        patch.object(sys, "executable", _WIN_PYTHON),
        patch("os.path.exists", return_value=True),
        patch("subprocess.run") as mock_run,
    ):
        mock_run.return_value = MagicMock(returncode=0)
        assert mgr.register_daily_task("07", "00") is True
    assert mock_run.call_args.args[0][0] == "schtasks"
    assert mgr.last_error == ""


def _proc(returncode, stdout="", stderr=""):
    m = MagicMock()
    m.returncode = returncode
    m.stdout = stdout
    m.stderr = stderr
    return m


def test_windows_schtasks_failure_reason_is_reported():
    """2026-11-02 감사 ISSUE-002: schtasks 실패 출력이 last_error로 전달된다."""
    mgr = SchedulerManager(script_path=_WIN_SCRIPT)
    with (
        patch("sys.platform", "win32"),
        patch.object(sys, "executable", _WIN_PYTHON),
        patch("os.path.exists", return_value=True),
        patch(
            "subprocess.run", return_value=_proc(1, stderr="ERROR: Access is denied.")
        ),
    ):
        assert mgr.register_daily_task("07", "00") is False
    assert "Access is denied." in mgr.last_error
    assert "schtasks" in mgr.last_error


def test_windows_schtasks_exception_is_reported():
    mgr = SchedulerManager(script_path=_WIN_SCRIPT)
    with (
        patch("sys.platform", "win32"),
        patch.object(sys, "executable", _WIN_PYTHON),
        patch("os.path.exists", return_value=True),
        patch("subprocess.run", side_effect=FileNotFoundError("schtasks not found")),
    ):
        assert mgr.register_daily_task("07", "00") is False
    assert "schtasks not found" in mgr.last_error


def test_macos_launchctl_failure_reason_is_reported():
    mgr = SchedulerManager(script_path="/tmp/x3_websync.py")
    with (
        patch("sys.platform", "darwin"),
        patch("os.path.expanduser", return_value="/tmp/LaunchAgents"),
        patch("os.makedirs"),
        patch("os.path.exists", return_value=False),
        patch("builtins.open", MagicMock()),
        patch(
            "subprocess.run",
            return_value=_proc(5, stderr=b"Load failed: 5: Input/output error"),
        ),
    ):
        assert mgr.register_daily_task("08", "00") is False
    assert "Input/output error" in mgr.last_error


def test_crontab_read_failure_does_not_overwrite_user_crontab(tmp_path):
    """crontab -l이 'no crontab'이 아닌 이유로 실패하면 쓰지 않는다."""
    mgr = SchedulerManager(script_path=str(tmp_path / "x3_websync.py"))
    mgr.project_dir = str(tmp_path)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        if list(cmd[:2]) == ["crontab", "-l"]:
            return _proc(1, stderr="crontab: permission denied")
        return _proc(0)

    with patch("sys.platform", "linux"), patch("subprocess.run", side_effect=fake_run):
        assert mgr.register_daily_task("07", "30") is False
        assert mgr.unregister_task() is False
    assert ["crontab", "-"] not in calls
    assert "permission denied" in mgr.last_error


def test_crontab_absent_is_created(tmp_path):
    mgr = SchedulerManager(script_path=str(tmp_path / "x3_websync.py"))
    mgr.project_dir = str(tmp_path)
    written = {}

    def fake_run(cmd, **kwargs):
        if list(cmd[:2]) == ["crontab", "-l"]:
            return _proc(1, stderr="no crontab for user")
        written["input"] = kwargs.get("input")
        return _proc(0)

    with patch("sys.platform", "linux"), patch("subprocess.run", side_effect=fake_run):
        assert mgr.register_daily_task("07", "30") is True
    assert SchedulerManager.CRON_BLOCK_BEGIN in written["input"]
    assert mgr.last_error == ""
def test_windows_task_details_use_xml_and_hresult(monkeypatch):
    import subprocess

    from websync.scheduler.manager import SchedulerManager

    manager = SchedulerManager()
    xml = """<?xml version="1.0" encoding="UTF-16"?>
    <Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
      <Triggers><CalendarTrigger><StartBoundary>2026-12-12T07:30:00</StartBoundary>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
      </CalendarTrigger></Triggers><Settings><Enabled>{}</Enabled></Settings>
    </Task>"""
    outcomes = iter([
        (0, xml.format("true").encode("utf-16")),
        (0, xml.format("false").encode("utf-16")),
        (0x80070002, b""),
        (0, b"not XML"),
    ])

    def run(command, **_kwargs):
        assert command[-2:] == ["/xml", "/hresult"]
        code, stdout = next(outcomes)
        return subprocess.CompletedProcess(command, code, stdout)

    monkeypatch.setattr(subprocess, "run", run)
    assert manager.get_windows_task_details() == ("registered_waiting", "07:30")
    assert manager.get_windows_task_details() == ("disabled", None)
    assert manager.get_windows_task_details() == ("not_registered", None)
    assert manager.get_windows_task_details() == ("status_unknown", None)
