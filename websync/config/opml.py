"""Interchange standard RSS/Atom subscriptions using local OPML files."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from xml.etree import ElementTree

from lxml import etree

from websync.core.atomic_fs import replace_with_retry
from websync.i18n import t

MAX_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 20
MAX_ITEMS = 2000


def _usable_url(url: str) -> bool:
    if not url or any(character.isspace() for character in url):
        return False
    try:
        parts = urlsplit(url)
        _ = parts.port  # Validate the port if one was supplied.
        return (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and parts.username is None
        )
    except ValueError:
        return False


def read_subscriptions(path: str) -> tuple[list[tuple[dict, str]], int]:
    """Return feed rows and their group paths without performing network I/O."""
    with open(path, "rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(t("pipeline.opml_limits"))
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    try:
        root = etree.fromstring(raw, parser)
    except etree.XMLSyntaxError:
        raise ValueError(t("pipeline.opml_invalid")) from None
    body = root.find("body")
    if root.tag != "opml" or root.getroottree().docinfo.doctype or body is None:
        raise ValueError(t("pipeline.opml_invalid"))

    rows = []
    invalid = 0
    count = 0

    def visit(parent, groups: tuple[str, ...]) -> None:
        nonlocal count, invalid
        for outline in parent.findall("outline"):
            count += 1
            if count > MAX_ITEMS or len(groups) >= MAX_DEPTH:
                raise ValueError(t("pipeline.opml_limits"))
            title = (outline.get("text") or outline.get("title") or "").strip()
            url = (outline.get("xmlUrl") or "").strip()
            kind = (outline.get("type") or "").lower()
            if url or kind or outline.get("url"):
                if kind in ("", "rss", "atom") and _usable_url(url):
                    rows.append(
                        (
                            {
                                "name": title or url,
                                "url": url,
                                "type": "rss",
                                "enabled": False,
                            },
                            " / ".join(group for group in groups if group),
                        )
                    )
                else:
                    invalid += 1
            visit(outline, (*groups, title))

    visit(body, ())
    return rows, invalid


def classify_import_rows(
    rows: list[tuple[dict, str]], existing_urls: list[str]
) -> tuple[list[tuple[dict, str]], int, int]:
    """Split OPML rows into add-candidates, exact duplicates, case variants.

    Returns (candidates, exact_duplicates, case_variants). Shared-settings keys
    (``merge_sites``, tombstones, ``merge_imported_sites``) are case-insensitive,
    while pipeline ``source_id`` hashes the raw URL. A row that differs from an
    existing site only by URL letter case is therefore skipped like a duplicate:
    importing it would create an entry that the next backup merge collapses.
    The two skip reasons stay separate so the UI can explain the difference.
    """
    existing = {(url or "").strip() for url in existing_urls if (url or "").strip()}
    lowered = {url.lower() for url in existing}
    candidates: list[tuple[dict, str]] = []
    exact = 0
    variants = 0
    for site, group in rows:
        url = ((site.get("url") if isinstance(site, dict) else "") or "").strip()
        if url in existing:
            exact += 1
            continue
        if url.lower() in lowered:
            variants += 1
            continue
        candidates.append((site, group))
        existing.add(url)
        lowered.add(url.lower())
    return candidates, exact, variants


def exportable_subscriptions(sites: list[dict]) -> list[dict]:
    return [
        site
        for site in sites
        if site.get("type") == "rss" and _usable_url(site.get("url") or "")
    ]


def write_subscriptions(path: str, sites: list[dict]) -> None:
    root = ElementTree.Element("opml", version="2.0")
    head = ElementTree.SubElement(root, "head")
    ElementTree.SubElement(head, "title").text = "XTEINK WebSync"
    body = ElementTree.SubElement(root, "body")
    for site in exportable_subscriptions(sites):
        url = site["url"].strip()
        title = site.get("name") or url
        ElementTree.SubElement(
            body, "outline", text=title, title=title, type="rss", xmlUrl=url
        )
    ElementTree.indent(root)
    raw = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
    if len(body) > MAX_ITEMS or len(raw) > MAX_BYTES:
        raise ValueError(t("pipeline.opml_limits"))
    temporary = None
    try:
        with NamedTemporaryFile(dir=Path(path).parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        replace_with_retry(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
