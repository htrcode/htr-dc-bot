from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from cogs.moderation import _friendly_error
from utils import embed_builders, embed_publisher, embed_service, storage, ui
from utils.embed_config import (
    COLOR_NAMES,
    LIMITS,
    MENU_UNAVAILABLE,
    PREVIEW_NOTICE,
    STYLE_CHOICES,
    EmbedError,
    parse_custom_id,
    try_parse_positive_id,
)

log = logging.getLogger("bot.embed")

STYLE_CHOICE_LIST = [app_commands.Choice(name=name, value=value) for name, value in STYLE_CHOICES]
EDIT_SECTION_CHOICES = [
    app_commands.Choice(name="Main embed", value="main"),
    app_commands.Choice(name="Main button + Level 2", value="button"),
    app_commands.Choice(name="Option + Level 3", value="option"),
    app_commands.Choice(name="Machine/plan + details", value="machine"),
]

HELP_TEXT = "\n".join([
    "**One-command full menu:** `/embed-manage build` opens a private wizard for categories (main buttons), locations (Level 2 buttons) and machines/CPUs (Level 3 buttons) with USD and INR prices. It builds everything in one save. The menu is saved in the database, so `/embed-manage edit embed:...` can open it again and change only the parts you pick: main message, categories, locations or machines and prices. `/embed-manage discount embed:... percent:...` applies or removes a discount on selected categories, locations or CPU names and updates both USD and INR prices.",
    "",
    "**Interactive embed builder — quick workflow**",
    "1. `/embed create name description title color` — make the public main embed. Title is optional.",
    "2. `/embed button add embed label level2_description level2_title` — add a main button and its private Level 2 embed. Title is optional.",
    "3. `/embed option add embed button label description title` — add a button inside Level 2 and its private Level 3 embed. Title is optional.",
    "4. `/embed machine add embed button option name` — add a machine button inside Level 3. Repeat for each machine; every button opens its own private details. `/embed plan add` adds the same button and adds an optional price. The details title is optional (`title`, or `none` to hide).",
    "",
    "**Optional titles:** every embed title can be left empty or cleared with `none`. For a large heading, put `## Your heading` in the description instead. Title fields are small and do not support `##`.",
    "5. `/embed preview embed` — click through the whole flow privately. Nothing is sent to ticket channels in preview.",
    "6. `/embed publish embed channel` — post the public main embed.",
    "",
    "**Manage:** `/embed edit`, `/embed-edit` (one command to edit main content, button names and any level), "
    "`/embed button edit|remove`, `/embed option edit|remove`, "
    "`/embed machine edit|remove`, `/embed plan edit|remove`, `/embed ticket set|clear`, "
    "`/embed delete`, `/embed list`.",
    "",
    "**Colors:** color fields autocomplete with premium names such as midnight, sapphire, emerald, "
    "gold, crimson, violet, rose and platinum. Any 6-digit hex code also works. Every button, "
    "including Back buttons, uses Discord's four allowed colors: Blurple, Gray, Green and Red. "
    "Link buttons keep Discord's fixed link style.",
    "",
    "**Input tips:** use `\\n` for a new line. In edit commands, use `none` to clear an optional field.",
    f"**Limits:** {LIMITS['MAX_MAIN_BUTTONS']} main buttons; {LIMITS['MAX_OPTIONS_PER_BUTTON']} options per "
    f"button and {LIMITS['MAX_PLANS_PER_OPTION']} machine/plan buttons per option (the Back button uses "
    "one of Discord's 25 button slots).",
])


# ------------------------------------------------------------------ helpers

def _admin(func):
    func = app_commands.checks.has_permissions(administrator=True)(func)
    func = app_commands.guild_only()(func)
    return func


def _option_value(interaction: discord.Interaction, name: str):
    namespace = getattr(interaction, "namespace", None)
    if namespace is not None:
        value = getattr(namespace, name, None)
        if value is not None:
            return value

    def find(options: list[dict] | None):
        for option in options or []:
            if option.get("name") == name:
                return option.get("value")
            nested = option.get("options")
            if nested:
                found = find(nested)
                if found is not None:
                    return found
        return None

    return find((interaction.data or {}).get("options", []))


def _pick(items: list[dict] | None, raw: object) -> dict | None:
    wanted = try_parse_positive_id(raw)
    if wanted is None:
        return None
    return next((item for item in items or [] if item.get("id") == wanted), None)


def _button_missing(raw: object) -> EmbedError:
    return EmbedError(
        f'Button ID "{str(raw or "").strip()}" was not found in this embed. Pick one from autocomplete.'
    )


def _option_missing(raw: object) -> EmbedError:
    return EmbedError(
        f'Option ID "{str(raw or "").strip()}" was not found under that button. Pick one from autocomplete.'
    )


def _plan_missing(raw: object) -> EmbedError:
    return EmbedError(
        f'Plan ID "{str(raw or "").strip()}" was not found under that option. Pick one from autocomplete.'
    )


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _sync_note(result: str, embed_name: str) -> str:
    if result == "updated":
        return " The published message was updated in place."
    if result == "missing":
        return " The old published message no longer exists. Run `/embed publish` to post it again."
    if result == "error":
        return " I could not update the published message. Check my Send Messages permission there."
    return f" It is not published yet. Use `/embed publish embed:{embed_name} channel:#...`."


def _require_channel(channel: discord.TextChannel | None, guild: discord.Guild) -> discord.TextChannel | None:
    if channel is None:
        return None
    if getattr(channel, "guild", None) is not None and channel.guild.id != guild.id:
        raise EmbedError("Pick a channel from this server.")
    if not embed_publisher.is_sendable_text_channel(channel):
        raise EmbedError("Pick a normal text channel where I can send messages.")
    return channel


def _setup_warnings(embed: dict) -> list[str]:
    summary = embed_service.structure_summary(embed)
    warnings = []
    if summary["buttons_without_options"] > 0:
        warnings.append(f"{_plural(summary['buttons_without_options'], 'button')} without options")
    if summary["options_without_plans"] > 0:
        warnings.append(
            f"{_plural(summary['options_without_plans'], 'option')} without machine/plan buttons"
        )
    return warnings


# ------------------------------------------------------------------ autocomplete

async def embed_name_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    guild = interaction.guild
    if guild is None:
        return []
    query = (current or "").strip().lower()
    choices: list[app_commands.Choice[str]] = []
    for embed in await embed_service.list_embeds(guild.id):
        if query and query not in embed["name"].lower() and query not in (embed.get("title") or "").lower():
            continue
        label = f"{embed['name']} — {embed.get('title') or ''}"[:100]
        choices.append(app_commands.Choice(name=label, value=embed["name"]))
        if len(choices) >= 25:
            break
    return choices


async def color_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    query = (current or "").strip().lower().replace("#", "")
    choices: list[app_commands.Choice[str]] = []
    for name, value in COLOR_NAMES.items():
        hex_code = f"{value:06X}"
        if query and query not in name and query not in hex_code.lower():
            continue
        choices.append(app_commands.Choice(name=f"{name.title()} — #{hex_code}"[:100], value=name))
        if len(choices) >= 25:
            break
    return choices


async def button_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    guild = interaction.guild
    if guild is None:
        return []
    embed_name = _option_value(interaction, "embed")
    if not embed_name:
        return []
    embed = await embed_service.get_embed_by_name(guild.id, embed_name)
    if embed is None:
        return []
    query = (current or "").strip().lower()
    choices = []
    for button in embed.get("buttons", []):
        if query and query not in button["label"].lower() and not str(button["id"]).startswith(query):
            continue
        emoji = f"{button['emoji']} " if button.get("emoji") else ""
        label = f"{emoji}{button['label']} (ID {button['id']})"[:100]
        choices.append(app_commands.Choice(name=label, value=str(button["id"])))
        if len(choices) >= 25:
            break
    return choices


async def option_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    guild = interaction.guild
    if guild is None:
        return []
    embed_name = _option_value(interaction, "embed")
    if not embed_name:
        return []
    embed = await embed_service.get_embed_by_name(guild.id, embed_name)
    if embed is None:
        return []
    button = _pick(embed.get("buttons"), _option_value(interaction, "button"))
    if button is None:
        return []
    query = (current or "").strip().lower()
    choices = []
    for option in button.get("options", []):
        if query and query not in option["label"].lower() and not str(option["id"]).startswith(query):
            continue
        emoji = f"{option['emoji']} " if option.get("emoji") else ""
        label = f"{emoji}{option['label']} (ID {option['id']})"[:100]
        choices.append(app_commands.Choice(name=label, value=str(option["id"])))
        if len(choices) >= 25:
            break
    return choices


async def plan_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    guild = interaction.guild
    if guild is None:
        return []
    embed_name = _option_value(interaction, "embed")
    if not embed_name:
        return []
    embed = await embed_service.get_embed_by_name(guild.id, embed_name)
    if embed is None:
        return []
    button = _pick(embed.get("buttons"), _option_value(interaction, "button"))
    if button is None:
        return []
    option = _pick(button.get("options"), _option_value(interaction, "option"))
    if option is None:
        return []
    query = (current or "").strip().lower()
    choices = []
    for plan in option.get("plans", []):
        if query and query not in plan["name"].lower() and not str(plan["id"]).startswith(query):
            continue
        price = f" — {plan['price']}" if plan.get("price") else ""
        label = f"{plan['name']}{price} (ID {plan['id']})"[:100]
        choices.append(app_commands.Choice(name=label, value=str(plan["id"])))
        if len(choices) >= 25:
            break
    return choices


# ------------------------------------------------------------------ persistent buttons

class EmbedMenuButton(discord.ui.DynamicItem[discord.ui.Button], template=r"es:[1-4]:[LP]:[0-9]+:[0-9]+(?::(?:[0-9]+|back)){0,2}"):
    """Routes every dynamic menu button click to the current configuration."""

    def __init__(self, item: discord.ui.Button, parsed: dict, cog: "EmbedMenus") -> None:
        super().__init__(item)
        self.parsed = parsed
        self.cog = cog

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        parsed = parse_custom_id(item.custom_id)
        if parsed is None:
            raise ValueError(f"Invalid embed menu custom ID: {item.custom_id}")
        cog = interaction.client.get_cog("EmbedMenus")
        if not isinstance(cog, EmbedMenus):
            raise RuntimeError("EmbedMenus cog is not loaded")
        return cls(item, parsed, cog)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_menu_button(interaction, self.parsed)


# ------------------------------------------------------------------ cog

class EmbedMenus(commands.Cog):
    """Administrator-built multi-level embed menus with private navigation."""

    embed_group = app_commands.Group(
        name="embed",
        description="Build and manage interactive multi-level embed menus.",
        guild_only=True,
        default_permissions=discord.Permissions(administrator=True),
    )
    ticket_group = app_commands.Group(
        name="ticket",
        description="Set or clear the fallback ticket channel for an embed.",
        parent=embed_group,
    )
    button_group = app_commands.Group(
        name="button",
        description="Add, edit or remove main buttons and their Level 2 embeds.",
        parent=embed_group,
    )
    option_group = app_commands.Group(
        name="option",
        description="Add, edit or remove Level 2 option buttons and their Level 3 embeds.",
        parent=embed_group,
    )
    plan_group = app_commands.Group(
        name="plan",
        description="Add, edit or remove machine/plan buttons and their pricing and specifications.",
        parent=embed_group,
    )
    machine_group = app_commands.Group(
        name="machine",
        description="Add, edit or remove machine buttons shown inside Level 3.",
        parent=embed_group,
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _run(self, interaction: discord.Interaction, action) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
        except discord.HTTPException:
            return
        try:
            result = await action()
        except EmbedError as exc:
            result = ui.error("Embed setup error", str(exc))
        except discord.Forbidden:
            result = ui.error("Missing permissions", "I do not have permission to do that.")
        except discord.HTTPException as exc:
            log.warning("Embed command Discord error in guild %s: %s", interaction.guild_id, exc)
            result = ui.error(
                "Discord error",
                "Discord rejected that action. Check my channel permissions and try again.",
            )
        except Exception:
            log.exception("Embed command failed in guild %s", interaction.guild_id)
            result = ui.error("Something went wrong", "That command hit an unexpected error and has been logged.")
        try:
            await interaction.followup.send(**ui.card_kwargs(result), ephemeral=True)
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------ embed commands

    @embed_group.command(name="create", description="Create a new interactive embed.")
    @app_commands.describe(
        name="Unique name: letters, numbers, hyphens and underscores",
        title="Optional main embed title. Leave empty for no title; use ## in the description for a large heading.",
        description="Main embed description. Use \\n for a new line. Supports ## headings.",
        color="Hex code (#6D28D9) or color name (purple). Default: purple.",
        footer="Small footer text. Use \\n for a new line.",
        thumbnail="Optional thumbnail image URL",
        image="Optional large image URL",
        ticket_channel="Fallback ticket channel when a user has no open ticket",
    )
    @app_commands.autocomplete(color=color_autocomplete)
    @_admin
    async def embed_create(
        self,
        interaction: discord.Interaction,
        name: str,
        description: str,
        title: str | None = None,
        color: str | None = None,
        footer: str | None = None,
        thumbnail: str | None = None,
        image: str | None = None,
        ticket_channel: discord.TextChannel | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            channel = _require_channel(ticket_channel, guild)
            embed = await embed_service.create_embed(guild.id, {
                "name": name,
                "title": title,
                "description": description,
                "color": color,
                "footer": footer,
                "thumbnail": thumbnail,
                "image": image,
                "ticket_channel_id": channel.id if channel else None,
            })
            return ui.success(
                "Embed created",
                f"Created embed **{embed['name']}**.\n"
                f"Next: add a button with `/embed button add embed:{embed['name']} label:... "
                "level2_description:... level2_title:...`.\n"
                "Then add options and plans, run `/embed preview embed:"
                f"{embed['name']}`, and publish with `/embed publish embed:{embed['name']} channel:#...`.",
            )

        await self._run(interaction, action)

    @embed_group.command(name="edit", description="Edit an existing embed. Use none to clear an optional field.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        title="New main embed title, or none to clear it.",
        description="New description. Use \\n for a new line; use none to clear.",
        color="New hex code or color name",
        footer="New footer, or none to clear.",
        thumbnail="New thumbnail URL, or none to clear.",
        image="New image URL, or none to clear.",
        ticket_channel="Set the fallback ticket channel",
    )
    @app_commands.autocomplete(embed=embed_name_autocomplete, color=color_autocomplete)
    @_admin
    async def embed_edit(
        self,
        interaction: discord.Interaction,
        embed: str,
        title: str | None = None,
        description: str | None = None,
        color: str | None = None,
        footer: str | None = None,
        thumbnail: str | None = None,
        image: str | None = None,
        ticket_channel: discord.TextChannel | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            patch: dict = {}
            for field, value in (
                ("title", title),
                ("description", description),
                ("color", color),
                ("footer", footer),
                ("thumbnail", thumbnail),
                ("image", image),
            ):
                if value is not None:
                    patch[field] = value
            channel = _require_channel(ticket_channel, guild)
            if channel is not None:
                patch["ticket_channel_id"] = channel.id
            if not patch:
                raise EmbedError(
                    "Provide at least one field to change. To remove the ticket channel, use `/embed ticket clear`."
                )
            updated = await embed_service.update_embed(guild.id, current["id"], patch)
            sync = await embed_publisher.sync_published_embed(self.bot, guild, updated["id"])
            return ui.success(
                "Embed updated",
                f"Updated embed **{updated['name']}**.{_sync_note(sync, updated['name'])}",
            )

        await self._run(interaction, action)

    @app_commands.command(
        name="embed-edit",
        description="Edit any part of an embed, including button names, in one command.",
    )
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        section="Which part to edit",
        button="Main button (needed for button, option or machine)",
        option="Option under that main button",
        machine="Machine/plan under that option",
        label="New main or option button name",
        name="New machine/plan name (button text)",
        title="New title, or none to clear it (also hides a machine/plan details title). Use ## in description for a large heading.",
        description="New description. Use\\n for new lines; none clears on main/machine.",
        color="Color name or hex; none clears an optional color",
        footer="New footer, or none to clear.",
        thumbnail="Thumbnail URL, or none to clear.",
        image="Image URL, or none to clear.",
        emoji="New button emoji, or none to clear.",
        style="New button color",
        back_label="New Back button label",
        back_style="New Back color",
        price="New price, or none to clear.",
        ram="RAM, or none to clear.",
        cpu="CPU, or none to clear.",
        storage="Storage, or none to clear.",
        ddos="DDoS protection, or none to clear.",
        location="Server location, or none to clear.",
        features="Features, \\n between items; none clears.",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        machine=plan_autocomplete,
        color=color_autocomplete,
    )
    @app_commands.choices(
        section=EDIT_SECTION_CHOICES, style=STYLE_CHOICE_LIST, back_style=STYLE_CHOICE_LIST
    )
    @_admin
    async def embed_edit_all(
        self,
        interaction: discord.Interaction,
        embed: str,
        section: str,
        button: str | None = None,
        option: str | None = None,
        machine: str | None = None,
        label: str | None = None,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        color: str | None = None,
        footer: str | None = None,
        thumbnail: str | None = None,
        image: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        back_label: str | None = None,
        back_style: str | None = None,
        price: str | None = None,
        ram: str | None = None,
        cpu: str | None = None,
        storage: str | None = None,
        ddos: str | None = None,
        location: str | None = None,
        features: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            fields = {
                "label": label,
                "name": name,
                "title": title,
                "description": description,
                "color": color,
                "footer": footer,
                "thumbnail": thumbnail,
                "image": image,
                "emoji": emoji,
                "style": style,
                "back_label": back_label,
                "back_style": back_style,
                "price": price,
                "ram": ram,
                "cpu": cpu,
                "storage": storage,
                "ddos": ddos,
                "location": location,
                "features": features,
            }

            def reject(extra: dict[str, object], allowed: set[str], target: str) -> None:
                bad = [key for key in fields if key not in allowed and fields[key] is not None]
                bad += [key for key, value in extra.items() if value is not None]
                if bad:
                    names = ", ".join(f"`{key}`" for key in bad)
                    raise EmbedError(f"These fields do not apply to {target}: {names}.")

            key = str(section or "").strip().lower()

            if key == "main":
                reject(
                    {"button": button, "option": option, "machine": machine},
                    {"title", "description", "color", "footer", "thumbnail", "image"},
                    "the main embed",
                )
                patch = {
                    field: fields[field]
                    for field in ("title", "description", "color", "footer", "thumbnail", "image")
                    if fields[field] is not None
                }
                if not patch:
                    raise EmbedError("Provide at least one field to change.")
                updated = await embed_service.update_embed(guild.id, current["id"], patch)
                sync = await embed_publisher.sync_published_embed(self.bot, guild, updated["id"])
                return ui.success(
                    "Main embed updated",
                    f"Updated the main embed **{updated['name']}**."
                    f"{_sync_note(sync, updated['name'])}",
                )

            if key == "button":
                reject(
                    {"option": option, "machine": machine},
                    {"label", "emoji", "style", "title", "description", "color", "footer", "back_label", "back_style"},
                    "a main button",
                )
                if not button:
                    raise EmbedError("Pick a main button with `button` for this section.")
                target = _pick(current.get("buttons"), button)
                if target is None:
                    raise _button_missing(button)
                mapping = (
                    ("label", "label"),
                    ("emoji", "emoji"),
                    ("style", "style"),
                    ("title", "level2_title"),
                    ("description", "level2_description"),
                    ("color", "level2_color"),
                    ("footer", "level2_footer"),
                    ("back_label", "back_label"),
                    ("back_style", "back_style"),
                )
                patch = {dest: fields[src] for src, dest in mapping if fields[src] is not None}
                if not patch:
                    raise EmbedError("Provide at least one field to change.")
                updated = await embed_service.update_button(
                    guild.id, current["id"], target["id"], patch
                )
                sync = await embed_publisher.sync_published_embed(self.bot, guild, current["id"])
                return ui.success(
                    "Button updated",
                    f"Updated button **{updated['label']}** (ID {updated['id']}) and its Level 2 "
                    f"embed in **{current['name']}**.{_sync_note(sync, current['name'])}",
                )

            if key == "option":
                reject(
                    {"machine": machine},
                    {"label", "emoji", "style", "title", "description", "color", "footer", "back_label", "back_style"},
                    "an option button",
                )
                if not button:
                    raise EmbedError("Pick a main button with `button` for this section.")
                if not option:
                    raise EmbedError("Pick an option with `option` for this section.")
                button_obj = _pick(current.get("buttons"), button)
                if button_obj is None:
                    raise _button_missing(button)
                option_obj = _pick(button_obj.get("options"), option)
                if option_obj is None:
                    raise _option_missing(option)
                mapping = (
                    ("label", "label"),
                    ("emoji", "emoji"),
                    ("style", "style"),
                    ("title", "level3_title"),
                    ("description", "level3_description"),
                    ("color", "level3_color"),
                    ("footer", "level3_footer"),
                    ("back_label", "back_label"),
                    ("back_style", "back_style"),
                )
                patch = {dest: fields[src] for src, dest in mapping if fields[src] is not None}
                if not patch:
                    raise EmbedError("Provide at least one field to change.")
                updated = await embed_service.update_option(
                    guild.id, current["id"], button_obj["id"], option_obj["id"], patch
                )
                return ui.success(
                    "Option updated",
                    f"Updated option **{updated['label']}** (ID {updated['id']}) and its Level 3 "
                    f"embed under button **{button_obj['label']}** in **{current['name']}**. "
                    "The live menu updates immediately.",
                )

            if key == "machine":
                reject(
                    {},
                    {
                        "title", "name", "price", "ram", "cpu", "storage", "ddos", "location",
                        "features", "description", "emoji", "style", "color",
                    },
                    "a machine/plan",
                )
                if not button:
                    raise EmbedError("Pick a main button with `button` for this section.")
                if not option:
                    raise EmbedError("Pick an option with `option` for this section.")
                if not machine:
                    raise EmbedError("Pick a machine/plan with `machine` for this section.")
                button_obj = _pick(current.get("buttons"), button)
                if button_obj is None:
                    raise _button_missing(button)
                option_obj = _pick(button_obj.get("options"), option)
                if option_obj is None:
                    raise _option_missing(option)
                machine_obj = _pick(option_obj.get("plans"), machine)
                if machine_obj is None:
                    raise EmbedError(
                        f'Machine/plan ID "{str(machine or "").strip()}" was not found under '
                        "that option. Pick one from autocomplete."
                    )
                mapping = (
                    "name", "title", "price", "ram", "cpu", "storage", "ddos", "location",
                    "features", "description", "emoji", "style", "color",
                )
                patch = {
                    ("embed_title" if field == "title" else field): fields[field]
                    for field in mapping if fields[field] is not None
                }
                if not patch:
                    raise EmbedError("Provide at least one field to change.")
                updated = await embed_service.update_plan(
                    guild.id, current["id"], button_obj["id"], option_obj["id"],
                    machine_obj["id"], patch,
                )
                return ui.success(
                    "Machine/plan updated",
                    f"Updated **{updated['name']}** (ID {updated['id']}) under option "
                    f"**{option_obj['label']}** in **{current['name']}**. The live menu shows "
                    "the new details immediately.",
                )

            raise EmbedError("Pick a valid section from the choices.")

        await self._run(interaction, action)

    @embed_group.command(name="delete", description="Delete an embed, its menus and its published message.")
    @app_commands.describe(embed="Embed name (autocomplete)")
    @app_commands.autocomplete(embed=embed_name_autocomplete)
    @_admin
    async def embed_delete(self, interaction: discord.Interaction, embed: str) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            deleted = await embed_service.delete_embed(guild.id, current["id"])
            removed_message = await embed_publisher.delete_published_message(self.bot, guild, deleted)
            message = f"Deleted embed **{deleted['name']}** and all of its buttons, options and plans."
            if deleted.get("published_message_id"):
                message += (
                    " I also removed the published message."
                    if removed_message
                    else " I could not remove the published message; delete it in Discord if it is still there."
                )
            return ui.success("Embed deleted", message)

        await self._run(interaction, action)

    @embed_group.command(name="list", description="List saved embeds with button, option and plan counts.")
    @_admin
    async def embed_list(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            embeds = await embed_service.list_embeds(guild.id)
            if not embeds:
                return ui.info(
                    "No embeds yet",
                    "Start with `/embed create`, or run `/embed help` for the full workflow.",
                )
            blocks: list[str] = []
            shown = 0
            for embed in embeds:
                summary = embed_service.structure_summary(embed)
                published = (
                    f"<#{embed['published_channel_id']}>"
                    if embed.get("published_channel_id") else "not published"
                )
                ticket = (
                    f"<#{embed['ticket_channel_id']}>"
                    if embed.get("ticket_channel_id") else "not set"
                )
                block = "\n".join([
                    f"**{embed['name']}** — {embed.get('title') or ''}",
                    f"Buttons: {summary['buttons']} · Options: {summary['options']} · Plans: {summary['plans']}",
                    f"Published: {published} · Ticket channel: {ticket}",
                ])
                if blocks and len("\n\n".join(blocks + [block])) > 3900:
                    break
                blocks.append(block)
                shown += 1
            footer = (
                f"Showing {shown} of {len(embeds)}. Delete old embeds to shorten this list."
                if shown < len(embeds) else None
            )
            return ui.info(f"Interactive embeds ({len(embeds)})", "\n\n".join(blocks), footer=footer)

        await self._run(interaction, action)

    @embed_group.command(name="preview", description="Open a private, clickable preview of the menu.")
    @app_commands.describe(embed="Embed name (autocomplete)")
    @app_commands.autocomplete(embed=embed_name_autocomplete)
    @_admin
    async def embed_preview(self, interaction: discord.Interaction, embed: str) -> None:
        guild = interaction.guild
        assert guild is not None
        try:
            current = await embed_service.require_embed_by_name(guild.id, embed)
            buttons = current.get("buttons", [])
            if not buttons:
                await interaction.response.send_message(
                    embed=ui.warn(
                        "No buttons yet",
                        f"**{current['name']}** has no main buttons yet. Add one with "
                        f"`/embed button add embed:{current['name']} ...`, then preview again.",
                    ),
                    ephemeral=True,
                )
                return
            note = PREVIEW_NOTICE
            warnings = _setup_warnings(current)
            if warnings:
                note += f" Setup notes: {'; '.join(warnings)}."
            view = embed_builders.build_main_view(current, buttons, "P")
            await interaction.response.send_message(
                content=note,
                embed=embed_builders.build_main_embed(current),
                view=view,
                ephemeral=True,
            )
        except EmbedError as exc:
            try:
                await interaction.response.send_message(
                    embed=ui.error("Embed setup error", str(exc)), ephemeral=True
                )
            except discord.HTTPException:
                pass
        except discord.HTTPException as exc:
            log.warning("Embed preview failed in guild %s: %s", guild.id, exc)

    @embed_group.command(name="publish", description="Post the main embed in a channel, or update it there.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        channel="Channel where the public embed is posted",
    )
    @app_commands.autocomplete(embed=embed_name_autocomplete)
    @_admin
    async def embed_publish(
        self, interaction: discord.Interaction, embed: str, channel: discord.TextChannel
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            if not current.get("buttons"):
                raise EmbedError(
                    f"Add at least one main button before publishing. Use "
                    f"`/embed button add embed:{current['name']} ...`."
                )
            target = _require_channel(channel, guild)
            assert target is not None
            previous_channel_id = current.get("published_channel_id")
            result = await embed_publisher.publish_embed(self.bot, guild, current["id"], target)
            verb = "Updated" if result == "updated" else "Published"
            parts = [f"{verb} embed **{current['name']}** in {target.mention}."]
            if result == "posted" and previous_channel_id and previous_channel_id != target.id:
                parts.append(
                    f"The older post in <#{previous_channel_id}> was left in place. Its buttons still "
                    "open this menu, but future live edits update only the new post."
                )
            warnings = _setup_warnings(current)
            if warnings:
                parts.append(f"Setup note: {'; '.join(warnings)}.")
            return ui.success("Embed published", " ".join(parts))

        await self._run(interaction, action)

    @embed_group.command(name="help", description="Show the quick workflow for building an embed.")
    @_admin
    async def embed_help(self, interaction: discord.Interaction) -> None:
        async def action():
            return ui.info("Embed builder help", HELP_TEXT)

        await self._run(interaction, action)

    # ------------------------------------------------------------ ticket commands

    @ticket_group.command(name="set", description="Set the fallback ticket channel for an embed.")
    @app_commands.describe(embed="Embed name (autocomplete)", channel="Ticket channel")
    @app_commands.autocomplete(embed=embed_name_autocomplete)
    @_admin
    async def ticket_set(
        self, interaction: discord.Interaction, embed: str, channel: discord.TextChannel
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            target = _require_channel(channel, guild)
            assert target is not None
            await embed_service.update_embed(guild.id, current["id"], {"ticket_channel_id": target.id})
            return ui.success(
                "Ticket channel set",
                f"Fallback ticket channel for **{current['name']}** set to {target.mention}. "
                "It is used when a user has no open ticket of their own.",
            )

        await self._run(interaction, action)

    @ticket_group.command(name="clear", description="Remove the fallback ticket channel from an embed.")
    @app_commands.describe(embed="Embed name (autocomplete)")
    @app_commands.autocomplete(embed=embed_name_autocomplete)
    @_admin
    async def ticket_clear(self, interaction: discord.Interaction, embed: str) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            await embed_service.update_embed(guild.id, current["id"], {"ticket_channel_id": None})
            return ui.success(
                "Ticket channel cleared",
                f"Fallback ticket channel removed from **{current['name']}**. Users with no open "
                'ticket will see a clear "no ticket channel" message.',
            )

        await self._run(interaction, action)

    # ------------------------------------------------------------ button commands

    @button_group.command(name="add", description="Add a main button with its own private Level 2 embed.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        label="Text shown on the main button",
        level2_title="Optional Level 2 title. Leave empty for no title; use ## in description for a large heading.",
        level2_description="Level 2 description. Use \\n for a new line. Supports ## headings.",
        emoji="Optional button emoji (Unicode or <:name:id>)",
        style="Button style (default: Primary)",
        level2_color="Level 2 color, or none. Default: main embed color.",
        level2_footer="Optional Level 2 footer text.",
        back_label="Label for the Back button inside Level 2 (default: Back)",
        back_style="Level 2 Back color (default: Gray)",
    )
    @app_commands.autocomplete(embed=embed_name_autocomplete, level2_color=color_autocomplete)
    @app_commands.choices(style=STYLE_CHOICE_LIST, back_style=STYLE_CHOICE_LIST)
    @_admin
    async def button_add(
        self,
        interaction: discord.Interaction,
        embed: str,
        label: str,
        level2_description: str,
        level2_title: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        level2_color: str | None = None,
        level2_footer: str | None = None,
        back_label: str | None = None,
        back_style: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button = await embed_service.add_button(guild.id, current["id"], {
                "label": label,
                "emoji": emoji,
                "style": style,
                "level2_title": level2_title,
                "level2_description": level2_description,
                "level2_color": level2_color,
                "level2_footer": level2_footer,
                "back_label": back_label,
                "back_style": back_style,
            })
            sync = await embed_publisher.sync_published_embed(self.bot, guild, current["id"])
            return ui.success(
                "Button added",
                f"Added button **{button['label']}** (ID {button['id']}) to **{current['name']}**. "
                f"Add options with `/embed option add embed:{current['name']} button:{button['id']} "
                f"label:... description:... title:...`.{_sync_note(sync, current['name'])}",
            )

        await self._run(interaction, action)

    @button_group.command(name="edit", description="Rename, restyle or edit a main button and its Level 2 embed.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        label="New main button text",
        emoji="New emoji, or none to clear.",
        style="New button style",
        level2_title="New Level 2 title, or none to clear it.",
        level2_description="New Level 2 description. Use \\n for a new line.",
        level2_color="New Level 2 color, or none to use the main color.",
        level2_footer="New Level 2 footer, or none to clear.",
        back_label="New Back button label",
        back_style="Level 2 Back color",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete, button=button_autocomplete, level2_color=color_autocomplete
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST, back_style=STYLE_CHOICE_LIST)
    @_admin
    async def button_edit(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        label: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        level2_title: str | None = None,
        level2_description: str | None = None,
        level2_color: str | None = None,
        level2_footer: str | None = None,
        back_label: str | None = None,
        back_style: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            target = _pick(current.get("buttons"), button)
            if target is None:
                raise _button_missing(button)
            patch: dict = {}
            for field, value in (
                ("label", label),
                ("emoji", emoji),
                ("style", style),
                ("level2_title", level2_title),
                ("level2_description", level2_description),
                ("level2_color", level2_color),
                ("level2_footer", level2_footer),
                ("back_label", back_label),
                ("back_style", back_style),
            ):
                if value is not None:
                    patch[field] = value
            updated = await embed_service.update_button(guild.id, current["id"], target["id"], patch)
            sync = await embed_publisher.sync_published_embed(self.bot, guild, current["id"])
            return ui.success(
                "Button updated",
                f"Updated button **{updated['label']}** (ID {updated['id']}) in **{current['name']}**."
                f"{_sync_note(sync, current['name'])}",
            )

        await self._run(interaction, action)

    @button_group.command(name="remove", description="Remove a main button and all of its options and plans.")
    @app_commands.describe(embed="Embed name (autocomplete)", button="Main button (autocomplete)")
    @app_commands.autocomplete(embed=embed_name_autocomplete, button=button_autocomplete)
    @_admin
    async def button_remove(self, interaction: discord.Interaction, embed: str, button: str) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            target = _pick(current.get("buttons"), button)
            if target is None:
                raise _button_missing(button)
            result = await embed_service.delete_button(guild.id, current["id"], target["id"])
            sync = await embed_publisher.sync_published_embed(self.bot, guild, current["id"])
            nested = ""
            if result["removed_options"] > 0 or result["removed_plans"] > 0:
                nested = (
                    f" It also removed {_plural(result['removed_options'], 'option')} and "
                    f"{_plural(result['removed_plans'], 'plan')}."
                )
            removed = result["button"]
            return ui.success(
                "Button removed",
                f"Removed button **{removed['label']}** (ID {removed['id']}) from **{current['name']}**."
                f"{nested}{_sync_note(sync, current['name'])}",
            )

        await self._run(interaction, action)

    # ------------------------------------------------------------ option commands

    @option_group.command(name="add", description="Add an option button under a main button, with a Level 3 embed.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        label="Text shown on the option button",
        title="Optional Level 3 title. Leave empty for no title; use ## in description for a large heading.",
        description="Level 3 description. Use \\n for a new line. Supports ## headings.",
        emoji="Optional option button emoji",
        style="Option button style (default: Primary)",
        color="Level 3 color, or none. Default: main embed color.",
        footer="Optional Level 3 footer text.",
        back_label="Back button label for Level 3 and Level 4 (default: Back)",
        back_style="Level 3/4 Back color (default: Gray)",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete, button=button_autocomplete, color=color_autocomplete
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST, back_style=STYLE_CHOICE_LIST)
    @_admin
    async def option_add(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        label: str,
        description: str,
        title: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        color: str | None = None,
        footer: str | None = None,
        back_label: str | None = None,
        back_style: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option = await embed_service.add_option(guild.id, current["id"], button_obj["id"], {
                "label": label,
                "emoji": emoji,
                "style": style,
                "level3_title": title,
                "level3_description": description,
                "level3_color": color,
                "level3_footer": footer,
                "back_label": back_label,
                "back_style": back_style,
            })
            return ui.success(
                "Option added",
                f"Added option **{option['label']}** (ID {option['id']}) under button "
                f"**{button_obj['label']}** (ID {button_obj['id']}) in **{current['name']}**. "
                f"Add machine buttons to its third embed with `/embed machine add "
                f"embed:{current['name']} button:{button_obj['id']} option:{option['id']} name:...`. "
                "The live menu updates immediately.",
            )

        await self._run(interaction, action)

    @option_group.command(name="edit", description="Rename, restyle or edit an option button and its Level 3 embed.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        label="New option button text",
        emoji="New emoji, or none to clear.",
        style="New button style",
        title="New Level 3 title, or none to clear it.",
        description="New Level 3 description. Use \\n for a new line.",
        color="New Level 3 color, or none to use the main color.",
        footer="New Level 3 footer, or none to clear.",
        back_label="New Back button label",
        back_style="New Back color",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        color=color_autocomplete,
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST, back_style=STYLE_CHOICE_LIST)
    @_admin
    async def option_edit(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        option: str,
        label: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        title: str | None = None,
        description: str | None = None,
        color: str | None = None,
        footer: str | None = None,
        back_label: str | None = None,
        back_style: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            patch: dict = {}
            for field, value in (
                ("label", label),
                ("emoji", emoji),
                ("style", style),
                ("level3_title", title),
                ("level3_description", description),
                ("level3_color", color),
                ("level3_footer", footer),
                ("back_label", back_label),
                ("back_style", back_style),
            ):
                if value is not None:
                    patch[field] = value
            updated = await embed_service.update_option(
                guild.id, current["id"], button_obj["id"], option_obj["id"], patch
            )
            return ui.success(
                "Option updated",
                f"Updated option **{updated['label']}** (ID {updated['id']}) under button "
                f"**{button_obj['label']}** in **{current['name']}**. The live menu updates immediately.",
            )

        await self._run(interaction, action)

    @option_group.command(name="remove", description="Remove an option button and all of its plans.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
    )
    @_admin
    async def option_remove(
        self, interaction: discord.Interaction, embed: str, button: str, option: str
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            result = await embed_service.delete_option(
                guild.id, current["id"], button_obj["id"], option_obj["id"]
            )
            nested = (
                f" It also removed {_plural(result['removed_plans'], 'plan')}."
                if result["removed_plans"] > 0 else ""
            )
            removed = result["option"]
            return ui.success(
                "Option removed",
                f"Removed option **{removed['label']}** (ID {removed['id']}) from button "
                f"**{button_obj['label']}** in **{current['name']}**.{nested} "
                "The live menu updates immediately.",
            )

        await self._run(interaction, action)

    # ------------------------------------------------------------ plan commands

    @plan_group.command(name="add", description="Add a machine/plan button on Level 3 with its own details response.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        name="Plan or machine name",
        price="Optional monthly price text, e.g. $9.99/mo",
        ram="RAM specification",
        cpu="CPU specification",
        storage="Storage specification",
        ddos="DDoS protection specification",
        location="Server location",
        features="Additional features. Use \\n between items.",
        description="Custom description. Use \\n for a new line.",
        emoji="Optional button emoji",
        style="Button color (default: Green)",
        color="Details color: name or hex",
        title="Optional details title. Leave empty to use the plan name; use none to hide it.",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        color=color_autocomplete,
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST)
    @_admin
    async def plan_add(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        option: str,
        name: str,
        price: str | None = None,
        ram: str | None = None,
        cpu: str | None = None,
        storage: str | None = None,
        ddos: str | None = None,
        location: str | None = None,
        features: str | None = None,
        description: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        color: str | None = None,
        title: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            plan = await embed_service.add_plan(
                guild.id, current["id"], button_obj["id"], option_obj["id"], {
                    "name": name,
                    "embed_title": title,
                    "price": price,
                    "ram": ram,
                    "cpu": cpu,
                    "storage": storage,
                    "ddos": ddos,
                    "location": location,
                    "features": features,
                    "description": description,
                    "emoji": emoji,
                    "style": style,
                    "color": color,
                },
            )
            return ui.success(
                "Plan button added",
                f"Added **{plan['name']}** (ID {plan['id']}) as a button on the third (Level 3) embed "
                f"for option **{option_obj['label']}** (ID {option_obj['id']}) in **{current['name']}**. "
                "It appears immediately. Add more buttons for other machines with the same command, "
                f"or edit this one with `/embed plan edit embed:{current['name']} "
                f"button:{button_obj['id']} option:{option_obj['id']} plan:{plan['id']} ...`.",
            )

        await self._run(interaction, action)

    @plan_group.command(name="edit", description="Edit a machine/plan button. Use none to clear an optional field.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        plan="Machine/plan under the selected option (autocomplete)",
        name="New machine/plan name",
        price="New monthly price text, or none to clear",
        ram="RAM, or none to clear.",
        cpu="CPU, or none to clear.",
        storage="Storage, or none to clear.",
        ddos="DDoS protection, or none to clear.",
        location="Server location, or none to clear.",
        features="Features. Use \\n between items; none clears.",
        description="Custom description, or none to clear.",
        emoji="New emoji, or none to clear.",
        style="New button color",
        color="New details color, or none",
        title="New details title, or none to hide it. Empty default uses the plan name.",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        plan=plan_autocomplete,
        color=color_autocomplete,
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST)
    @_admin
    async def plan_edit(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        option: str,
        plan: str,
        name: str | None = None,
        price: str | None = None,
        ram: str | None = None,
        cpu: str | None = None,
        storage: str | None = None,
        ddos: str | None = None,
        location: str | None = None,
        features: str | None = None,
        description: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        color: str | None = None,
        title: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            plan_obj = _pick(option_obj.get("plans"), plan)
            if plan_obj is None:
                raise _plan_missing(plan)
            patch: dict = {}
            for field, value in (
                ("name", name),
                ("embed_title", title),
                ("price", price),
                ("ram", ram),
                ("cpu", cpu),
                ("storage", storage),
                ("ddos", ddos),
                ("location", location),
                ("features", features),
                ("description", description),
                ("emoji", emoji),
                ("style", style),
                ("color", color),
            ):
                if value is not None:
                    patch[field] = value
            updated = await embed_service.update_plan(
                guild.id, current["id"], button_obj["id"], option_obj["id"], plan_obj["id"], patch
            )
            return ui.success(
                "Plan updated",
                f"Updated plan **{updated['name']}** (ID {updated['id']}) under option "
                f"**{option_obj['label']}** in **{current['name']}**. The live menu shows the new "
                "details immediately.",
            )

        await self._run(interaction, action)

    @plan_group.command(name="remove", description="Remove a machine/plan button from an option.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        plan="Plan under the selected option (autocomplete)",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        plan=plan_autocomplete,
    )
    @_admin
    async def plan_remove(
        self, interaction: discord.Interaction, embed: str, button: str, option: str, plan: str
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            plan_obj = _pick(option_obj.get("plans"), plan)
            if plan_obj is None:
                raise _plan_missing(plan)
            removed = await embed_service.delete_plan(
                guild.id, current["id"], button_obj["id"], option_obj["id"], plan_obj["id"]
            )
            return ui.success(
                "Plan removed",
                f"Removed plan **{removed['name']}** (ID {removed['id']}) from option "
                f"**{option_obj['label']}** in **{current['name']}**. The live menu updates immediately.",
            )

        await self._run(interaction, action)

    # ------------------------------------------------------------ machine commands

    @machine_group.command(
        name="add", description="Add a machine button to the third (Level 3) embed."
    )
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        name="Machine name (button text)",
        price="Optional price text, e.g. $9.99/mo",
        ram="RAM specification",
        cpu="CPU specification",
        storage="Storage specification",
        ddos="DDoS protection specification",
        location="Server location",
        features="Additional machine features. Use \\n between items.",
        description="Machine description. Use \\n for a new line.",
        emoji="Optional button emoji",
        style="Button color (default: Green)",
        color="Details color: name or hex",
        title="Optional details title. Leave empty to use the machine name; use none to hide it.",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        color=color_autocomplete,
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST)
    @_admin
    async def machine_add(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        option: str,
        name: str,
        price: str | None = None,
        ram: str | None = None,
        cpu: str | None = None,
        storage: str | None = None,
        ddos: str | None = None,
        location: str | None = None,
        features: str | None = None,
        description: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        color: str | None = None,
        title: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            machine = await embed_service.add_plan(
                guild.id, current["id"], button_obj["id"], option_obj["id"], {
                    "name": name,
                    "embed_title": title,
                    "price": price,
                    "ram": ram,
                    "cpu": cpu,
                    "storage": storage,
                    "ddos": ddos,
                    "location": location,
                    "features": features,
                    "description": description,
                    "emoji": emoji,
                    "style": style,
                    "color": color,
                },
            )
            return ui.success(
                "Machine button added",
                f"Added **{machine['name']}** (ID {machine['id']}) as a button on the third "
                f"(Level 3) embed for option **{option_obj['label']}** (ID {option_obj['id']}) "
                f"in **{current['name']}**. It appears immediately. Repeat `/embed machine add` "
                "for every other machine, or use `/embed machine edit` to change its specs.",
            )

        await self._run(interaction, action)

    @machine_group.command(
        name="edit", description="Edit a machine button and its private details. Use none to clear."
    )
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        machine="Machine button under the selected option (autocomplete)",
        name="New machine name",
        price="New price text, or none to clear",
        ram="RAM, or none to clear.",
        cpu="CPU, or none to clear.",
        storage="Storage, or none to clear.",
        ddos="DDoS protection, or none to clear.",
        location="Server location, or none to clear.",
        features="Features. Use \\n between items; none clears.",
        description="Machine description, or none to clear.",
        emoji="New emoji, or none to clear.",
        style="New button color",
        color="New details color, or none",
        title="New details title, or none to hide it. Empty default uses the machine name.",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        machine=plan_autocomplete,
        color=color_autocomplete,
    )
    @app_commands.choices(style=STYLE_CHOICE_LIST)
    @_admin
    async def machine_edit(
        self,
        interaction: discord.Interaction,
        embed: str,
        button: str,
        option: str,
        machine: str,
        name: str | None = None,
        price: str | None = None,
        ram: str | None = None,
        cpu: str | None = None,
        storage: str | None = None,
        ddos: str | None = None,
        location: str | None = None,
        features: str | None = None,
        description: str | None = None,
        emoji: str | None = None,
        style: str | None = None,
        color: str | None = None,
        title: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            machine_obj = _pick(option_obj.get("plans"), machine)
            if machine_obj is None:
                raise EmbedError(
                    f'Machine ID "{str(machine or "").strip()}" was not found under that option. '
                    "Pick one from autocomplete."
                )
            patch: dict = {}
            for field, value in (
                ("name", name),
                ("embed_title", title),
                ("price", price),
                ("ram", ram),
                ("cpu", cpu),
                ("storage", storage),
                ("ddos", ddos),
                ("location", location),
                ("features", features),
                ("description", description),
                ("emoji", emoji),
                ("style", style),
                ("color", color),
            ):
                if value is not None:
                    patch[field] = value
            if not patch:
                raise EmbedError("Provide at least one field to change.")
            updated = await embed_service.update_plan(
                guild.id, current["id"], button_obj["id"], option_obj["id"], machine_obj["id"], patch
            )
            return ui.success(
                "Machine button updated",
                f"Updated **{updated['name']}** (ID {updated['id']}) on the third (Level 3) embed "
                f"for option **{option_obj['label']}** in **{current['name']}**. "
                "The live menu shows the new details immediately.",
            )

        await self._run(interaction, action)

    @machine_group.command(name="remove", description="Remove a machine button from the third (Level 3) embed.")
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        button="Main button (autocomplete)",
        option="Option button (autocomplete)",
        machine="Machine button under the selected option (autocomplete)",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        button=button_autocomplete,
        option=option_autocomplete,
        machine=plan_autocomplete,
    )
    @_admin
    async def machine_remove(
        self, interaction: discord.Interaction, embed: str, button: str, option: str, machine: str
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            button_obj = _pick(current.get("buttons"), button)
            if button_obj is None:
                raise _button_missing(button)
            option_obj = _pick(button_obj.get("options"), option)
            if option_obj is None:
                raise _option_missing(option)
            machine_obj = _pick(option_obj.get("plans"), machine)
            if machine_obj is None:
                raise EmbedError(
                    f'Machine ID "{str(machine or "").strip()}" was not found under that option. '
                    "Pick one from autocomplete."
                )
            removed = await embed_service.delete_plan(
                guild.id, current["id"], button_obj["id"], option_obj["id"], machine_obj["id"]
            )
            return ui.success(
                "Machine button removed",
                f"Removed **{removed['name']}** (ID {removed['id']}) from the third (Level 3) "
                f"embed for option **{option_obj['label']}** in **{current['name']}**. "
                "The live menu updates immediately.",
            )

        await self._run(interaction, action)

    # ------------------------------------------------------------ ticket lookup

    async def _find_open_ticket_channel(self, guild: discord.Guild, user_id: int):
        """Return the newest open ticket channel for this user, if any."""
        try:
            state = await storage.read_guild_state(guild.id)
        except Exception:
            log.exception("Could not read ticket state for guild %s", guild.id)
            return None
        best = None
        for channel_id, ticket in state.get("tickets", {}).items():
            if not isinstance(ticket, dict):
                continue
            if ticket.get("opener") != user_id or ticket.get("status") != "open":
                continue
            if not str(channel_id).isdigit():
                continue
            if best is None or str(ticket.get("created_at") or "") >= str(best[1].get("created_at") or ""):
                best = (channel_id, ticket)
        if best is None:
            return None
        channel = await embed_publisher._find_channel(self.bot, guild, best[0])
        return channel if embed_publisher.is_sendable_text_channel(channel) else None

    async def _resolve_ticket_channel(
        self, guild: discord.Guild, user_id: int, configured_channel_id: int | None
    ):
        personal = await self._find_open_ticket_channel(guild, user_id)
        if personal is not None:
            return personal, "ticket"
        if configured_channel_id:
            channel = await embed_publisher._find_channel(self.bot, guild, configured_channel_id)
            if embed_publisher.is_sendable_text_channel(channel):
                return channel, "configured"
        return None, "none"

    # ------------------------------------------------------------ button handling

    async def _menu_error(self, interaction: discord.Interaction, message: str) -> None:
        embed = ui.error("Menu error", message)
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(content=None, embed=embed, view=None)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            pass

    async def _navigation_payload(self, guild: discord.Guild, parsed: dict):
        embed = await embed_service.get_embed_by_id(guild.id, parsed["embed_id"])
        if embed is None:
            raise EmbedError(MENU_UNAVAILABLE)
        button = _pick(embed.get("buttons"), parsed["button_id"])
        if button is None:
            raise EmbedError(MENU_UNAVAILABLE)
        mode = parsed["mode"]
        kind = parsed["type"]

        if kind == "backToLevel1":
            return (
                embed_builders.build_main_embed(embed),
                embed_builders.build_main_view(embed, embed.get("buttons", []), mode),
            )
        if kind == "backToLevel2":
            options = button.get("options", [])
            return (
                embed_builders.build_level2_embed(embed, button),
                embed_builders.build_level2_view(embed, button, options, mode),
            )
        option = _pick(button.get("options"), parsed.get("option_id"))
        if option is None:
            raise EmbedError(MENU_UNAVAILABLE)
        plans = option.get("plans", [])
        return (
            embed_builders.build_level3_embed(embed, option),
            embed_builders.build_level3_view(embed, button, option, plans, mode),
        )

    async def handle_menu_button(self, interaction: discord.Interaction, parsed: dict) -> None:
        guild = interaction.guild
        if guild is None:
            return
        mode = parsed["mode"]
        preview = mode == "P"
        note = PREVIEW_NOTICE if preview else None
        kind = parsed["type"]

        try:
            if kind == "main":
                embed = await embed_service.get_embed_by_id(guild.id, parsed["embed_id"])
                if embed is None:
                    raise EmbedError(MENU_UNAVAILABLE)
                button = _pick(embed.get("buttons"), parsed["button_id"])
                if button is None:
                    raise EmbedError(MENU_UNAVAILABLE)
                kwargs: dict = {
                    "embed": embed_builders.build_level2_embed(embed, button),
                    "view": embed_builders.build_level2_view(
                        embed, button, button.get("options", []), mode
                    ),
                    "ephemeral": True,
                }
                if preview:
                    kwargs["content"] = note
                await interaction.response.send_message(**kwargs)
                return

            if kind in ("backToLevel1", "option", "backToLevel2", "backToLevel3"):
                discord_embed, view = await self._navigation_payload(guild, parsed)
                await interaction.response.edit_message(content=note, embed=discord_embed, view=view)
                return

            if kind != "plan":
                raise EmbedError(MENU_UNAVAILABLE)

            # Acknowledge first: ticket delivery can take longer than Discord's
            # 3-second response window.
            try:
                await interaction.response.defer()
            except discord.NotFound:
                return

            embed = await embed_service.get_embed_by_id(guild.id, parsed["embed_id"])
            if embed is None:
                raise EmbedError(MENU_UNAVAILABLE)
            button = _pick(embed.get("buttons"), parsed["button_id"])
            if button is None:
                raise EmbedError(MENU_UNAVAILABLE)
            option = _pick(button.get("options"), parsed.get("option_id"))
            if option is None:
                raise EmbedError(MENU_UNAVAILABLE)
            plan = _pick(option.get("plans"), parsed.get("plan_id"))
            if plan is None:
                raise EmbedError(MENU_UNAVAILABLE)

            channel, source = await self._resolve_ticket_channel(
                guild, interaction.user.id, embed.get("ticket_channel_id")
            )
            if channel is None:
                ticket_text = (
                    "No ticket channel was found. Open a ticket, then select this plan again, "
                    "or contact our staff team."
                )
            elif preview:
                kind_text = (
                    "your open ticket" if source == "ticket" else "the configured ticket channel"
                )
                ticket_text = (
                    f"Preview: your plan details would be sent to {channel.mention} ({kind_text}). "
                    "Nothing was sent."
                )
            else:
                sent = True
                try:
                    ticket_embed = embed_builders.build_plan_embed(
                        embed,
                        plan,
                        ticket_text=channel.mention,
                        selected_by=interaction.user.id,
                        footer=embed.get("footer"),
                    )
                    await channel.send(embed=ticket_embed, allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException as exc:
                    sent = False
                    log.warning(
                        "Could not send plan %s to ticket channel %s in guild %s: %s",
                        plan.get("id"), getattr(channel, "id", "?"), guild.id, exc,
                    )
                mention = channel.mention
                if not sent:
                    prefix = "Your open ticket" if source == "ticket" else "Configured ticket channel"
                    ticket_text = (
                        f"{prefix}: {mention}\nI could not send your plan there. "
                        "Open the channel and share this plan with staff."
                    )
                elif source == "ticket":
                    ticket_text = f"Your open ticket: {mention}\nYour plan details were sent there."
                else:
                    ticket_text = (
                        f"No open ticket was found, so your plan details were sent to {mention} "
                        "(the configured ticket channel)."
                    )

            discord_embed = embed_builders.build_plan_embed(
                embed, plan, ticket_text=ticket_text, footer=embed.get("footer")
            )
            view = embed_builders.build_level4_view(
                embed,
                guild.id,
                button,
                option,
                mode,
                ticket_channel_id=channel.id if channel is not None else None,
            )
            await interaction.edit_original_response(content=note, embed=discord_embed, view=view)

        except EmbedError as exc:
            await self._menu_error(interaction, str(exc))
        except discord.NotFound as exc:
            if getattr(exc, "code", None) == 10062 or getattr(exc, "status", None) == 404:
                log.warning(
                    "Embed menu interaction expired before it could respond (custom_id=%s)",
                    interaction.data.get("custom_id") if interaction.data else None,
                )
            else:
                log.exception("Embed menu interaction error")
        except discord.HTTPException as exc:
            if getattr(exc, "code", None) == 40060:
                log.warning("Embed menu interaction was already acknowledged (custom_id=%s)", parsed)
                return
            log.exception("Embed menu button handler failed for %s", parsed)
            await self._menu_error(interaction, "Something went wrong while opening this menu. Please try again.")
        except Exception:
            log.exception("Embed menu button handler failed for %s", parsed)
            await self._menu_error(interaction, "Something went wrong while opening this menu. Please try again.")

    # ------------------------------------------------------------ errors

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        embed = _friendly_error(error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    cog = EmbedMenus(bot)
    await bot.add_cog(cog)
    bot.add_dynamic_items(EmbedMenuButton)
