"""Discord embeds and views for the configurable /embed menus."""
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


def parse_emoji(raw: str | None) -> discord.PartialEmoji | str | None:
    if not raw:
        return None
    try:
        return discord.PartialEmoji.from_str(raw)
    except Exception:
        return raw


def build_channel_url(guild_id: int, channel_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}"


def _color(value: int | None) -> discord.Color:
    return discord.Color(value if value is not None else DEFAULTS["COLOR"])


def build_main_embed(embed: dict) -> discord.Embed:
    result = discord.Embed(
        title=embed.get("title") or None,
        description=embed.get("description") or None,
        color=_color(embed.get("color")),
    )
    if embed.get("footer"):
        result.set_footer(text=embed["footer"])
    if embed.get("thumbnail"):
        result.set_thumbnail(url=embed["thumbnail"])
    if embed.get("image"):
        result.set_image(url=embed["image"])
    return ui.decorate_embed(result)


def build_private_embed(
    title: str | None, description: str, color: int | None, footer: str | None
) -> discord.Embed:
    result = discord.Embed(title=title or None, description=description, color=_color(color))
    if footer:
        result.set_footer(text=footer)
    return ui.decorate_embed(result)


def build_level2_embed(embed: dict, button: dict) -> discord.Embed:
    return build_private_embed(
        button.get("level2_title") or None,
        button.get("level2_description") or "",
        button.get("level2_color") if button.get("level2_color") is not None else embed.get("color"),
        button.get("level2_footer"),
    )


def build_level3_embed(embed: dict, option: dict) -> discord.Embed:
    return build_private_embed(
        option.get("level3_title") or None,
        option.get("level3_description") or "",
        option.get("level3_color") if option.get("level3_color") is not None else embed.get("color"),
        option.get("level3_footer"),
    )


def build_plan_embed(
    embed: dict,
    plan: dict,
    *,
    ticket_text: str,
    selected_by: int | None = None,
    footer: str | None = None,
) -> discord.Embed:
    if "embed_title" in plan:
        raw_title = plan.get("embed_title")
        if raw_title is None:
            raw_title = plan.get("name")
    else:
        raw_title = plan.get("name")
    result = discord.Embed(
        title=raw_title or None,
        description=plan.get("description") or None,
        color=_color(plan.get("color") if plan.get("color") is not None else embed.get("color")),
    )
    if plan.get("price"):
        result.add_field(name=PLAN_FIELD_NAMES["price"], value=plan["price"], inline=True)
    for key in ("ram", "cpu", "storage", "ddos", "location"):
        if plan.get(key):
            result.add_field(name=PLAN_FIELD_NAMES[key], value=plan[key], inline=True)
    if plan.get("features"):
        formatted = format_features(plan.get("features"))
        if formatted:
            result.add_field(name=PLAN_FIELD_NAMES["features"], value=formatted[:1024], inline=False)
    if selected_by:
        result.add_field(name=PLAN_FIELD_NAMES["selected_by"], value=f"<@{selected_by}>", inline=False)
    result.add_field(name=PLAN_FIELD_NAMES["ticket"], value=ticket_text, inline=False)
    if footer:
        result.set_footer(text=footer)
    return ui.decorate_embed(result)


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


def _view(buttons: list[discord.ui.Button]) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for index, button in enumerate(buttons[:25]):
        button.row = index // 5
        view.add_item(button)
    return view


def build_main_view(embed: dict, buttons: list[dict], mode: str) -> discord.ui.View:
    return _view([
        _menu_button(
            button.get("label") or "Button",
            main_button_id(mode, embed["id"], button["id"]),
            button.get("emoji"),
            button.get("style", DEFAULTS["MAIN_STYLE"]),
        )
        for button in buttons
    ])


def build_level2_view(embed: dict, button: dict, options: list[dict], mode: str) -> discord.ui.View:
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
    return _view(buttons)


def build_level3_view(embed: dict, button: dict, option: dict, plans: list[dict], mode: str) -> discord.ui.View:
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
    return _view(buttons)


def build_level4_view(
    embed: dict,
    guild_id: int,
    button: dict,
    option: dict,
    mode: str,
    *,
    ticket_channel_id: int | None = None,
) -> discord.ui.View:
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
    return _view(buttons)
