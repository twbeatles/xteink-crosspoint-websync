"""ISSUE-003: digest 판정은 digest_success 기준, 사이트 오류는 partial 정보.

(a) daily_digest: 2사이트 중 1곳 스크래퍼 예외 + 다이제스트 업로드 성공이면
    반환 True, failed_sites에 예외 사이트 보존, partial 토스트.
(b) per_site 동일 조건: 반환 False 유지 (대조군).
"""

from unittest.mock import MagicMock, patch

from websync.config.manager import ConfigManager
from websync.i18n import t
from websync.pipeline.service import SyncService
from websync.scrapers.factory import ScraperFactory


def _cfg(merge_mode):
    return {
        "x3_ip": "127.0.0.1",
        "x3_devices": [],
        "output_dir": "./output",
        "font_family": "serif",
        "font_size": 16,
        "line_height": 1.7,
        "epub_cover": False,
        "epub_merge_mode": merge_mode,
        "sites": [
            {
                "name": "Good",
                "type": "rss",
                "url": "https://good.example/feed",
                "enabled": True,
                "limit": 1,
            },
            {
                "name": "Bad",
                "type": "rss",
                "url": "https://bad.example/feed",
                "enabled": True,
                "limit": 1,
            },
        ],
        "ai_summary": {"enabled": False},
        "translation": {"enabled": False},
    }


def _make_svc(cfg):
    cm = MagicMock(spec=ConfigManager)
    cm.load_config.return_value = cfg
    cm.get_resolved_output_dir.return_value = "./output"
    svc = SyncService(cm)
    svc.db.needs_sync = MagicMock(return_value=True)
    svc.db.is_synced_for_device = MagicMock(return_value=False)
    svc.db.mark_synced_many = MagicMock(return_value=1)
    return svc


def _fetch_one_good(site):
    if site.get("name") == "Bad":
        raise RuntimeError("bad site boom")
    return [{"title": "t", "content": "<p>x</p>", "url": "https://good.example/1"}]


def test_digest_verdict_success_despite_site_error():
    """다이제스트 전송 성공 + 1사이트 오류 → True + failed_sites + partial 토스트."""
    svc = _make_svc(_cfg("daily_digest"))
    with (
        patch.object(svc, "_reload_config"),
        patch.object(svc, "maybe_backup_pull", return_value={"skipped": True}),
        patch.object(svc, "maybe_backup_push", return_value={"skipped": True}),
        patch.object(ScraperFactory, "get_scraper") as mock_get,
        patch.object(svc.epub_builder, "build_digest", return_value="/tmp/digest.epub"),
        patch.object(
            svc.uploader, "upload_to_targets", return_value={"127.0.0.1": True}
        ),
        patch(
            "websync.pipeline.sync_pipeline.ToastNotifier.show_toast"
        ) as mock_toast,
    ):
        mock_get.return_value.fetch_articles.side_effect = _fetch_one_good
        result = svc.run_sync_pipeline()

    assert result is True
    res = svc.get_last_pipeline_result()
    assert res["digest_success"] is True
    assert res["success"] is True
    assert res["site_errors"] == 1
    assert "Bad" in res["failed_sites"]
    titles = [c.args[0] for c in mock_toast.call_args_list]
    assert t("toast.partial_title") in titles


def test_persite_verdict_still_false_with_site_error():
    """per_site 동일 조건 → 실패 사이트 기사가 없으므로 False 유지."""
    svc = _make_svc(_cfg("per_site"))
    with (
        patch.object(svc, "_reload_config"),
        patch.object(svc, "maybe_backup_pull", return_value={"skipped": True}),
        patch.object(svc, "maybe_backup_push", return_value={"skipped": True}),
        patch.object(ScraperFactory, "get_scraper") as mock_get,
        patch.object(svc.epub_builder, "build", return_value="/tmp/site.epub"),
        patch.object(
            svc.uploader, "upload_to_targets", return_value={"127.0.0.1": True}
        ),
        patch("websync.pipeline.sync_pipeline.ToastNotifier.show_toast"),
    ):
        mock_get.return_value.fetch_articles.side_effect = _fetch_one_good
        result = svc.run_sync_pipeline()

    assert result is False
    res = svc.get_last_pipeline_result()
    assert res["success"] is False
    assert res["site_errors"] == 1
    assert "Bad" in res["failed_sites"]
