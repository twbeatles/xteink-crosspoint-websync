"""로컬 원자 저장의 일시 잠금 재시도 (ISSUE-004)."""

import copy
import json
import os

import pytest

from websync.config.exceptions import ConfigSaveError
from websync.config.manager import ConfigManager
from websync.config.opml import write_subscriptions
from websync.upload.local_path import publish_local_download


def _locked_error():
    err = PermissionError("locked by another process")
    err.winerror = 32
    return err


def _flaky_replace(monkeypatch):
    calls = {"n": 0}
    real_replace = os.replace

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _locked_error()
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    return calls


def test_save_config_retries_locked_replace(tmp_path, monkeypatch):
    mgr = ConfigManager(config_path=str(tmp_path / "config.json"))
    calls = _flaky_replace(monkeypatch)
    mgr.save_config(copy.deepcopy(ConfigManager.DEFAULT_CONFIG))
    assert calls["n"] == 2
    data = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert data["_config_revision"] >= 1


def test_restore_config_retries_locked_replace(tmp_path, monkeypatch):
    mgr = ConfigManager(config_path=str(tmp_path / "config.json"))
    source = tmp_path / "good.json"
    source.write_text(
        json.dumps(copy.deepcopy(ConfigManager.DEFAULT_CONFIG)), encoding="utf-8"
    )
    calls = _flaky_replace(monkeypatch)
    preserved = mgr.restore_config(str(source))
    assert calls["n"] == 2
    assert preserved is None
    assert (tmp_path / "config.json").is_file()


def test_write_subscriptions_retries_locked_replace(tmp_path, monkeypatch):
    calls = _flaky_replace(monkeypatch)
    target = tmp_path / "subs.opml"
    write_subscriptions(
        str(target),
        [{"name": "A", "url": "https://example.com/feed", "type": "rss"}],
    )
    assert calls["n"] == 2
    assert target.is_file()


def test_publish_local_download_retries_locked_replace(tmp_path, monkeypatch):
    src = tmp_path / "dl.part"
    src.write_bytes(b"data")
    calls = _flaky_replace(monkeypatch)
    dest = str(tmp_path / "out.epub")
    publish_local_download(str(src), dest, overwrite=True)
    assert calls["n"] == 2
    assert (tmp_path / "out.epub").read_bytes() == b"data"


def test_save_config_non_lock_error_fails_fast(tmp_path, monkeypatch):
    mgr = ConfigManager(config_path=str(tmp_path / "config.json"))
    calls = {"n": 0}

    def denied(src, dst):
        calls["n"] += 1
        raise PermissionError("denied")

    monkeypatch.setattr(os, "replace", denied)
    with pytest.raises(ConfigSaveError):
        mgr.save_config(copy.deepcopy(ConfigManager.DEFAULT_CONFIG))
    assert calls["n"] == 1
    assert list(tmp_path.glob("*.tmp")) == []
