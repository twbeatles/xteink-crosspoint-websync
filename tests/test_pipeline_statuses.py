"""Phase 3: 파이프라인 상태 상수 중앙화 + 진단 접근자 회귀 테스트."""

import threading
from unittest.mock import MagicMock

from websync.config.manager import ConfigManager
from websync.pipeline import statuses
from websync.pipeline.service import SyncService
from websync.upload.uploader import X3Uploader


def test_status_constants_match_wire_values():
    assert statuses.RUNNING == "running"
    assert statuses.CANCELLED == "cancelled"
    assert statuses.COMPLETED == "completed"
    assert statuses.FAILED == "failed"
    assert statuses.NO_SITES == "no_sites"
    assert statuses.NO_TARGETS == "no_targets"
    assert statuses.NO_NEW == "no_new"
    assert statuses.ERRORS == "errors"
    assert statuses.EMPTY_FETCH == "empty_fetch"
    assert statuses.DB_ERROR == "db_error"
    assert statuses.BACKUP_PULL_FAILED == "backup_pull_failed"
    assert statuses.BACKUP_PUSH_FAILED == "backup_push_failed"


def test_pipeline_statuses_covers_all_producer_values():
    assert set(statuses.PIPELINE_STATUSES) == {
        "running",
        "cancelled",
        "completed",
        "failed",
        "no_sites",
        "no_targets",
        "no_new",
        "errors",
        "empty_fetch",
        "db_error",
        "backup_pull_failed",
        "backup_push_failed",
    }


def _svc_no_sites():
    cm = MagicMock(spec=ConfigManager)
    cm.load_config.return_value = {
        "x3_ip": "127.0.0.1",
        "x3_devices": [],
        "output_dir": "./output",
        "font_family": "serif",
        "font_size": 16,
        "line_height": 1.7,
        "epub_cover": False,
        "sites": [],
        "ai_summary": {"enabled": False},
        "translation": {"enabled": False},
    }
    cm.get_resolved_output_dir.return_value = "./output"
    return SyncService(cm)


def test_no_sites_result_uses_central_constant():
    svc = _svc_no_sites()
    assert svc.run_sync_pipeline() is False
    assert svc.get_last_pipeline_result()["status"] == statuses.NO_SITES


def test_set_last_pipeline_result_is_thread_safe_and_copied():
    svc = _svc_no_sites()
    errors = []

    def writer(i):
        try:
            for _ in range(50):
                svc.set_last_pipeline_result({"status": statuses.RUNNING, "n": i})
                svc.get_last_pipeline_result()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=10)
    assert not errors

    payload = {"status": statuses.COMPLETED, "success": True}
    svc.set_last_pipeline_result(payload)
    payload["status"] = "mutated"
    assert svc.get_last_pipeline_result()["status"] == statuses.COMPLETED
    out = svc.get_last_pipeline_result()
    out["status"] = "mutated"
    assert svc.get_last_pipeline_result()["status"] == statuses.COMPLETED


def test_uploader_get_last_errors_returns_copy():
    uploader = X3Uploader("127.0.0.1")
    uploader.last_errors = {"10.0.0.1": "boom"}
    got = uploader.get_last_errors()
    assert got == {"10.0.0.1": "boom"}
    got["x"] = "y"
    assert "x" not in uploader.get_last_errors()
