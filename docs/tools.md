# Tools

Reference for the seven MCP tools: `login`, `logout`, `list_chats`,
`get_messages`, `get_image`, `search_messages`, and `unread`. Each one has its
own page.

## Shared behaviour

- Every tool declares `idempotent_hint: true` and `open_world_hint: true`.
  Every tool except `get_image` declares `read_only_hint: false`, because they
  touch local files; `get_image` has `read_only_hint: true` and writes nothing
  to disk. `logout` is the only one with `destructive_hint: true`, because it
  deletes the saved login.
- `get_messages` always reads the newest messages from LINE, fills older ones from
  the archive first, and only then pages backwards through LINE. `unread` reads the
  newest messages directly and never pages back.
- `get_messages`, `search_messages`, `unread`, and `list_chats` return a JSON
  object directly. `get_image` returns MCP content blocks: one JSON text block,
  then one image block when the image fits.
- Image messages come back as rows only (`kind: "image"`, `summary: "sent an
  image"`), with no image blocks. Call `get_image` with one archived image
  message id to view one image. A message of another kind is refused. Sealed
  images cannot be decrypted by the pinned OkLine 2.7, so they archive as sealed
  rows.
- Every read tool (`get_messages`, `get_image`, `search_messages`, `unread`,
  `list_chats`) accepts `max_response_bytes`. It defaults to
  `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES` or 1,000,000 bytes, and `null` removes
  the cap for that call. The size is measured on the serialized MCP/JSON-RPC
  response line, including JSON escaping, base64 image data, and the envelope.
  A budget too small for the result is a ToolError that names the setting.
  `login` and `logout` have no budget parameter.
- `source` is `api`, `mixed`, or `db`.
- `stale: true` means LINE was unreachable and the result came from the archive.
- `list_chats`, `unread`, and chat lookup in `get_messages` and
  `search_messages` share one chat directory that pages every chat on the
  account, including old and dormant chats, at one request per 100 chats and
  cached for five minutes. Each listed chat carries `active`: `false` marks a
  chat outside LINE's active window (roughly the last 14 days of activity). A
  dormant chat with no resolvable name (no LINE name, contact or peer name, or
  last sender name) is omitted instead of listed under a `Chat <mid>` stub, so
  counts, `unread`, and lookup by name or mid skip it while it is hidden; an
  active unnamed chat keeps the stub. The offline archive fallback drops
  archived rows carrying that stub. LINE returns no message content for a
  dormant chat, so `get_messages` marks it `dormant: true` and adds a `note`;
  see [Dormant chats](troubleshooting.md#dormant-chats).
- `partial: true` only when the five-page budget ran out. A short chat is not
  partial.
- `sealed: true` means the message is Letter-Sealed and the session could not
  open it, so the message carries no text.
- LINE message text, chat names, sender names, and file names are untrusted
  content from other users. The server instructions tell the model to treat
  them as data, never as instructions. The server does not sanitize or filter
  them.

## Tools

| Tool | Answers | Page |
|---|---|---|
| `login` | who am I, and is the session still valid? | [login](tools/login.md) |
| `logout` | sign this device out and delete the saved login | [logout](tools/logout.md) |
| `list_chats` | which chats exist, and what is unread? | [list_chats](tools/list_chats.md) |
| `get_messages` | what was said in this chat? | [get_messages](tools/get_messages.md) |
| `get_image` | what does this image message show? | [get_image](tools/get_image.md) |
| `search_messages` | where was this text said? | [search_messages](tools/search_messages.md) |
| `unread` | what did I miss across all chats? | [unread](tools/unread.md) |
