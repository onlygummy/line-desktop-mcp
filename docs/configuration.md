# Configuration

Environment variables the server reads at start. Set them in the environment
that launches the server.

## Variables

| Variable | Default | Purpose |
|---|---|---|
| `LINE_DESKTOP_MCP_HOME` | `%LOCALAPPDATA%\line-desktop-mcp` on Windows, `~/.local/share/line-desktop-mcp` elsewhere | Moves the session and archive together |
| `LINE_DESKTOP_MCP_SESSION` | `<home>\session.json` | Session file |
| `LINE_DESKTOP_MCP_DB` | `<home>\archive.db` | SQLite archive |
| `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES` | `1000000` | Default response budget in bytes for every read tool |
| `LINE_NODE` | unset, uses `node` on `PATH` | Node.js executable used by OkLine's WASM bridge |

## Notes

- `LINE_DESKTOP_MCP_HOME` sets the base directory. `LINE_DESKTOP_MCP_SESSION`
  and `LINE_DESKTOP_MCP_DB` override one path each, and their defaults follow
  the home directory.
- `LINE_DESKTOP_MCP_MAX_RESPONSE_BYTES` is a positive integer read at server
  start. It sets the default cap on the serialized MCP/JSON-RPC response line
  for every read tool. Each read tool (`get_messages`, `get_image`,
  `search_messages`, `unread`, `list_chats`) also accepts `max_response_bytes`
  per call, and `null` removes the cap for that call. A non-positive or
  non-integer value fails at start. `login` and `logout` have no budget
  parameter. A budget too small for a result raises a ToolError that names the
  setting.
- `LINE_NODE` names the Node binary that OkLine uses to run LINE's `ltsm.wasm`
  and compute the `X-Hmac` signature. Leave it unset to use `node` on `PATH`.
- These paths decide what [local storage](storage.md) holds. Read that page
  before you move the directory.
