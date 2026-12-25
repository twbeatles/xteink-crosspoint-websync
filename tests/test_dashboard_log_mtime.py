import time
from unittest.mock import patch

from websync.servers.dashboard.handler import DashboardHandler


class DummyServer:
    def __init__(self):
        self.api_token = "testtoken"
        self.allow_lan = False
        self.get_log_callback = None


def test_dashboard_handler_log_selection_mtime(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    # 알파벳순으로는 먼저 오는 파일이지만 이전 시각에 생성된 old 파일
    old_file = log_dir / "sync_2026-07-01.log"
    old_file.write_text("OLD LOG CONTENT", encoding="utf-8")

    # 다른 파일명이 섞여 있는 상태
    z_file = log_dir / "z_debug.log"
    z_file.write_text("DEBUG LOG CONTENT", encoding="utf-8")

    time.sleep(0.05)

    # 알파벳순으로는 중간이지만 최신 mtime을 가지는 sync 파일
    new_file = log_dir / "sync_2026-07-31.log"
    new_file.write_text("NEWEST LOG CONTENT", encoding="utf-8")

    handler = DashboardHandler.__new__(DashboardHandler)
    handler.path = "/api/log"
    handler.headers = {"Authorization": "Bearer testtoken"}
    handler.server = DummyServer()

    json_payload = {}

    def mock_send_json(code, payload):
        json_payload.update(payload)

    handler._send_json = mock_send_json

    with patch("websync.core.paths.PROJECT_ROOT", str(tmp_path)):
        handler.do_GET()

    assert json_payload.get("log") == "NEWEST LOG CONTENT"


def test_tail_text_returns_last_100_lines_of_large_log(tmp_path):
    """ISSUE-004: 대용량 로그도 끝 100줄만 읽는다. 작은 청크로 나눠 읽어도 같다."""
    from websync.servers.dashboard.handler import tail_text

    log = tmp_path / "sync_big.log"
    total = 5000
    with open(log, "w", encoding="utf-8") as f:
        for i in range(total):
            f.write(f"line {i:05d} 내용\n")
    with open(log, encoding="utf-8") as f:
        expected = f.readlines()[-100:]
    got = tail_text(str(log), chunk_size=1024)
    assert got.splitlines() == [line.rstrip("\n") for line in expected]
    assert got.splitlines()[0] == f"line {total - 100:05d} 내용"
    assert got.splitlines()[-1] == f"line {total - 1:05d} 내용"


def test_tail_text_short_and_empty_file(tmp_path):
    from websync.servers.dashboard.handler import tail_text

    short = tmp_path / "short.log"
    short.write_text("a\nb\n", encoding="utf-8")
    assert tail_text(str(short)).splitlines() == ["a", "b"]
    empty = tmp_path / "empty.log"
    empty.write_text("", encoding="utf-8")
    assert tail_text(str(empty)) == ""


def test_tail_text_clips_single_huge_line(tmp_path):
    from websync.servers.dashboard.handler import MAX_LOG_LINE_CHARS, tail_text

    log = tmp_path / "huge_line.log"
    log.write_text("head\n" + "x" * (MAX_LOG_LINE_CHARS + 100) + "\n", encoding="utf-8")
    got = tail_text(str(log))
    lines = got.splitlines()
    assert lines[0] == "head"
    assert len(lines[1]) <= MAX_LOG_LINE_CHARS + len("…[truncated]")
    assert lines[1].endswith("…[truncated]")
