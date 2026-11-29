"""수집된 기사 데이터를 EPUB 파일로 빌드."""

from __future__ import annotations

import html
import logging
import os
from datetime import date, datetime

from ebooklib import epub

from websync.core.logger import get_logger
from websync.epub.cover import make_cover_image
from websync.epub.css import build_default_css, load_theme_css, resolve_css
from websync.epub.filenames import (
    DIGEST_PREFIX,
    epub_basename,
    safe_site_component,
)
from websync.epub.filenames import (
    batch_digest as _batch_digest,
)
from websync.epub.images import ImageAssets
from websync.epub.sanitize import sanitize_body_html
from websync.i18n import t


def _remove_partial_file(path: str, logger: logging.Logger) -> None:
    """실패한 빌드의 부분 zip을 best-effort로 삭제한다."""
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        logger.warning(t("epub.partial_remove_failed", path=path))


class EpubBuilder:
    """수집된 기사 데이터를 받아 EPUB 파일로 빌드하는 역할을 전담하는 클래스"""

    def __init__(
        self,
        output_dir: str = "./output",
        font_family: str = "serif",
        font_size: int = 16,
        line_height: float = 1.7,
        epub_theme: str = "default",
        epub_custom_css: str = "",
        *,
        logger: logging.Logger | None = None,
    ):
        self.logger = logger if logger is not None else get_logger()
        self.output_dir = output_dir
        self.font_family = font_family
        self.font_size = font_size
        self.line_height = line_height
        self.epub_theme = epub_theme
        self.epub_custom_css = epub_custom_css

    def _load_theme_css(self) -> str:
        """테마 설정에 따라 CSS를 로딩합니다."""
        return load_theme_css(
            self.epub_theme,
            self.epub_custom_css,
            self.font_family,
            self.font_size,
            self.line_height,
            self.logger,
        )

    def _build_default_css(self) -> str:
        """기본 CSS를 생성합니다 (검증된 값 사용)."""
        return build_default_css(self.font_family, self.font_size, self.line_height)

    @staticmethod
    def _sanitize_body_html(content: str) -> str:
        """본문 HTML에서 script/style 제거 후 반환합니다."""
        return sanitize_body_html(content)

    def _make_cover_image(
        self, site_name: str, article_count: int, today_str: str
    ) -> bytes | None:
        """Pillow를 사용해 EPUB 표지 이미지를 동적으로 생성. Pillow 미설치 시 None 반환."""
        return make_cover_image(site_name, article_count, today_str)

    def _resolve_css(self) -> str:
        return resolve_css(
            self.epub_theme,
            self.epub_custom_css,
            self.font_family,
            self.font_size,
            self.line_height,
            self.logger,
        )

    def build(self, site_name: str, articles: list, generate_cover: bool = True) -> str:
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)

        today_str = datetime.now().strftime("%Y-%m-%d")
        safe_site_name = safe_site_component(site_name)
        batch_id = _batch_digest(articles)
        file_name = epub_basename(safe_site_name, today_str, batch_id)
        file_path = os.path.join(self.output_dir, file_name)

        if os.path.exists(file_path):
            file_name = epub_basename(
                safe_site_name, today_str, batch_id, time_suffix=True
            )
            file_path = os.path.join(self.output_dir, file_name)

        book = epub.EpubBook()
        book.set_title(f"{site_name} ({today_str})")
        book.set_language("ko")
        book.set_identifier(f"x3-websync-{safe_site_name}-{today_str}-{batch_id}")

        if generate_cover:
            cover_bytes = self._make_cover_image(site_name, len(articles), today_str)
            if cover_bytes:
                cover_item = epub.EpubItem(
                    uid="cover-image",
                    file_name="images/cover.jpg",
                    media_type="image/jpeg",
                    content=cover_bytes,
                )
                book.add_item(cover_item)
                book.set_cover("images/cover.jpg", cover_bytes)

        spine: list = ["nav"]
        toc = []
        custom_css = self._resolve_css()
        images = ImageAssets(book, self.logger)

        for idx, art in enumerate(articles):
            safe_title = html.escape(art.get("title", ""), quote=True)
            summary_html = art.get("summary_html", "")
            body_html = self._sanitize_body_html(art.get("content", ""))
            if art.get("include_images", False):
                body_html = images.embed(body_html, art.get("url", ""))

            chapter = epub.EpubHtml(
                title=art.get("title", f"Chapter {idx + 1}"),
                file_name=f"chap_{idx + 1}.xhtml",
                lang="ko",
            )
            chapter.content = f"""
            <?xml version="1.0" encoding="utf-8"?>
            <!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
            <html xmlns="http://www.w3.org/1999/xhtml" xml:lang="ko">
            <head>
                <meta http-equiv="Content-Type" content="application/xhtml+xml; charset=utf-8" />
                <title>{safe_title}</title>
                <style>
                    {custom_css}
                </style>
            </head>
            <body>
                <h1>{safe_title}</h1>
                {summary_html}
                {body_html}
            </body>
            </html>
            """
            book.add_item(chapter)
            toc.append(chapter)
            spine.append(chapter)

        book.toc = tuple(toc)
        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())
        book.spine = spine

        # write_epub은 내부 예외를 삼키고 False를 반환하는데 부분 zip을
        # 남긴다. 깨진 책이 전송되지 않도록 부분 파일을 지우고 실패를 알린다.
        try:
            ok = epub.write_epub(file_path, book)
        except BaseException:
            _remove_partial_file(file_path, self.logger)
            raise
        if not ok:
            _remove_partial_file(file_path, self.logger)
            raise RuntimeError(t("epub.write_failed", path=file_path))
        return file_path

    def build_digest(
        self, articles_by_site: dict[str, list], generate_cover: bool = True
    ) -> str:
        """
        여러 사이트의 기사를 하나의 일간 합본 EPUB으로 빌드합니다.

        Args:
            articles_by_site: {사이트명: [기사 dict, ...]} 형식
            generate_cover: 표지 생성 여부
        Returns:
            생성된 epub 파일 경로
        """
        os.makedirs(self.output_dir, exist_ok=True)
        today = date.today().isoformat()

        total_articles = sum(len(arts) for arts in articles_by_site.values())
        if total_articles == 0:
            raise ValueError(t("epub.digest.empty"))

        batch_id = _batch_digest(
            [art for arts in articles_by_site.values() for art in arts]
        )
        filename = epub_basename(DIGEST_PREFIX, today, batch_id)
        epub_path = os.path.join(self.output_dir, filename)
        if os.path.exists(epub_path):
            filename = epub_basename(DIGEST_PREFIX, today, batch_id, time_suffix=True)
            epub_path = os.path.join(self.output_dir, filename)

        book = epub.EpubBook()
        book.set_identifier(f"x3-websync-digest-{today}-{batch_id}")
        book.set_title(f"Daily Digest {today}")
        book.set_language("ko")
        book.add_metadata(
            "DC",
            "description",
            t(
                "epub.digest.description",
                sites=len(articles_by_site),
                articles=total_articles,
            ),
        )

        if generate_cover:
            cover_data = self._make_cover_image("Daily Digest", total_articles, today)
            if cover_data:
                cover_item = epub.EpubItem(
                    uid="cover-image",
                    file_name="images/cover.jpg",
                    media_type="image/jpeg",
                    content=cover_data,
                )
                book.add_item(cover_item)
                book.set_cover("images/cover.jpg", cover_data)

        theme_css = self._resolve_css()
        images = ImageAssets(book, self.logger)

        chapters = []
        toc_sections = []
        chapter_num = 0

        for source_key, articles in articles_by_site.items():
            if not articles:
                continue

            site_name = articles[0].get("_source_name") or source_key
            safe_site_name = html.escape(site_name, quote=True)
            section_chapters = []
            for art in articles:
                chapter_num += 1
                title = art.get("title", t("epub.digest.untitled", n=chapter_num))
                safe_title = html.escape(title, quote=True)
                body_html = self._sanitize_body_html(art.get("content", ""))
                if art.get("include_images", False):
                    body_html = images.embed(body_html, art.get("url", ""))
                summary_html = art.get("summary_html", "")
                summary_block = (
                    f'<blockquote class="ai-summary">{summary_html}</blockquote>'
                    if summary_html
                    else ""
                )

                ch = epub.EpubHtml(
                    title=f"[{site_name}] {title}",
                    file_name=f"chapter_{chapter_num:03d}.xhtml",
                    lang="ko",
                )
                ch.content = (
                    '<?xml version="1.0" encoding="utf-8"?>'
                    '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
                    '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="ko">'
                    '<head><meta http-equiv="Content-Type" content="application/xhtml+xml; charset=utf-8"/>'
                    f"<title>{safe_title}</title>"
                    f"<style>{theme_css}</style>"
                    "</head><body>"
                    f'<p style="font-size:0.8em;color:#888;">&mdash; {safe_site_name}</p>'
                    f"<h1>{safe_title}</h1>"
                    f"{summary_block}"
                    f"{body_html}"
                    "</body></html>"
                ).encode("utf-8")
                book.add_item(ch)
                chapters.append(ch)
                section_chapters.append(ch)

            toc_sections.append((epub.Section(site_name), tuple(section_chapters)))

        book.toc = tuple(toc_sections)
        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())
        book.spine = ["nav"] + chapters

        # build()와 같은 원자성 보장: 실패 시 부분 파일을 지운다.
        try:
            ok = epub.write_epub(epub_path, book)
        except BaseException:
            _remove_partial_file(epub_path, self.logger)
            raise
        if not ok:
            _remove_partial_file(epub_path, self.logger)
            raise RuntimeError(t("epub.write_failed", path=epub_path))
        return epub_path
