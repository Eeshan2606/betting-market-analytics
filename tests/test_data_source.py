import os
import time

import data_source


def test_override_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("BETTING_DB_PATH", str(tmp_path / "x.duckdb"))
    assert data_source.resolve()[1] == "local override"


def test_fresh_cache_is_not_downloaded_again(monkeypatch, tmp_path):
    monkeypatch.delenv("BETTING_DB_PATH", raising=False)
    monkeypatch.setattr(data_source, "ROOT", tmp_path)
    cache = tmp_path / "cache.duckdb"
    cache.write_bytes(b"x")
    monkeypatch.setattr(data_source, "CACHE_PATH", cache)
    calls = []
    monkeypatch.setattr(data_source, "_download", lambda url, dest: calls.append(url))
    assert data_source.resolve()[0] == cache
    assert calls == []


def test_stale_cache_is_kept_when_download_fails(monkeypatch, tmp_path):
    monkeypatch.delenv("BETTING_DB_PATH", raising=False)
    monkeypatch.setattr(data_source, "ROOT", tmp_path)
    cache = tmp_path / "cache.duckdb"
    cache.write_bytes(b"x")
    old = time.time() - 2 * data_source.MAX_AGE_SECONDS
    os.utime(cache, (old, old))
    monkeypatch.setattr(data_source, "CACHE_PATH", cache)

    def boom(url, dest):
        raise OSError("offline")

    monkeypatch.setattr(data_source, "_download", boom)
    assert data_source.resolve()[0] == cache
