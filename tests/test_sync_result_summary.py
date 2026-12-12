import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from websync.config.manager import ConfigManager
from websync.db.history import SyncHistoryDb
from websync.pipeline.service import SyncService


def test_summary_survives_new_service_and_ignores_busy_or_failed_write(tmp_path):
    config = ConfigManager(str(tmp_path / "config.json"))
    db = SyncHistoryDb(str(tmp_path / "history.db"))
    original = SyncService(config, db=db)

    def complete(*_args):
        original.set_last_pipeline_result(
            {
                "status": "completed",
                "success": False,
                "partial_count": 1,
                "site_errors": 1,
                "failed_sites": ["private name"],
                "message": "private URL",
            }
        )
        return False

    with patch.object(original, "_run_pipeline_body", side_effect=complete):
        assert original.run_sync_pipeline(origin="cli") is False
    new_service = SyncService(config, db=db)
    saved = new_service.get_recent_sync_result()
    assert saved["origin"] == "cli"
    assert saved["partial"] is True
    assert saved["site_errors"] == 1
    assert "message" not in saved
    assert "failed_sites" not in saved
    with patch.object(new_service, "_try_acquire_pipeline_locks", return_value=False):
        assert new_service.run_sync_pipeline() is False
    assert new_service.get_recent_sync_result() == saved
    with patch(
        "websync.pipeline.service.write_json_atomic", side_effect=OSError("disk full")
    ):
        assert new_service.run_sync_pipeline() is False
    assert new_service.get_recent_sync_result() == saved
    Path(new_service._recent_sync_path).write_text("{", encoding="utf-8")
    assert new_service.get_recent_sync_result() == {}


def test_headless_result_available_to_desktop_service(tmp_path):
    config = ConfigManager(str(tmp_path / "config.json"))
    config.patch_fields(sites=[])
    script = Path(__file__).resolve().parents[1] / "x3_websync.py"
    result = subprocess.run(
        [sys.executable, str(script), "--sync"],
        env={**os.environ, "X3_WEBSYNC_STORAGE_ROOT": str(tmp_path)},
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 1, result.stderr
    db = SyncHistoryDb(str(tmp_path / "sync_history.db"))
    saved = SyncService(config, db=db).get_recent_sync_result()
    assert saved["origin"] == "cli"
    assert saved["status"] == "no_sites"
