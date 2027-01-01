"""Components V2 cards and views for the configurable /embed menus."""
from __future__ import annotations

import discord

from utils import ui
from utils.embed_config import (
    DEFAULTS,
    PLAN_FIELD_NAMES,
    back_from_level2_id,
    back_from_level3_id,
    back_from_level4_id,
    format_features,
    main_button_id,
    option_button_id,
    plan_button_id,
)

TEXT_LIMIT = 4000
BUTTONS_PER_ROW = 5


def parse_emoji(raw: str | None) -> discord.PartialEmoji | str | None:
    if not raw:
        return None
    try:
        return discord.PartialEmoji.from_str(raw)
    except Exception:
        return raw


def build_channel_url(guild_id: int, channel_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}"


def _hex(value: int | None) -> int:
    return value if value is not None else DEFAULTS["COLOR"]


def _color(value: int | None) -> discord.Color:
    return discord.Color(_hex(value))


def _text(content: str | None) -> discord.ui.TextDisplay | None:
    content = (content or "").strip()
    if not content:
        return None
    return discord.ui.TextDisplay(ui.clamp(content, TEXT_LIMIT) or content[:TEXT_LIMIT])


def _card_items(
    *,
    title: str | None,
    sections: list[str],
    footer: str | None = None,
    thumbnail: str | None = None,
    image: str | None = None,
    note: str | None = None,
) -> list[discord.ui.Item]:
    """Builds the inside of a card: note, header, sections with real
    Separator lines between them, footer and optional media."""
    items: list[discord.ui.Item] = []

    if note:
        display = _text(f"-# {note}")
        if display is not None:
            items.append(display)
            items.append(discord.ui.Separator())

    header_text = ui.heading(title, level="##") if title else (f"-# {ui.BRAND_TAGLINE}" if ui.BRAND_TAGLINE else "")
    header = _text(header_text)
    if header is not None:
        if thumbnail:
            items.append(discord.ui.Section(header, accessory=discord.ui.Thumbnail(thumbnail)))
        else:
            items.append(header)
        items.append(discord.ui.Separator())

    blocks = [block for block in (_text(section) for section in sections) if block is not None]
    for index, block in enumerate(blocks):
        items.append(block)
        if index < len(blocks) - 1:
            items.append(discord.ui.Separator())

    if image and ui.is_valid_url(image):
        if not items or not isinstance(items[-1], discord.ui.Separator):
            items.append(discord.ui.Separator())
        items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(image)))

    if footer:
        footer_display = _text(f"-# {footer}")
        if footer_display is not None:
            if items and not isinstance(items[-1], discord.ui.Separator):
                items.append(discord.ui.Separator())
            items.append(footer_display)

    return items


class MenuView(discord.ui.LayoutView):
    """Components V2 card with its buttons inside the same container."""

    def __init__(
        self,
        *,
        items: list[discord.ui.Item],
        buttons: list[discord.ui.Button] | None = None,
        color: int | None = None,
        timeout: float | None = None,
    ) -> None:
        super().__init__(timeout=timeout)
        children = list(items)
        if buttons:
            if children and not isinstance(children[-1], discord.ui.Separator):
                children.append(discord.ui.Separator())
            for start in range(0, len(buttons[:25]), BUTTONS_PER_ROW):
                row_buttons = buttons[start : start + BUTTONS_PER_ROW]
                children.append(discord.ui.ActionRow(*row_buttons))
        self.add_item(ui.container(*children, color=_hex(color)))


def build_main_view(
    embed: dict,
    buttons: list[dict],
    mode: str,
    *,
    note: str | None = None,
) -> MenuView:
    items = _card_items(
        title=embed.get("title") or None,
        sections=[embed.get("description") or ""],
        footer=embed.get("footer") or None,
        thumbnail=embed.get("thumbnail") or None,
        image=embed.get("image") or None,
        note=note,
    )
    return MenuView(
        items=items,
        buttons=[
            _menu_button(
                button.get("label") or "Button",
                main_button_id(mode, embed["id"], button["id"]),
                button.get("emoji"),
                button.get("style", DEFAULTS["MAIN_STYLE"]),
            )
            for button in buttons
        ],
        color=embed.get("color"),
    )


def _private_view(
    *,
    title: str | None,
    description: str,
    color: int | None,
    footer: str | None,
    buttons: list[discord.ui.Button],
    note: str | None = None,
) -> MenuView:
    items = _card_items(
        title=title or None,
        sections=[description or ""],
        footer=footer or None,
        note=note,
    )
    return MenuView(items=items, buttons=buttons, color=color)


def build_level2_view(
    embed: dict,
    button: dict,
    options: list[dict],
    mode: str,
    *,
    note: str | None = None,
) -> MenuView:
    buttons = [
        _menu_button(
            option.get("label") or "Option",
            option_button_id(mode, embed["id"], button["id"], option["id"]),
            option.get("emoji"),
            option.get("style", DEFAULTS["OPTION_STYLE"]),
        )
        for option in options
    ]
    buttons.append(
        _menu_button(
            button.get("back_label") or DEFAULTS["BACK_LABEL"],
            back_from_level2_id(mode, embed["id"], button["id"]),
            None,
            button.get("back_style") or DEFAULTS["BACK_STYLE"],
        )
    )
    color = button.get("level2_color") if button.get("level2_color") is not None else embed.get("color")
    return _private_view(
        title=button.get("level2_title") or None,
        description=button.get("level2_description") or "",
        color=color,
        footer=button.get("level2_footer"),
        buttons=buttons,
        note=note,
    )


def build_level3_view(
    embed: dict,
    button: dict,
    option: dict,
    plans: list[dict],
    mode: str,
    *,
    note: str | None = None,
) -> MenuView:
    buttons = [
        _menu_button(
            plan.get("name") or "Plan",
            plan_button_id(mode, embed["id"], button["id"], option["id"], plan["id"]),
            plan.get("emoji"),
            plan.get("style", DEFAULTS["PLAN_STYLE"]),
        )
        for plan in plans
    ]
    buttons.append(
        _menu_button(
            option.get("back_label") or DEFAULTS["BACK_LABEL"],
            back_from_level3_id(mode, embed["id"], button["id"], option["id"]),
            None,
            option.get("back_style") or DEFAULTS["BACK_STYLE"],
        )
    )
    color = option.get("level3_color") if option.get("level3_color") is not None else embed.get("color")
    return _private_view(
        title=option.get("level3_title") or None,
        description=option.get("level3_description") or "",
        color=color,
        footer=option.get("level3_footer"),
        buttons=buttons,
        note=note,
    )


def _plan_sections(plan: dict, *, ticket_text: str, selected_by: int | None) -> list[str]:
    specs: list[str] = []
    for key in ("price", "ram", "cpu", "storage", "ddos", "location"):
        if plan.get(key):
            specs.append(f"**{PLAN_FIELD_NAMES[key]}:** {plan[key]}")
    sections: list[str] = []
    if plan.get("description"):
        sections.append(plan["description"])
    if specs:
        sections.append("\n".join(specs))
    if plan.get("features"):
        formatted = format_features(plan.get("features"))
        if formatted:
            sections.append(f"**{PLAN_FIELD_NAMES['features']}:**\n{formatted}")
    if selected_by:
        sections.append(f"**{PLAN_FIELD_NAMES['selected_by']}:** <@{selected_by}>")
    sections.append(f"**{PLAN_FIELD_NAMES['ticket']}:**\n{ticket_text}")
    return sections


def _plan_items(
    embed: dict,
    plan: dict,
    *,
    ticket_text: str,
    selected_by: int | None = None,
    footer: str | None = None,
    note: str | None = None,
) -> list[discord.ui.Item]:
    if "embed_title" in plan:
        raw_title = plan.get("embed_title")
        if raw_title is None:
            raw_title = plan.get("name")
    else:
        raw_title = plan.get("name")
    return _card_items(
        title=raw_title or None,
        sections=_plan_sections(plan, ticket_text=ticket_text, selected_by=selected_by),
        footer=footer or None,
        note=note,
    )


def _plan_color(embed: dict, plan: dict) -> int | None:
    return plan.get("color") if plan.get("color") is not None else embed.get("color")


def build_plan_view(
    embed: dict,
    plan: dict,
    *,
    ticket_text: str,
    selected_by: int | None = None,
    footer: str | None = None,
) -> MenuView:
    """Standalone plan card (sent to a ticket channel, no buttons)."""
    return MenuView(
        items=_plan_items(
            embed,
            plan,
            ticket_text=ticket_text,
            selected_by=selected_by,
            footer=footer,
        ),
        color=_plan_color(embed, plan),
    )


def _style(value: object) -> discord.ButtonStyle:
    try:
        return discord.ButtonStyle(int(value))  # type: ignore[arg-type]
    except (ValueError, TypeError):
        return discord.ButtonStyle.primary


def _menu_button(label: str, custom_id: str, emoji: str | None, style: object) -> discord.ui.Button:
    return discord.ui.Button(
        label=(label or "Button")[:80],
        custom_id=custom_id,
        emoji=parse_emoji(emoji),
        style=_style(style),
    )


def build_level4_view(
    embed: dict,
    guild_id: int,
    button: dict,
    option: dict,
    mode: str,
    *,
    ticket_channel_id: int | None = None,
    plan: dict | None = None,
    ticket_text: str = "",
    note: str | None = None,
) -> MenuView:
    back = _menu_button(
        option.get("back_label") or DEFAULTS["BACK_LABEL"],
        back_from_level4_id(mode, embed["id"], button["id"], option["id"]),
        None,
        option.get("back_style") or DEFAULTS["BACK_STYLE"],
    )
    buttons = [back]
    if ticket_channel_id:
        buttons.append(
            discord.ui.Button(
                label="Open ticket channel",
                style=discord.ButtonStyle.link,
                url=build_channel_url(guild_id, ticket_channel_id),
            )
        )
    if plan is not None:
        items = _plan_items(
            embed,
            plan,
            ticket_text=ticket_text,
            footer=embed.get("footer"),
            note=note,
        )
        color = _plan_color(embed, plan)
    else:
        items = _card_items(note=note, title=None, sections=[ticket_text])
        color = embed.get("color")
    return MenuView(items=items, buttons=buttons, color=color)
