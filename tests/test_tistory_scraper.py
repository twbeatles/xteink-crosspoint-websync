"""TistoryScraper — 본문 컨테이너 선택·zero_body 단위 테스트."""

from unittest.mock import MagicMock, patch

import pytest

from websync.scrapers.tistory import TistoryScraper

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Blog</title>
<item><title>글제목</title><link>https://example.tistory.com/1</link></item>
</channel></rss>"""

HTML = """<html><body>
<div class="tt_article_useless_p_margin"><p>티스토리 본문 내용입니다. 충분히 긴 문장입니다.</p>
<a href="https://example.com/x">링크</a><img src="https://example.com/i.png"/></div>
</body></html>"""

EMPTY_HTML = "<html><body><div class='other'>관련 없음</div></body></html>"


def _resp(text):
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.text = text
    return resp


def test_container_selector_collects_body():
    def fake_fetch(url, **kwargs):
        return _resp(RSS if url.endswith("/rss") else HTML)

    sc = TistoryScraper()
    with patch("websync.scrapers.tistory.fetch_url", side_effect=fake_fetch):
        arts = sc.fetch_articles({"url": "https://example.tistory.com", "limit": 1})
    assert len(arts) == 1
    assert arts[0]["title"] == "글제목"
    assert "티스토리 본문 내용" in arts[0]["content"]
    assert 'href="https://example.com/x"' in arts[0]["content"]
    assert arts[0]["url"] == "https://example.tistory.com/1"


def test_no_container_raises_zero_body():
    def fake_fetch(url, **kwargs):
        return _resp(RSS if url.endswith("/rss") else EMPTY_HTML)

    sc = TistoryScraper()
    with patch("websync.scrapers.tistory.fetch_url", side_effect=fake_fetch):
        with pytest.raises(Exception, match="수집 성공 0건"):
            sc.fetch_articles({"url": "https://example.tistory.com", "limit": 1})
