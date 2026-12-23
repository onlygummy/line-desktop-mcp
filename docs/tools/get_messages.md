# get_messages

```text
get_messages(
    chat: str,
    limit: int = 30,
    after: str | None = None,
    before: str | None = None,
    around: str | None = None,
    context: int = 5,
    max_response_bytes: int | None = 1000000,
)
```

- `chat` accepts a chat mid or part of a chat name. An exact mid wins, then an
  exact name, then a substring. If more than one chat matches, the call fails
  with the candidate list instead of guessing. The ref resolves against every
  chat on the account, including old and dormant chats. A dormant chat resolves
  but returns no message content from LINE; see `dormant` below.
- `limit` is 1 to 200 and caps how many messages come back.
- `after` and `before` read a time window instead of the newest slice. They take
  a date (`YYYY-MM-DD`) or an ISO timestamp; a bare date means local midnight,
  and `before` includes the whole day. An empty window is refused.
- A window is answered from the archive first, so a window read before costs
  nothing and works offline. LINE cannot jump to a date, so filling the rest
  means walking back from the newest message, at most five pages; `partial: true`
  says the budget ran out before the window's older edge.
- `around` takes a message id from an earlier result and returns the messages
  around it, with `context` messages on each side (1 to 50). It comes from the
  archive only, so the id must have been read before; `limit` is ignored in this
  mode, and `after` / `before` cannot be combined with it.
- Messages are ordered oldest first and shaped `{id, at (local ISO 8601), from,
  kind, text, ...}`.
- `kind` is `text`, `image`, `video`, `audio`, `sticker`, `file`, `location`,
  `contact`, `flex`, `chimevent`, `link`, `call`, or `typeN` for unknown content
  types.
- Non-text messages add a readable `summary` and a typed detail object
  (`sticker`, `location`, `contact`, `file`, `media`, `flex`, `event`), such as
  "sent a sticker (package 11537)" or "sent a file report.pdf (1234 bytes)".
- Image messages come back as rows only, with `kind: "image"` and
  `summary: "sent an image"`. Call `get_image` with the message id to view one;
  no image blocks are attached.
- `max_response_bytes` defaults to 1,000,000 bytes or
  `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES`. Pass `null` to remove the cap for one
  call.
- `dormant` is always returned. It is `true` when the chat is outside LINE's
  active window (roughly the last 14 days of activity). LINE returns no message
  content for a dormant chat, so the result carries only rows already in the
  local archive. With archived rows, `source` is `mixed` and `stale` may be
  false; with none, `returned` is 0, `source` is `api`, and `stale` is false.
  Do not report a dormant chat as empty: tell the user LINE does not serve the
  messages until the chat is active again, and that the chat can be read in
  the LINE app. See [Dormant chats](../troubleshooting.md#dormant-chats).
- `note` is present only when `dormant` is `true`. It explains that LINE does
  not serve the chat's message content and that only archived messages are
  shown.
- When the serialized result exceeds the budget, the oldest messages are dropped
  first so the newest stay. `truncated: true` reports that and `returned` is the
  kept count. If the single newest remaining message still does not fit, its
  text is cut with a trailing `…` and the row carries `text_truncated: true`. A
  budget too small for the result is a ToolError.

The tool returns the JSON object directly:
`{ok, chat{mid,name,kind}, messages[], returned, window{after,before}, around,
source, e2ee_ready, stale, partial, dormant, note (only when dormant), truncated,
response_bytes, max_response_bytes}`. `response_bytes` is the serialized frame
size, and `partial` keeps its meaning: the LINE page budget ran out before
`limit`.
