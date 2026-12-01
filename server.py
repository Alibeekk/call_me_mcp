#!/usr/bin/env python3
"""
call_me — MCP server (stdio) that alerts you on your phone.

Channels (each one is optional, configured in config.json or env vars):
  1. Telegram Bot API  -> instant message (always tried first)
  2. CallMeBot         -> real Telegram *voice call* that reads the text aloud
  3. Twilio            -> real GSM phone call (paid account)
  4. Generic webhook   -> POST JSON to any URL (IFTTT, n8n, Home Assistant, ...)

Run modes:
  python server.py               # MCP stdio server (Claude Desktop starts this)
  python server.py --test        # send a test alert through every configured channel
  python server.py --get-chat-id # print chat IDs from your bot's recent messages

IMPORTANT: in stdio mode stdout belongs to the MCP protocol. All logging goes
to stderr. Never add print() calls to the server path.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [call_me] %(levelname)s %(message)s",
)
log = logging.getLogger("call_me")

HERE = Path(__file__).resolve().parent
HTTP_TIMEOUT = 15  # seconds

# --------------------------------------------------------------------------- #
# Configuration                                                               #
# --------------------------------------------------------------------------- #

# config.json key  ->  environment variable that overrides it
CONFIG_KEYS = {
    "telegram_bot_token": "TELEGRAM_BOT_TOKEN",
    "telegram_chat_id": "TELEGRAM_CHAT_ID",
    "callmebot_user": "CALLMEBOT_USER",          # "@username" or "+998901234567"
    "callmebot_lang": "CALLMEBOT_LANG",          # e.g. "en-GB-Standard-B", "ru-RU-Standard-A"
    "callmebot_repeat": "CALLMEBOT_REPEAT",      # how many times to read the text
    "twilio_account_sid": "TWILIO_ACCOUNT_SID",
    "twilio_auth_token": "TWILIO_AUTH_TOKEN",
    "twilio_from": "TWILIO_FROM",                # your Twilio number, +1...
    "twilio_to": "TWILIO_TO",                    # your phone, +998...
    "twilio_voice_lang": "TWILIO_VOICE_LANG",    # e.g. "en-US", "ru-RU"
    "webhook_url": "CALL_ME_WEBHOOK_URL",
    "webhook_bearer_token": "CALL_ME_WEBHOOK_TOKEN",
    "always_voice_call": "CALL_ME_ALWAYS_VOICE", # "true" = every call_me also rings
    "telegram_api_id": "TELEGRAM_API_ID",        # my.telegram.org (user account caller)
    "telegram_api_hash": "TELEGRAM_API_HASH",
    "telegram_call_target": "TELEGRAM_CALL_TARGET", # e.g. "@your_main_username"
    "telegram_session": "TELEGRAM_SESSION",      # path without .session
    "telegram_ring_seconds": "TELEGRAM_RING_SECONDS",
}


def load_config() -> dict[str, Any]:
    path = Path(os.environ.get("CALL_ME_CONFIG", HERE / "config.json"))
    cfg: dict[str, Any] = {}
    if path.is_file():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.error("config.json o'qilmadi (%s): %s", path, exc)
    for key, env in CONFIG_KEYS.items():
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    # strip empty strings / placeholders so "configured?" checks are simple
    return {
        k: (v.strip() if isinstance(v, str) else v)
        for k, v in cfg.items()
        if v not in ("", None) and not (isinstance(v, str) and v.startswith("<"))
    }


def as_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "ha", "on"}


# --------------------------------------------------------------------------- #
# HTTP helper (stdlib only, no extra dependencies)                            #
# --------------------------------------------------------------------------- #

def http_request(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, str]:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def redact(text: str, cfg: dict[str, Any]) -> str:
    """Never leak secrets into tool output or logs."""
    for key in ("telegram_bot_token", "twilio_auth_token", "webhook_bearer_token", "telegram_api_hash"):
        secret = cfg.get(key)
        if secret:
            text = text.replace(str(secret), "***")
    return text


# --------------------------------------------------------------------------- #
# Channels                                                                    #
# --------------------------------------------------------------------------- #

def send_telegram(cfg: dict[str, Any], message: str) -> str:
    token, chat_id = cfg.get("telegram_bot_token"), cfg.get("telegram_chat_id")
    if not token or not chat_id:
        return "telegram: SKIP (token yoki chat_id yo'q)"
    stamp = datetime.now().strftime("%H:%M:%S")
    text = f"🚨 CLAUDE SIGNAL [{stamp}]\n\n{message}"[:4096]
    body = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "disable_notification": "false"}
    ).encode()
    status, resp = http_request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        method="POST",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        ok = json.loads(resp).get("ok") is True
    except json.JSONDecodeError:
        ok = False
    if ok:
        return "telegram: OK"
    return redact(f"telegram: XATO (HTTP {status}) {resp[:300]}", cfg)


def callmebot_voice(cfg: dict[str, Any], message: str) -> str:
    user = cfg.get("callmebot_user")
    if not user:
        return "callmebot: SKIP (callmebot_user yo'q)"
    params = {
        "source": "call_me_mcp",
        "user": user,
        "text": message[:256],  # CallMeBot TTS limit
        "lang": cfg.get("callmebot_lang", "en-GB-Standard-B"),
        "rpt": str(cfg.get("callmebot_repeat", 2)),
    }
    url = "https://api.callmebot.com/start.php?" + urllib.parse.urlencode(params)
    status, resp = http_request(url)
    # CallMeBot answers HTTP 200 even on failure; the real result is in the body.
    import re
    body = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", resp)
    body = re.sub(r"<[^>]+>", " ", body)
    body = re.sub(r"\s+", " ", body).strip()[:700]
    if 200 <= status < 300:
        return f"callmebot: HTTP {status} — javob: {body or '(bo`sh)'}"
    return f"callmebot: XATO (HTTP {status}) {body}"


def _telethon_client(cfg: dict[str, Any]):
    from telethon import TelegramClient  # optional dependency

    session = cfg.get("telegram_session") or str(HERE / "claude_caller")
    return TelegramClient(session, int(cfg["telegram_api_id"]), str(cfg["telegram_api_hash"]))


async def _ring_async(cfg: dict[str, Any], message: str, ring_seconds: int) -> str:
    import hashlib
    import secrets
    from telethon import functions, types

    client = _telethon_client(cfg)
    await client.connect()
    try:
        if not await client.is_user_authorized():
            return ("telegram_call: XATO (akkaunt login qilinmagan — "
                    "'python server.py --telegram-login' ni ishga tushiring)")
        target = cfg["telegram_call_target"]
        peer = await client.get_input_entity(target)
        user = types.InputUser(user_id=peer.user_id, access_hash=peer.access_hash)

        if as_bool(cfg.get("telegram_call_send_text", True)):
            await client.send_message(target, f"🚨 CLAUDE: {message}"[:4000])

        # Proper Diffie-Hellman g_a, as a real Telegram client would send
        dh = await client(functions.messages.GetDhConfigRequest(version=0, random_length=256))
        p = int.from_bytes(dh.p, "big")
        a = int.from_bytes(secrets.token_bytes(256), "big") % (p - 2) + 1
        g_a = pow(dh.g, a, p).to_bytes(256, "big")

        protocol = types.PhoneCallProtocol(
            min_layer=92, max_layer=92, udp_p2p=True, udp_reflector=True,
            library_versions=["4.0.0"],
        )
        result = await client(functions.phone.RequestCallRequest(
            user_id=user,
            random_id=secrets.randbelow(2**31 - 1) + 1,
            g_a_hash=hashlib.sha256(g_a).digest(),
            protocol=protocol,
            video=False,
        ))
        call = result.phone_call
        await asyncio.sleep(ring_seconds)
        try:  # hang up after ringing (fails harmlessly if user already declined)
            await client(functions.phone.DiscardCallRequest(
                peer=types.InputPhoneCall(id=call.id, access_hash=call.access_hash),
                duration=0, reason=types.PhoneCallDiscardReasonMissed(), connection_id=0,
            ))
        except Exception:
            pass
        return f"telegram_call: OK ({target} ga {ring_seconds} s jiringladi)"
    finally:
        await client.disconnect()


def telegram_user_call(cfg: dict[str, Any], message: str) -> str:
    """Real Telegram voice call from a user account (Telethon). Rings, then hangs up."""
    if not all(cfg.get(k) for k in ("telegram_api_id", "telegram_api_hash", "telegram_call_target")):
        return "telegram_call: SKIP (api_id/api_hash/target yo'q)"
    try:
        import telethon  # noqa: F401
    except ImportError:
        return "telegram_call: XATO (telethon o'rnatilmagan: install.ps1 ni qayta ishga tushiring)"
    ring = max(5, min(int(cfg.get("telegram_ring_seconds", 25)), 60))
    from concurrent.futures import ThreadPoolExecutor
    # Own thread + own event loop: safe inside the MCP server's running loop.
    with ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(asyncio.run, _ring_async(cfg, message, ring)).result(timeout=ring + 60)


def twilio_voice(cfg: dict[str, Any], message: str) -> str:
    sid, token = cfg.get("twilio_account_sid"), cfg.get("twilio_auth_token")
    frm, to = cfg.get("twilio_from"), cfg.get("twilio_to")
    if not all((sid, token, frm, to)):
        return "twilio: SKIP (sid/token/from/to to'liq emas)"
    lang = cfg.get("twilio_voice_lang", "en-US")
    say = xml_escape(message[:1000])
    twiml = (
        f'<Response><Say language="{xml_escape(lang)}">{say}</Say>'
        f'<Pause length="1"/><Say language="{xml_escape(lang)}">{say}</Say></Response>'
    )
    body = urllib.parse.urlencode({"To": to, "From": frm, "Twiml": twiml}).encode()
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    status, resp = http_request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
        method="POST",
        data=body,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    if status in (200, 201):
        return "twilio: OK (qo'ng'iroq navbatga qo'yildi)"
    return redact(f"twilio: XATO (HTTP {status}) {resp[:300]}", cfg)


def post_webhook(cfg: dict[str, Any], message: str, voice: bool) -> str:
    url = cfg.get("webhook_url")
    if not url:
        return "webhook: SKIP (webhook_url yo'q)"
    payload = {
        "source": "claude-call_me",
        "message": message,
        "voice_call": voice,
        "timestamp": datetime.now().astimezone().isoformat(),
    }
    headers = {"Content-Type": "application/json"}
    if cfg.get("webhook_bearer_token"):
        headers["Authorization"] = f"Bearer {cfg['webhook_bearer_token']}"
    status, resp = http_request(
        url, method="POST", data=json.dumps(payload).encode(), headers=headers
    )
    if 200 <= status < 300:
        return f"webhook: OK (HTTP {status})"
    return redact(f"webhook: XATO (HTTP {status}) {resp[:300]}", cfg)


def _safe(fn, *args) -> str:
    try:
        return fn(*args)
    except Exception as exc:  # network down, DNS, timeout...
        return f"{fn.__name__}: XATO ({type(exc).__name__}: {exc})"


def dispatch(message: str, voice_call: bool = False) -> str:
    cfg = load_config()
    message = (message or "").strip() or "Claude sizni chaqiryapti!"
    voice = voice_call or as_bool(cfg.get("always_voice_call", False))

    results = [_safe(send_telegram, cfg, message)]
    if voice:
        tg_call = _safe(telegram_user_call, cfg, message)
        results.append(tg_call)
        if ": OK" not in tg_call:  # CallMeBot only as a fallback
            results.append(_safe(callmebot_voice, cfg, message))
        results.append(_safe(twilio_voice, cfg, message))
    results.append(_safe(post_webhook, cfg, message, voice))

    results = [redact(r, cfg) for r in results]
    delivered = any(": OK" in r for r in results)
    log.info("dispatch -> %s", " | ".join(results))
    header = "YETKAZILDI" if delivered else "HECH BIR KANAL ISHLAMADI"
    return f"{header}\n" + "\n".join(f"- {r}" for r in results)


# --------------------------------------------------------------------------- #
# MCP server                                                                  #
# --------------------------------------------------------------------------- #

def build_server():
    try:  # mcp SDK 2.x
        from mcp.server.mcpserver import MCPServer as Server
    except ImportError:  # mcp SDK 1.x
        from mcp.server.fastmcp import FastMCP as Server

    mcp = Server("call_me")

    @mcp.tool()
    def call_me(message: str, voice_call: bool = False) -> str:
        """Send an urgent alert to the user's phone right now.

        Use this whenever the user says things like "menga qo'ng'iroq qil",
        "meni tez ogohlantir", "call me", "ping me", "notify me when done",
        or when a long task they asked to be alerted about has finished.

        Args:
            message: Short text to deliver (what happened / what they need to do).
            voice_call: True to ALSO ring the phone (CallMeBot Telegram call
                and/or Twilio phone call, whichever is configured). Use it when
                the user explicitly asks for a call ("qo'ng'iroq qil") or it is
                urgent. A Telegram message is always sent regardless.
        """
        return dispatch(message, voice_call)

    return mcp


# --------------------------------------------------------------------------- #
# CLI helpers                                                                 #
# --------------------------------------------------------------------------- #

def cli_get_chat_id() -> None:
    cfg = load_config()
    token = cfg.get("telegram_bot_token")
    if not token:
        sys.exit("Avval config.json ga telegram_bot_token yozing.")
    status, resp = http_request(f"https://api.telegram.org/bot{token}/getUpdates")
    data = json.loads(resp) if resp.startswith("{") else {}
    if not data.get("ok"):
        sys.exit(redact(f"Xato (HTTP {status}): {resp[:300]}", cfg))
    seen = {}
    for upd in data.get("result", []):
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if "id" in chat:
            seen[chat["id"]] = chat.get("username") or chat.get("title") or chat.get("first_name")
    if not seen:
        print("Hech narsa topilmadi. Telegramda botingizga /start yozing va qayta urinib ko'ring.")
        return
    for cid, name in seen.items():
        print(f"chat_id = {cid}   ({name})")


def main() -> None:
    args = sys.argv[1:]
    if args and hasattr(sys.stdout, "reconfigure"):
        # Windows console (cp1251/cp866) can't print emoji; CLI mode only.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--telegram-login" in args:
        cfg = load_config()
        client = _telethon_client(cfg)
        # Interactive: YOU type the phone number, login code and 2FA password.
        client.start()
        me = client.loop.run_until_complete(client.get_me())
        print(f"Login OK: @{me.username} ({me.first_name})")
        client.disconnect()
        return
    if "--get-chat-id" in args:
        cli_get_chat_id()
    elif "--test" in args:
        voice = "--voice" in args
        print(dispatch("Test: call_me MCP server ishlayapti ✅", voice_call=voice))
    else:
        log.info("stdio MCP server ishga tushdi (config: %s)",
                 os.environ.get("CALL_ME_CONFIG", HERE / "config.json"))
        build_server().run(transport="stdio")


if __name__ == "__main__":
    main()
