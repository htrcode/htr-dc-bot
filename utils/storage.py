"""
Lightweight JSON-backed persistence.

Not a database — deliberately simple so it survives a Pterodactyl
container restart with zero external services required. All access
goes through a single asyncio.Lock so concurrent slash commands can
never corrupt the file or race each other.
"""
from __future__ import annotations

import copy
import json
import asyncio
import logging
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("bot.storage")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_FILE = DATA_DIR / "store.json"

_lock = asyncio.Lock()
_cache: dict[str, Any] | None = None


def _default_guild() -> dict[str, Any]:
    return {
        "mod_log_channel": None,
        "ticket_category": None,
        "ticket_support_role": None,
        "ticket_log_channel": None,
        "ticket_panel_message": None,
        "ticket_panel_channel": None,
        "ticket_panel_title": "🎫 Need a hand?",
        "ticket_panel_description": (
            "Click the button below to open a private ticket with our support team. "
            "Please include as much detail as you can — server ID, error messages, "
            "screenshots, etc. — so we can help faster."
        ),
        "ticket_panel_footer": None,
        "ticket_types": [],   # list[dict]: key, label, description, emoji, category, support_role
        "ticket_type_counter": 0,
        "ticket_counter": 0,
        "tickets": {},      # channel_id (str) -> ticket dict
        "warnings": {},     # user_id (str) -> list[dict]
        "status_java": None,         # {"host": ..., "port": ...} or None
        "status_bedrock": None,      # {"host": ..., "port": ...} or None
        "status_servers": [],       # list[dict]: name, host, port, edition
        "status_panel_channel": None,
        "status_panel_message": None,
        "reviews_channel": None,    # where new review cards get posted
        "reviews": [],              # list[dict]: rating, reviewer_id, reviewer_name, text, at
        "review_counter": 0,
        "panels": {},                # name (str) -> panel dict, see create_panel()
        "giveaways": {},             # message_id (str) -> giveaway dict
        "welcome_channel": None,
        "welcome_ping": True,
        "welcome_title": "🚀 GET STARTED",
        "welcome_description": (
            "Welcome {mention} to **{server}**! We're glad to have you here — "
            "check out the info below to get started."
        ),
        "welcome_author_name": None,
        "welcome_author_icon": None,
        "welcome_image": None,
        "welcome_thumbnail": None,
        "welcome_footer_text": None,
        "welcome_footer_icon": None,
        "welcome_links": [],   # list[[label, url]], max 5 — website/ticket/support/etc.
        "autoresponder_channels": [],  # list[int]: channels where keyword auto-replies are allowed
        "autoresponder_rules": [],     # list[dict]: keyword, response, mode (contains | exact)
        "embeds": {},              # name -> configurable multi-level embed menu
        "embed_counter": 0,
        "embed_button_counter": 0,
        "embed_option_counter": 0,
        "embed_plan_counter": 0,
    }


def _read_from_disk() -> dict[str, Any]:
    """Runs on a background thread — see _load(). Plain blocking I/O
    is fine in here since it never touches the event loop directly."""
    if DATA_FILE.exists():
        with DATA_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {"guilds": {}}


def _write_to_disk(snapshot: dict[str, Any]) -> None:
    """Runs on a background thread — see _save(). Atomic-ish write:
    write to a temp file then replace, so a crash mid-write can't
    leave store.json truncated/corrupt."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)
    tmp.replace(DATA_FILE)


async def _load() -> dict[str, Any]:
    global _cache
    if _cache is not None:
        return _cache
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        # The actual read runs on a worker thread — for a store.json
        # that's grown large (lots of guilds/tickets/history), a
        # synchronous read here would otherwise stall the entire
        # event loop, delaying every other interaction in the bot.
        _cache = await asyncio.to_thread(_read_from_disk)
    except (json.JSONDecodeError, OSError) as exc:
        log.error("store.json was unreadable (%s); starting fresh, "
                   "old file kept as store.json.bak", exc)
        try:
            await asyncio.to_thread(DATA_FILE.rename, DATA_FILE.with_suffix(".json.bak"))
        except OSError:
            pass
        _cache = {"guilds": {}}
    _cache.setdefault("guilds", {})
    return _cache


async def _save() -> None:
    """Persists the in-memory cache to disk. The actual write runs on
    a background thread (asyncio.to_thread) instead of blocking the
    event loop directly — every mutation in this module calls _save(),
    so without this, a big store.json could stall the whole bot for
    long enough that Discord considers unrelated pending interactions
    expired (this is what caused the "Unknown interaction" / 404
    error on ticket dropdown selections: the event loop was blocked
    on a synchronous file write when the click came in, so the modal
    response didn't reach Discord within its 3-second window).

    This function is always called while the caller still holds
    `_lock` (see every function below), so `_cache` can't be mutated
    concurrently while the background thread serializes it — safe to
    hand off the current object directly rather than deep-copying it.
    """
    assert _cache is not None
    await asyncio.to_thread(_write_to_disk, _cache)


async def all_guilds() -> list[tuple[int, dict[str, Any]]]:
    """Every (guild_id, guild_data) currently on disk — used at startup
    to re-register per-guild persistent views (ticket panels, etc.)."""
    async with _lock:
        data = await _load()
        return [(int(gid), g) for gid, g in data.get("guilds", {}).items()]


async def get_guild(guild_id: int) -> dict[str, Any]:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        if gid not in data["guilds"]:
            data["guilds"][gid] = _default_guild()
            await _save()
        # Backfill any keys added in later versions of the bot.
        merged = _default_guild()
        merged.update(data["guilds"][gid])
        data["guilds"][gid] = merged
        return merged


async def save_guild(guild_id: int, guild_data: dict[str, Any]) -> None:
    async with _lock:
        data = await _load()
        data["guilds"][str(guild_id)] = guild_data
        await _save()


async def update_guild(guild_id: int, **fields: Any) -> dict[str, Any]:
    """Merge `fields` into the guild's stored config and persist."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        current = data["guilds"].get(gid, _default_guild())
        current.update(fields)
        data["guilds"][gid] = current
        await _save()
        return current


async def read_guild_state(guild_id: int) -> dict[str, Any]:
    """Return a private copy of one guild's config without writing to disk."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        merged = _default_guild()
        merged.update(data["guilds"].get(gid, {}))
        return copy.deepcopy(merged)


async def mutate_guild_state(guild_id: int, mutator: Callable[[dict[str, Any]], Any]) -> Any:
    """Atomically read, change and save one guild's config.

    The mutator gets a private copy. If it raises, nothing is saved and the
    cached guild data stays untouched. The return value is deep-copied so
    callers cannot mutate the live cache later.
    """
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        current = _default_guild()
        # Deep-copy saved data so a mutator that raises cannot change the live cache.
        current.update(copy.deepcopy(data["guilds"].get(gid, {})))
        result = mutator(current)
        data["guilds"][gid] = current
        await _save()
        return copy.deepcopy(result)


async def add_ticket(guild_id: int, channel_id: int, ticket: dict[str, Any]) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g["tickets"][str(channel_id)] = ticket
        await _save()


async def get_ticket(guild_id: int, channel_id: int) -> dict[str, Any] | None:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return None
        return g["tickets"].get(str(channel_id))


async def update_ticket(guild_id: int, channel_id: int, **fields: Any) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        ticket = g["tickets"].get(str(channel_id))
        if ticket is None:
            return
        ticket.update(fields)
        await _save()


async def remove_ticket(guild_id: int, channel_id: int) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g["tickets"].pop(str(channel_id), None)
        await _save()


async def user_has_open_ticket(guild_id: int, user_id: int) -> int | None:
    """Returns the channel_id of the user's open ticket, if any."""
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return None
        for channel_id, ticket in g["tickets"].items():
            if ticket.get("opener") == user_id and ticket.get("status") == "open":
                return int(channel_id)
        return None


async def next_ticket_number(guild_id: int) -> int:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g["ticket_counter"] = int(g.get("ticket_counter", 0)) + 1
        await _save()
        return g["ticket_counter"]


async def add_warning(guild_id: int, user_id: int, warning: dict[str, Any]) -> int:
    """Returns total warning count for that user after adding."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        lst = g["warnings"].setdefault(str(user_id), [])
        lst.append(warning)
        await _save()
        return len(lst)


async def get_warnings(guild_id: int, user_id: int) -> list[dict[str, Any]]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return []
        return list(g["warnings"].get(str(user_id), []))


async def clear_warnings(guild_id: int, user_id: int) -> int:
    """Returns number of warnings removed."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        removed = len(g["warnings"].get(str(user_id), []))
        g["warnings"].pop(str(user_id), None)
        await _save()
        return removed


# ---------------------------------------------------------- status panel

async def add_status_server(guild_id: int, server: dict[str, Any]) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g.setdefault("status_servers", []).append(server)
        await _save()


async def remove_status_server(guild_id: int, name: str) -> bool:
    """Returns True if a server with that name was found and removed."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        servers = g.setdefault("status_servers", [])
        before = len(servers)
        servers[:] = [s for s in servers if s["name"].lower() != name.lower()]
        await _save()
        return len(servers) != before


async def list_status_servers(guild_id: int) -> list[dict[str, Any]]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return []
        return list(g.get("status_servers", []))


# ---------------------------------------------------------- reviews

async def add_review(guild_id: int, review: dict[str, Any]) -> int:
    """Stores a submitted review and returns its review number."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g["review_counter"] = int(g.get("review_counter", 0)) + 1
        review = dict(review)
        review["number"] = g["review_counter"]
        g.setdefault("reviews", []).append(review)
        await _save()
        return review["number"]


async def get_reviews(guild_id: int) -> list[dict[str, Any]]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return []
        return list(g.get("reviews", []))


# ---------------------------------------------------------- select-menu panels

def _new_panel(title: str, description: str, footer: str | None) -> dict[str, Any]:
    return {
        "title": title,
        "description": description,
        "footer": footer,
        "placeholder": "Select an option...",
        "options": [],       # list[dict]: key, label, description, emoji, response_title, response_body
        "option_counter": 0,
        "published": [],     # list[dict]: channel_id, message_id — every place this panel is currently posted
    }


async def create_panel(guild_id: int, name: str, title: str, description: str, footer: str | None) -> bool:
    """Returns False if a panel with that name already exists on this guild."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panels = g.setdefault("panels", {})
        if name in panels:
            return False
        panels[name] = _new_panel(title, description, footer)
        await _save()
        return True


async def update_panel(guild_id: int, name: str, **fields: Any) -> bool:
    """Merges `fields` (e.g. title=, description=, footer=) into an
    existing panel. Returns False if the panel doesn't exist."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panel = g.setdefault("panels", {}).get(name)
        if panel is None:
            return False
        panel.update(fields)
        await _save()
        return True


async def delete_panel(guild_id: int, name: str) -> bool:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panels = g.setdefault("panels", {})
        if name not in panels:
            return False
        del panels[name]
        await _save()
        return True


async def get_panel(guild_id: int, name: str) -> dict[str, Any] | None:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return None
        return g.get("panels", {}).get(name)


async def list_panels(guild_id: int) -> dict[str, dict[str, Any]]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return {}
        return dict(g.get("panels", {}))


async def add_panel_option(
    guild_id: int,
    name: str,
    *,
    label: str,
    description: str,
    emoji: str | None,
    response_title: str,
    response_body: str,
) -> str | None:
    """Returns the new option's stable key, or None if the panel doesn't exist."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panel = g.setdefault("panels", {}).get(name)
        if panel is None:
            return None
        panel["option_counter"] = int(panel.get("option_counter", 0)) + 1
        key = str(panel["option_counter"])
        panel.setdefault("options", []).append({
            "key": key,
            "label": label,
            "description": description,
            "emoji": emoji,
            "response_title": response_title,
            "response_body": response_body,
        })
        await _save()
        return key


async def update_panel_option(guild_id: int, name: str, option_key: str, **fields: Any) -> bool:
    """Merges `fields` into one existing option (matched by key).
    Returns False if the panel or option doesn't exist."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panel = g.setdefault("panels", {}).get(name)
        if panel is None:
            return False
        for option in panel.get("options", []):
            if option["key"] == option_key:
                option.update(fields)
                await _save()
                return True
        return False


async def remove_panel_option(guild_id: int, name: str, option_key: str) -> bool:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panel = g.setdefault("panels", {}).get(name)
        if panel is None:
            return False
        before = len(panel.get("options", []))
        panel["options"] = [o for o in panel.get("options", []) if o["key"] != option_key]
        await _save()
        return len(panel["options"]) != before


async def add_published_message(guild_id: int, name: str, channel_id: int, message_id: int) -> None:
    """Records that this panel now has a live message at
    (channel_id, message_id), so a future edit can find and update it."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panel = g.setdefault("panels", {}).get(name)
        if panel is None:
            return
        panel.setdefault("published", []).append({"channel_id": channel_id, "message_id": message_id})
        await _save()


async def remove_published_message(guild_id: int, name: str, message_id: int) -> None:
    """Stops tracking a published message — call this once it's been
    deleted or can no longer be found/edited."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        panel = g.setdefault("panels", {}).get(name)
        if panel is None:
            return
        panel["published"] = [p for p in panel.get("published", []) if p.get("message_id") != message_id]
        await _save()


async def all_panels() -> list[tuple[int, str, dict[str, Any]]]:
    """Every (guild_id, panel_name, panel_dict) across every guild —
    used at bot startup to re-register persistent select menus after a
    restart, since Discord doesn't remember which callback goes with
    which custom_id on its own."""
    async with _lock:
        data = await _load()
        result: list[tuple[int, str, dict[str, Any]]] = []
        for gid, g in data.get("guilds", {}).items():
            for name, panel in g.get("panels", {}).items():
                result.append((int(gid), name, panel))
        return result


# ---------------------------------------------------------- ticket types & panel text

async def set_ticket_panel_text(guild_id: int, *, title: str, description: str, footer: str | None) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g["ticket_panel_title"] = title
        g["ticket_panel_description"] = description
        g["ticket_panel_footer"] = footer
        await _save()


async def set_ticket_panel_location(guild_id: int, *, channel_id: int | None, message_id: int | None) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g["ticket_panel_channel"] = channel_id
        g["ticket_panel_message"] = message_id
        await _save()


async def add_ticket_type(
    guild_id: int,
    *,
    label: str,
    description: str,
    emoji: str | None,
    category: int | None,
    support_role: int | None,
    log_channel: int | None,
) -> str | None:
    """Returns the new type's stable key, or None if the panel already has 25 sections."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        types = g.setdefault("ticket_types", [])
        if len(types) >= 25:
            return None
        g["ticket_type_counter"] = int(g.get("ticket_type_counter", 0)) + 1
        key = str(g["ticket_type_counter"])
        types.append({
            "key": key,
            "label": label,
            "description": description,
            "emoji": emoji,
            "category": category,
            "support_role": support_role,
            "log_channel": log_channel,
        })
        await _save()
        return key


async def remove_ticket_type(guild_id: int, key: str) -> bool:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        types = g.setdefault("ticket_types", [])
        before = len(types)
        g["ticket_types"] = [t for t in types if t["key"] != key]
        await _save()
        return len(g["ticket_types"]) != before


async def list_ticket_types(guild_id: int) -> list[dict[str, Any]]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return []
        return list(g.get("ticket_types", []))


# ---------------------------------------------------------- auto-responder

async def list_autoresponders(guild_id: int) -> list[dict[str, Any]]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return []
        return [dict(rule) for rule in g.get("autoresponder_rules", [])]


async def add_autoresponder(guild_id: int, keyword: str, response: str, mode: str) -> bool:
    """Returns False if a rule with that keyword (any case) already exists."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        rules = g.setdefault("autoresponder_rules", [])
        if any(str(r.get("keyword", "")).casefold() == keyword.casefold() for r in rules):
            return False
        rules.append({"keyword": keyword, "response": response, "mode": mode})
        await _save()
        return True


async def update_autoresponder(guild_id: int, match_keyword: str, **fields: Any) -> bool:
    """Merges `fields` into the rule that matches `match_keyword` (any case)."""
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return False
        for rule in g.get("autoresponder_rules", []):
            if str(rule.get("keyword", "")).casefold() == match_keyword.casefold():
                rule.update(fields)
                await _save()
                return True
        return False


async def remove_autoresponder(guild_id: int, keyword: str) -> bool:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return False
        rules = g.get("autoresponder_rules", [])
        before = len(rules)
        g["autoresponder_rules"] = [
            r for r in rules if str(r.get("keyword", "")).casefold() != keyword.casefold()
        ]
        if len(g["autoresponder_rules"]) == before:
            return False
        await _save()
        return True


async def get_autoresponder_channels(guild_id: int) -> list[int]:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return []
        result: list[int] = []
        for value in g.get("autoresponder_channels", []):
            try:
                channel_id = int(value)
            except (TypeError, ValueError):
                continue
            if channel_id not in result:
                result.append(channel_id)
        return result


async def set_autoresponder_channels(guild_id: int, channel_ids: list[int]) -> list[int]:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        cleaned: list[int] = []
        for value in channel_ids:
            try:
                channel_id = int(value)
            except (TypeError, ValueError):
                continue
            if channel_id not in cleaned:
                cleaned.append(channel_id)
        g["autoresponder_channels"] = cleaned
        await _save()
        return list(cleaned)


# ---------------------------------------------------------- giveaways

async def add_giveaway(guild_id: int, message_id: int, giveaway: dict[str, Any]) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        g.setdefault("giveaways", {})[str(message_id)] = giveaway
        await _save()


async def get_giveaway(guild_id: int, message_id: int) -> dict[str, Any] | None:
    async with _lock:
        data = await _load()
        g = data["guilds"].get(str(guild_id))
        if not g:
            return None
        return g.get("giveaways", {}).get(str(message_id))


async def update_giveaway(guild_id: int, message_id: int, **fields: Any) -> None:
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        giveaway = g.setdefault("giveaways", {}).get(str(message_id))
        if giveaway is None:
            return
        giveaway.update(fields)
        await _save()


async def add_giveaway_entry(guild_id: int, message_id: int, user_id: int) -> bool:
    """Returns True if the entry was newly added, False if they'd already entered."""
    async with _lock:
        data = await _load()
        gid = str(guild_id)
        g = data["guilds"].setdefault(gid, _default_guild())
        giveaway = g.setdefault("giveaways", {}).get(str(message_id))
        if giveaway is None:
            return False
        entries = giveaway.setdefault("entries", [])
        if user_id in entries:
            return False
        entries.append(user_id)
        await _save()
        return True


async def all_active_giveaways() -> list[tuple[int, int, dict[str, Any]]]:
    """Every (guild_id, message_id, giveaway_dict) that hasn't ended yet,
    across every guild — used by the background loop that ends
    giveaways on time, restart-safe since it's re-derived from disk."""
    async with _lock:
        data = await _load()
        result: list[tuple[int, int, dict[str, Any]]] = []
        for gid, g in data.get("guilds", {}).items():
            for mid, giveaway in g.get("giveaways", {}).items():
                if not giveaway.get("ended"):
                    result.append((int(gid), int(mid), giveaway))
        return result


# ---------------------------------------------------------- bot-wide branding tagline
# Unlike everything above, this isn't per-guild — it's a single global
# value shown under every title across every server the bot is in
# (see utils/ui.py's heading() helper). Stored at the top level of the
# JSON file, next to "guilds", not inside any one guild's data.

async def get_brand_tagline() -> str | None:
    async with _lock:
        data = await _load()
        return data.get("brand_tagline")


async def set_brand_tagline(text: str | None) -> None:
    async with _lock:
        data = await _load()
        data["brand_tagline"] = text or None
        await _save()
