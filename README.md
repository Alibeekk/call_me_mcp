# call_me — let Claude call you

A small [MCP](https://modelcontextprotocol.io) server that gives Claude Desktop a `call_me` tool.
Say *"call me when you're done"* (or *"menga qo'ng'iroq qil"*) and Claude pings your phone:
a Telegram message, and — if you want — a **real Telegram voice call** that makes your phone ring.

```
You: refactor this project and call me when you're done
Claude: ...works for 20 minutes...
        → call_me("Refactor finished, 3 tests need your review", voice_call=true)
📱 Telegram: "🚨 CLAUDE SIGNAL — Refactor finished..."  +  your phone rings
```

## Channels

| Channel | What you get | Needs |
|---|---|---|
| **Telegram bot** | Instant message, always sent | Bot token + chat id |
| **Telegram user call** (Telethon) | Real Telegram call from a second account; phone rings for N seconds, then hangs up | `api_id` / `api_hash` from [my.telegram.org](https://my.telegram.org) + a spare Telegram account |
| **CallMeBot** | Free Telegram voice call that reads the text aloud (fallback) | `/start` to [@CallMeBot_txtbot](https://t.me/CallMeBot_txtbot) |
| **Twilio** | Regular GSM phone call | Paid Twilio account |
| **Webhook** | `POST` JSON to any URL (IFTTT, n8n, Home Assistant…) | A URL |

Every channel is optional. With `voice_call=true` the Telethon call is tried first; CallMeBot is used only if it fails.

## Quick start (Windows)

```powershell
git clone https://github.com/Alibeekk/call_me_mcp
cd call_me_mcp
powershell -ExecutionPolicy Bypass -File .\install.ps1      # venv + dependencies + config.json
notepad config.json                                          # paste your bot token
.\.venv\Scripts\python.exe server.py --get-chat-id           # after sending /start to your bot
.\.venv\Scripts\python.exe server.py --test                  # Telegram message
```

Optional — real Telegram calls from a second account:

```powershell
# fill telegram_api_id, telegram_api_hash, telegram_call_target in config.json
.\.venv\Scripts\python.exe server.py --telegram-login        # you type phone + code yourself
.\.venv\Scripts\python.exe server.py --test --voice          # your phone should ring
```

Connect it to Claude Desktop:

```powershell
powershell -ExecutionPolicy Bypass -File .\add_to_claude.ps1
```

Then **quit Claude from the tray** and reopen it. Check *Settings → Desktop app → Local MCP servers*: `call_me` should show **Running**.

<details>
<summary>Manual config / macOS / Linux</summary>

Add this to `claude_desktop_config.json` (open it with *Settings → Desktop app → Edit config*):

```json
{
  "mcpServers": {
    "call_me": {
      "command": "/absolute/path/to/call_me_mcp/.venv/bin/python",
      "args": ["/absolute/path/to/call_me_mcp/server.py"]
    }
  }
}
```
On macOS/Linux create the venv with `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
</details>

## Configuration

Settings live in `config.json` (copied from `config.example.json`). Every key can also be set
as an environment variable (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_API_ID`, …), which wins over the file.
`config.json` is re-read on every call, so changes apply without restarting Claude.

| Key | Meaning |
|---|---|
| `telegram_bot_token`, `telegram_chat_id` | Bot channel |
| `telegram_api_id`, `telegram_api_hash`, `telegram_call_target`, `telegram_session`, `telegram_ring_seconds` | Telethon call channel |
| `callmebot_user`, `callmebot_lang`, `callmebot_repeat` | CallMeBot (e.g. `ru-RU-Standard-A`, `en-GB-Standard-B`) |
| `twilio_*` | Twilio call |
| `webhook_url`, `webhook_bearer_token` | Generic webhook |
| `always_voice_call` | `true` = every `call_me` also rings |

## Troubleshooting

- **`call_me` not listed in Claude** — Store (MSIX) builds of Claude Desktop read config from
  `%LOCALAPPDATA%\Claude-Data\claude_*\`, not `%APPDATA%\Claude`. Use *Edit config* to see the real path.
- **CallMeBot says OK but nothing rings** — CallMeBot returns HTTP 200 even on errors; the tool shows its
  real reply. It also refuses two calls to the same user within 65 seconds.
- **`install.ps1` can't create the venv** — the `py` launcher may point to a removed Python; the script
  tries installed versions directly.
- **PowerShell parse errors** — scripts must stay ASCII (Windows PowerShell 5.1 misreads UTF-8 without BOM).

## Security

- `config.json` and `*.session` are git-ignored. **Never commit them.** A Telethon `.session` file plus
  `api_hash` gives full access to that Telegram account — use a dedicated spare account.
- Secrets are redacted (`***`) in tool output and logs.
- In stdio mode stdout belongs to the MCP protocol; all logging goes to stderr.

## Tests

```bash
pip install "mcp>=1.2" telethon
python tests/test_call_me.py     # MCP handshake + tool call against a local webhook
```

Works with MCP Python SDK 1.x (`FastMCP`) and 2.x (`MCPServer`).
