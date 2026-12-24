from pathlib import Path

import pytest

from websync.config.manager import ConfigManager
from websync.config.opml import (
    classify_import_rows,
    read_subscriptions,
    write_subscriptions,
)
from websync.pipeline.sources import source_id


def test_opml_import_and_export_preserves_urls_and_noop_revision(tmp_path):
    path = tmp_path / "feeds.opml"
    url = "https://example.test/News.xml?channel=MixedCase"
    path.write_text(
        f"""<opml version="2.0"><body><outline text="읽을거리">
        <outline text="한국어 뉴스" type="rss" xmlUrl="{url}"/>
        <outline text="Atom" type="atom" xmlUrl="https://example.test/Atom"/>
        <outline text="Link" type="link" url="https://example.test/"/>
        </outline></body></opml>""",
        encoding="utf-8",
    )
    rows, invalid = read_subscriptions(str(path))
    assert invalid == 1
    assert rows[0][1] == "읽을거리"
    manager = ConfigManager(str(tmp_path / "config.json"))
    manager.load_config()
    selected = [rows[0][0]]
    added = manager.merge_imported_sites(selected, skip_unchanged=True)
    assert len(added) == 1
    assert added[0]["url"] == url
    assert added[0]["enabled"] is False
    before = Path(manager.config_path).read_bytes()
    assert manager.merge_imported_sites(selected, skip_unchanged=True) == []
    assert Path(manager.config_path).read_bytes() == before
    write_subscriptions(
        str(path), [*added, {"type": "css", "url": "https://example.test/"}]
    )
    assert read_subscriptions(str(path)) == ([(selected[0], "")], 0)


@pytest.mark.parametrize(
    "contents",
    [
        "<opml><body>",
        '<!DOCTYPE opml SYSTEM "https://example.test/other"><opml><body/></opml>',
        "<not-opml><body/></not-opml>",
    ],
)
def test_opml_rejects_malformed_or_external_xml(tmp_path, contents):
    path = tmp_path / "invalid.opml"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        read_subscriptions(str(path))


def test_opml_case_variant_is_skipped_like_duplicate(tmp_path):
    # ISSUE-002: 대소문자만 다른 주소는 별도 후보가 아니라 중복으로 분류하고,
    # 파이프라인 식별은 원문을 구분한다는 정책을 한곳에 고정한다.
    manager = ConfigManager(str(tmp_path / "config.json"))
    manager.load_config()
    base = {"name": "Feed", "type": "rss", "url": "https://example.test/Feed"}
    assert manager.merge_imported_sites([base], skip_unchanged=True) != []
    rows = [
        ({"name": "Exact", "type": "rss", "url": "https://example.test/Feed"}, ""),
        ({"name": "Case", "type": "rss", "url": "https://example.test/feed"}, ""),
        ({"name": "New", "type": "rss", "url": "https://example.test/other"}, ""),
        ({"name": "Case2", "type": "rss", "url": "https://example.test/FEED"}, ""),
    ]
    existing = [s["url"] for s in manager.load_config()["sites"]]
    candidates, exact, variants = classify_import_rows(rows, existing)
    assert [site["name"] for site, _group in candidates] == ["New"]
    assert exact == 1
    assert variants == 2
    assert manager.merge_imported_sites(
        [site for site, _group in candidates], skip_unchanged=True
    ) != []
    assert (
        source_id({"url": "https://example.test/Feed"})
        != source_id({"url": "https://example.test/feed"})
    )
