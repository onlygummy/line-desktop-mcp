# Development

Commands, tests, source layout, and architecture notes.

## Commands

```bash
uv sync
uv run line-desktop-mcp
uv run pytest                  # no network, Node or Tk needed
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy
uv run python scripts/benchmark_search.py   # search timings on a throwaway archive
uv build
```

`uv` installs `uvx`, which the client configuration uses.

## Structure

```text
src/line_desktop_mcp/
  __init__.py      # __version__
  __main__.py      # python -m line_desktop_mcp
  main.py          # FastMCP wiring: instructions, shared reader + archive, registration
  paths.py         # where the session and database live
  reader.py        # LineReader: one LINE client, ensure_ready(), caches, error mapping
  lookup.py        # chat lookup by mid or name, shared by the read tools
  history.py       # newest page, then older pages: keep one chat archived
  archive.py       # SQLite archive: chats, messages, search
  budget.py        # response budget: measure and fit serialized tool results
  media.py         # image format and MIME type checks from bytes
  view.py          # message -> model view / archive row, chat matching
  when.py          # the date bounds get_messages and search_messages share
  qr_window.py     # Tk card (child process) with the QR, PIN and outcome states
  tools/
    login.py
    logout.py
    list_chats.py
    get_messages.py
    get_image.py
    search_messages.py
    unread.py
tests/
  test_login.py  test_logout.py  test_list_chats.py  test_get_messages.py
  test_get_image.py  test_search_messages.py  test_unread.py  test_reader.py
  test_archive.py  test_archive_search.py  test_history.py  test_media.py
  test_budget.py  test_view.py  test_when.py  test_qr_window.py  test_main.py
  test_paths.py  stubs.py
scripts/
  benchmark_search.py  # search timings on a throwaway archive
```

## Architecture

- The tool thread never touches Tk. The window is a child process driven by JSON
  lines on stdin, because Tk must own its process main thread.
- The blocking `qr_login` call runs in a worker thread.
- Every read tool calls `ensure_ready()` first.
- Every read tool measures its result against the response budget before
  returning it: `budget.py` sizes the serialized frame, drops the oldest rows or
  the last hits to fit, and raises a ToolError when even the skeleton does not
  fit.
- The LINE client is one shared instance, guarded by a lock, because
  `requests.Session` and the Node signer are not thread safe.
- The chat directory walks every `getMessageBoxes` page with `minChatId` and
  `hasNext` and `activeOnly=false`, so old and dormant chats are listed. It
  also walks the `activeOnly=true` pages and tags each chat `active`. A dormant
  chat with no resolvable name is skipped instead of listed under a `Chat <mid>`
  stub; an active unresolved chat keeps it. Chats are deduplicated by id and the
  result is cached for five minutes. The offline archive fallback drops
  archived rows named with that stub.
- The archive is one SQLite connection with WAL.
- `logout` revokes the session on LINE, closes the client while holding the call
  lock, then deletes the session file. It also deletes a leftover `qr.txt`, even
  when no session file remains. The archive is never in scope.
- `main.py` wires FastMCP with `mask_error_details=True` (unexpected exceptions
  become a generic `Error calling tool '<name>'`, while deliberate `ToolError`s
  keep their text) and `strict_input_validation=True` (wrong JSON argument
  types fail validation instead of being coerced). It reports
  `version=__version__` and the repository URL, and `main()` calls
  `mcp.run(transport="stdio")` explicitly so no network listener opens.
- The QR window child process starts as
  `sys.executable -I -m line_desktop_mcp.qr_window` in isolated mode, so a
  `line_desktop_mcp` package in the working directory cannot shadow the
  installed one. stdout and stderr go to `DEVNULL`; no shell.

## Protocol

The server runs on the unofficial OkLine Python SDK, which speaks the LINE
Chrome-extension protocol: the gateway `line-chrome-gw.line-apps.com`, `X-Hmac`
signatures computed by LINE's `ltsm.wasm` through a Node.js bridge, and E2EE
Letter Sealing. FastMCP provides the MCP layer.

The Node bridge needs Node.js 18 or newer on `PATH`. Set `LINE_NODE` to use a
different binary. Tk support must be in the Python build: the python.org
installers include it, and uv-managed CPython 3.14 on Windows reports Tk 8.6.

## Tests

The suite needs no network, Node, or Tk. `tests/stubs.py` holds the shared
fakes. `test_main.py` covers the version metadata, the untrusted-content
instructions, strict argument validation, masked unexpected errors, and
actionable ToolErrors. `test_qr_window.py` covers the isolated child command,
and `test_logout.py` covers the `qr.txt` cleanup without a session file.

## Search performance

The archive searches text with a plain `LIKE` scan: no index to maintain, and no
second copy of every message. The cost is linear in the number of messages, so
`scripts/benchmark_search.py` measures it on a throwaway archive before any
storage change:

```bash
uv run python scripts/benchmark_search.py --messages 100000
```

Measured on a Windows laptop with 100,000 seeded messages: 30 ms for a common
word, 17 ms for a rare phrase, 26 ms for a two-term `words` search. That is far
below the point where a query feels slow, so the archive keeps the scan and
FTS5 stays out. Re-run the script if the archive grows or the schema changes; a
median past roughly 300 ms would be the moment to revisit it.
