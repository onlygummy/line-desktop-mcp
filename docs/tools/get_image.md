# get_image

```text
get_image(message_id: str, max_response_bytes: int | None = 1000000)
```

- `message_id` is an image message id from `get_messages`, `search_messages`,
  or `unread`. Message ids are the archive primary key and unique across chats,
  so there is no chat argument.
- The message must already be archived. A missing id fails with a ToolError that
  tells you to call `get_messages` first.
- A message whose `kind` is not `image` fails with a ToolError.
- The tool needs a saved LINE session (`ensure_ready`). It downloads the bytes
  from LINE into memory only and never writes them to disk.
- A failed download, or bytes that fail the image format check, is a ToolError.
- `max_response_bytes` defaults to 1,000,000 bytes or
  `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES`. Pass `null` to remove the cap for one
  call.

When the image fits the response budget, the result is one JSON text block
followed by one MCP image content block. The JSON is `{ok, message_id,
chat{mid}, attached: true, bytes, mime, response_bytes, max_response_bytes}`.

When the image alone would exceed the budget, the result is only the JSON text
block: `{ok: true, message_id, chat{mid}, attached: false, reason: "too_large",
bytes, response_bytes, max_response_bytes}`. If even that JSON cannot fit the
budget, the call fails with a ToolError saying the budget is too small.
