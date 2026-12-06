"""YouTube 자막 API 0.6 / 1.x 호환 래퍼."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from websync.i18n import t
from websync.scrapers.youtube import YoutubeScraper


def test_fetch_transcript_segments_legacy_get_transcript():
    fake = [{"text": "안녕"}, {"text": "하세요"}]

    class _Legacy:
        @staticmethod
        def get_transcript(video_id, languages=None):
            return fake

    mod = MagicMock()
    mod.YouTubeTranscriptApi = _Legacy
    with patch.dict(sys.modules, {"youtube_transcript_api": mod}):
        segs = YoutubeScraper._fetch_transcript_segments("vid", ["ko"])
    assert segs == fake


def test_fetch_transcript_segments_v1_fetch():
    snippet = SimpleNamespace(text="hello")

    class _V1:
        def fetch(self, video_id, languages=None):
            return [snippet]

    mod = MagicMock()
    mod.YouTubeTranscriptApi = _V1
    with patch.dict(sys.modules, {"youtube_transcript_api": mod}):
        segs = YoutubeScraper._fetch_transcript_segments("vid", ["en"])
    assert segs[0]["text"] == "hello"


def test_fetch_transcript_missing_api_reports_and_returns_empty(capsys):
    sc = YoutubeScraper()
    with patch.dict(sys.modules, {"youtube_transcript_api": None}):
        assert sc._fetch_transcript("vid", "제목") == ""
    assert t("youtube.missing_api") in capsys.readouterr().out


def test_fetch_transcript_failure_reports_video_id(capsys):
    sc = YoutubeScraper()
    with patch.object(
        YoutubeScraper, "_fetch_transcript_segments", side_effect=RuntimeError("boom")
    ):
        assert sc._fetch_transcript("vid123", "제목") == ""
    assert "vid123" in capsys.readouterr().out


def test_fetch_transcript_ko_preferred_over_en():
    sc = YoutubeScraper()
    calls = []

    def fake_segments(video_id, languages):
        calls.append(list(languages))
        if languages == ["ko"]:
            return [{"text": "안녕"}]
        return [{"text": "hello"}]

    with patch.object(
        YoutubeScraper, "_fetch_transcript_segments", side_effect=fake_segments
    ):
        assert "안녕" in sc._fetch_transcript("vid", "제목")
    assert calls[0] == ["ko"]
