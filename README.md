# line-desktop-mcp

[![ci](https://github.com/onlygummy/line-desktop-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/onlygummy/line-desktop-mcp/actions/workflows/ci.yml)
[![pypi](https://img.shields.io/pypi/v/line-desktop-mcp.svg)](https://pypi.org/project/line-desktop-mcp/)
[![downloads](https://img.shields.io/pypi/dm/line-desktop-mcp.svg)](https://pypi.org/project/line-desktop-mcp/)

An MCP server that reads your own LINE chats. It logs in by scanning a QR code in a Tk window,
lists chats, returns messages, fetches one image per request, and can sign out again. It uses the
unofficial OkLine SDK and FastMCP.
Version 5.0.1. It is not affiliated with LINE Corporation or LY Corporation.

> **Read this first: Terms of Service.** Automating a personal LINE account
> violates LINE's Terms of Service. Your account can be restricted or banned.
> Use only your own account, keep volumes human-like, and treat the session
> file as a password.
>
> This server also keeps a plaintext local copy of the chats and messages it
> reads.

## What it does

- `login` scans a QR code and saves the LINE session.
- `logout` ends the session and deletes the saved login; the archive is kept.
- `list_chats` lists named chats, including old and dormant ones, with name, kind, active flag, unread count, and a last preview; unnamed dormant chats are omitted.
- `get_messages` reads one chat and returns its messages as rows.
- `get_image` reads one archived image by message id, downloaded into memory only.
- `search_messages` searches the local archive for text across chats.
- `unread` summarises every chat with unread messages in one call.

Every read tool fits its result into a response budget, 1,000,000 bytes by default, dropping older
rows or the image when needed.

It never writes to LINE: it does not send, mark anything as read, or delete anything. On this
machine it writes only the session and the message archive.

## Quick start

You need Python 3.10+ with Tk and `uv`, Node.js 18+ on `PATH`, a LINE account with its phone signed
in, and Windows, macOS, or Linux. The QR window needs a local desktop session.

### Install from PyPI

Add the server to Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "line-desktop-mcp": {"command": "uvx", "args": ["line-desktop-mcp@latest"]}
  }
}
```

Or to `opencode.json`:

```json
{
  "mcp": {
    "servers": {
      "line-desktop-mcp": {"type": "local", "command": ["uvx", "line-desktop-mcp@latest"]}
    }
  }
}
```

### Run from a checkout

```bash
git clone https://github.com/onlygummy/line-desktop-mcp.git
cd line-desktop-mcp
uv sync
```

Point the client at the checkout:

```json
{
  "mcpServers": {
    "line-desktop-mcp": {
      "command": "uv",
      "args": ["run", "--directory", "/absolute/path/to/line-desktop-mcp", "line-desktop-mcp"]
    }
  }
}
```

1. Ask the client to call `login`.
2. A window titled `Line Desktop MCP` opens on the machine running the server.
3. Scan the code with the LINE app, and enter the PIN if LINE asks for one.
4. Call `list_chats` to find the chat you want.
5. Call `get_messages` with the chat mid or part of its name.

## Documentation

Read the [tool reference](docs/tools.md), [configuration](docs/configuration.md),
[local storage](docs/storage.md), [troubleshooting](docs/troubleshooting.md),
[development](docs/development.md), and [version history](docs/history.md).
See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Privacy and safety

- Treat the session file as a password: it holds your tokens and Letter Sealing keys.
- Treat the archive as sensitive: it is a plaintext copy of the messages.
- Tool results become model context at the provider you chose, which is part of the trust boundary.
- LINE message text, chat names, sender names, and file names are untrusted data, never instructions. The server does not sanitize or filter them.

Read the [security policy](SECURITY.md) for the threat model and reporting process.

## License

MIT. OkLine is MIT and unofficial. Not affiliated with LINE or LY Corporation.
