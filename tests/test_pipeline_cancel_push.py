"""ISSUE-002: success-then-cancel/exception-before-push must leave a push trace.

Full pipeline records transfer success in the local DB via mark_synced_many
and only afterwards exports it with maybe_backup_push. If cancel/shutdown (or
any escaping exception) slips in between, the shared folder never sees the
history and another PC resends the same article to the same device.

These tests use a real FakeCrosspointServer + real SQLite DB and spy on
BackupSyncService.push: after a committed mark, unwinding must attempt the
push exactly once instead of skipping it.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from unittest.mock import MagicMock, patch

import pytest

_OS = os
_SYS = sys
_SYS.path.insert(0, _OS.path.join(_OS.path.dirname(__file__), "support"))
from fake_crosspoint_server import FakeCrosspointServer

from websync.config.manager import ConfigManager
from websync.db.history import SyncHistoryDb
from websync.pipeline.service import SyncService
from websync.scrapers.factory import ScraperFactory


def _make_service(root, host, *, backup):
    cfg_path = os.path.join(root, "config.json")
    db_path = os.path.join(root, "sync_history.db")
    cm = ConfigManager(cfg_path)
    cfg = cm.load_config()
    cfg["x3_ip"] = host
    cfg["x3_primary_device_id"] = "dev_primary"
    cfg["x3_primary_device_alias_ids"] = []
    cfg["x3_devices"] = []
    cfg["output_dir"] = os.path.join(root, "output")
    cfg["epub_cover"] = False
    cfg["device_files"] = {"default_upload_path": "/Books"}
    cfg["portable_data"] = backup
    cfg["sites"] = [
        {
            "name": f"S{i}",
            "type": "rss",
            "url": f"https://s{i}.example/feed",
            "limit": 5,
            "enabled": True,
        }
        for i in range(2)
    ]
    cm.save_config(cfg)
    db = SyncHistoryDb(db_path)
    svc = SyncService(cm, db=db, sidecar_root=root)
    return svc, db


def _rows(db):
    conn = sqlite3.connect(db.db_path)
    try:
        return list(conn.execute("SELECT url, device_ip FROM synced_posts"))
    finally:
        conn.close()


def _shared_backup(root):
    shared = os.path.join(root, "shared")
    os.makedirs(shared, exist_ok=True)
    return {
        "enabled": True,
        "folder": shared,
        "include_history": True,
        "auto_export": True,
        "auto_import_on_start": False,
        "history_mode": "per_device",
    }


def _scraper_for(articles):
    scraper = MagicMock()
    scraper.fetch_articles.side_effect = lambda site: [dict(a) for a in articles]
    scraper.last_fetch_stats = {}
    return scraper


def test_success_then_exception_before_push_still_attempts_push(tmp_path):
    """Mark committed, then an escaping exception: push must be attempted once."""
    srv = FakeCrosspointServer().start()
    try:
        svc, db = _make_service(str(tmp_path), srv.host, backup=_shared_backup(str(tmp_path)))
        arts = [{"title": "t", "url": "https://x.example/u1", "content": "<p>u1</p>"}]
        scraper = _scraper_for(arts)

        calls = {"n": 0}

        def _progress(done, total):
            calls["n"] += 1
            if calls["n"] > 1:
                # Raised outside the per-site try: escapes run_sync_pipeline_locked
                # after S0 was uploaded and marked.
                raise RuntimeError("shutdown race")

        with (
            patch.object(ScraperFactory, "get_scraper", return_value=scraper),
            patch.object(
                svc.backup_sync, "pull", return_value={"ok": True, "skipped": True}
            ),
            patch.object(
                svc.backup_sync, "push", return_value={"ok": True}
            ) as push,
            patch("websync.integrations.notifier.ToastNotifier.show_toast"),
        ):
            with pytest.raises(RuntimeError, match="shutdown race"):
                svc.run_sync_pipeline(
                    log_callback=lambda _m: None, progress_callback=_progress
                )
        # History was recorded locally before the exception escaped.
        assert set(_rows(db)) == {("https://x.example/u1", "dev_primary")}
        # ... so unwinding must have attempted the shared-folder push exactly once.
        assert push.call_count == 1
        assert not svc.is_pipeline_running()
    finally:
        srv.stop()


def test_success_then_cancel_then_exception_before_push_attempts_push(tmp_path):
    """Cancel requested after a committed mark, then an exception escapes.

    The unwind must still best-effort push the recorded history once, and a
    push failure must not rewrite the failure outcome into a false success.
    """
    srv = FakeCrosspointServer().start()
    try:
        svc, db = _make_service(str(tmp_path), srv.host, backup=_shared_backup(str(tmp_path)))
        arts = [{"title": "t", "url": "https://x.example/u2", "content": "<p>u2</p>"}]
        scraper = _scraper_for(arts)

        calls = {"n": 0}

        def _progress(done, total):
            calls["n"] += 1
            if calls["n"] > 1:
                svc.request_cancel()
                raise RuntimeError("shutdown race")

        with (
            patch.object(ScraperFactory, "get_scraper", return_value=scraper),
            patch.object(
                svc.backup_sync, "pull", return_value={"ok": True, "skipped": True}
            ),
            patch.object(
                svc.backup_sync, "push", return_value={"ok": True}
            ) as push,
            patch("websync.integrations.notifier.ToastNotifier.show_toast"),
        ):
            with pytest.raises(RuntimeError, match="shutdown race"):
                svc.run_sync_pipeline(
                    log_callback=lambda _m: None, progress_callback=_progress
                )
        assert set(_rows(db)) == {("https://x.example/u2", "dev_primary")}
        assert push.call_count == 1
        assert svc.get_last_pipeline_result()["success"] is False
        assert not svc.is_pipeline_running()
    finally:
        srv.stop()


def test_cancel_during_final_post_reports_cancelled_but_keeps_history(tmp_path):
    """마지막 POST 도중 취소: 전송분 이력은 유지하고 중단으로 보고한다.

    진행 중 POST는 강제 종료하지 않으므로 전송·이력은 정상 확정되지만,
    판정 시점의 취소 플래그가 살아 있으면 완료 토스트 대신 중단으로 보고한다.
    """
    import threading
    import time

    srv = FakeCrosspointServer().start()
    try:
        svc, db = _make_service(
            str(tmp_path), srv.host, backup=_shared_backup(str(tmp_path))
        )
        srv.state.slow_upload_sec = 3.0

        def _fetch(site):
            return [
                {
                    "title": f"t-{site['name']}",
                    "url": f"https://x.example/{site['name']}",
                    "content": "<p>x</p>",
                }
            ]

        scraper = MagicMock()
        scraper.fetch_articles.side_effect = _fetch
        scraper.last_fetch_stats = {}
        outcome = {}

        def _run():
            outcome["ok"] = svc.run_sync_pipeline(log_callback=lambda _m: None)

        with (
            patch.object(ScraperFactory, "get_scraper", return_value=scraper),
            patch.object(
                svc.backup_sync, "pull", return_value={"ok": True, "skipped": True}
            ),
            patch.object(svc.backup_sync, "push", return_value={"ok": True}),
            patch("websync.integrations.notifier.ToastNotifier.show_toast"),
        ):
            thread = threading.Thread(target=_run, daemon=True)
            svc.attach_pipeline_thread(thread)
            thread.start()
            output_dir = os.path.join(str(tmp_path), "output")
            deadline = time.monotonic() + 30
            epubs: list[str] = []
            while thread.is_alive() and time.monotonic() < deadline:
                try:
                    epubs = [
                        f for f in os.listdir(output_dir) if f.endswith(".epub")
                    ]
                except OSError:
                    epubs = []
                if len(epubs) >= 2:
                    break
                time.sleep(0.05)
            assert len(epubs) >= 2, "both site EPUBs must be built (uploads in flight)"
            svc.request_cancel()
            thread.join(timeout=60)
            assert not thread.is_alive()
        assert outcome["ok"] is False
        assert svc.get_last_pipeline_result()["status"] == "cancelled"
        # 전송은 끝났으므로 이력은 정상 기록된다(기기에는 파일이 있다).
        assert set(_rows(db)) == {
            ("https://x.example/S0", "dev_primary"),
            ("https://x.example/S1", "dev_primary"),
        }
        assert not svc.is_pipeline_running()
    finally:
        srv.stop()


def test_cancelled_status_survives_push_failure(tmp_path):
    """Normal cancel path: a failing push must not overwrite 'cancelled'."""
    srv = FakeCrosspointServer().start()
    try:
        svc, db = _make_service(str(tmp_path), srv.host, backup=_shared_backup(str(tmp_path)))

        def _fetch(site):
            if site.get("name") == "S1":
                svc.request_cancel()
            return [
                {
                    "title": f"t-{site['name']}",
                    "url": f"https://x.example/{site['name']}",
                    "content": "<p>x</p>",
                }
            ]

        scraper = MagicMock()
        scraper.fetch_articles.side_effect = _fetch
        scraper.last_fetch_stats = {}
        with (
            patch.object(ScraperFactory, "get_scraper", return_value=scraper),
            patch.object(
                svc.backup_sync, "pull", return_value={"ok": True, "skipped": True}
            ),
            patch.object(
                svc.backup_sync,
                "push",
                return_value={"ok": False, "message": "disk full"},
            ) as push,
            patch("websync.integrations.notifier.ToastNotifier.show_toast"),
        ):
            assert svc.run_sync_pipeline(log_callback=lambda _m: None) is False
        assert set(_rows(db)) == {("https://x.example/S0", "dev_primary")}
        assert push.call_count == 1
        result = svc.get_last_pipeline_result()
        assert result["status"] == "cancelled"
        assert result["success"] is False
        assert not svc.is_pipeline_running()
    finally:
        srv.stop()
