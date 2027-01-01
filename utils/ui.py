"""
Shared Components V2 building blocks.

Discord's newer "Components V2" message format replaces classic
embeds with a tree of layout components (Container / TextDisplay /
Section / ActionRow / ...). In discord.py this is done by sending a
`discord.ui.LayoutView` instead of content/embeds. This module keeps
that boilerplate in one place so every cog looks/feels consistent.
"""
from __future__ import annotations

import logging

import discord

log = logging.getLogger("bot.ui")

# Professional purple used for every card that has no color selector.
BRAND_HEX = 0x6D28D9
BRAND_COLOR = discord.Color(BRAND_HEX)
SUCCESS_COLOR = BRAND_COLOR
ERROR_COLOR = BRAND_COLOR
WARN_COLOR = BRAND_COLOR

# A short line shown directly under the title/heading of *every*
# Components V2 message the bot sends — success/error/info cards,
# ticket panels, review cards, giveaways, announcements, etc. Kept as
# a plain in-memory value (not re-read from disk on every message) so
# building a card never needs to be async; main.py loads the persisted
# value into this at startup, and /branding-tagline updates both the
# persisted copy and this one together. None/"" means "don't show one".
BRAND_TAGLINE: str | None = None


def set_tagline(text: str | None) -> None:
    global BRAND_TAGLINE
    BRAND_TAGLINE = text or None


def heading(title: str, *, level: str = "##") -> str:
    """A heading line, with the brand tagline line directly under it
    if one is configured. Every title in the bot should be built with
    this instead of an inline f"## {title}" so the tagline shows up
    everywhere consistently."""
    text = f"{level} {title}"
    if BRAND_TAGLINE:
        text += f"\n-# {BRAND_TAGLINE}"
    return text


def title_and_body(title: str, body: str = "", *, level: str = "##", divider: bool = True) -> list[discord.ui.Item]:
    """The standard shape for every card in the bot: a title block
    (heading + tagline), then a thin divider line, then the body text
    as its own block. Returns a list so callers can splat it straight
    into a Container(...) call alongside any other items (buttons,
    selects, footers, ...).

    Pass divider=False for the rare card that shouldn't have the line
    (e.g. a title with no body text underneath it at all)."""
    items: list[discord.ui.Item] = [discord.ui.TextDisplay(heading(title, level=level))]
    if divider:
        items.append(discord.ui.Separator())
    if body:
        items.append(discord.ui.TextDisplay(body))
        items.append(discord.ui.Separator())
    return items


def ensure_separator(items: list[discord.ui.Item]) -> None:
    """Appends a Separator unless the list already ends with one —
    keeps optional trailing blocks (footers, etc.) from ever stacking
    two divider lines back-to-back."""
    if not items or not isinstance(items[-1], discord.ui.Separator):
        items.append(discord.ui.Separator())


def clamp(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def container(*items: discord.ui.Item, color: int | discord.Color | None = None) -> discord.ui.Container:
    """A Components V2 container with the purple accent stripe (unless a
    card has its own configured color)."""
    accent = color if color is not None else BRAND_COLOR
    return discord.ui.Container(*items, accent_color=accent)


class PersistentView(discord.ui.LayoutView):
    """Base for every view whose buttons/selects live on a message for
    a long time (ticket panels, ticket controls, giveaways, etc.).

    If a member clicks one of these after Discord's ~3s interaction
    window has already lapsed (e.g. the host briefly stalled, a slow
    network hop, whatever), discord.py itself already treats that as
    non-fatal — it just isn't something we can recover from, since
    there's no way to respond to an interaction Discord has already
    expired. Left to the default handler, though, that still dumps a
    full traceback to the logs every time, which drowns out actual
    bugs. This narrows that down to a single line for the specific,
    expected "interaction expired" cases and only prints a traceback
    for genuinely unexpected errors.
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


class StatusView(PersistentView):
    """A single-container status card. Not persistent (fine for
    one-off command replies that don't need to survive a restart).
    Uses the purple accent stripe like every other card. Title and
    body are separated by a real divider line, and a second divider
    sits above the footer (or at the bottom when there is no footer)."""

    def __init__(
        self,
        title: str,
        description: str = "",
        *,
        footer: str | None = None,
        timeout: float | None = None,
    ) -> None:
        super().__init__(timeout=timeout)
        items: list[discord.ui.Item] = [discord.ui.TextDisplay(heading(title, level="###")), discord.ui.Separator()]
        if description:
            items.append(discord.ui.TextDisplay(description))
        if footer:
            if description:
                ensure_separator(items)
            items.append(discord.ui.TextDisplay(f"-# {footer}"))
        elif description:
            items.append(discord.ui.Separator())
        self.add_item(container(*items))


def success(title: str, description: str = "", footer: str | None = None) -> StatusView:
    return StatusView(f"✅ {title}", description, footer=footer)


def error(title: str, description: str = "", footer: str | None = None) -> StatusView:
    return StatusView(f"❌ {title}", description, footer=footer)


def warn(title: str, description: str = "", footer: str | None = None) -> StatusView:
    return StatusView(f"⚠️ {title}", description, footer=footer)


def info(title: str, description: str = "", footer: str | None = None) -> StatusView:
    return StatusView(f"ℹ️ {title}", description, footer=footer)


def plain(title: str, description: str = "", footer: str | None = None) -> StatusView:
    """Same card as the others, but with no auto-added icon in front
    of the title. Use this for admin-authored content (panel option
    responses, welcome messages, etc.) that may already have its own
    styling — stacking our ✅/❌/⚠️/ℹ️ in front of it looks cluttered."""
    return StatusView(title, description, footer=footer)


# ------------------------------------------------------------------ rich embed-style cards
# Shared by /announce and the DM broadcast tool so both produce the
# same "embed-like" Components V2 card: optional small author line,
# a required title + description, an optional large image, an
# optional corner thumbnail, an optional footer line, and an optional
# row of link buttons. Purple accent stripe, same as every other card.

def is_valid_url(url: str | None) -> bool:
    if not url:
        return True
    return url.startswith("http://") or url.startswith("https://")


def rich_card_items(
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
) -> list[discord.ui.Item]:
    items: list[discord.ui.Item] = []

    if author_name:
        author_display = discord.ui.TextDisplay(f"**{author_name}**")
        if author_icon:
            items.append(discord.ui.Section(author_display, accessory=discord.ui.Thumbnail(author_icon)))
        else:
            items.append(author_display)

    body_display = discord.ui.TextDisplay(description) if description else None
    items.append(discord.ui.TextDisplay(heading(title)))
    items.append(discord.ui.Separator())
    if body_display is not None:
        if thumbnail_url:
            items.append(discord.ui.Section(body_display, accessory=discord.ui.Thumbnail(thumbnail_url)))
        else:
            items.append(body_display)
    elif thumbnail_url:
        items.append(discord.ui.Section(discord.ui.TextDisplay("\u200b"), accessory=discord.ui.Thumbnail(thumbnail_url)))

    if image_url:
        items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(image_url)))

    if footer_text or footer_icon:
        ensure_separator(items)
        footer_display = discord.ui.TextDisplay(f"-# {footer_text}" if footer_text else "-# \u200b")
        if footer_icon:
            items.append(discord.ui.Section(footer_display, accessory=discord.ui.Thumbnail(footer_icon)))
        else:
            items.append(footer_display)

    cleaned_links = [(label, url) for label, url in (links or []) if label and url]
    if cleaned_links:
        ensure_separator(items)
        buttons = [
            discord.ui.Button(label=label[:80], url=url, style=discord.ButtonStyle.link)
            for label, url in cleaned_links[:5]
        ]
        items.append(discord.ui.ActionRow(*buttons))
    elif not (footer_text or footer_icon) and body_display is not None:
        ensure_separator(items)

    return items


class RichCardView(PersistentView):
    """A single-container, embed-style card: required title +
    description, everything else optional. Not persistent — built
    fresh each time it's sent (announcements / DMs are one-shot)."""

    def __init__(
        self,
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
        timeout: float | None = None,
    ) -> None:
        super().__init__(timeout=timeout)
        items = rich_card_items(
            title=title,
            description=description,
            author_name=author_name,
            author_icon=author_icon,
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            footer_text=footer_text,
            footer_icon=footer_icon,
            links=links,
        )
        self.add_item(container(*items))
