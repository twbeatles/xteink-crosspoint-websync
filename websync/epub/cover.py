"""EPUB 표지 이미지 생성 (Pillow 선택 의존)."""

from __future__ import annotations

import io
from typing import Callable

from websync.i18n import t

# 흑백 e-ink 에서 번지지 않도록 흰 바탕에 검정·진회색만 쓴다
_PAPER = 255
_INK = 0
_GRAY = 70

_WIDTH, _HEIGHT = 600, 800
_MARGIN = 48
_TITLE_SIZES = (64, 56, 48, 40)
_TITLE_MAX_LINES = 5

# (파일, 글꼴 번호) — Windows, macOS, Linux 순
_BOLD_FONTS = (
    ("malgunbd.ttf", 0),
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 6),
    ("NotoSansCJK-Bold.ttc", 1),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 1),
    ("NanumGothicBold.ttf", 0),
)
_REGULAR_FONTS = (
    ("malgun.ttf", 0),
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 0),
    ("NotoSansCJK-Regular.ttc", 1),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 1),
    ("NanumGothic.ttf", 0),
)


def _load_font(candidates, size: int):
    from PIL import ImageFont

    for name, index in candidates:
        try:
            return ImageFont.truetype(name, size, index=index)
        except OSError:
            continue
    return ImageFont.load_default(size)


def wrap_to_width(
    text: str, max_width: float, measure: Callable[[str], float]
) -> list[str]:
    """실제 글자 폭으로 줄을 나눈다. 한 줄보다 긴 낱말은 글자 단위로 끊는다."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        joined = f"{line} {word}" if line else word
        if measure(joined) <= max_width:
            line = joined
            continue
        if line:
            lines.append(line)
        line = ""
        for ch in word:
            if line and measure(line + ch) > max_width:
                lines.append(line)
                line = ""
            line += ch
    if line:
        lines.append(line)
    return lines


def _fit_title(title: str, max_width: int):
    """제목이 정해진 줄 수 안에 들어오는 가장 큰 글꼴, 그 크기, 줄 목록."""
    font, size, lines = None, 0, []
    for size in _TITLE_SIZES:
        font = _load_font(_BOLD_FONTS, size)
        lines = wrap_to_width(title, max_width, font.getlength)
        if len(lines) <= _TITLE_MAX_LINES:
            return font, size, lines
    lines = lines[:_TITLE_MAX_LINES]
    last = lines[-1]
    while last and font.getlength(last + "…") > max_width:
        last = last[:-1]
    lines[-1] = last + "…"
    return font, size, lines


def make_cover_image(
    site_name: str, article_count: int, today_str: str
) -> bytes | None:
    """Pillow를 사용해 EPUB 표지 이미지를 동적으로 생성. Pillow 미설치 시 None 반환."""
    try:
        from PIL import Image, ImageDraw

        img = Image.new("L", (_WIDTH, _HEIGHT), color=_PAPER)
        draw = ImageDraw.Draw(img)
        right, bottom = _WIDTH - _MARGIN, _HEIGHT - _MARGIN

        # 리더기 서재의 작은 썸네일에서도 날짜와 제목이 구분되도록 크게 쓴다
        draw.text(
            (_MARGIN, _MARGIN),
            today_str,
            font=_load_font(_BOLD_FONTS, 40),
            fill=_INK,
            anchor="lt",
        )
        draw.rectangle([_MARGIN, 112, right, 117], fill=_INK)

        font_title, title_size, lines = _fit_title(site_name, right - _MARGIN)
        y = 160
        for line in lines:
            draw.text((_MARGIN, y), line, font=font_title, fill=_INK, anchor="la")
            y += round(title_size * 1.35)

        font_small = _load_font(_REGULAR_FONTS, 28)
        draw.text(
            (_MARGIN, bottom),
            t("epub.cover.articles", n=article_count),
            font=font_small,
            fill=_INK,
            anchor="ls",
        )
        draw.text(
            (right, bottom), "X3 WebSync", font=font_small, fill=_GRAY, anchor="rs"
        )

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        return buf.getvalue()
    except ImportError:
        try:
            from websync.core.logger import get_logger

            get_logger().info(t("epub.cover.pillow_skip"))
        except Exception:
            pass
        return None
    except Exception:
        return None
