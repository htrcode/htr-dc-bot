"""
Shared normal-embed building blocks.

Every message card in the bot uses a classic `discord.Embed` (title,
description, footer, optional images) with a professional purple accent
color, plus a normal `discord.ui.View` when buttons or selects are needed.
No Components V2 (LayoutView / Container) is used anywhere.
"""
from __future__ import annotations

import logging

import discord

log = logging.getLogger("bot.ui")

# Professional purple used for every embed that has no color selector.
BRAND_HEX = 0x6D28D9
BRAND_COLOR = discord.Color(BRAND_HEX)

# A short line shown directly under the title of *every* bot card the
# bot sends — success/error/info cards, ticket panels, review cards,
# giveaways, announcements, etc. Kept as a plain in-memory value (not
# re-read from disk on every message) so building a card never needs
# to be async; app.py loads the persisted value into this at startup,
# and /branding-tagline updates both copies together. None/"" means
# "don't show one".
BRAND_TAGLINE: str | None = None

# Thin gray horizontal line shown in every embed card. Normal embeds have
# no native separator component, so a line of box-drawing characters in
# subtext gives the same subtle divider as the reference cards. Long enough
# to span most of the card width, short enough not to wrap on phones.
DIVIDER_WIDTH = 40
DIVIDER = "-# " + "─" * DIVIDER_WIDTH
EMBED_TOTAL_LIMIT = 6000


def set_tagline(text: str | None) -> None:
    global BRAND_TAGLINE
    BRAND_TAGLINE = text or None


def with_tagline(text: str) -> str:
    """Prepends the brand tagline line to card body text when one is set."""
    if not BRAND_TAGLINE:
        return text
    line = f"-# {BRAND_TAGLINE}"
    return f"{line}\n{text}" if text else line


def clamp(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _used_chars(embed: discord.Embed) -> int:
    """Characters already used outside the description (Discord's 6000 total)."""
    used = len(embed.title or "")
    author = getattr(embed, "author", None)
    if author is not None:
        used += len(getattr(author, "name", None) or "")
    footer = getattr(embed, "footer", None)
    if footer is not None:
        used += len(getattr(footer, "text", None) or "")
    for field in embed.fields or []:
        used += len(field.name or "") + len(field.value or "")
    return used


def _fit_description(embed: discord.Embed, text: str) -> str | None:
    """Clamps the description so the whole embed stays within Discord's total."""
    limit = min(4096, max(0, EMBED_TOTAL_LIMIT - _used_chars(embed)))
    return clamp(text, limit) or None


def decorate_embed(embed: discord.Embed) -> discord.Embed:
    """Adds divider lines under the header and at the bottom of the body."""
    body = (embed.description or "").strip("\n")
    has_header = bool(embed.title or (getattr(getattr(embed, "author", None), "name", None)))
    lines: list[str] = []
    if has_header:
        lines.append(DIVIDER)
    if body:
        lines.append(body)
        lines.append(DIVIDER)
    body_added = bool(lines)
    if lines:
        embed.description = _fit_description(embed, "\n".join(lines))
    fields = list(embed.fields)
    if fields:
        # Header divider above the fields, when the card has no body line.
        if has_header and not body_added:
            embed.description = _fit_description(embed, DIVIDER)
        last = fields[-1]
        value = last.value or ""
        if value:
            combined = f"{value}\n{DIVIDER}"
            if len(combined) <= 1024 and _used_chars(embed) - len(value) + len(combined) <= EMBED_TOTAL_LIMIT:
                embed.set_field_at(
                    len(fields) - 1,
                    name=last.name,
                    value=combined,
                    inline=last.inline,
                )
    return embed


def build_embed(
    *,
    title: str | None = None,
    description: str | None = None,
    footer: str | None = None,
    footer_icon: str | None = None,
    color: int | discord.Color | None = None,
    author_name: str | None = None,
    author_icon: str | None = None,
    image_url: str | None = None,
    thumbnail_url: str | None = None,
) -> discord.Embed:
    """Builds a normal Discord embed with the brand tagline, dividers and color."""
    embed = discord.Embed(
        title=clamp(title, 256) or None,
        description=None,
        color=color if color is not None else BRAND_COLOR,
    )
    if author_name:
        embed.set_author(
            name=clamp(author_name, 256) or "",
            icon_url=author_icon or None,
        )
    if footer:
        embed.set_footer(text=clamp(footer, 2048) or "", icon_url=footer_icon or None)
    if image_url:
        embed.set_image(url=image_url)
    if thumbnail_url:
        embed.set_thumbnail(url=thumbnail_url)

    lines: list[str] = []
    if BRAND_TAGLINE:
        lines.append(f"-# {BRAND_TAGLINE}")
    if embed.title or author_name or BRAND_TAGLINE:
        lines.append(DIVIDER)
    body = description or ""
    if body:
        lines.append(body)
        lines.append(DIVIDER)
    if lines:
        embed.description = _fit_description(embed, "\n".join(lines))
    return embed


class PersistentView(discord.ui.View):
    """Base for every view whose buttons/selects live on a message for
    a long time (ticket panels, ticket controls, giveaways, etc.).

    If a member clicks one of these after Discord's ~3s interaction
    window has already lapsed, discord.py already treats that as
    non-fatal. Left to the default handler, though, it dumps a full
    traceback to the logs every time. This narrows that down to a single
    line for the expected "interaction expired" case.
    """

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        if isinstance(error, discord.NotFound) and error.code == 10062:
            log.warning(
                "Interaction expired before %s could respond (custom_id=%s) — "
                "nothing to do, Discord already invalidated it.",
                type(item).__name__, getattr(item, "custom_id", None),
            )
            return
        log.exception("Unhandled error in a view item", exc_info=error)


def _status(title: str, description: str = "", *, footer: str | None = None) -> discord.Embed:
    return build_embed(title=title, description=description, footer=footer)


def success(title: str, description: str = "", footer: str | None = None) -> discord.Embed:
    return _status(f"✅ {title}", description, footer=footer)


def error(title: str, description: str = "", footer: str | None = None) -> discord.Embed:
    return _status(f"❌ {title}", description, footer=footer)


def warn(title: str, description: str = "", footer: str | None = None) -> discord.Embed:
    return _status(f"⚠️ {title}", description, footer=footer)


def info(title: str, description: str = "", footer: str | None = None) -> discord.Embed:
    return _status(f"ℹ️ {title}", description, footer=footer)


def plain(title: str, description: str = "", footer: str | None = None) -> discord.Embed:
    """Same card as the others, but with no auto-added icon in front of
    the title. Use this for admin-authored content (panel option
    responses, welcome messages, etc.) that may already have its own
    styling — stacking our ✅/❌/⚠️/ℹ️ in front of it looks cluttered."""
    return _status(title, description, footer=footer)


# ------------------------------------------------------------------ rich embed cards
# Shared by /announce, /dm-all and the welcome card so all three
# produce the same normal embed: optional small author line, required
# title + description, optional large image, optional corner thumbnail,
# optional footer line, and an optional row of link buttons.

def is_valid_url(url: str | None) -> bool:
    if not url:
        return True
    return url.startswith("http://") or url.startswith("https://")


def rich_embed(
    *,
    title: str,
    description: str,
    author_name: str | None = None,
    author_icon: str | None = None,
    image_url: str | None = None,
    thumbnail_url: str | None = None,
    footer_text: str | None = None,
    footer_icon: str | None = None,
) -> discord.Embed:
    return build_embed(
        title=title,
        description=description,
        author_name=author_name,
        author_icon=author_icon,
        image_url=image_url,
        thumbnail_url=thumbnail_url,
        footer=footer_text,
        footer_icon=footer_icon,
    )


def link_view(links: list[tuple[str, str]] | None) -> discord.ui.View | None:
    cleaned = [(label, url) for label, url in (links or []) if label and url]
    if not cleaned:
        return None
    view = discord.ui.View(timeout=None)
    for label, url in cleaned[:5]:
        view.add_item(
            discord.ui.Button(label=label[:80], url=url, style=discord.ButtonStyle.link)
        )
    return view


def rich_card(
    *,
    title: str,
    description: str,
    author_name: str | None = None,
    author_icon: str | None = None,
    image_url: str | None = None,
    thumbnail_url: str | None = None,
    footer_text: str | None = None,
    footer_icon: str | None = None,
    links: list[tuple[str, str]] | None = None,
) -> tuple[discord.Embed, discord.ui.View | None]:
    embed = rich_embed(
        title=title,
        description=description,
        author_name=author_name,
        author_icon=author_icon,
        image_url=image_url,
        thumbnail_url=thumbnail_url,
        footer_text=footer_text,
        footer_icon=footer_icon,
    )
    return embed, link_view(links)


def card_kwargs(result: discord.Embed | discord.ui.View) -> dict:
    """Message keyword arguments for a card result.

    A plain embed is sent as `embed=...`. A View that carries its card on
    `.embed` is sent with both `embed=...` and `view=...`.
    """
    if isinstance(result, discord.Embed):
        return {"embed": result}
    embed = getattr(result, "embed", None)
    kwargs: dict = {"view": result}
    if isinstance(embed, discord.Embed):
        kwargs["embed"] = embed
    return kwargs
