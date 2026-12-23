"""The `list_chats` tool: which chats exist, and what is unread."""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from line_desktop_mcp import budget, lookup
from line_desktop_mcp.archive import Archive
from line_desktop_mcp.reader import LineReader

# Listing writes to the local archive (names, kinds, unread), so it is honest
# to say this tool touches the machine -- but it never changes anything in LINE.
ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)


def register(mcp: FastMCP, reader: LineReader, archive: Archive) -> None:
    @mcp.tool(
        name="list_chats", title="List LINE chats", tags={"line", "read"}, annotations=ANNOTATIONS
    )
    def list_chats(
        unread_only: Annotated[bool, "Only chats that have unread messages."] = False,
        query: Annotated[str | None, "Case-insensitive substring filter on the chat name."] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 30,
        max_response_bytes: Annotated[
            int | None,
            Field(
                ge=1,
                description="Maximum serialized response frame in bytes; null removes the cap.",
            ),
        ] = budget.CONFIGURED_RESPONSE_BUDGET,
    ) -> dict[str, Any]:
        """List your LINE chats with name, kind, unread count and last preview.

        Call this before `get_messages` to find the chat you want. A direct
        chat is named after the other person; a group keeps its LINE name.
        Nothing is marked as read. The listing is cached for a few minutes and
        archived locally, so it still answers when LINE cannot be reached
        (`stale: true` says the data came from the archive). `total` counts the
        chats after filtering and before the limit; `truncated` is true when
        more chats exist than `limit` returned. Each chat has `active`; a
        named dormant chat (`active: false`, quiet outside LINE's active
        window) stays listed, but LINE returns no message content for it. A
        dormant chat that LINE cannot name and no contact names is omitted
        instead of showing a `Chat <mid>` stub; an active one keeps the stub.

        Every result fits the response budget: `max_response_bytes` defaults
        to 1,000,000 bytes (or LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES). Chats are
        dropped from the end when the JSON would exceed it, `truncated` stays
        true, and `response_bytes` reports the frame size. Pass `null` to
        remove the cap for one call.
        """
        reader.ensure_ready()

        chats, stale = lookup.directory_with_state(reader, archive)
        if query and not stale and not _filter(chats, unread_only, query):
            # LINE caps the listing, so a miss gets one refetch. Offline, the
            # archive already answered and there is nothing left to ask.
            chats, stale = lookup.directory_with_state(reader, archive, refresh=True)

        chats = _filter(chats, unread_only, query)

        shown = chats[:limit]
        total = len(chats)
        dropped = False

        def build(response_bytes: int) -> dict[str, Any]:
            return {
                "ok": True,
                "chats": shown,
                "returned": len(shown),
                "total": total,
                "truncated": total > len(shown) or dropped,
                "unread_total": sum(int(chat.get("unread") or 0) for chat in chats),
                "stale": stale,
                "response_bytes": response_bytes,
                "max_response_bytes": max_response_bytes,
            }

        result = budget.finalize(build, budget.payload_frame_bytes)
        if max_response_bytes is not None:
            while shown and budget.payload_frame_bytes(result) > max_response_bytes:
                shown.pop()
                dropped = True
                result = budget.finalize(build, budget.payload_frame_bytes)
            if budget.payload_frame_bytes(result) > max_response_bytes:
                raise budget.budget_too_small(max_response_bytes)
        return result


def _filter(
    chats: list[dict[str, Any]], unread_only: bool, query: str | None
) -> list[dict[str, Any]]:
    result = chats
    if unread_only:
        result = [chat for chat in result if int(chat.get("unread") or 0) > 0]
    if query:
        needle = query.strip().casefold()
        result = [chat for chat in result if needle in str(chat.get("name") or "").casefold()]
    return result
