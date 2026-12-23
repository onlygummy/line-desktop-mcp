"""`get_messages`: hybrid fetch, archiving, response budget, resolution errors."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from line_desktop_mcp import budget
from line_desktop_mcp.archive import Archive
from line_desktop_mcp.tools import get_messages as tool
from line_desktop_mcp.view import to_row
from stubs import FakeReader, StubMCP

FAMILY = {"mid": "c1", "name": "Family", "kind": "group", "unread": 1, "last_ms": 3_000}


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


def _call(reader: FakeReader, archive: Archive, chat: str = "Family", limit: int = 30, **extra):
    mcp = StubMCP()
    tool.register(mcp, reader, archive)  # type: ignore[arg-type]
    return mcp.tools["get_messages"](chat=chat, limit=limit, **extra)


def _at(year: int, month: int, day: int, hour: int = 12) -> int:
    return int(datetime(year, month, day, hour).timestamp() * 1000)


def test_returns_messages_oldest_first(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m2", ms=2_000), msg("m1", ms=1_000)])

    result = _call(reader, store, limit=10)

    assert [message["id"] for message in result["messages"]] == ["m1", "m2"]
    assert result["source"] == "api"
    assert result["partial"] is False


def test_preflight_runs_before_anything_else(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1")])

    _call(reader, store)

    assert reader.calls[0] == "ensure_ready"


def test_every_message_read_is_archived(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1"), msg("m2", ms=2_000)])

    _call(reader, store, limit=10)

    assert [row["id"] for row in store.messages("c1", limit=10)] == ["m2", "m1"]


def test_older_messages_come_from_the_archive_first(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m0", ms=500), {"u1": "Soda"}, "c1")])
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1", ms=1_000)])

    result = _call(reader, store, limit=2)

    assert [message["id"] for message in result["messages"]] == ["m0", "m1"]
    assert result["source"] == "mixed"
    assert ("previous", "m1") not in reader.calls


def test_pages_backwards_when_the_archive_is_short(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY],
        recent=[msg("m1", ms=1_000)],
        previous={"m1": [msg("m0", ms=500)]},
    )

    result = _call(reader, store, limit=2)

    assert [message["id"] for message in result["messages"]] == ["m0", "m1"]
    assert ("previous", "m1") in reader.calls


def test_sender_names_are_resolved_before_rendering(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY],
        recent=[msg("m1", ms=1_000)],
        names={"u1": "Soda"},
    )

    result = _call(reader, store, limit=5)

    assert result["messages"][0]["from"] == "Soda"
    assert ("resolve_names", 1) in reader.calls


def test_a_full_page_from_line_is_not_labelled_mixed(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m0", ms=500), {"u1": "Soda"}, "c1")])
    reader = FakeReader(chats=[FAMILY], recent=[msg("m2", ms=2_000), msg("m1", ms=1_000)])

    result = _call(reader, store, limit=2)

    assert [message["id"] for message in result["messages"]] == ["m1", "m2"]
    assert result["source"] == "api"


def test_a_short_chat_is_not_partial(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1")])

    result = _call(reader, store, limit=5)

    assert result["returned"] == 1
    assert result["partial"] is False


def test_an_ambiguous_chat_lists_the_candidates(store: Archive) -> None:
    reader = FakeReader(
        chats=[FAMILY, {"mid": "c2", "name": "Family", "kind": "group", "unread": 0}]
    )

    with pytest.raises(ToolError, match="2 chats match"):
        _call(reader, store, chat="Family")


def test_an_unknown_chat_asks_for_the_listing(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY])

    with pytest.raises(ToolError, match="No chat matches"):
        _call(reader, store, chat="Nowhere")


def test_serves_the_archive_when_line_is_unreachable(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1"), {"u1": "Soda"}, "c1")])
    reader = FakeReader(chats=[FAMILY], recent=ToolError("LINE request failed: offline"))

    result = _call(reader, store, limit=5)

    assert result["stale"] is True
    assert result["source"] == "db"
    assert [message["id"] for message in result["messages"]] == ["m1"]


def test_image_rows_come_back_without_an_attachment(store: Archive) -> None:
    image = msg("m1", text="", ct=1, contentMetadata={"FILE_SIZE": "9"})
    reader = FakeReader(chats=[FAMILY], recent=[image], download=lambda _message: b"unused")

    result = _call(reader, store, limit=10)

    assert result["messages"][0]["kind"] == "image"
    assert result["messages"][0]["summary"] == "sent an image"
    assert "images" not in result
    assert reader.downloaded == []
    assert not list(store.path.parent.glob("*.png"))


def test_the_result_reports_its_serialized_size(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1")])

    result = _call(reader, store, limit=10)

    assert result["max_response_bytes"] == budget.CONFIGURED_RESPONSE_BUDGET
    assert 0 < result["response_bytes"] <= budget.CONFIGURED_RESPONSE_BUDGET
    assert result["truncated"] is False


def test_old_messages_are_dropped_to_fit_the_budget(store: Archive) -> None:
    recent = [msg(f"m{index}", text="x" * 500, ms=1_000 + index) for index in range(5)]
    reader = FakeReader(chats=[FAMILY], recent=recent)
    full = _call(reader, store, limit=5)

    budget_bytes = full["response_bytes"] - 300
    result = _call(reader, store, limit=5, max_response_bytes=budget_bytes)

    assert result["truncated"] is True
    assert 1 <= result["returned"] < 5
    assert [message["id"] for message in result["messages"]] == [
        f"m{index}" for index in range(5 - result["returned"], 5)
    ]
    assert result["response_bytes"] <= budget_bytes


def test_a_lone_oversized_message_has_its_text_truncated(store: Archive) -> None:
    small = _call(FakeReader(chats=[FAMILY], recent=[msg("m1", text="tiny")]), store, limit=1)
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1", text="a" * 3_000)])
    budget_bytes = small["response_bytes"] + 200

    result = _call(reader, store, limit=1, max_response_bytes=budget_bytes)

    message = result["messages"][0]
    assert result["returned"] == 1
    assert message["text_truncated"] is True
    assert message["text"].endswith("…")
    assert len(message["text"]) < 3_000
    assert result["response_bytes"] <= budget_bytes


def test_a_budget_too_small_for_the_skeleton_is_refused(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1")])

    with pytest.raises(ToolError, match="too small"):
        _call(reader, store, limit=10, max_response_bytes=10)


def test_null_removes_the_budget_cap(store: Archive) -> None:
    recent = [msg(f"m{index}", text="x" * 500, ms=1_000 + index) for index in range(3)]
    reader = FakeReader(chats=[FAMILY], recent=recent)

    result = _call(reader, store, limit=3, max_response_bytes=None)

    assert result["max_response_bytes"] is None
    assert result["returned"] == 3
    assert result["truncated"] is False
    assert result["response_bytes"] > 0


def test_a_window_the_archive_covers_never_asks_line(store: Archive) -> None:
    names = {"u1": "Soda"}
    store.upsert_messages(
        [
            to_row(msg("m1", ms=_at(2026, 10, 5)), names, "c1"),
            to_row(msg("m2", ms=_at(2026, 10, 6)), names, "c1"),
        ]
    )
    reader = FakeReader(chats=[FAMILY], recent=[msg("m9", ms=_at(2026, 11, 1))])

    result = _call(reader, store, limit=2, after="2026-10-01", before="2026-10-31")

    assert result["source"] == "db"
    assert [message["id"] for message in result["messages"]] == ["m1", "m2"]
    assert ("recent", "c1", 50) not in reader.calls
    assert result["window"] == {"after": "2026-10-01", "before": "2026-10-31"}


def test_a_window_fills_the_rest_from_line(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1", ms=_at(2026, 10, 5)), {"u1": "Soda"}, "c1")])
    reader = FakeReader(
        chats=[FAMILY],
        recent=[msg("m2", ms=_at(2026, 10, 6)), msg("m3", ms=_at(2026, 10, 7))],
    )

    result = _call(reader, store, limit=3, after="2026-10-01", before="2026-10-31")

    assert result["source"] == "mixed"
    assert [message["id"] for message in result["messages"]] == ["m1", "m2", "m3"]


def test_a_window_stops_at_its_older_edge(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1", ms=_at(2026, 9, 1))])

    result = _call(reader, store, limit=5, after="2026-10-01")

    assert result["returned"] == 0
    assert result["partial"] is False
    assert result["stale"] is False


def test_a_window_reports_partial_when_the_budget_runs_out(store: Archive) -> None:
    stamps = {f"m{i}": _at(2026, 10, i) for i in range(5, 11)}
    reader = FakeReader(
        chats=[FAMILY],
        recent=[msg("m10", ms=stamps["m10"])],
        previous={f"m{i}": [msg(f"m{i - 1}", ms=stamps[f"m{i - 1}"])] for i in range(6, 11)},
    )

    result = _call(reader, store, limit=10, after="2026-10-01", before="2026-11-01")

    assert result["returned"] == 6
    assert result["partial"] is True


def test_an_empty_window_is_rejected(store: Archive) -> None:
    reader = FakeReader(chats=[FAMILY], recent=[msg("m1")])

    with pytest.raises(ToolError, match="earlier than"):
        _call(reader, store, after="2026-11-30", before="2026-11-01")


def test_a_window_works_offline(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1", ms=_at(2026, 10, 5)), {"u1": "Soda"}, "c1")])
    reader = FakeReader(chats=[FAMILY], recent=ToolError("LINE request failed: offline"))

    result = _call(reader, store, limit=5, after="2026-10-01")

    assert result["stale"] is True
    assert result["source"] == "db"
    assert [message["id"] for message in result["messages"]] == ["m1"]


def test_around_returns_context_on_both_sides(store: Archive) -> None:
    names = {"u1": "Soda"}
    store.upsert_messages([to_row(msg(f"m{i}", ms=i * 1_000), names, "c1") for i in range(1, 6)])
    reader = FakeReader(chats=[FAMILY])

    result = _call(reader, store, around="m3", context=1)

    assert result["source"] == "db"
    assert result["around"] == "m3"
    assert [message["id"] for message in result["messages"]] == ["m2", "m3", "m4"]
    assert not any(isinstance(call, tuple) and call[0] == "recent" for call in reader.calls)


def test_around_near_the_start_shows_what_exists(store: Archive) -> None:
    names = {"u1": "Soda"}
    store.upsert_messages([to_row(msg(f"m{i}", ms=i * 1_000), names, "c1") for i in range(1, 4)])

    result = _call(FakeReader(chats=[FAMILY]), store, around="m2", context=5)

    assert [message["id"] for message in result["messages"]] == ["m1", "m2", "m3"]


def test_around_requires_an_archived_message(store: Archive) -> None:
    with pytest.raises(ToolError, match="not archived"):
        _call(FakeReader(chats=[FAMILY]), store, around="missing")


def test_around_rejects_a_message_from_another_chat(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1"), {"u1": "Soda"}, "c2")])

    with pytest.raises(ToolError, match="not archived"):
        _call(FakeReader(chats=[FAMILY]), store, around="m1")


def test_around_cannot_be_combined_with_a_window(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1"), {"u1": "Soda"}, "c1")])

    with pytest.raises(ToolError, match="already selects a window"):
        _call(FakeReader(chats=[FAMILY]), store, around="m1", after="2026-10-01")


def test_around_never_looks_up_sender_names(store: Archive) -> None:
    names = {"u1": "Soda"}
    store.upsert_messages([to_row(msg(f"m{i}", ms=i * 1_000), names, "c1") for i in range(1, 4)])
    reader = FakeReader(chats=[FAMILY])

    _call(reader, store, around="m2", context=1)

    assert not any(isinstance(call, tuple) and call[0] == "resolve_names" for call in reader.calls)


def test_around_survives_a_failed_name_lookup(store: Archive) -> None:
    names = {"u1": "Soda"}
    store.upsert_messages([to_row(msg(f"m{i}", ms=i * 1_000), names, "c1") for i in range(1, 4)])
    reader = FakeReader(chats=[FAMILY], names_error=ToolError("LINE request failed: offline"))

    result = _call(reader, store, around="m2", context=1)

    assert [message["id"] for message in result["messages"]] == ["m1", "m2", "m3"]
    assert result["messages"][0]["from"] == "Soda"  # the archived row still names it


def test_an_archive_window_survives_a_failed_name_lookup(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1", ms=_at(2026, 10, 5)), {"u1": "Soda"}, "c1")])
    reader = FakeReader(chats=[FAMILY], names_error=ToolError("LINE request failed: offline"))

    result = _call(reader, store, limit=1, after="2026-10-01", before="2026-10-31")

    assert result["source"] == "db"
    assert result["returned"] == 1


def test_a_dormant_chat_explains_why_no_messages_arrive(store: Archive) -> None:
    dormant = {**FAMILY, "active": False}
    reader = FakeReader(chats=[dormant], recent=[])

    result = _call(reader, store, limit=10)

    assert result["returned"] == 0
    assert result["dormant"] is True
    assert "dormant" in result["note"]
    assert result["stale"] is False


def test_an_active_chat_is_not_marked_dormant(store: Archive) -> None:
    active = {**FAMILY, "active": True}
    reader = FakeReader(chats=[active], recent=[msg("m1")])

    result = _call(reader, store, limit=10)

    assert result["dormant"] is False
    assert "note" not in result


def test_a_dormant_chat_still_returns_archived_rows(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1"), {"u1": "Soda"}, "c1")])
    dormant = {**FAMILY, "active": False}
    reader = FakeReader(chats=[dormant], recent=[])

    result = _call(reader, store, limit=10)

    assert [message["id"] for message in result["messages"]] == ["m1"]
    assert result["source"] == "mixed"
    assert result["stale"] is False
    assert result["dormant"] is True
