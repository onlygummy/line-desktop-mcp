"""The `get_image` tool: return one archived image per request.

One image per call keeps every response small and predictable: the image is
downloaded into memory, checked with the magic-byte helper and returned as a
single MCP image content block. It is never written to disk. When the one
image would exceed the response budget the result is JSON only, so the client
connection stays alive.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image
from mcp.types import TextContent, ToolAnnotations
from pydantic import Field

from line_desktop_mcp import budget, media
from line_desktop_mcp.archive import Archive
from line_desktop_mcp.reader import LineReader

ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)


def register(mcp: FastMCP, reader: LineReader, archive: Archive) -> None:
    @mcp.tool(
        name="get_image",
        title="Read one LINE image",
        tags={"line", "read"},
        annotations=ANNOTATIONS,
    )
    def get_image(
        message_id: Annotated[
            str,
            "Image message id from get_messages or search_messages.",
        ],
        max_response_bytes: Annotated[
            int | None,
            Field(
                ge=1,
                description="Maximum serialized response frame in bytes; null removes the cap.",
            ),
        ] = budget.CONFIGURED_RESPONSE_BUDGET,
    ) -> list[Any]:
        """Return one archived image as an MCP image content block.

        Pass an image message id from `get_messages` or `search_messages`. The
        bytes are downloaded from LINE into memory, so nothing is written to
        disk; a message that was never archived is refused, and so is a
        message that is not an image.

        The result is a JSON text block followed by the image block when the
        image fits the response budget (`max_response_bytes`, default 1,000,000
        bytes or LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES). When the image alone
        would exceed it, the result is JSON only with `attached: false` and
        `reason: "too_large"`, `bytes`, `response_bytes` and
        `max_response_bytes`; the connection stays up. Pass `null` to remove
        the cap for one call.
        """
        reader.ensure_ready()
        row = archive.message_by_id(message_id)
        if row is None:
            raise ToolError(
                f"Message {message_id} is not archived. Call get_messages for its "
                "chat first, then retry with an image message id."
            )
        kind = str(row.get("kind") or "")
        if kind != "image":
            raise ToolError(
                f"Message {message_id} is a {kind or 'unknown'} message, not an image. "
                "get_image returns image messages only."
            )

        data = reader.download(_raw_payload(row) or {"id": message_id})
        if not data:
            raise ToolError(
                f"Could not download image {message_id} from LINE. Check the "
                "connection and retry; the message is still archived."
            )
        ext = media.image_ext(data)
        if ext is None:
            raise ToolError(
                f"LINE returned bytes for {message_id} that are not a supported image format."
            )

        block = Image(data=data, format=ext)
        payload, size = _attached_payload(
            message_id, str(row.get("chat_mid") or ""), len(data), ext, block, max_response_bytes
        )
        if max_response_bytes is None or size <= max_response_bytes:
            return [
                TextContent(type="text", text=budget.json_text(payload)),
                block,
            ]

        payload = _too_large_payload(
            message_id, str(row.get("chat_mid") or ""), len(data), max_response_bytes
        )
        return [TextContent(type="text", text=budget.json_text(payload))]


def _attached_payload(
    message_id: str,
    chat_mid: str,
    raw_bytes: int,
    ext: str,
    block: Image,
    max_response_bytes: int | None,
) -> tuple[dict[str, Any], int]:
    """The JSON block for an attached image, fitted with its own image block."""

    def build(response_bytes: int) -> dict[str, Any]:
        return {
            "ok": True,
            "message_id": message_id,
            "chat": {"mid": chat_mid},
            "attached": True,
            "bytes": raw_bytes,
            "mime": media.mime_type(ext),
            "response_bytes": response_bytes,
            "max_response_bytes": max_response_bytes,
        }

    def measure(payload: Mapping[str, Any]) -> int:
        return budget.blocks_frame_bytes(
            [TextContent(type="text", text=budget.json_text(payload)), block]
        )

    payload = budget.finalize(build, measure)
    return payload, measure(payload)


def _too_large_payload(
    message_id: str,
    chat_mid: str,
    raw_bytes: int,
    max_response_bytes: int,
) -> dict[str, Any]:
    """The JSON-only result when the image alone exceeds the budget."""

    def build(response_bytes: int) -> dict[str, Any]:
        return {
            "ok": True,
            "message_id": message_id,
            "chat": {"mid": chat_mid},
            "attached": False,
            "reason": "too_large",
            "bytes": raw_bytes,
            "response_bytes": response_bytes,
            "max_response_bytes": max_response_bytes,
        }

    payload = budget.finalize(build, budget.text_frame_bytes)
    if budget.text_frame_bytes(payload) > max_response_bytes:
        raise budget.budget_too_small(max_response_bytes)
    return payload


def _raw_payload(row: Mapping[str, Any]) -> dict[str, Any]:
    """The stored raw message of one archive row, for the download metadata."""
    stored = row.get("raw_json")
    if not isinstance(stored, str) or not stored:
        return {}
    try:
        parsed = json.loads(stored)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
