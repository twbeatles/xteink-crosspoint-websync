import os
import tempfile
from unittest.mock import patch

from websync.upload.uploader import (
    X3Uploader,
    normalize_device_host,
    normalize_upload_remote_dir,
)


def test_gui_make_uploader_passes_primary_device_id():
    from unittest.mock import MagicMock

    from websync.gui.app_core.helpers import AppHelpersMixin

    helper = AppHelpersMixin.__new__(AppHelpersMixin)
    helper.service = MagicMock()
    helper.service.config = {
        "x3_ip": "1.2.3.4",
        "x3_devices": [],
        "device_files": {"default_upload_path": "/books"},
        "x3_primary_device_id": "dev_abc",
    }
    helper.tab_sync = MagicMock()
    helper.tab_sync.ip_entry.get.return_value = ""
    up = helper._make_uploader()
    assert up.primary_device_id == "dev_abc"


def test_normalize_device_host_strips_slash_and_scheme():
    assert normalize_device_host("192.168.31.54/") == "192.168.31.54"
    assert normalize_device_host("http://192.168.31.54/") == "192.168.31.54"
    assert normalize_device_host("https://crosspoint.local/path") == "crosspoint.local"
    assert normalize_device_host("  10.0.0.1  ") == "10.0.0.1"
    assert normalize_device_host("") == ""


def test_sanitize_filename_korean():
    u = X3Uploader("127.0.0.1")
    name = u._sanitize_filename("/tmp/한글 제목 테스트.epub")
    assert " " not in name
    assert name.endswith(".epub")
    assert "한글_제목_테스트" in name
    assert name != u._sanitize_filename("/tmp/다른 제목.epub")


def test_build_target_list_dedup():
    u = X3Uploader(
        "192.168.1.10/",
        devices=[
            {"name": "추가", "ip": "http://192.168.1.20/"},
            {"name": "dup", "ip": "192.168.1.10"},
        ],
    )
    targets = u._build_target_list()
    ips = [t["ip"] for t in targets]
    assert ips.count("192.168.1.10") == 1
    assert "192.168.1.20" in ips
    assert all(not ip.endswith("/") for ip in ips)


def test_calc_timeout_scales_with_size():
    u = X3Uploader("127.0.0.1")
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"x" * (2 * 1024 * 1024))
        path = f.name
    try:
        assert u._calc_timeout(path) >= 30
    finally:
        os.remove(path)


def test_calc_timeout_has_upper_bound(monkeypatch):
    u = X3Uploader("127.0.0.1")
    monkeypatch.setattr(os.path, "getsize", lambda _path: 500 * 1024 * 1024)
    assert u._calc_timeout("/fake/big.epub") == X3Uploader.UPLOAD_TIMEOUT_MAX_SECONDS
    monkeypatch.setattr(os.path, "getsize", lambda _path: 1024 * 1024)
    assert u._calc_timeout("/fake/small.epub") == 30


def test_upload_to_targets_all_success():
    u = X3Uploader("10.0.0.1", devices=[{"name": "B", "ip": "10.0.0.2"}])
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        with patch.object(u, "_upload_to_ip", return_value=True) as mock_up:
            results = u.upload_to_targets(path)
        assert results == {"10.0.0.1": True, "10.0.0.2": True}
        assert mock_up.call_count == 2
    finally:
        os.remove(path)


def test_upload_to_targets_partial_failure():
    u = X3Uploader("10.0.0.1", devices=[{"name": "B", "ip": "10.0.0.2"}])
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:

        def side_effect(file_path, ip, safe_filename, timeout, remote_dir=None, **kwargs):
            return ip == "10.0.0.1"

        with patch.object(u, "_upload_to_ip", side_effect=side_effect):
            results = u.upload_to_targets(path)
        assert results["10.0.0.1"] is True
        assert results["10.0.0.2"] is False
    finally:
        os.remove(path)


def test_upload_to_targets_only_ips_filter():
    u = X3Uploader("10.0.0.1", devices=[{"name": "B", "ip": "10.0.0.2"}])
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        with patch.object(u, "_upload_to_ip", return_value=True) as mock_up:
            results = u.upload_to_targets(path, only_ips=["10.0.0.2"])
        assert results == {"10.0.0.2": True}
        assert mock_up.call_count == 1
        assert mock_up.call_args.args[1] == "10.0.0.2"
    finally:
        os.remove(path)


def test_upload_to_targets_no_devices():
    u = X3Uploader("")
    results = u.upload_to_targets("/tmp/x.epub")
    assert results == {}


def test_upload_to_ip_retries_transient_connection_error():
    """일시적 ConnectionError 1회 후 성공하면 재시도해서 True를 반환한다."""
    import requests

    u = X3Uploader("10.0.0.1")
    u.retry_backoff = 0
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        mock_resp = type("R", (), {"status_code": 200, "text": "ok"})()
        with patch(
            "websync.upload.uploader.requests.post",
            side_effect=[requests.ConnectionError("boom"), mock_resp],
        ) as mpost:
            assert u._upload_to_ip(path, "10.0.0.1", "book.epub", 30) is True
        assert mpost.call_count == 2
    finally:
        os.remove(path)


def test_upload_to_ip_no_retry_on_client_error():
    """4xx는 일시 오류가 아니므로 재시도 없이 1회로 끝난다."""
    u = X3Uploader("10.0.0.1")
    u.retry_backoff = 0
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        mock_resp = type("R", (), {"status_code": 400, "text": "bad"})()
        with patch(
            "websync.upload.uploader.requests.post", return_value=mock_resp
        ) as mpost:
            assert u._upload_to_ip(path, "10.0.0.1", "book.epub", 30) is False
        assert mpost.call_count == 1
    finally:
        os.remove(path)


def test_upload_to_targets_cancel_skips_pending_devices():
    """취소 상태에서는 전송을 시작하지 않고 전부 False로 기록한다."""
    u = X3Uploader("10.0.0.1", devices=[{"name": "B", "ip": "10.0.0.2"}])
    u.cancel_requested = lambda: True
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        with patch.object(u, "_upload_to_ip") as mock_up:
            results = u.upload_to_targets(path)
        assert results == {"10.0.0.1": False, "10.0.0.2": False}
        mock_up.assert_not_called()
        assert "10.0.0.1" in u.last_errors
    finally:
        os.remove(path)


def test_normalize_upload_remote_dir():
    assert normalize_upload_remote_dir("") == "/"
    assert normalize_upload_remote_dir("/Books/") == "/Books"
    assert normalize_upload_remote_dir("Books/Sub") == "/Books/Sub"
    assert normalize_upload_remote_dir("/a/../b") == "/b"


def test_upload_to_ip_includes_remote_path_query():
    u = X3Uploader("10.0.0.1", remote_dir="/Books")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        mock_resp = type("R", (), {"status_code": 200, "text": "ok"})()
        with patch(
            "websync.upload.uploader.requests.post", return_value=mock_resp
        ) as mpost:
            assert u._upload_to_ip(path, "10.0.0.1", "book.epub", 30) is True
        url = mpost.call_args.args[0]
        assert url.startswith("http://10.0.0.1/upload")
        assert "path=" in url
        assert "Books" in url
    finally:
        os.remove(path)


def test_upload_to_ip_root_no_path_query():
    u = X3Uploader("10.0.0.1", remote_dir="/")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        mock_resp = type("R", (), {"status_code": 200, "text": "ok"})()
        with patch(
            "websync.upload.uploader.requests.post", return_value=mock_resp
        ) as mpost:
            u._upload_to_ip(path, "10.0.0.1", "book.epub", 30)
        assert mpost.call_args.args[0] == "http://10.0.0.1/upload"
    finally:
        os.remove(path)


def test_upload_to_targets_collects_per_thread_errors_locally():
    """워커 스레드가 공유 last_errors에 직접 쓰지 않고 끝에만 병합한다."""
    u = X3Uploader("10.0.0.1", devices=[{"name": "B", "ip": "10.0.0.2"}])

    def side_effect(file_path, ip, safe_filename, timeout, remote_dir=None, errors=None):
        assert errors is not None
        errors[ip] = f"boom-{ip}"
        return False

    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        with patch.object(u, "_upload_to_ip", side_effect=side_effect):
            results = u.upload_to_targets(path)
        assert results == {"10.0.0.1": False, "10.0.0.2": False}
        assert u.last_errors == {
            "10.0.0.1": "boom-10.0.0.1",
            "10.0.0.2": "boom-10.0.0.2",
        }
    finally:
        os.remove(path)


def test_upload_to_targets_concurrent_calls_do_not_clobber_errors():
    """동시 호출이 서로의 진단 메시지를 리셋으로 유실하지 않는다."""
    import threading

    u = X3Uploader("10.0.0.1", devices=[{"name": "B", "ip": "10.0.0.2"}])
    # 2호출 x 2기기 = 워커 4개가 모두 모인 뒤에야 풀어준다.
    barrier = threading.Barrier(4)
    outcomes = {}

    def side_effect(file_path, ip, safe_filename, timeout, remote_dir=None, errors=None):
        assert errors is not None
        barrier.wait(timeout=10)
        errors[ip] = f"boom-{ip}"
        return False

    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        def run(tag):
            outcomes[tag] = u.upload_to_targets(path)

        # patch 경합을 피하려고 두 스레드를 하나의 공유 mock 안에서 실행한다.
        with patch.object(u, "_upload_to_ip", side_effect=side_effect):
            threads = [threading.Thread(target=run, args=(tag,)) for tag in ("a", "b")]
            for th in threads:
                th.start()
            for th in threads:
                th.join(timeout=30)
        assert outcomes["a"] == {"10.0.0.1": False, "10.0.0.2": False}
        assert outcomes["b"] == {"10.0.0.1": False, "10.0.0.2": False}
        # 마지막에 끝난 호출의 완전한 병합본이 남는다 (빈 dict·부분본 금지).
        assert u.last_errors == {
            "10.0.0.1": "boom-10.0.0.1",
            "10.0.0.2": "boom-10.0.0.2",
        }
    finally:
        os.remove(path)


def test_upload_to_ip_direct_call_keeps_compat_last_errors():
    """단건 전송 경로는 기존처럼 self.last_errors에 직접 기록한다 (호환)."""
    u = X3Uploader("10.0.0.1")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as f:
        f.write(b"data")
        path = f.name
    try:
        assert u._upload_to_ip(path, "", "book.epub", 30) is False
        assert "" in u.last_errors or "10.0.0.1" in u.last_errors or u.last_errors
    finally:
        os.remove(path)


def test_test_connection_requires_2xx_status():
    """ISSUE-002: 404/500을 연결 성공으로 오판하지 않는다."""
    from unittest.mock import MagicMock

    u = X3Uploader("127.0.0.1")
    ok = MagicMock()
    ok.status_code = 200
    not_found = MagicMock()
    not_found.status_code = 404
    server_error = MagicMock()
    server_error.status_code = 500
    with patch("websync.upload.uploader.requests.get", return_value=ok):
        assert u.test_connection() is True
    with patch("websync.upload.uploader.requests.get", return_value=not_found):
        assert u.test_connection() is False
    with patch("websync.upload.uploader.requests.get", return_value=server_error):
        assert u.test_connection() is False
    with patch(
        "websync.upload.uploader.requests.get",
        side_effect=ConnectionError("down"),
    ):
        assert u.test_connection() is False
