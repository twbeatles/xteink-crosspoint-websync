"""EPUB 빌드 원자성 회귀 테스트 (audit 4 / ISSUE-001).

write_epub이 False를 반환하거나 예외를 던지면 output/에 부분 zip이
남아서는 안 된다. 깨진 책이 남아 있으면 후속 전송 파이프라인이
깨진 EPUB을 기기로 보낼 수 있다.
"""

from __future__ import annotations

import os

import pytest

import websync.epub.builder as builder_module
from websync.epub.builder import EpubBuilder
from websync.epub.filenames import batch_digest


def _articles():
    return [{"title": "t", "content": "<p>x</p>", "url": "https://ex.com/1"}]


def test_build_false_leaves_no_partial_file(monkeypatch, tmp_path):
    """write_epub False -> RuntimeError + 부분 파일 삭제."""

    def fake_write_epub(path, book, options=None):
        # 실제 ebooklib 실패처럼 부분 zip을 남긴 뒤 False 반환.
        with open(path, "wb") as fh:
            fh.write(b"partial-zip-bytes")
        return False

    monkeypatch.setattr(builder_module.epub, "write_epub", fake_write_epub)
    builder = EpubBuilder(output_dir=str(tmp_path))
    with pytest.raises(RuntimeError):
        builder.build("사이트", _articles(), generate_cover=False)
    leftovers = [n for n in os.listdir(str(tmp_path)) if n.endswith(".epub")]
    assert leftovers == []


def test_build_raise_leaves_no_partial_file(monkeypatch, tmp_path):
    """write_epub 예외 -> 원 예외 전파 + 부분 파일 삭제."""

    def fake_write_epub(path, book, options=None):
        with open(path, "wb") as fh:
            fh.write(b"partial-zip-bytes")
        raise ValueError("boom")

    monkeypatch.setattr(builder_module.epub, "write_epub", fake_write_epub)
    builder = EpubBuilder(output_dir=str(tmp_path))
    with pytest.raises(ValueError, match="boom"):
        builder.build("사이트", _articles(), generate_cover=False)
    leftovers = [n for n in os.listdir(str(tmp_path)) if n.endswith(".epub")]
    assert leftovers == []


def test_rebuild_same_input_yields_same_unsuffixed_name(tmp_path):
    """같은 입력 재빌드는 같은 unsuffixed 결정적 이름을 내고 성공한다."""
    import re
    import zipfile

    builder = EpubBuilder(output_dir=str(tmp_path))
    arts = _articles()
    digest = batch_digest(arts)
    first = builder.build("사이트", arts, generate_cover=False)
    assert re.fullmatch(
        rf"사이트_\d{{4}}-\d{{2}}-\d{{2}}_{digest}\.epub",
        os.path.basename(first),
    )
    os.remove(first)
    second = builder.build("사이트", arts, generate_cover=False)
    assert os.path.basename(second) == os.path.basename(first)
    assert os.path.isfile(second)
    with zipfile.ZipFile(second, "r") as zf:
        assert zf.testzip() is None
