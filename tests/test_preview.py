"""ISSUE-003: preview 취소 계약 회귀 테스트."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from websync.backup.service import BackupSyncError
from websync.db.history import SyncHistoryDbError
from websync.gui.sync_tab.preview import SyncPreviewMixin
from websync.pipeline.preview import preview_articles


def _make_preview_svc(sites, cancel_seq):
    svc = MagicMock()
    svc._try_acquire_pipeline_locks.return_value = True
    svc.maybe_backup_pull.return_value = {"skipped": True}
    svc.config_manager.load_config.return_value = {
        "x3_ip": "127.0.0.1",
        "x3_devices": [],
        "x3_primary_device_id": "",
        "device_files": {"default_upload_path": "/"},
        "portable_data": {"history_mode": "per_device"},
        "backup_sync": {},
        "sites": sites,
    }
    svc.db.needs_sync_many.side_effect = lambda urls, *args, **kwargs: set(urls)
    svc.is_cancel_requested.side_effect = cancel_seq
    return svc


def _sites():
    return [
        {"name": "A", "type": "css", "url": "https://a.example/feed"},
        {"name": "B", "type": "css", "url": "https://b.example/feed"},
    ]


def test_preview_returns_partial_results_when_cancelled():
    """두 번째 사이트 전에 취소되면 수집済み 결과만 반환하고 중단한다."""
    svc = _make_preview_svc(_sites(), [False, True])
    scraper_a = MagicMock()
    scraper_a.fetch_articles.return_value = [
        {"title": "A1", "url": "https://a.example/1", "content": "<p>a</p>"}
    ]
    scraper_b = MagicMock()
    with patch("websync.pipeline.preview.ScraperFactory") as mock_factory:
        mock_factory.get_scraper.side_effect = [scraper_a, scraper_b]
        results = preview_articles(svc)

    assert [r["site_name"] for r in results] == ["A"]
    scraper_b.fetch_articles.assert_not_called()
    svc._release_pipeline_locks.assert_called_once()


def test_preview_does_not_scrape_when_shared_history_pull_fails():
    svc = _make_preview_svc(_sites(), [False])
    svc.maybe_backup_pull.return_value = {"ok": False, "message": "cloud unavailable"}
    with patch("websync.pipeline.preview.ScraperFactory") as factory:
        with pytest.raises(BackupSyncError, match="cloud unavailable"):
            preview_articles(svc)
    factory.get_scraper.assert_not_called()
    assert svc.set_last_pipeline_result.call_args.args[0]["status"] == "backup_pull_failed"
    svc._release_pipeline_locks.assert_called_once()


@pytest.mark.parametrize("database_failure", [False, True])
def test_preview_separates_site_and_database_failure(database_failure):
    svc = _make_preview_svc(_sites(), [False, False, False])
    captured = {}
    with patch("websync.pipeline.preview.ScraperFactory") as factory:
        first, second = MagicMock(), MagicMock()
        first.fetch_articles.return_value = [
            {"title": "A1", "url": "https://a.example/1", "content": "<p>a</p>"}
        ]
        second.fetch_articles.return_value = [
            {"title": "B1", "url": "https://b.example/1", "content": "<p>b</p>"}
        ]
        if database_failure:
            svc.db.needs_sync_many.side_effect = [
                {"https://a.example/1"}, SyncHistoryDbError("DB failed")
            ]
        else:
            second.fetch_articles.side_effect = RuntimeError("source failed")
        factory.get_scraper.side_effect = [first, second]
        articles = preview_articles(svc, result_callback=captured.update)
    if database_failure:
        assert captured["status"] == "db_error"
        assert articles == []
    else:
        assert captured["failed_sites"] == ["B"]
        assert captured["status"] == "errors"
        assert [article["title"] for article in articles] == ["A1"]


@pytest.mark.parametrize(
    ("status", "expected", "opens_picker"),
    [("errors", "warn", True), ("cancelled", "warn", True), ("db_error", "error", False)],
)
def test_preview_picker_preserves_usable_results_only(status, expected, opens_picker):
    panel = SimpleNamespace(
        app=MagicMock(),
        _preview_data=[{"title": "A"}],
        _preview_result={"status": status, "failed_sites": ["B"]} if status == "errors"
        else {"status": status},
    )
    with patch(
        "websync.gui.sync_tab.preview.ctk.CTkToplevel",
        side_effect=RuntimeError("picker boundary"),
    ) as picker:
        if opens_picker:
            with pytest.raises(RuntimeError, match="picker boundary"):
                SyncPreviewMixin._show_preview_results(panel)
        else:
            SyncPreviewMixin._show_preview_results(panel)
            assert panel._preview_data == []
    assert bool(picker.called) is opens_picker
    assert panel.app._set_status.call_args.args[-1] == expected


def test_preview_uses_shared_uploader_construction():
    """ISSUE-006: 미리보기가 본 파이프라인과 같은 업로더 구성을 쓴다."""
    svc = _make_preview_svc(_sites(), [False, False, False])
    scraper = MagicMock()
    scraper.fetch_articles.return_value = [
        {"title": "A1", "url": "https://a.example/1", "content": "<p>a</p>"}
    ]
    from websync.pipeline.service import build_uploader_from_config

    with (
        patch("websync.pipeline.preview.ScraperFactory") as factory,
        patch(
            "websync.pipeline.service.build_uploader_from_config",
            wraps=build_uploader_from_config,
        ) as helper,
    ):
        factory.get_scraper.return_value = scraper
        articles = preview_articles(svc)
    assert helper.call_count == 1
    assert helper.call_args.args[0] is svc.config_manager.load_config.return_value
    assert [a["title"] for a in articles] == ["A1", "A1"]
