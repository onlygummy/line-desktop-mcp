"""The `unread` tool: everything that needs attention, in one call.

`get_messages` answers "read this chat". This answers "what did I miss", so it
stops at the newest few messages of each unread chat and never pages back.
Every message it reads is archived like any other read, and nothing is marked
as read on LINE. Image messages come back as rows only; `get_image` fetches
one image per request.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from line_desktop_mcp import budget, lookup
from line_desktop_mcp.archive import Archive
from line_desktop_mcp.reader import LineReader
from line_desktop_mcp.view import row_to_view, to_row, to_view

#: Chats are capped because each one costs a LINE request behind the call lock.
CHATS_LIMIT = 10
#: Messages per chat: enough to follow the conversation, not the whole history.
PER_CHAT = 10

ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)


def register(mcp: FastMCP, reader: LineReader, archive: Archive) -> None:
    @mcp.tool(
        name="unread",
        title="Read unread messages",
        tags={"line", "read"},
        annotations=ANNOTATIONS,
    )
    def unread(
        chats_limit: Annotated[
            int,
            Field(ge=1, le=20, description="How many unread chats to summarise."),
        ] = CHATS_LIMIT,
        per_chat: Annotated[
            int,
            Field(ge=1, le=50, description="How many newest messages per chat."),
        ] = PER_CHAT,
        max_response_bytes: Annotated[
            int | None,
            Field(
                ge=1,
                description="Maximum serialized response frame in bytes; null removes the cap.",
            ),
        ] = budget.CONFIGURED_RESPONSE_BUDGET,
    ) -> dict[str, Any]:
        """List chats with unread messages and the newest messages in each.

        One call instead of one `get_messages` per chat. Chats are ordered by
        their latest activity, and `chats_skipped` says how many unread chats
        did not fit in `chats_limit`. Every message read is archived, and
        nothing is marked as read on LINE: the counts stay until the chat is
        opened on the phone. Image messages are returned as rows only; call
        `get_image` with an image message id to view one image.

        Every result fits the response budget. `max_response_bytes` defaults
        to 1,000,000 bytes (or LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES). When the
        digest is too large, the oldest messages of the least recent chat are
        dropped first, then that chat itself (`chats_skipped` grows); a single
        remaining message has its text cut with a marker. `truncated: true`
        says something was dropped, and `response_bytes` reports the frame
        size. Pass `null` to remove the cap for one call.

        It costs one LINE request per chat, so the caps are low on purpose.
        When LINE cannot be reached the archive answers instead, and `stale`
        says so.
        """
        ready = reader.ensure_ready()
        directory, directory_stale = lookup.directory_with_state(reader, archive)

        pending = [chat for chat in directory if int(chat.get("unread") or 0) > 0]
        pending.sort(key=lambda chat: int(chat.get("last_ms") or 0), reverse=True)
        chosen = pending[:chats_limit]

        entries = [_digest_chat(reader, archive, chat, per_chat) for chat in chosen]
        truncated = False

        def build(response_bytes: int) -> dict[str, Any]:
            return {
                "ok": True,
                "chats": entries,
                "chats_returned": len(entries),
                "chats_skipped": len(pending) - len(entries),
                "unread_total": sum(int(chat.get("unread") or 0) for chat in pending),
                "messages_returned": sum(entry["returned"] for entry in entries),
                "source": _source(directory_stale, entries),
                "stale": directory_stale,
                "e2ee_ready": ready.e2ee_ready,
                "truncated": truncated,
                "response_bytes": response_bytes,
                "max_response_bytes": max_response_bytes,
            }

        payload = budget.finalize(build, budget.payload_frame_bytes)
        if max_response_bytes is not None:
            # Keep the newest message: drop the oldest of the least recent
            # chat first, and the chat itself once it has no messages left.
            while _message_count(entries) > 1 and (
                budget.payload_frame_bytes(payload) > max_response_bytes
            ):
                _drop_oldest(entries)
                truncated = True
                payload = budget.finalize(build, budget.payload_frame_bytes)
            if _message_count(entries) == 1 and (
                budget.payload_frame_bytes(payload) > max_response_bytes
            ):
                payload = _truncate_newest(entries, build, max_response_bytes)
            if budget.payload_frame_bytes(payload) > max_response_bytes:
                raise budget.budget_too_small(max_response_bytes)
        return payload


def _digest_chat(
    reader: LineReader,
    archive: Archive,
    chat: dict[str, Any],
    per_chat: int,
) -> dict[str, Any]:
    """Newest messages of one unread chat: LINE first, the archive if that fails."""
    chat_mid = str(chat.get("mid") or "")
    stale = False
    try:
        raw = reader.recent(chat_mid, per_chat)
    except ToolError:
        raw = []
        stale = True

    raw.sort(key=_ms)
    raw = raw[-per_chat:]

    if raw:
        try:
            names = reader.resolve_names(
                [str(message.get("from")) for message in raw if message.get("from")]
            )
        except ToolError:
            names = {}  # the mids still render; the text is what matters
        archive.upsert_messages(
            [to_row(message, names, chat_mid, reader.decrypt) for message in raw]
        )
        views = [to_view(message, names, reader.decrypt) for message in raw]
    else:
        rows = archive.messages(chat_mid, per_chat)
        views = [row_to_view(row) for row in rows]
        stale = stale or bool(rows)

    return {
        "chat": {"mid": chat_mid, "name": chat.get("name"), "kind": chat.get("kind")},
        "unread": int(chat.get("unread") or 0),
        "messages": views,
        "returned": len(views),
        "stale": stale,
    }


def _message_count(entries: list[dict[str, Any]]) -> int:
    return sum(len(entry["messages"]) for entry in entries)


def _drop_oldest(entries: list[dict[str, Any]]) -> None:
    """Drop the oldest message of the least recent chat, or that chat itself."""
    if not entries:
        return
    entry = entries[-1]
    if entry["messages"]:
        del entry["messages"][0]
        entry["returned"] = len(entry["messages"])
    if not entry["messages"]:
        entries.pop()


def _truncate_newest(
    entries: list[dict[str, Any]],
    build: Callable[[int], dict[str, Any]],
    max_response_bytes: int,
) -> dict[str, Any]:
    """Cut the lone remaining message's text so the frame fits the budget."""
    entry = next(entry for entry in reversed(entries) if entry["messages"])
    newest = entry["messages"][-1]
    original = newest.get("text") or ""
    newest["text_truncated"] = True

    def fits(candidate: str) -> bool:
        newest["text"] = candidate
        payload = budget.finalize(build, budget.payload_frame_bytes)
        return budget.payload_frame_bytes(payload) <= max_response_bytes

    budget.truncate_text_to_fit(original, fits)
    return budget.finalize(build, budget.payload_frame_bytes)


def _source(directory_stale: bool, entries: list[dict[str, Any]]) -> str:
    """Same vocabulary as the other read tools: `api`, `mixed`, or `db`."""
    from_archive = directory_stale or any(entry["stale"] for entry in entries)
    if not from_archive:
        return "api"
    if not entries or all(entry["stale"] for entry in entries):
        return "db"
    return "mixed"


def _ms(message: dict[str, Any]) -> int:
    try:
        return int(message.get("deliveredTime") or message.get("createdTime") or 0)
    except (TypeError, ValueError):
        return 0
