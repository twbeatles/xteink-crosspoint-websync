import pytest

from websync.scrapers.factory import ScraperFactory
from websync.scrapers.types import SCRAPER_TYPES


def test_get_scraper_known_types():
    for t in SCRAPER_TYPES:
        scraper = ScraperFactory.get_scraper(t)
        assert scraper is not None


def test_get_scraper_unknown_raises():
    with pytest.raises(ValueError, match="지원하지 않는"):
        ScraperFactory.get_scraper("unknown_type")


def test_list_types_matches_supported():
    assert ScraperFactory.list_types() == list(SCRAPER_TYPES)


def test_get_scraper_non_string_raises_value_error():
    # ISSUE-003: None/숫자 타입도 AttributeError가 아니라 ValueError로 안내한다.
    for bad in (None, 123, b"rss"):
        with pytest.raises(ValueError):
            ScraperFactory.get_scraper(bad)
