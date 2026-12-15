"""
Central config loader. Reads everything from environment variables
(populated from .env by python-dotenv). Nothing here should be hardcoded.
"""
from __future__ import annotations

import os
import sys
import logging
from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("bot.config")


def _int_or_none(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _int_set(value: str | None) -> set[int]:
    if not value:
        return set()
    out = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.add(int(part))
        except ValueError:
            log.warning("Ignoring invalid ID in list: %r", part)
    return out


BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
DEV_GUILD_ID: int | None = _int_or_none(os.getenv("DEV_GUILD_ID"))
OWNER_IDS: set[int] = _int_set(os.getenv("OWNER_IDS"))

# Optional fallback defaults (used only if a guild hasn't run the setup
# commands yet). These are all overridable per-guild at runtime.
DEFAULT_MOD_LOG_CHANNEL_ID: int | None = _int_or_none(os.getenv("MOD_LOG_CHANNEL_ID"))
DEFAULT_TICKET_CATEGORY_ID: int | None = _int_or_none(os.getenv("TICKET_CATEGORY_ID"))
DEFAULT_TICKET_SUPPORT_ROLE_ID: int | None = _int_or_none(os.getenv("TICKET_SUPPORT_ROLE_ID"))
DEFAULT_TICKET_LOG_CHANNEL_ID: int | None = _int_or_none(os.getenv("TICKET_LOG_CHANNEL_ID"))


def validate() -> None:
    """Fail fast with a clear message instead of a confusing traceback."""
    if not BOT_TOKEN:
        log.critical(
            "BOT_TOKEN is missing. Create a .env file (see .env.example) "
            "and set BOT_TOKEN=your-bot-token-here."
        )
        sys.exit(1)
