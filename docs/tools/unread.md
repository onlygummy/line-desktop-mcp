# unread

```text
unread(
    chats_limit: int = 10,
    per_chat: int = 10,
    max_response_bytes: int | None = 1000000,
)
```

- Returns the JSON object directly, with no content blocks. It lists only chats
  with unread messages, ordered by latest activity, including dormant and
  hidden chats with unread counts. A dormant chat can still show an unread
  count, but LINE returns no message content for it, so its `messages` list is
  empty or holds only archived rows. See
  [Dormant chats](troubleshooting.md#dormant-chats).
- `chats_limit` is 1 to 20. Listing the chats costs one LINE request per 100
  chats, and each chat costs one LINE request, so the cap is small on purpose.
- `per_chat` is 1 to 50 of the newest messages, returned oldest first.
- Image messages come back as rows only, with `kind: "image"` and
  `summary: "sent an image"`. Call `get_image` with the message id to view one.
- Every message read is archived, so a later `search_messages` can find it.
- Nothing is marked as read on LINE. The unread counts stay until the chat is
  opened on the phone.
- One failing chat does not fail the call: it is served from the archive with
  `stale: true`, and `source` reports `mixed`.
- `max_response_bytes` defaults to 1,000,000 bytes or
  `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES`. Pass `null` to remove the cap for one
  call. When the digest exceeds the budget, the oldest messages of the least
  recent chat are dropped first, then that whole chat (which increases
  `chats_skipped`). Only as a last resort is the last remaining message's text
  cut with a trailing `…` and `text_truncated: true`. A budget too small for
  the result is a ToolError.

The result is `{ok, chats[{chat{mid,name,kind}, unread, messages[], returned,
stale}], chats_returned, chats_skipped, unread_total, messages_returned, source,
stale, e2ee_ready, truncated, response_bytes, max_response_bytes}`.

- `chats_skipped` counts unread chats that did not fit in `chats_limit` or were
  dropped for the response budget.
- `unread_total` sums every unread chat, including the skipped ones.
- The top-level `stale` means the chat list itself came from the archive.
- `truncated` is true when rows or whole chats were dropped for the budget, and
  `response_bytes` reports the serialized frame size.
