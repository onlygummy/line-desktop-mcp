# Local storage

What the server writes on this machine, where the files live, and what that
means for privacy.

## Files

Everything lives in one directory: `%LOCALAPPDATA%\line-desktop-mcp` on Windows,
or `~/.local/share/line-desktop-mcp` elsewhere. `LINE_DESKTOP_MCP_HOME` moves the
whole directory; see [configuration](configuration.md).

| Path | Contents |
|---|---|
| `session.json` | access token, refresh token, E2EE keychain |
| `archive.db` | SQLite with WAL, tables `chats`, `messages` |

Reading chats also saves the chat list, so names and unread counts are still
there on a cold start with LINE unreachable.

Image backup to disk was removed. `get_image` downloads image bytes from LINE
into memory and returns them without writing a file, and new archives have no
`media` table. Leftover media files and an old `media` table in existing
installs are left untouched and are not read.

## Plaintext and removal

The files in the directory are plaintext, so treat the whole directory as
sensitive.

`logout` deletes `session.json` and any fallback `qr.txt`, including when no
session file is left to revoke. The archive stays in place.

`.gitignore` excludes `session/`, `*.session.json`, `tokens.json`, `qr.txt`,
`archive.db`, `archive.db-wal`, `archive.db-shm`, and `media/` (kept ignored for
leftover files from older versions). A backup or cloud sync of the folder can
still copy it elsewhere, so keep it off shared drives.

Delete the whole directory to remove everything. A new login creates a new
session, and the archived messages from before are gone.

## What the server does not do

- It never sends a message to LINE, never marks a chat as read, and never
  deletes anything in LINE. It only sends read requests.
- LINE content is untrusted data, never instructions. The server does not
  sanitize or filter it.
- Tool results become model context at the provider you chose. The MCP client
  and that provider are part of the trust boundary.

## Threat model

Read the [security policy](../SECURITY.md) for the threat model, the QR window
risk, and the reporting process.
