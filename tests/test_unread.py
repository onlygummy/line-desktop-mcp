"""`unread`: the digest of unread chats, its caps, and its offline path."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from line_desktop_mcp.archive import Archive
from line_desktop_mcp.tools import unread as tool
from line_desktop_mcp.view import to_row
from stubs import FakeReader, StubMCP

FAMILY = {"mid": "c1", "name": "Family", "kind": "group", "unread": 3, "last_ms": 3_000}
WORK = {"mid": "c2", "name": "Work", "kind": "group", "unread": 2, "last_ms": 5_000}
QUIET = {"mid": "c3", "name": "Old", "kind": "dm", "unread": 0, "last_ms": 1_000}


def msg(message_id: str, text: str = "hi", ms: int = 1_000, ct: int = 0, **extra):
    message = {
        "id": message_id,
        "from": "u1",
        "deliveredTime": ms,
        "contentType": ct,
        "text": text,
    }
    message.update(extra)
    return message


@pytest.fixture()
def store(tmp_path: Path) -> Archive:
    archive = Archive(tmp_path / "archive.db")
    yield archive
    archive.close()


def _call(reader: FakeReader, archive: Archive, **kwargs):
    mcp = StubMCP()
    tool.register(mcp, reader, archive)  # type: ignore[arg-type]
    return mcp.tools["unread"](**kwargs)


def test_only_unread_chats_newest_activity_first(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY, WORK, QUIET],
        recent_by_chat={"c1": [msg("m1")], "c2": [msg("m2")]},
    )

    result = _call(reader, store)

    assert [chat["chat"]["mid"] for chat in result["chats"]] == ["c2", "c1"]
    assert result["chats_returned"] == 2
    assert result["chats_skipped"] == 0
    assert result["unread_total"] == 5


def test_the_cap_reports_what_it_skipped(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY, WORK],
        recent_by_chat={"c1": [msg("m1")], "c2": [msg("m2")]},
    )

    result = _call(reader, store, chats_limit=1)

    assert result["chats_returned"] == 1
    assert result["chats_skipped"] == 1
    assert result["unread_total"] == 5  # every unread chat, not just the shown one
    assert result["chats"][0]["chat"]["mid"] == "c2"


def test_every_message_read_is_archived(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY],
        recent_by_chat={"c1": [msg("m1", ms=1_000), msg("m2", ms=2_000)]},
    )

    _call(reader, store)

    assert [row["id"] for row in store.messages("c1", limit=10)] == ["m2", "m1"]


def test_messages_are_oldest_first_and_capped_per_chat(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY],
        recent_by_chat={"c1": [msg(f"m{i}", ms=i * 1_000) for i in range(5)]},
    )

    result = _call(reader, store, per_chat=2)

    assert [message["id"] for message in result["chats"][0]["messages"]] == ["m3", "m4"]
    assert result["chats"][0]["returned"] == 2


def test_one_failing_chat_does_not_drop_the_others(store: Archive) -> None:
    store.upsert_messages([to_row(msg("old", ms=500), {"u1": "Soda"}, "c1")])
    reader = FakeReader(
        chats=[FAMILY, WORK],
        recent_by_chat={"c2": [msg("m2", ms=2_000)]},
        fail_recent_for={"c1"},
    )

    result = _call(reader, store)

    assert result["stale"] is False
    assert result["source"] == "mixed"
    assert result["chats"][0]["chat"]["mid"] == "c2"
    assert result["chats"][0]["stale"] is False
    assert result["chats"][1]["chat"]["mid"] == "c1"
    assert result["chats"][1]["stale"] is True
    assert [message["id"] for message in result["chats"][1]["messages"]] == ["old"]


def test_everything_offline_is_served_from_the_archive(store: Archive) -> None:
    store.upsert_chats([FAMILY])
    store.upsert_messages([to_row(msg("m1"), {"u1": "Soda"}, "c1")])
    reader = FakeReader(chats=ToolError("LINE request failed: offline"), fail_recent_for={"c1"})

    result = _call(reader, store)

    assert result["stale"] is True
    assert result["source"] == "db"
    assert result["chats"][0]["chat"]["name"] == "Family"
    assert [message["id"] for message in result["chats"][0]["messages"]] == ["m1"]


def test_a_message_without_a_sender_is_not_looked_up(store: Archive) -> None:
    """A missing `from` must not become the literal mid "None" in a contact call."""
    reader = FakeReader(
        chats=[FAMILY],
        recent_by_chat={
            "c1": [
                msg("m1"),
                {"id": "m2", "deliveredTime": 2_000, "contentType": 0, "text": "system"},
            ]
        },
    )

    _call(reader, store)

    assert ("resolve_names", 1) in reader.calls


def test_the_preflight_runs_first(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent_by_chat={"c1": [msg("m1")]})

    _call(reader, store)

    assert reader.calls[0] == "ensure_ready"


def test_image_rows_come_back_without_an_attachment(store: Archive) -> None:
    image = msg("m1", text="", ct=1)
    reader = FakeReader(chats=[FAMILY], recent_by_chat={"c1": [image]}, download=lambda _m: b"x")

    result = _call(reader, store)

    assert result["chats"][0]["messages"][0]["kind"] == "image"
    assert "images" not in result["chats"][0]
    assert reader.downloaded == []
    assert result["response_bytes"] <= result["max_response_bytes"]


def test_the_budget_drops_the_least_recent_chat_first(store: Archive) -> None:
    messages = {
        "c1": [msg(f"a{index}", text="x" * 400, ms=7_000 + index) for index in range(3)],
        "c2": [msg(f"b{index}", text="x" * 400, ms=9_000 + index) for index in range(3)],
    }
    reader = FakeReader(chats=[FAMILY, WORK], recent_by_chat=messages)
    full = _call(reader, store)

    budget_bytes = full["response_bytes"] - 600
    result = _call(reader, store, max_response_bytes=budget_bytes)

    assert result["truncated"] is True
    assert result["response_bytes"] <= budget_bytes
    kept = sum(entry["returned"] for entry in result["chats"])
    assert 1 <= kept < 6
    # The newest chat keeps its messages while the older one loses them first.
    assert [message["id"] for message in result["chats"][0]["messages"]][-1] == "b2"


def test_a_lone_oversized_message_has_its_text_truncated(store: Archive) -> None:
    small = _call(
        FakeReader(chats=[FAMILY], recent_by_chat={"c1": [msg("m1", text="tiny")]}), store
    )
    reader = FakeReader(chats=[FAMILY], recent_by_chat={"c1": [msg("m1", text="a" * 3_000)]})
    budget_bytes = small["response_bytes"] + 200

    result = _call(reader, store, max_response_bytes=budget_bytes)

    message = result["chats"][0]["messages"][0]
    assert message["text_truncated"] is True
    assert message["text"].endswith("…")
    assert len(message["text"]) < 3_000
    assert result["response_bytes"] <= budget_bytes


def test_a_budget_too_small_for_the_skeleton_is_refused(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent_by_chat={"c1": [msg("m1")]})

    with pytest.raises(ToolError, match="too small"):
        _call(reader, store, max_response_bytes=10)


def test_annotations_and_silence(store: Archive, capsys: pytest.CaptureFixture[str]) -> None:
    reader = FakeReader(chats=[FAMILY], recent_by_chat={"c1": [msg("m1")]})
    mcp = StubMCP()
    tool.register(mcp, reader, store)  # type: ignore[arg-type]

    mcp.tools["unread"]()

    assert capsys.readouterr().out == ""
    annotations = mcp.annotations["unread"]
    assert annotations.read_only_hint is False
    assert annotations.destructive_hint is False
    assert annotations.idempotent_hint is True
