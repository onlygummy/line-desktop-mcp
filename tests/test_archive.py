"""The SQLite archive: upserts, ordering, chat metadata, message lookup."""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

import pytest

from line_desktop_mcp import archive as archive_module
from line_desktop_mcp.archive import SCHEMA_VERSION, Archive


@pytest.fixture()
def archive(tmp_path: Path) -> Archive:
    store = Archive(tmp_path / "archive.db")
    yield store
    store.close()


def _row(**extra):
    row = {
        "id": "m1",
        "chat_mid": "c1",
        "from_mid": "u1",
        "from_name": "Soda",
        "delivered_ms": 1000,
        "kind": "text",
        "text": "hi",
        "sealed": 0,
        "content_type": 0,
        "raw_json": '{"id": "m1"}',
    }
    row.update(extra)
    return row


def test_schema_is_versioned(archive: Archive) -> None:
    version = archive._connection().execute("PRAGMA user_version").fetchone()[0]

    assert int(version) == SCHEMA_VERSION


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits only")
def test_archive_database_and_sidecars_are_private(tmp_path: Path) -> None:
    path = tmp_path / "state" / "archive.db"
    store = Archive(path)
    try:
        store.upsert_messages([_row()])
        files = [path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")]
        existing = [candidate for candidate in files if candidate.exists()]
        assert path in existing
        assert all(stat.S_IMODE(candidate.stat().st_mode) == 0o600 for candidate in existing)
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    finally:
        store.close()


def test_upserting_the_same_message_twice_keeps_one_row(archive: Archive) -> None:
    archive.upsert_messages([_row()])
    archive.upsert_messages([_row()])

    rows = archive.messages("c1", limit=10)

    assert len(rows) == 1
    assert rows[0]["text"] == "hi"


def test_a_later_plaintext_upgrades_a_sealed_row(archive: Archive) -> None:
    archive.upsert_messages([_row(text=None, sealed=1)])
    archive.upsert_messages([_row(text="opened", sealed=0)])

    (row,) = archive.messages("c1", limit=10)

    assert row["text"] == "opened"
    assert row["sealed"] == 0


def test_an_edited_message_replaces_the_archived_text(archive: Archive) -> None:
    archive.upsert_messages([_row(text="old text")])
    archive.upsert_messages([_row(text="new text")])

    (row,) = archive.messages("c1", limit=10)

    assert row["text"] == "new text"


def test_a_sealed_row_does_not_erase_known_text(archive: Archive) -> None:
    archive.upsert_messages([_row(text="opened", sealed=0)])
    archive.upsert_messages([_row(text=None, sealed=1)])

    (row,) = archive.messages("c1", limit=10)

    assert row["text"] == "opened"
    assert row["sealed"] == 0


def test_messages_come_back_newest_first_and_respect_the_cursor(archive: Archive) -> None:
    archive.upsert_messages(
        [
            _row(id="m1", delivered_ms=1000),
            _row(id="m2", delivered_ms=2000),
            _row(id="m3", delivered_ms=3000),
        ]
    )

    newest = archive.messages("c1", limit=2)
    older = archive.messages("c1", limit=2, before_ms=2000)

    assert [row["id"] for row in newest] == ["m3", "m2"]
    assert [row["id"] for row in older] == ["m1"]


def test_a_renamed_sender_replaces_the_archived_name(archive: Archive) -> None:
    archive.upsert_messages([_row(from_name="Soda")])
    archive.upsert_messages([_row(from_name="Soda S.")])

    (row,) = archive.messages("c1", limit=10)

    assert row["from_name"] == "Soda S."


def test_a_missing_sender_name_does_not_erase_the_archived_one(archive: Archive) -> None:
    archive.upsert_messages([_row(from_name="Soda")])
    archive.upsert_messages([_row(from_name=None)])

    (row,) = archive.messages("c1", limit=10)

    assert row["from_name"] == "Soda"


def test_chat_upsert_keeps_a_known_name(archive: Archive) -> None:
    archive.upsert_chats([{"mid": "c1", "name": "Family", "kind": "group", "unread": 2}])
    archive.upsert_chats([{"mid": "c1", "name": None, "kind": "group", "unread": 0}])

    (chat,) = archive.chats()

    assert chat["name"] == "Family"
    assert chat["unread"] == 0


def test_the_chat_upsert_writes_only_what_changed(
    archive: Archive, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read tools persist the listing every call; unchanged rows must stay untouched."""
    monkeypatch.setattr(archive_module.time, "time", lambda: 100.0)
    archive.upsert_chats([{"mid": "c1", "name": "Family", "kind": "group", "unread": 2}])

    monkeypatch.setattr(archive_module.time, "time", lambda: 200.0)
    archive.upsert_chats([{"mid": "c1", "name": "Family", "kind": "group", "unread": 2}])
    unchanged = archive._connection().execute("SELECT updated_ms FROM chats").fetchone()

    monkeypatch.setattr(archive_module.time, "time", lambda: 300.0)
    archive.upsert_chats([{"mid": "c1", "name": "Family", "kind": "group", "unread": 0}])
    changed = archive._connection().execute("SELECT updated_ms FROM chats").fetchone()

    assert unchanged["updated_ms"] == 100_000
    assert changed["updated_ms"] == 300_000


def test_message_by_id_finds_a_row_without_a_chat(archive: Archive) -> None:
    archive.upsert_messages([_row(id="m7", chat_mid="c9", text="hello")])

    row = archive.message_by_id("m7")

    assert row is not None
    assert row["chat_mid"] == "c9"
    assert row["raw_json"] == '{"id": "m1"}'
    assert archive.message_by_id("missing") is None


def test_a_new_archive_has_no_media_table(archive: Archive) -> None:
    tables = archive._connection().execute("SELECT name FROM sqlite_master WHERE type='table'")

    assert "media" not in {row[0] for row in tables.fetchall()}


def test_an_existing_media_table_is_left_untouched(tmp_path: Path) -> None:
    path = tmp_path / "archive.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE media (message_id TEXT PRIMARY KEY, bytes INTEGER)")
    conn.execute("INSERT INTO media VALUES ('m1', 3)")
    conn.commit()
    conn.close()
    store = Archive(path)
    try:
        store.upsert_messages([_row()])
        row = store._connection().execute("SELECT message_id, bytes FROM media").fetchone()
        assert tuple(row) == ("m1", 3)
    finally:
        store.close()


def test_senders_are_grouped_with_the_latest_name(archive: Archive) -> None:
    archive.upsert_messages(
        [
            _row(id="m1", from_mid="u1", from_name="Soda", delivered_ms=1_000),
            _row(id="m2", from_mid="u1", from_name="Soda S.", delivered_ms=5_000),
            _row(id="m3", from_mid="u2", from_name="Mint", delivered_ms=2_000),
        ]
    )

    rows = archive.senders()
    names = {row["from_mid"]: row["from_name"] for row in rows}

    assert [(row["from_mid"], row["from_name"]) for row in rows] == [
        ("u1", "Soda S."),  # the latest name is listed first
        ("u2", "Mint"),
        ("u1", "Soda"),
    ]
    assert names["u2"] == "Mint"


def test_archive_creates_its_parent_directory(tmp_path: Path) -> None:
    store = Archive(tmp_path / "deep" / "nested" / "archive.db")
    try:
        store.upsert_chats([{"mid": "c1", "name": "x", "kind": "dm", "unread": 0}])
        assert (tmp_path / "deep" / "nested" / "archive.db").exists()
    finally:
        store.close()


def test_wal_mode_is_enabled(archive: Archive) -> None:
    mode = archive._connection().execute("PRAGMA journal_mode").fetchone()[0]

    assert str(mode).lower() == "wal"


def test_rows_are_plain_dicts(tmp_path: Path) -> None:
    store = Archive(tmp_path / "a.db")
    try:
        store.upsert_messages([_row()])
        (row,) = store.messages("c1", limit=1)
        assert isinstance(row, dict)
        assert not isinstance(row, sqlite3.Row)
    finally:
        store.close()
