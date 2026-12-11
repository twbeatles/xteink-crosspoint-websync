"""ISSUE-001/003 회귀: 혼합 타임스탬프 형식과 naive 시각 처리."""

import logging
import os
import sqlite3
import tempfile
import time
from contextlib import closing

from websync.db.history import SyncHistoryDb


def _make_file_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return SyncHistoryDb(path), path


def _cleanup_db(db, path):
    del db
    time.sleep(0.05)
    try:
        os.remove(path)
    except OSError:
        pass
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            os.remove(path + suffix)
        except OSError:
            pass


def test_canonicalize_time_value_cases(caplog):
    """정식 Z는 보존, 레거시/오프셋은 UTC Z로, naive T는 UTC 간주+경고."""
    canon = SyncHistoryDb._canonicalize_time_value
    assert canon("2026-01-01T00:00:00Z") == "2026-01-01T00:00:00Z"
    assert canon("2026-01-01T00:00:00.123456Z") == "2026-01-01T00:00:00.123456Z"
    assert canon("2026-01-02 00:00:00") == "2026-01-02T00:00:00Z"
    assert canon("2026-01-01T09:00:00+09:00") == "2026-01-01T00:00:00Z"
    assert canon("") == ""
    assert canon(None) == ""
    assert canon("not-a-date") == "not-a-date"
    with caplog.at_level(logging.WARNING, logger="websync.db.history"):
        assert canon("2026-01-01T00:00:00") == "2026-01-01T00:00:00Z"
    assert any("naive timestamp" in r.message for r in caplog.records)


def test_upgrade_sweep_normalizes_legacy_rows():
    """구 DB의 레거시 공백 형식이 SyncHistoryDb 생성 시 Z로 정규화된다."""
    db, path = _make_file_db()
    try:
        url = "https://example.com/legacy"
        with closing(sqlite3.connect(path, timeout=10.0)) as conn:
            conn.execute(
                "INSERT INTO synced_posts"
                " (url, device_ip, site_name, title, synced_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (url, "10.0.0.1", "s", "t", "2026-01-02 00:00:00"),
            )
            conn.commit()
        del db
        db = SyncHistoryDb(path)
        rows = db.export_all_posts()
        assert len(rows) == 1
        assert rows[0]["synced_at"] == "2026-01-02T00:00:00Z"
    finally:
        _cleanup_db(db, path)


def test_mixed_formats_get_history_picks_latest_instant():
    """ISSUE-001: 혼합 형식에서도 최신 instant 행이 대표로 선택된다."""
    db, path = _make_file_db()
    try:
        url = "https://example.com/mixed"
        with closing(sqlite3.connect(path, timeout=10.0)) as conn:
            conn.executemany(
                "INSERT INTO synced_posts"
                " (url, device_ip, site_name, title, synced_at)"
                " VALUES (?, ?, ?, ?, ?)",
                [
                    (url, "10.0.0.1", "old site", "old", "2026-01-01T00:00:00Z"),
                    (url, "10.0.0.2", "new site", "new", "2026-01-02 00:00:00"),
                ],
            )
            conn.commit()
        del db
        db = SyncHistoryDb(path)
        history = db.get_history(limit=10)
        assert len(history) == 1
        row = history[0]
        assert row[3] == "2026-01-02T00:00:00Z"
        assert row[1] == "new site"
    finally:
        _cleanup_db(db, path)


def test_naive_t_import_converges_across_pcs():
    """ISSUE-003: naive T 가져오기가 PC마다 같은 UTC 값으로 수렴한다."""
    db1, path1 = _make_file_db()
    db2, path2 = _make_file_db()
    try:
        post = {
            "url": "https://example.com/naive",
            "device_ip": "10.0.0.9",
            "site_name": "s",
            "title": "t",
            "synced_at": "2026-03-01T12:00:00",
        }
        assert db1.import_posts_union([dict(post)]) == 1
        assert db2.import_posts_union([dict(post)]) == 1
        stored1 = db1.export_all_posts()[0]["synced_at"]
        stored2 = db2.export_all_posts()[0]["synced_at"]
        assert stored1 == stored2 == "2026-03-01T12:00:00Z"
    finally:
        _cleanup_db(db1, path1)
        _cleanup_db(db2, path2)


def test_export_import_roundtrip_preserves_canonical_strings():
    """내보내기→가져오기 왕복에서 정식 Z 문자열이 바이트 단위로 보존된다."""
    db, path = _make_file_db()
    db2, path2 = _make_file_db()
    try:
        db.mark_synced("https://example.com/rt", "s", "t", device_ip="10.0.0.1")
        posts = db.export_all_posts()
        assert posts[0]["synced_at"].endswith("Z")
        assert db2.import_posts_union(posts) == 1
        assert db2.export_all_posts()[0]["synced_at"] == posts[0]["synced_at"]
    finally:
        _cleanup_db(db, path)
        _cleanup_db(db2, path2)
