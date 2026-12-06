"""SubstackScraper — paywall 클렌징·속성 보존 단위 테스트."""

from unittest.mock import MagicMock, patch

from websync.scrapers.substack import SubstackScraper

FEED = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>Test</title>
<item>
<title>첫 글</title>
<link>https://example.substack.com/p/first</link>
<content:encoded><![CDATA[
<div><p>본문입니다.</p><img src="https://example.substack.com/img.png"/>
<div class="subscribe-widget"><p>구독하세요</p></div>
<div class="paywall"><p>유료 구간</p></div>
<div class="button-wrapper"><button>버튼</button></div>
<div class="post-footer"><p>푸터</p></div>
</div>
]]></content:encoded>
</item>
</channel></rss>"""


def _feed_resp():
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.text = FEED
    return resp


def test_paywall_cleansed_and_img_src_kept():
    sc = SubstackScraper()
    with patch("websync.scrapers.substack.fetch_url", return_value=_feed_resp()):
        arts = sc.fetch_articles(
            {"url": "https://example.substack.com", "limit": 1, "include_images": True}
        )
    assert len(arts) == 1
    html = arts[0]["content"]
    assert "본문입니다" in html
    for gone in (
        "subscribe-widget",
        "paywall",
        "button-wrapper",
        "post-footer",
        "구독하세요",
        "유료 구간",
    ):
        assert gone not in html
    assert 'src="https://example.substack.com/img.png"' in html
    assert arts[0]["url"] == "https://example.substack.com/p/first"


def test_feed_suffix_appended_and_images_stripped_by_default():
    seen = {}

    def fake_fetch(url, **kwargs):
        seen["url"] = url
        return _feed_resp()

    sc = SubstackScraper()
    with patch("websync.scrapers.substack.fetch_url", side_effect=fake_fetch):
        arts = sc.fetch_articles({"url": "https://example.substack.com/", "limit": 1})
    assert seen["url"] == "https://example.substack.com/feed"
    assert "<img" not in arts[0]["content"]
    assert "본문입니다" in arts[0]["content"]
