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


def test_cached_copy_keeps_the_name_dbt_views_expect(fixture_warehouse, tmp_path):
    """Silver views reference the database as "warehouse"; a renamed copy breaks them."""
    import shutil

    import duckdb

    assert data_source.CACHE_PATH.name == "warehouse.duckdb"
    renamed = tmp_path / "other_name.duckdb"
    shutil.copy(fixture_warehouse, renamed)
    with duckdb.connect(str(renamed), read_only=True) as con:
        try:
            con.execute("select count(*) from silver.stg_bookmaker_odds").fetchone()
            renamed_works = True
        except duckdb.Error:
            renamed_works = False
    same = tmp_path / "copy" / "warehouse.duckdb"
    same.parent.mkdir()
    shutil.copy(fixture_warehouse, same)
    with duckdb.connect(str(same), read_only=True) as con:
        assert con.execute("select count(*) from silver.stg_bookmaker_odds").fetchone()[0] > 0
    assert not renamed_works  # documents why the name matters
