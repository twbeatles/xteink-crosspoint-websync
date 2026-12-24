"""NewsRetryStore 자가 격리: 손상된 저장소가 재시도 작업을 막지 않는다.

ISSUE-001 회귀. tmp_path만 사용하며 네트워크·실기기에 닿지 않는다.
"""

from __future__ import annotations

import json
import os

from websync.pipeline.news_retry import NewsRetryStore


def _store(tmp_path, name="news_retry_jobs.json") -> NewsRetryStore:
    return NewsRetryStore(os.path.join(str(tmp_path), name))


def _quarantined(tmp_path, name="news_retry_jobs.json") -> list[str]:
    return [
        p
        for p in os.listdir(str(tmp_path))
        if p.startswith(name + ".corrupt.") and p.endswith(".json")
    ]


def test_corrupt_file_is_quarantined_and_read_returns_empty(tmp_path):
    store = _store(tmp_path)
    raw = b"{bad json"
    with open(store.path, "wb") as f:
        f.write(raw)
    assert store.read() == []
    kept = _quarantined(tmp_path)
    assert len(kept) == 1
    with open(os.path.join(str(tmp_path), kept[0]), "rb") as f:
        assert f.read() == raw
    assert not os.path.exists(store.path)


def test_bad_version_is_quarantined_and_read_returns_empty(tmp_path):
    store = _store(tmp_path)
    with open(store.path, "w", encoding="utf-8") as f:
        json.dump({"version": 99, "jobs": []}, f)
    assert store.read() == []
    assert len(_quarantined(tmp_path)) == 1


def test_invalid_jobs_are_quarantined_and_read_returns_empty(tmp_path):
    store = _store(tmp_path)
    with open(store.path, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "jobs": [{"broken": True}]}, f)
    assert store.read() == []
    assert len(_quarantined(tmp_path)) == 1


def test_missing_file_returns_empty_without_quarantine(tmp_path):
    store = _store(tmp_path)
    assert store.read() == []
    assert _quarantined(tmp_path) == []


def test_store_recovers_after_quarantine(tmp_path):
    store = _store(tmp_path)
    with open(store.path, "w", encoding="utf-8") as f:
        f.write("{truncated")
    assert store.read() == []
    epub = os.path.join(str(tmp_path), "book.epub")
    with open(epub, "wb") as f:
        f.write(b"Z" * 4096)
    store.remember(
        epub,
        [("https://news.example/a", "Blog", "Title")],
        [{"id": "dev_x", "ip": "192.0.2.1"}],
        "/Books",
        "per_device",
    )
    jobs = store.read()
    assert len(jobs) == 1
    assert jobs[0]["device_id"] == "dev_x"


def test_retry_news_epubs_with_corrupt_store_returns_empty_summary(tmp_path):
    from unittest.mock import patch

    from websync.config.manager import ConfigManager
    from websync.db.history import SyncHistoryDb
    from websync.pipeline.service import SyncService

    root = str(tmp_path)
    cm = ConfigManager(os.path.join(root, "config.json"))
    cfg = cm.load_config()
    cfg["x3_ip"] = "192.0.2.1"
    cfg["x3_primary_device_id"] = "dev_primary"
    cfg["x3_primary_device_alias_ids"] = []
    cfg["x3_devices"] = []
    cfg["output_dir"] = os.path.join(root, "output")
    cfg["epub_cover"] = False
    cfg["device_files"] = {"default_upload_path": "/Books"}
    cfg["portable_data"] = {"enabled": False}
    cfg["sites"] = []
    cfg["experimental_news_retry"] = True
    cm.save_config(cfg)
    db = SyncHistoryDb(os.path.join(root, "sync_history.db"))
    with (
        patch("websync.pipeline.service.SyncHistoryDb", return_value=db),
        patch("websync.backup.local_import.import_local_sidecars", return_value={}),
    ):
        svc = SyncService(cm)
    with open(svc._news_retry.path, "w", encoding="utf-8") as f:
        f.write("{truncated")
    summary = svc.retry_news_epubs(log_callback=lambda _m: None)
    assert summary["sent"] == 0
    assert summary["blocked"] == 0
    assert summary["already_sent"] == 0
    assert summary["success"] is True
    assert len(_quarantined(tmp_path)) == 1
