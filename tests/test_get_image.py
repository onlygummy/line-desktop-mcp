"""`get_image`: one image per request, JSON-only when the image is too large."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from line_desktop_mcp.archive import Archive
from line_desktop_mcp.tools import get_image as tool
from line_desktop_mcp.view import to_row
from stubs import FakeReader, StubMCP

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 300


def msg(message_id: str, text: str = "", ms: int = 1_000, ct: int = 1, **extra):
    message = {
        "id": message_id,
        "from": "u1",
        "deliveredTime": ms,
        "contentType": ct,
        "text": text,
        "contentMetadata": {"serviceCode": "talk", "sid": "1", "objectId": message_id},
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
    return mcp.tools["get_image"](**kwargs)


def _payload(blocks) -> dict:
    return json.loads(blocks[0].text)


def _archived_image(store: Archive, chat_mid: str = "c1") -> None:
    store.upsert_messages([to_row(msg("m1"), {"u1": "Soda"}, chat_mid)])


def test_returns_the_json_block_and_one_image_block(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: PNG)

    blocks = _call(reader, store, message_id="m1")

    payload = _payload(blocks)
    assert len(blocks) == 2
    assert blocks[1].__class__.__name__ == "Image"
    assert payload["ok"] is True
    assert payload["attached"] is True
    assert payload["message_id"] == "m1"
    assert payload["chat"] == {"mid": "c1"}
    assert payload["bytes"] == len(PNG)
    assert payload["mime"] == "image/png"
    assert payload["response_bytes"] <= payload["max_response_bytes"]
    assert reader.downloaded == ["m1"]


def test_nothing_is_written_to_disk(store: Archive, tmp_path: Path) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: PNG)

    _call(reader, store, message_id="m1")

    written = {path.name for path in tmp_path.iterdir()}
    assert written <= {"archive.db", "archive.db-wal", "archive.db-shm"}
    assert not (tmp_path / "media").exists()


def test_preflight_runs_first(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: PNG)

    _call(reader, store, message_id="m1")

    assert reader.calls[0] == "ensure_ready"


def test_an_unknown_message_id_is_refused(store: Archive) -> None:
    reader = FakeReader(download=lambda _message: PNG)

    with pytest.raises(ToolError, match="not archived"):
        _call(reader, store, message_id="missing")


def test_a_non_image_message_is_refused(store: Archive) -> None:
    store.upsert_messages([to_row(msg("m1", text="hello", ct=0), {"u1": "Soda"}, "c1")])
    reader = FakeReader(download=lambda _message: PNG)

    with pytest.raises(ToolError, match="not an image"):
        _call(reader, store, message_id="m1")


def test_a_failed_download_is_reported(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: None)

    with pytest.raises(ToolError, match="Could not download"):
        _call(reader, store, message_id="m1")


def test_bytes_that_are_not_an_image_are_reported(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: b"%PDF-1.7")

    with pytest.raises(ToolError, match="not a supported image"):
        _call(reader, store, message_id="m1")


def test_an_image_larger_than_the_budget_stays_json_only(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: PNG)
    full = _payload(_call(reader, store, message_id="m1"))["response_bytes"]
    budget_bytes = full - 100

    blocks = _call(reader, store, message_id="m1", max_response_bytes=budget_bytes)

    payload = _payload(blocks)
    assert len(blocks) == 1
    assert payload["ok"] is True
    assert payload["attached"] is False
    assert payload["reason"] == "too_large"
    assert payload["bytes"] == len(PNG)
    assert payload["max_response_bytes"] == budget_bytes
    assert payload["response_bytes"] <= budget_bytes


def test_a_budget_too_small_for_the_json_is_refused(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: PNG)

    with pytest.raises(ToolError, match="too small"):
        _call(reader, store, message_id="m1", max_response_bytes=10)


def test_null_removes_the_budget_cap(store: Archive) -> None:
    _archived_image(store)
    reader = FakeReader(download=lambda _message: PNG)

    blocks = _call(reader, store, message_id="m1", max_response_bytes=None)

    payload = _payload(blocks)
    assert len(blocks) == 2
    assert payload["attached"] is True
    assert payload["max_response_bytes"] is None
