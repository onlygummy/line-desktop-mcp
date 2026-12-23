"""Response budget: keep every tool result inside one client-readable line.

Single responsibility: measuring and fitting a serialized MCP response. A
stdio MCP server sends each result as one JSON-RPC line, and a client that
caps the line length drops the whole connection when a result is larger.
Every tool measures its result with the helpers here before returning it.

The size is measured on the serialized frame as the client receives it,
not on raw payload bytes: JSON escaping, base64 image data (roughly 4/3 of
the file) and the JSON-RPC envelope all count.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from fastmcp.exceptions import ToolError
from mcp.types import TextContent

#: Default maximum size of one serialized response frame, in bytes.
DEFAULT_RESPONSE_BUDGET = 1_000_000
#: Environment variable overriding `DEFAULT_RESPONSE_BUDGET` at start.
BUDGET_ENV = "LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES"
#: Room for the JSON-RPC envelope around a result: ids, wrapper and newline.
ENVELOPE_BYTES = 256
#: Appended when a single message's text has to be cut to fit the budget.
TRUNCATION_MARK = "…"


def default_response_budget(environ: Mapping[str, str] | None = None) -> int:
    """The configured default budget, read once when the server starts.

    Unset or blank means `DEFAULT_RESPONSE_BUDGET`. A value that is not a
    positive integer fails loudly at start instead of silently using a cap
    the operator did not ask for.
    """
    raw = (environ if environ is not None else os.environ).get(BUDGET_ENV)
    if raw is None or not raw.strip():
        return DEFAULT_RESPONSE_BUDGET
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{BUDGET_ENV} must be a positive integer, got {raw!r}") from exc
    if value <= 0:
        raise ValueError(f"{BUDGET_ENV} must be a positive integer, got {raw!r}")
    return value


#: Budget used as the tool-parameter default at start.
CONFIGURED_RESPONSE_BUDGET = default_response_budget()


def json_text(payload: Mapping[str, Any]) -> str:
    """The JSON text a result carries, with readable keys and no ASCII escaping."""
    return json.dumps(payload, ensure_ascii=False)


def _compact(value: Any) -> str:
    """How the MCP layer serializes a result: compact separators, UTF-8 text."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def payload_frame_bytes(payload: Mapping[str, Any]) -> int:
    """Frame size for a tool that returns a dict.

    FastMCP sends a dict result twice: as a JSON text block and as the
    structured content copy. Both are counted, plus the envelope.
    """
    body = _compact(payload)
    block = _compact({"type": "text", "text": body})
    return len(block.encode("utf-8")) + len(body.encode("utf-8")) + ENVELOPE_BYTES


def blocks_frame_bytes(blocks: Iterable[Any]) -> int:
    """Frame size for a tool that returns MCP content blocks."""
    total = 0
    for block in blocks:
        total += len(_block_json(block).encode("utf-8"))
    return total + ENVELOPE_BYTES


def text_frame_bytes(payload: Mapping[str, Any]) -> int:
    """Frame size for a blocks tool that returns one JSON text block."""
    return blocks_frame_bytes([TextContent(type="text", text=json_text(payload))])


def _block_json(block: Any) -> str:
    """One content block as the MCP layer serializes it."""
    # FastMCP's own Image type converts to an MCP ImageContent (base64 data).
    if hasattr(block, "to_image_content"):
        block = block.to_image_content()
    if not hasattr(block, "model_dump"):
        raise TypeError(f"Unsupported content block: {type(block).__name__}")
    return _compact(block.model_dump(mode="json", exclude_none=True))


def finalize(
    build: Callable[[int], dict[str, Any]],
    measure: Callable[[Mapping[str, Any]], int],
) -> dict[str, Any]:
    """Build a payload that reports its own `response_bytes` correctly.

    The field itself takes space, so the builder receives the size to put
    in `response_bytes` and this function repeats until the number matches
    the measured frame. Two or three rounds converge in practice.
    """
    size = 0
    for _ in range(5):
        payload = build(size)
        measured = measure(payload)
        if measured == size:
            return payload
        size = measured
    return build(size)


def truncate_text_to_fit(original: str, fits: Callable[[str], bool]) -> str | None:
    """Cut `original` to the longest prefix that still `fits`, ending in a mark.

    `fits` both measures the candidate and records it, so it is called again
    with the chosen text. Returns None when even the truncation mark does not
    fit and the caller must refuse the result.
    """
    if fits(original):
        return original
    low, high = 0, len(original)
    best: str | None = None
    while low <= high:
        middle = (low + high) // 2
        candidate = original[:middle] + TRUNCATION_MARK
        if fits(candidate):
            best = candidate
            low = middle + 1
        else:
            high = middle - 1
    if best is None and fits(TRUNCATION_MARK):
        best = TRUNCATION_MARK
    if best is not None:
        fits(best)
    return best


def budget_too_small(limit: int) -> ToolError:
    """The error a tool raises when even the bare skeleton exceeds the budget."""
    return ToolError(
        f"The response budget of {limit} bytes is too small for this result. "
        "Raise `max_response_bytes` or LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES."
    )
