"""One-command quick builder and USD/INR discount tools for /embed menus."""
from __future__ import annotations

import logging
import time
import uuid
from decimal import Decimal

import discord
from discord import app_commands
from discord.ext import commands

from cogs.embed import _option_value, embed_name_autocomplete
from cogs.moderation import _friendly_error
from utils import embed_quick, embed_service, ui
from utils.embed_config import (
    LIMITS,
    EmbedError,
    assert_embed_total,
    normalize_embed_name,
    normalize_optional_line,
    normalize_optional_paragraph,
    normalize_paragraph,
)

log = logging.getLogger("bot.embed_manage")

DRAFT_MAX_AGE_SECONDS = 6 * 60 * 60
MODAL_TEXT_LIMIT = 3800


def _admin(func):
    func = app_commands.checks.has_permissions(administrator=True)(func)
    func = app_commands.guild_only()(func)
    return func


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


class BuilderButton(discord.ui.Button):
    def __init__(self, label: str, style: discord.ButtonStyle, action, key: tuple[int, int]) -> None:
        super().__init__(
            label=label,
            style=style,
            custom_id=f"quickbuild:{uuid.uuid4().hex[:24]}",
        )
        self._action = action
        self._key = key

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._action(interaction, self._key)


class MainModal(discord.ui.Modal, title="Quick build — Main embed"):
    def __init__(self, cog: "EmbedManage", guild_id: int, user_id: int, ticket_channel_id: int | None) -> None:
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        self.ticket_channel_id = ticket_channel_id
        self.name_input = discord.ui.TextInput(
            label="Menu name (letters, numbers, _ -)",
            placeholder="hosting-menu",
            style=discord.TextStyle.short,
            max_length=LIMITS["EMBED_NAME"],
            required=True,
        )
        self.title_input = discord.ui.TextInput(
            label="Main title (optional)",
            placeholder="Leave empty for no title",
            style=discord.TextStyle.short,
            max_length=LIMITS["EMBED_TITLE"],
            required=False,
        )
        self.description_input = discord.ui.TextInput(
            label="Main description",
            placeholder="Short description about your machines and the Performance, Standard and Budget categories.",
            style=discord.TextStyle.paragraph,
            max_length=LIMITS["EMBED_DESCRIPTION"],
            required=True,
        )
        self.footer_input = discord.ui.TextInput(
            label="Main footer (optional)",
            style=discord.TextStyle.paragraph,
            max_length=LIMITS["EMBED_FOOTER"],
            required=False,
        )
        for item in (self.name_input, self.title_input, self.description_input, self.footer_input):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_main(
            interaction,
            guild_id=self.guild_id,
            user_id=self.user_id,
            ticket_channel_id=self.ticket_channel_id,
            name=str(self.name_input.value),
            title=str(self.title_input.value),
            description=str(self.description_input.value),
            footer=str(self.footer_input.value),
        )


class CategoriesModal(discord.ui.Modal, title="Quick build — Categories"):
    def __init__(self, cog: "EmbedManage", key: tuple[int, int], current: str) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.text_input = discord.ui.TextInput(
            label="Categories: Name | Level 2 description",
            placeholder="Performance | Choose a location below.\nStandard | Choose a location below.",
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=True,
            default=current or None,
        )
        self.add_item(self.text_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_categories(interaction, self.key, str(self.text_input.value))


class LocationsModal(discord.ui.Modal, title="Quick build — Locations"):
    def __init__(self, cog: "EmbedManage", key: tuple[int, int], current: str) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.text_input = discord.ui.TextInput(
            label="Locations: Name | Level 3 description",
            placeholder="India | Low latency servers in Mumbai.\nGermany | Fast EU routing.",
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=True,
            default=current or None,
        )
        self.add_item(self.text_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_locations(interaction, self.key, str(self.text_input.value))


class MachinesModal(discord.ui.Modal, title="Quick build — Machines"):
    def __init__(self, cog: "EmbedManage", key: tuple[int, int], current: str) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.text_input = discord.ui.TextInput(
            label="Machine lines (see guide on card)",
            placeholder="Performance | all | RYZEN 9 9950X | 18 | 1499",
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=False,
            default=current or None,
        )
        self.add_item(self.text_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_machines(interaction, self.key, str(self.text_input.value))


async def _discount_embed(interaction: discord.Interaction) -> dict | None:
    guild = interaction.guild
    if guild is None:
        return None
    embed_name = _option_value(interaction, "embed")
    if not embed_name:
        return None
    return await embed_service.get_embed_by_name(guild.id, embed_name)


async def discount_category_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    embed = await _discount_embed(interaction)
    if embed is None:
        return []
    query = (current or "").strip().lower()
    choices: list[app_commands.Choice[str]] = []
    seen: set[str] = set()
    for button in embed.get("buttons", []):
        label = str(button.get("label") or "")
        if not label or label.casefold() in seen:
            continue
        if query and query not in label.lower() and not str(button.get("id")).startswith(query):
            continue
        seen.add(label.casefold())
        choices.append(app_commands.Choice(name=f"{label} (ID {button.get('id')})"[:100], value=label))
        if len(choices) >= 25:
            break
    return choices


async def discount_location_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    embed = await _discount_embed(interaction)
    if embed is None:
        return []
    query = (current or "").strip().lower()
    choices: list[app_commands.Choice[str]] = []
    seen: set[str] = set()
    for button in embed.get("buttons", []):
        for option in button.get("options", []):
            label = str(option.get("label") or "")
            if not label or label.casefold() in seen:
                continue
            if query and query not in label.lower() and not str(option.get("id")).startswith(query):
                continue
            seen.add(label.casefold())
            choices.append(app_commands.Choice(name=f"{label} (ID {option.get('id')})"[:100], value=label))
            if len(choices) >= 25:
                break
        if len(choices) >= 25:
            break
    return choices


async def discount_cpu_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    embed = await _discount_embed(interaction)
    if embed is None:
        return []
    query = (current or "").strip().lower()
    choices: list[app_commands.Choice[str]] = []
    seen: set[str] = set()
    for button in embed.get("buttons", []):
        for option in button.get("options", []):
            for plan in option.get("plans", []):
                label = str(plan.get("name") or "")
                if not label or label.casefold() in seen:
                    continue
                if query and query not in label.lower() and not str(plan.get("id")).startswith(query):
                    continue
                seen.add(label.casefold())
                choices.append(app_commands.Choice(name=f"{label} (ID {plan.get('id')})"[:100], value=label))
                if len(choices) >= 25:
                    break
            if len(choices) >= 25:
                break
        if len(choices) >= 25:
            break
    return choices


class EmbedManage(commands.Cog):
    """Quick-build complete embed menus and manage USD/INR plan discounts."""

    manage_group = app_commands.Group(
        name="embed-manage",
        description="Quick-build a full menu and apply USD/INR plan discounts.",
        guild_only=True,
        default_permissions=discord.Permissions(administrator=True),
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._drafts: dict[tuple[int, int], dict] = {}

    def _cleanup_drafts(self) -> None:
        cutoff = time.time() - DRAFT_MAX_AGE_SECONDS
        for key, draft in list(self._drafts.items()):
            if float(draft.get("updated_at") or 0) < cutoff:
                self._drafts.pop(key, None)

    async def _run(self, interaction: discord.Interaction, action) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
        except discord.HTTPException:
            return
        try:
            view = await action()
        except EmbedError as exc:
            view = ui.error("Discount error", str(exc))
        except discord.Forbidden:
            view = ui.error("Missing permissions", "I do not have permission to do that.")
        except discord.HTTPException as exc:
            log.warning("Embed manage Discord error in guild %s: %s", interaction.guild_id, exc)
            view = ui.error(
                "Discord error",
                "Discord rejected that action. Check my channel permissions and try again.",
            )
        except Exception:
            log.exception("Embed manage command failed in guild %s", interaction.guild_id)
            view = ui.error("Something went wrong", "That command hit an unexpected error and has been logged.")
        try:
            await interaction.followup.send(view=view, ephemeral=True)
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------ quick build command

    @manage_group.command(
        name="build",
        description="Open one private wizard to build categories, locations, machines and prices.",
    )
    @app_commands.describe(
        ticket_channel="Optional fallback ticket channel for the Level 4 ticket link and delivery",
    )
    @_admin
    async def build(
        self,
        interaction: discord.Interaction,
        ticket_channel: discord.TextChannel | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        ticket_channel_id: int | None = None
        if ticket_channel is not None:
            if getattr(ticket_channel, "guild", None) is not None and ticket_channel.guild.id != guild.id:
                await interaction.response.send_message(
                    view=ui.error("Wrong server", "Pick a ticket channel from this server."), ephemeral=True
                )
                return
            if not isinstance(ticket_channel, discord.TextChannel):
                await interaction.response.send_message(
                    view=ui.error("Invalid channel", "Pick a normal text channel."), ephemeral=True
                )
                return
            ticket_channel_id = ticket_channel.id
        self._cleanup_drafts()
        await interaction.response.send_modal(
            MainModal(self, guild.id, interaction.user.id, ticket_channel_id)
        )

    async def finish_main(
        self,
        interaction: discord.Interaction,
        *,
        guild_id: int,
        user_id: int,
        ticket_channel_id: int | None,
        name: str,
        title: str,
        description: str,
        footer: str,
    ) -> None:
        try:
            normalized_name = normalize_embed_name(name)
            if await embed_service.get_embed_by_name(guild_id, normalized_name) is not None:
                raise EmbedError(
                    f'An embed named "{normalized_name}" already exists. Pick another name or delete the old one.'
                )
            clean_title = normalize_optional_line(
                title.strip() or None, field="Main embed title", max_len=LIMITS["EMBED_TITLE"]
            )
            clean_description = normalize_paragraph(
                description, field="Main embed description", max_len=LIMITS["EMBED_DESCRIPTION"]
            )
            clean_footer = normalize_optional_paragraph(
                footer.strip() or None, field="Main embed footer", max_len=LIMITS["EMBED_FOOTER"]
            )
            assert_embed_total(clean_title, clean_description, clean_footer or "", label="Main embed")
        except EmbedError as exc:
            await self._modal_error(interaction, "Quick build error", str(exc))
            return
        key = (guild_id, user_id)
        now = time.time()
        draft = {
            "guild_id": guild_id,
            "user_id": user_id,
            "ticket_channel_id": ticket_channel_id,
            "name": normalized_name,
            "title": clean_title,
            "description": clean_description,
            "footer": clean_footer,
            "categories": [],
            "locations": [],
            "machines": [],
            "created_at": now,
            "updated_at": now,
        }
        self._drafts[key] = draft
        await self._send_draft_view(interaction, key, draft)

    async def _modal_error(self, interaction: discord.Interaction, title: str, message: str) -> None:
        try:
            await interaction.response.send_message(view=ui.error(title, message), ephemeral=True)
        except discord.HTTPException:
            pass

    async def _send_draft_view(self, interaction: discord.Interaction, key: tuple[int, int], draft: dict) -> None:
        view = self._draft_view(key, draft)
        try:
            await interaction.response.send_message(view=view, ephemeral=True)
        except discord.HTTPException:
            try:
                await interaction.followup.send(view=view, ephemeral=True)
            except discord.HTTPException:
                pass

    def _draft_summary(self, draft: dict) -> str:
        categories = draft.get("categories") or []
        locations = draft.get("locations") or []
        machines = draft.get("machines") or []
        category_names = _shorten(", ".join(item["label"] for item in categories), 350) or "none yet"
        location_names = _shorten(", ".join(item["label"] for item in locations), 350) or "none yet"
        ticket = (
            f"<#{draft['ticket_channel_id']}>"
            if draft.get("ticket_channel_id")
            else "not set (users need an open ticket for the Level 4 link)"
        )
        title_line = f" — {draft['title']}" if draft.get("title") else ""
        return "\n".join([
            f"**Menu:** `{draft['name']}`{title_line}",
            f"**Fallback ticket channel:** {ticket}",
            f"**Categories ({len(categories)}):** {category_names}",
            f"**Locations ({len(locations)}):** {location_names}",
            f"**Machine lines ({len(machines)}):** {len(machines)}",
            "",
            "**How to fill this menu:**",
            "• **Categories** = main buttons, e.g. Performance, Standard, Budget. One per line: `Name | Level 2 description`.",
            "• **Locations** = buttons under every category, e.g. India, Germany, UK, France, Singapore. One per line: `Name | Level 3 description`.",
            "• **Machines** = CPU/plan buttons under each location. One per line:",
            "`Category | Locations | CPU name | USD | INR | RAM | Storage | DDoS | Features`",
            "• Use `all` for Category or Locations. Use commas for several names. Columns after INR are optional; use `-` for an empty column. Use `\\n` in Features for new lines.",
            "• Submit an empty Machines box to clear all machine lines.",
            "• Level 4 shows the USD and INR price and the ticket link. Use `/embed-manage discount` to change discounted prices.",
            "• After saving: `/embed preview embed:<name>`, then `/embed publish embed:<name> channel:#...`.",
        ])

    def _draft_view(self, key: tuple[int, int], draft: dict) -> discord.ui.LayoutView:
        view = discord.ui.LayoutView(timeout=1800)
        items: list[discord.ui.Item] = ui.title_and_body("Quick build", self._draft_summary(draft))
        items.append(discord.ui.ActionRow(
            BuilderButton("Categories", discord.ButtonStyle.secondary, self._open_categories, key),
            BuilderButton("Locations", discord.ButtonStyle.secondary, self._open_locations, key),
            BuilderButton("Machines", discord.ButtonStyle.secondary, self._open_machines, key),
        ))
        items.append(discord.ui.ActionRow(
            BuilderButton("Save menu", discord.ButtonStyle.success, self._save_draft, key),
            BuilderButton("Cancel", discord.ButtonStyle.danger, self._cancel_draft, key),
        ))
        view.add_item(discord.ui.Container(*items))
        return view

    async def _require_draft(
        self, interaction: discord.Interaction, key: tuple[int, int]
    ) -> dict | None:
        guild = interaction.guild
        if guild is None or guild.id != key[0] or interaction.user.id != key[1]:
            try:
                await interaction.response.send_message(
                    view=ui.error("Not allowed", "This quick-build card belongs to another administrator."),
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
            return None
        draft = self._drafts.get(key)
        if draft is None:
            try:
                await interaction.response.send_message(
                    view=ui.error(
                        "Quick build expired",
                        "Run `/embed-manage build` again to start a new menu.",
                    ),
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
            return None
        return draft

    async def _open_categories(self, interaction: discord.Interaction, key: tuple[int, int]) -> None:
        draft = await self._require_draft(interaction, key)
        if draft is None:
            return
        current = embed_quick.serialize_category_lines(draft.get("categories") or [])
        if len(current) > MODAL_TEXT_LIMIT:
            try:
                await interaction.response.send_message(
                    view=ui.error(
                        "List too long",
                        "The category descriptions are too long for one Discord popup. "
                        "Shorten them or edit the saved menu with `/embed-edit`.",
                    ),
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
            return
        await interaction.response.send_modal(CategoriesModal(self, key, current))

    async def _open_locations(self, interaction: discord.Interaction, key: tuple[int, int]) -> None:
        draft = await self._require_draft(interaction, key)
        if draft is None:
            return
        current = embed_quick.serialize_location_lines(draft.get("locations") or [])
        if len(current) > MODAL_TEXT_LIMIT:
            try:
                await interaction.response.send_message(
                    view=ui.error(
                        "List too long",
                        "The location descriptions are too long for one Discord popup. "
                        "Shorten them or edit the saved menu with `/embed-edit`.",
                    ),
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
            return
        await interaction.response.send_modal(LocationsModal(self, key, current))

    async def _open_machines(self, interaction: discord.Interaction, key: tuple[int, int]) -> None:
        draft = await self._require_draft(interaction, key)
        if draft is None:
            return
        current = embed_quick.serialize_machine_lines(draft.get("machines") or [])
        if len(current) > MODAL_TEXT_LIMIT:
            try:
                await interaction.response.send_message(
                    view=ui.error(
                        "List too long",
                        f"Your machine lines are {len(current)} characters, but one Discord popup can hold "
                        f"about {MODAL_TEXT_LIMIT}. Use fewer/shorter lines, or use `all` for categories "
                        "and locations to shorten the list.",
                    ),
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
            return
        await interaction.response.send_modal(MachinesModal(self, key, current))

    async def _finish_modal_error(
        self, interaction: discord.Interaction, title: str, message: str
    ) -> None:
        try:
            await interaction.response.send_message(view=ui.error(title, message), ephemeral=True)
        except discord.HTTPException:
            pass

    async def finish_categories(
        self, interaction: discord.Interaction, key: tuple[int, int], text: str
    ) -> None:
        draft = self._drafts.get(key)
        if draft is None:
            await self._finish_modal_error(
                interaction, "Quick build expired", "Run `/embed-manage build` again to start a new menu."
            )
            return
        try:
            categories = embed_quick.parse_category_lines(text)
        except EmbedError as exc:
            await self._finish_modal_error(interaction, "Categories not saved", str(exc))
            return
        except Exception:
            log.exception("Quick build categories failed")
            await self._finish_modal_error(interaction, "Categories not saved", "Something went wrong. Try again.")
            return
        draft["categories"] = categories
        draft["updated_at"] = time.time()
        await self._send_draft_view(interaction, key, draft)

    async def finish_locations(
        self, interaction: discord.Interaction, key: tuple[int, int], text: str
    ) -> None:
        draft = self._drafts.get(key)
        if draft is None:
            await self._finish_modal_error(
                interaction, "Quick build expired", "Run `/embed-manage build` again to start a new menu."
            )
            return
        try:
            locations = embed_quick.parse_location_lines(text)
        except EmbedError as exc:
            await self._finish_modal_error(interaction, "Locations not saved", str(exc))
            return
        except Exception:
            log.exception("Quick build locations failed")
            await self._finish_modal_error(interaction, "Locations not saved", "Something went wrong. Try again.")
            return
        draft["locations"] = locations
        draft["updated_at"] = time.time()
        await self._send_draft_view(interaction, key, draft)

    async def finish_machines(
        self, interaction: discord.Interaction, key: tuple[int, int], text: str
    ) -> None:
        draft = self._drafts.get(key)
        if draft is None:
            await self._finish_modal_error(
                interaction, "Quick build expired", "Run `/embed-manage build` again to start a new menu."
            )
            return
        try:
            if not text.strip():
                machines: list[dict] = []
            else:
                machines = embed_quick.parse_machine_lines(text)
        except EmbedError as exc:
            await self._finish_modal_error(interaction, "Machines not saved", str(exc))
            return
        except Exception:
            log.exception("Quick build machines failed")
            await self._finish_modal_error(interaction, "Machines not saved", "Something went wrong. Try again.")
            return
        draft["machines"] = machines
        draft["updated_at"] = time.time()
        await self._send_draft_view(interaction, key, draft)

    async def _save_draft(self, interaction: discord.Interaction, key: tuple[int, int]) -> None:
        draft = await self._require_draft(interaction, key)
        if draft is None:
            return
        try:
            await interaction.response.defer(ephemeral=True)
        except discord.HTTPException:
            return
        try:
            embed = await embed_service.create_full_embed(key[0], {
                "name": draft["name"],
                "title": draft.get("title"),
                "description": draft["description"],
                "footer": draft.get("footer"),
                "ticket_channel_id": draft.get("ticket_channel_id"),
                "categories": draft.get("categories") or [],
                "locations": draft.get("locations") or [],
                "machines": draft.get("machines") or [],
            })
        except EmbedError as exc:
            try:
                await interaction.followup.send(view=ui.error("Menu not saved", str(exc)), ephemeral=True)
            except discord.HTTPException:
                pass
            return
        except Exception:
            log.exception("Quick build save failed in guild %s", key[0])
            try:
                await interaction.followup.send(
                    view=ui.error("Menu not saved", "Something went wrong while saving. The error was logged."),
                    ephemeral=True,
                )
            except discord.HTTPException:
                pass
            return

        self._drafts.pop(key, None)
        summary = embed_service.structure_summary(embed)
        message = (
            f"Built **{embed['name']}** with {summary['buttons']} categories, "
            f"{summary['options']} location buttons and {summary['plans']} plan buttons.\n"
            f"Next: run `/embed preview embed:{embed['name']}` and click through the menu, then "
            f"`/embed publish embed:{embed['name']} channel:#...`.\n"
            "Use `/embed-manage discount embed:... percent:...` to change prices in USD and INR."
        )
        result = ui.success("Menu built", message)
        try:
            await interaction.edit_original_response(view=result)
        except discord.HTTPException:
            try:
                await interaction.followup.send(view=result, ephemeral=True)
            except discord.HTTPException:
                pass

    async def _cancel_draft(self, interaction: discord.Interaction, key: tuple[int, int]) -> None:
        guild = interaction.guild
        if guild is None or guild.id != key[0] or interaction.user.id != key[1]:
            await self._require_draft(interaction, key)
            return
        self._drafts.pop(key, None)
        try:
            await interaction.response.edit_message(
                view=ui.info("Quick build cancelled", "Nothing was saved. Run `/embed-manage build` to start again.")
            )
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------ discount command

    @manage_group.command(
        name="discount",
        description="Apply or remove a % discount on selected plans. Updates USD and INR prices.",
    )
    @app_commands.describe(
        embed="Embed name (autocomplete)",
        percent="Discount percent from 0 to 100. Use 0 to remove the discount and restore base prices.",
        category="Optional category/main button name or ID. Separate several with commas. Empty = all.",
        location="Optional location/option button name or ID. Separate several with commas. Empty = all.",
        cpu="Optional CPU/plan name or ID. Separate several with commas. Empty = all.",
    )
    @app_commands.autocomplete(
        embed=embed_name_autocomplete,
        category=discount_category_autocomplete,
        location=discount_location_autocomplete,
        cpu=discount_cpu_autocomplete,
    )
    @_admin
    async def discount(
        self,
        interaction: discord.Interaction,
        embed: str,
        percent: float,
        category: str | None = None,
        location: str | None = None,
        cpu: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        async def action():
            current = await embed_service.require_embed_by_name(guild.id, embed)
            result = await embed_service.apply_discount(
                guild.id,
                current["id"],
                percent=percent,
                category=category,
                location=location,
                cpu=cpu,
            )
            percent_value = Decimal(result["percent"])
            if percent_value == 0:
                text = (
                    f"Removed the discount from **{result['updated']}** plan"
                    f"{'' if result['updated'] == 1 else 's'} in **{current['name']}**. "
                    "The base USD and INR prices are shown again."
                )
            else:
                text = (
                    f"Applied **{result['percent']}% off** to **{result['updated']}** plan"
                    f"{'' if result['updated'] == 1 else 's'} in **{current['name']}**. "
                    "Level 4 now shows the discounted USD and INR price and the old price."
                )
            if result["skipped"]:
                text += (
                    f" Skipped {result['skipped']} plan"
                    f"{'' if result['skipped'] == 1 else 's'} with manually typed prices only."
                )
            text += " Prices are calculated from the base prices, so changing the percent never stacks discounts."
            return ui.success("Discount updated", text)

        await self._run(interaction, action)

    # ------------------------------------------------------------ errors

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        view = _friendly_error(error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(view=view, ephemeral=True)
            else:
                await interaction.response.send_message(view=view, ephemeral=True)
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(EmbedManage(bot))
