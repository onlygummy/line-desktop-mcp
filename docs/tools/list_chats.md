# list_chats

```text
list_chats(
    unread_only: bool = False,
    query: str | None = None,
    limit: int = 30,
    max_response_bytes: int | None = 1000000,
)
```

- `unread_only` keeps only chats with unread messages.
- `query` is a case-insensitive substring filter on the chat name.
- `limit` is 1 to 100.
- The listing pages through every chat on the account, including old, dormant,
  and hidden ones. A refresh costs one LINE request per 100 chats. Named
  dormant chats are listed, but a dormant chat with no resolvable name (no LINE
  `chatName`, contact or peer name, or last sender name) is omitted instead of
  listed under the `Chat <mid>` stub (`Chat ` plus the first six characters of
  its mid). An active unnamed chat still appears under that stub, so an unread
  message from a non-contact is not lost. The default `limit` stays 30, so
  filter with `query` or raise `limit` to reach an old chat, or pass its mid to
  `get_messages`.
- Each chat carries `active`. `true` means the chat is inside LINE's active
  window (roughly the last 14 days of activity). `false` means the chat is
  dormant: LINE still lists its metadata, such as name, unread count, and last
  preview, but returns no message content for it. `get_messages` marks such a
  chat `dormant: true`; see
  [Dormant chats](../troubleshooting.md#dormant-chats).
- `max_response_bytes` defaults to 1,000,000 bytes or
  `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES`. Pass `null` to remove the cap for one
  call. When the JSON exceeds the budget, chats are dropped from the end of the
  result and `truncated` stays true. The result skeleton is never dropped; a
  budget too small for it is a ToolError.
- The listing is cached for five minutes. Every tool that reads the directory
  saves it to the archive, so names and unread counts survive a cold start; when
  LINE is unreachable, the call still answers from the archive with `stale: true`.
- Nothing is marked as read.

The result is `{ok, chats[], returned, total, truncated, unread_total, stale,
response_bytes, max_response_bytes}`.
Each chat is `{mid, name, kind, active, unread, last_ms, last_preview}`. `kind`
is `group`, `room`, or `dm`; `active` is `false` for a dormant chat. A chat is
named after its LINE name, else a contact or last sender name, else, only while
it is active, the stub `Chat ` plus the first six characters of its mid. An
unnamed dormant chat is omitted. `total` counts the filtered chats before
`limit`, excluding omitted chats, and `unread_total` also counts only listed
chats; `truncated` is true when `total` is larger than `returned` or chats were
dropped for the budget. `response_bytes` is the serialized frame size.
