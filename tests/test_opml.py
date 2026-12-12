from pathlib import Path

import pytest

from websync.config.manager import ConfigManager
from websync.config.opml import read_subscriptions, write_subscriptions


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
