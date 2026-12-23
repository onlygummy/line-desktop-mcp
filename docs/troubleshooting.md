# Troubleshooting

Fixes for the errors the server and its dependencies report.

## Common problems

- **`Node.js not found`.** Install Node.js 18 or newer, or set `LINE_NODE` to
  the executable path.
- **Login times out.** Call `login` again and scan promptly, or raise
  `timeout_sec` (up to 900).
- **LINE rejects the login (code `10201` and similar).** Call `logout`, then
  `login` to scan a fresh QR code.
- **`No LINE session yet`.** You called `logout`, or the session file was
  deleted. Call `login`; the archive is still on disk, but nothing can read it
  without a session.
- **No window appears.** The Python build lacks Tk. The QR is still written to
  `qr.txt` beside the session file, and the result reports `ui: "text"`.
- **`REQUEST_INVALID_HMAC` (code `10005`).** The bundled WASM or bridge could
  not sign. Make sure Node runs the package's own `okline/ltsm` files, and that
  the installed `okline` was not hand-modified.
- **`get_image` fails on a message id.** A missing id is not archived; call
  `get_messages` for its chat first. A non-image message id, a failed download,
  or bytes that fail the image format check raise a ToolError. The message row
  stays in the archive.
- **A result is smaller than expected, or an image comes back JSON-only.** Check
  `truncated` and `text_truncated`. In `get_image`, `attached: false` with
  `reason: "too_large"` means the image alone exceeds the response budget.
- **`The response budget of ... bytes is too small`.** The budget cannot fit the
  result skeleton. Raise `max_response_bytes` for the call, pass `null`, or
  raise `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES` at start.
- **The data directory keeps growing.** Expected: every chat listing and message
  read is stored. Delete the directory to reset it, or point
  `LINE_DESKTOP_MCP_HOME` elsewhere.
- **A result looks out of date.** `stale: true` means LINE was unreachable and
  the data came from the archive. Retry when the network is back.
- **A chat you expect is missing from `list_chats`.** `list_chats` pages
  through every chat on the account, including old and dormant ones; the
  default `limit` of 30 shows only the first 30. Filter with `query` or raise
  `limit`.
  An unnamed dormant chat, with no name from LINE, contacts, or the last sender,
  is intentionally omitted rather than listed under a `Chat <mid>` stub. Open it
  in the LINE app or make it active to see it again with a name or stub. Each
  listed chat carries `active`: `false` marks a dormant chat, whose metadata is
  listed but whose message content LINE will not return. See
  [Dormant chats](#dormant-chats). The first listing after start costs one LINE
  request per 100 chats.
- **A chat name in a group shows a mid prefix.** LINE does not put sender names
  in group messages. The server resolves the name when it can, and shows the mid
  when it cannot.

## Dormant chats

Symptom: a chat returns no messages, and `get_messages` returns `dormant: true`.

LINE keeps an active window of roughly the last 14 days of activity. A chat
inside that window has `active: true` in `list_chats` and returns its history
normally, even weeks back. A quiet chat outside the window is dormant: if it
has a resolvable name it is listed with `active: false` and its metadata (id,
name, unread count, last delivered message id and time), but LINE returns no
message content for it. An unnamed dormant chat is omitted from `list_chats`;
open it in the LINE app or make it active to see it with a name or stub.

For a listed dormant chat, `get_messages` still resolves the chat by mid or
name and adds a `note`. It shows only messages already in the local archive from the
time this machine read the chat while it was active. If rows are archived,
`source` is `mixed` and `stale` may be false; otherwise `returned` is 0,
`source` is `api`, and `stale` is false. Do not treat this as an empty chat.

These LINE calls were tried and returned empty for dormant chats, even though
`lastDeliveredMessageId` exists: `getRecentMessagesV2`,
`getPreviousMessagesV2WithRequest` (including the max-int64 id and server-time
sentinel), and `getMessageBoxesByIds(lastMessagesCount=1)`. The dormant message
box has empty `lastMessages`. A chat whose history was cleared
(`lastRemovedMessageId` or `lastRemovedTime`) also has no content. This is a
limit of the Chrome-extension protocol LINE exposes, not a tool bug and not
the response budget. The server cannot bypass it and never writes to LINE, so
sending a message to wake the chat is not a workaround.

To read a dormant chat, open it in the LINE app on your primary device, or
export the chat from LINE itself.

## Next steps

If none of these entries fits, read the [tool reference](tools.md) for the flags
that report the failure, or the [security policy](../SECURITY.md) for problems
with the session file and the QR window.
