# Version history

How versions 4 and 5 differ from versions 1 to 3.

## v1 to v3

Versions 1 to 3 drove headless Chrome with the LINE Chrome Extension through the
`line-ext-msg` library: Playwright, CDP, a Tk QR dialog, and DOM scraping.

## v4

Version 4 is a full rewrite on the OkLine protocol SDK. There is no browser, no
CDP port, and no extension install. It replaces the earlier implementation
rather than building on it, and the previous code is kept outside this
repository.

"Desktop" in the name is inherited. It does not mean the LINE desktop app.

## v4.0.1

This patch fixes the login window so the PIN that LINE asks for stays inside
the card. The card now measures the PIN and widens to fit it, and the digits
shrink on a small screen. No tools or behaviour changed.

## v5.0.0

Version 5 changes the tool API and stops writing image files to disk.

- `get_messages` and `unread` return the JSON object directly, with no MCP
  content blocks and no image blocks. Image messages come back as rows only.
- The attachment parameters are removed: `include_images`, `max_images`, and
  `max_image_bytes` from `get_messages`, and `include_images` from `unread`.
  They were removed rather than deprecated in a major version, because inline
  images could exceed a client's maximum response line length and drop the
  session.
- `get_image(message_id)` returns one image per request, downloaded from LINE
  into memory. An image that alone exceeds the response budget comes back as a
  JSON-only result with `attached: false`.
- Disk image backup is removed. The `LINE_DESKTOP_MCP_MEDIA` variable and the
  archive `media` table are gone. Existing media files and `media` tables in
  older installs are left untouched and are never read.
- Every read tool now has a response budget.
  `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES` sets the default cap at start, each read
  tool accepts `max_response_bytes`, and `null` removes the cap for one call.
  `login` and `logout` have no budget parameter. The budget keeps every result
  on one JSON-RPC line the client can read.
- Chat listing and chat lookup now page through every `getMessageBoxes` page,
  including dormant chats, instead of reading only the first 100 active chats.
- Chats now carry `active`, from LINE's active-window listing. A dormant chat
  (`active: false`) still appears with its metadata, but LINE serves no message
  content for it. `get_messages` marks such a chat `dormant: true` and adds a
  `note`, so it no longer looks like an empty chat.
- Server hardening: `mask_error_details=True` turns unexpected exceptions into
  a generic tool error while deliberate `ToolError`s keep their guidance;
  `strict_input_validation=True` rejects wrong JSON argument types instead of
  coercing them; the server reports version 5.0.0 and the repository URL;
  `main()` runs `mcp.run(transport="stdio")` explicitly; the QR window child
  runs in isolated mode (`-I`).
- Server instructions treat message text, chat names, and sender names as
  untrusted data, never as instructions. The wording now says the server never
  sends a message and never marks a chat as read; it does send read requests to
  LINE. The server does not sanitize or filter content.
- `logout` deletes a leftover fallback `qr.txt` even when `session.json` is
  already missing.

## v5.0.1

- `list_chats` and the shared chat directory omit a dormant chat that has no
  resolvable name instead of listing it under a `Chat <mid>` stub. An active
  unnamed chat keeps the stub, and counts, `unread`, and lookup by name or mid
  follow the same directory.
- The offline archive fallback drops archived rows named with that stub,
  including rows saved by 5.0.0, and raises the original LINE ToolError when no
  other archived chat remains.

## After v4

The tool surface is `login`, `logout`, `list_chats`, `get_messages`,
`get_image`, `search_messages`, and `unread`. See the
[tool reference](tools.md) for their behaviour.
