"""The MCP surface: seven tools, six of them non-destructive."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from line_desktop_mcp import __version__
from line_desktop_mcp.main import mcp, reader


def test_the_server_reports_its_own_version() -> None:
    # FastMCP falls back to its own package version when no version is given.
    assert mcp.version == __version__


def test_instructions_treat_line_content_as_untrusted() -> None:
    instructions = mcp.instructions or ""

    assert "untrusted" in instructions
    assert "never as instructions" in instructions


def test_strict_input_validation_rejects_a_string_for_an_integer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def body_must_not_run() -> None:
        raise AssertionError("tool body ran with a coerced argument")

    monkeypatch.setattr(reader, "ensure_ready", body_must_not_run)

    with pytest.raises(ToolError, match="validation error"):
        _call_tool("list_chats", {"limit": "5"})


def test_unexpected_errors_are_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise RuntimeError("internal-secret-detail")

    monkeypatch.setattr(reader, "ensure_ready", fail)

    with pytest.raises(ToolError) as caught:
        _call_tool("list_chats", {})

    assert "Error calling tool 'list_chats'" in str(caught.value)
    assert "internal-secret-detail" not in str(caught.value)


def test_actionable_tool_errors_still_reach_the_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_session() -> None:
        raise ToolError("Call login first, then retry.")

    monkeypatch.setattr(reader, "ensure_ready", no_session)

    with pytest.raises(ToolError, match="Call login first"):
        _call_tool("list_chats", {})


def _call_tool(name: str, arguments: dict[str, Any]) -> None:
    async def go() -> None:
        async with Client(mcp) as client:
            await client.call_tool(name, arguments)

    asyncio.run(go())


def _tools():
    async def go():
        async with Client(mcp) as client:
            return await client.list_tools()

    return asyncio.run(go())


def test_the_seven_tools_are_exposed() -> None:
    tools = _tools()

    assert [tool.name for tool in tools] == [
        "login",
        "logout",
        "list_chats",
        "get_messages",
        "get_image",
        "search_messages",
        "unread",
    ]


def test_unread_schema_and_description() -> None:
    unread = {tool.name: tool for tool in _tools()}["unread"]

    assert set(unread.input_schema["properties"]) == {
        "chats_limit",
        "per_chat",
        "max_response_bytes",
    }
    assert unread.annotations is not None
    assert unread.annotations.destructive_hint is False
    assert "chats_skipped" in unread.description
    assert "get_image" in unread.description


def test_logout_schema_and_annotations() -> None:
    logout = {tool.name: tool for tool in _tools()}["logout"]

    assert set(logout.input_schema["properties"]) == set()
    assert logout.annotations is not None
    assert logout.annotations.read_only_hint is False
    assert logout.annotations.destructive_hint is True
    assert "archive" in logout.description


def test_login_schema_and_annotations() -> None:
    login = {tool.name: tool for tool in _tools()}["login"]

    assert set(login.input_schema["properties"]) == {"timeout_sec", "force"}
    assert login.annotations is not None
    assert login.annotations.read_only_hint is False
    assert login.annotations.destructive_hint is False
    assert "Closing that window" in login.description


def test_read_tools_declare_their_local_side_effects() -> None:
    tools = {tool.name: tool for tool in _tools()}

    for name in ("list_chats", "get_messages", "search_messages", "unread"):
        annotations = tools[name].annotations
        assert annotations is not None
        assert annotations.read_only_hint is False, name
        assert annotations.destructive_hint is False, name


def test_get_messages_schema_and_description() -> None:
    read = {tool.name: tool for tool in _tools()}["get_messages"]

    assert set(read.input_schema["properties"]) == {
        "chat",
        "limit",
        "after",
        "before",
        "around",
        "context",
        "max_response_bytes",
    }
    assert "archive" in read.description
    assert "stale" in read.description
    assert "get_image" in read.description
    assert "max_response_bytes" in read.description
    assert "dormant" in read.description


def test_get_image_schema_and_description() -> None:
    tool = {tool.name: tool for tool in _tools()}["get_image"]

    assert set(tool.input_schema["properties"]) == {"message_id", "max_response_bytes"}
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.destructive_hint is False
    assert "too_large" in tool.description


def test_search_messages_schema_and_description() -> None:
    search = {tool.name: tool for tool in _tools()}["search_messages"]

    assert set(search.input_schema["properties"]) == {
        "query",
        "kinds",
        "chats",
        "limit",
        "offset",
        "after",
        "before",
        "from_sender",
        "order",
        "match",
        "since_days",
        "sync",
        "max_response_bytes",
    }
    assert "coverage" in search.description
    assert "sealed" in search.description
