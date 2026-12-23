"""Response budget: frame measurement, self-reporting size, text truncation."""

from __future__ import annotations

import json

import pytest
from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image

from line_desktop_mcp import budget

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_the_default_budget_is_one_megabyte_when_unset() -> None:
    assert budget.default_response_budget({}) == 1_000_000


@pytest.mark.parametrize("raw", ["1234", " 1234 "])
def test_the_environment_overrides_the_default_budget(raw: str) -> None:
    assert budget.default_response_budget({budget.BUDGET_ENV: raw}) == 1234


@pytest.mark.parametrize("raw", ["abc", "0", "-5", "1.5"])
def test_an_invalid_budget_fails_loudly(raw: str) -> None:
    with pytest.raises(ValueError, match=budget.BUDGET_ENV):
        budget.default_response_budget({budget.BUDGET_ENV: raw})


def test_payload_size_covers_the_actual_json_rpc_line() -> None:
    payload = {"ok": True, "text": 'a"b'}
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    block = json.dumps({"type": "text", "text": body}, ensure_ascii=False, separators=(",", ":"))
    line = (
        '{"jsonrpc":"2.0","id":1,"result":{"content":['
        + block
        + '],"structured_content":'
        + body
        + ',"is_error":false,"result_type":"complete"}}'
    )

    assert budget.payload_frame_bytes(payload) >= len(line.encode("utf-8")) + 1


def test_block_size_counts_base64_inflation() -> None:
    block = Image(data=PNG, format="png")

    measured = budget.blocks_frame_bytes([block])

    encoded_floor = 4 * ((len(PNG) + 2) // 3)
    assert measured >= encoded_floor


def test_finalize_reports_its_own_measured_size() -> None:
    def build(size: int) -> dict:
        return {"ok": True, "response_bytes": size, "text": "x" * 50}

    payload = budget.finalize(build, budget.payload_frame_bytes)

    assert payload["response_bytes"] == budget.payload_frame_bytes(payload)


def test_truncation_returns_the_longest_prefix_that_fits() -> None:
    assert budget.truncate_text_to_fit("abc", lambda text: len(text) <= 10) == "abc"
    assert budget.truncate_text_to_fit("abcdefghijklmnop", lambda text: len(text) <= 10) == (
        "abcdefghi…"
    )
    assert budget.truncate_text_to_fit("abcdef", lambda text: len(text) <= 0) is None


def test_budget_too_small_names_the_setting() -> None:
    with pytest.raises(ToolError, match="LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES"):
        raise budget.budget_too_small(10)
