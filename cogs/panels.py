from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui, storage
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.panels")

PANEL_SELECT_PREFIX = "panel_select:"


def _parse_emoji(raw: str | None) -> discord.PartialEmoji | None:
    if not raw:
        return None
    try:
        return discord.PartialEmoji.from_str(raw)
    except Exception:
        return None


# ------------------------------------------------------------------ modals
#
# The description / response text fields are collected via a modal
# rather than a slash-command option, same reasoning as /announce:
# Discord's slash-command string options are effectively single-line
# (typed line breaks don't survive), which is exactly why paragraphs
# were coming out squished together with no spacing. A modal's
# paragraph-style text box preserves line breaks properly.

class PanelDescriptionModal(discord.ui.Modal, title="Panel description"):
    description = discord.ui.TextInput(
        label="Description",
        placeholder="Body text shown under the heading...\n\nYou can use multiple lines/paragraphs here.",
        style=discord.TextStyle.paragraph,
        max_length=3900,
        required=True,
    )

    def __init__(self, cog: "Panels", *, key: str, title_text: str, footer: str | None) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.title_text = title_text
        self.footer = footer

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_panel_create(
            interaction, key=self.key, title=self.title_text, description=str(self.description.value), footer=self.footer
        )


class PanelOptionResponseModal(discord.ui.Modal, title="Option response"):
    response = discord.ui.TextInput(
        label="Response message",
        placeholder="The private message shown when someone picks this option...\n\nSupports multiple lines.",
        style=discord.TextStyle.paragraph,
        max_length=3900,
        required=True,
    )

    def __init__(self, cog: "Panels", *, key: str, label: str, option_description: str | None, emoji: str | None, response_title: str) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.label_ = label
        self.option_description = option_description
        self.emoji = emoji
        self.response_title = response_title

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_panel_add_option(
            interaction,
            key=self.key,
            label=self.label_,
            option_description=self.option_description,
            emoji=self.emoji,
            response_title=self.response_title,
            response=str(self.response.value),
        )


class PanelEditModal(discord.ui.Modal, title="Edit panel"):
    """Same idea as PanelDescriptionModal, but pre-fills the text box
    with the panel's current description so you're editing it instead
    of retyping it from scratch."""

    def __init__(self, cog: "Panels", *, key: str, title_text: str, footer: str | None, current_description: str) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.title_text = title_text
        self.footer = footer
        self.description_input = discord.ui.TextInput(
            label="Description",
            style=discord.TextStyle.paragraph,
            max_length=3900,
            required=True,
            default=current_description,
        )
        self.add_item(self.description_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_panel_edit(
            interaction, key=self.key, title=self.title_text, description=str(self.description_input.value), footer=self.footer
        )


class PanelOptionEditModal(discord.ui.Modal, title="Edit option response"):
    """Same idea as PanelOptionResponseModal, pre-filled with the
    option's current response text."""

    def __init__(
        self,
        cog: "Panels",
        *,
        key: str,
        option_key: str,
        label: str,
        option_description: str | None,
        emoji: str | None,
        response_title: str,
        current_response: str,
    ) -> None:
        super().__init__()
        self.cog = cog
        self.key = key
        self.option_key = option_key
        self.label_ = label
        self.option_description = option_description
        self.emoji = emoji
        self.response_title = response_title
        self.response_input = discord.ui.TextInput(
            label="Response message",
            style=discord.TextStyle.paragraph,
            max_length=3900,
            required=True,
            default=current_response,
        )
        self.add_item(self.response_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.finish_panel_edit_option(
            interaction,
            key=self.key,
            option_key=self.option_key,
            label=self.label_,
            option_description=self.option_description,
            emoji=self.emoji,
            response_title=self.response_title,
            response=str(self.response_input.value),
        )


# ------------------------------------------------------------------ components

class PanelSelect(discord.ui.Select):
    """A dropdown for one configured panel.

    NOTE on custom_id: it only encodes the panel *name*, not the guild.
    That's intentional — the callback re-reads the option data fresh
    from storage using (interaction.guild_id, panel_name, selected key)
    every time, so it never depends on which specific registered view
    instance actually received the dispatch. Two different guilds can
    safely have a panel with the same name without colliding.
    """

    def __init__(self, cog: "Panels", panel_name: str, panel: dict) -> None:
        options_data = panel.get("options", [])
        if options_data:
            options = [
                discord.SelectOption(
                    label=o["label"][:100],
                    description=((o.get("description") or "")[:100] or None),
                    value=o["key"],
                    emoji=_parse_emoji(o.get("emoji")),
                )
                for o in options_data[:25]
            ]
            disabled = False
        else:
            options = [discord.SelectOption(label="No options configured yet", value="__none__")]
            disabled = True

        super().__init__(
            custom_id=f"{PANEL_SELECT_PREFIX}{panel_name}",
            placeholder=panel.get("placeholder") or "Select an option...",
            min_values=1,
            max_values=1,
            options=options,
            disabled=disabled,
        )
        self.cog = cog
        self.panel_name = panel_name

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.handle_selection(interaction, self.panel_name, self.values[0])


class PanelView(ui.PersistentView):
    """The published panel: an info card followed by the select menu,
    rendered as its own detached dropdown beneath it."""

    def __init__(self, cog: "Panels", panel_name: str, panel: dict) -> None:
        super().__init__(timeout=None)

        items: list[discord.ui.Item] = ui.title_and_body(panel["title"], panel["description"])
        if panel.get("footer"):
            ui.ensure_separator(items)
            items.append(discord.ui.TextDisplay(f"-# {panel['footer']}"))
        self.add_item(discord.ui.Container(*items))
        self.add_item(discord.ui.ActionRow(PanelSelect(cog, panel_name, panel)))


# ------------------------------------------------------------------ cog

class Panels(commands.Cog):
    """Admin-configurable select-menu panels — build one with
    /panel-create + /panel-add-option, then /panel-publish it to any
    number of channels. Picking an option replies privately to whoever
    picked it; nobody else in the channel sees that reply."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _sync_published(self, guild: discord.Guild, key: str, panel: dict) -> int:
        """Re-renders every already-posted message for this panel so an
        edit shows up immediately without re-running /panel-publish.
        Stale entries (message/channel deleted) are cleaned up as we
        go. Returns how many live messages were actually updated."""
        updated = 0
        for entry in list(panel.get("published", [])):
            channel_id = entry.get("channel_id")
            message_id = entry.get("message_id")
            if not channel_id or not message_id:
                continue

            channel = guild.get_channel(channel_id)
            if channel is None:
                try:
                    channel = await guild.fetch_channel(channel_id)
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    await storage.remove_published_message(guild.id, key, message_id)
                    continue

            if not isinstance(channel, discord.TextChannel):
                await storage.remove_published_message(guild.id, key, message_id)
                continue

            try:
                message = await channel.fetch_message(message_id)
                await message.edit(view=PanelView(self, key, panel))
                updated += 1
            except discord.NotFound:
                await storage.remove_published_message(guild.id, key, message_id)
            except discord.Forbidden:
                log.warning("Missing permission to update panel message %s in guild %s", message_id, guild.id)
            except discord.HTTPException as exc:
                log.warning("Failed to update panel message %s: %s", message_id, exc)
        return updated

    @staticmethod
    def _sync_note(updated: int) -> str:
        if updated:
            return f"\nUpdated {updated} already-posted message(s) automatically."
        return "\nNo posted messages found to update yet — use `/panel-publish` to post it."

    # -------------------------------------------------- setup commands

    @app_commands.command(name="panel-create", description="Create a new select-menu panel.")
    @app_commands.describe(
        name="Short internal name for this panel, e.g. vps-plans (no spaces)",
        title="Heading shown at the top of the panel",
        footer="Small text shown at the bottom (optional)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_create(
        self,
        interaction: discord.Interaction,
        name: str,
        title: str,
        footer: str | None = None,
    ) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        if not key or len(key) > 60:
            await interaction.response.send_message(view=ui.error("Invalid name", "Use a short name with no spaces, under 60 characters."), ephemeral=True)
            return

        existing = await storage.get_panel(interaction.guild.id, key)
        if existing is not None:
            await interaction.response.send_message(
                view=ui.error("Already exists", f"A panel named `{key}` already exists. Use `/panel-delete` first if you want to replace it."),
                ephemeral=True,
            )
            return

        # Description is collected in a follow-up modal (see
        # PanelDescriptionModal) so it can actually span multiple lines.
        await interaction.response.send_modal(PanelDescriptionModal(self, key=key, title_text=title, footer=footer))

    async def finish_panel_create(self, interaction: discord.Interaction, *, key: str, title: str, description: str, footer: str | None) -> None:
        assert interaction.guild is not None
        created = await storage.create_panel(interaction.guild.id, key, title, description, footer)
        if not created:
            await interaction.response.send_message(
                view=ui.error("Already exists", f"A panel named `{key}` already exists. Use `/panel-delete` first if you want to replace it."),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            view=ui.success(
                "Panel created",
                f"Panel `{key}` created.\nNext, add options with `/panel-add-option`, then post it somewhere with `/panel-publish`.",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="panel-add-option", description="Add a dropdown option to a panel.")
    @app_commands.describe(
        name="The panel's internal name",
        label="Text shown in the dropdown (e.g. 'INDIA')",
        title="Title shown at the top of the private response (optional, defaults to the label)",
        option_description="Short text shown under the label in the dropdown (optional)",
        emoji="Emoji shown next to the label in the dropdown (optional)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_add_option(
        self,
        interaction: discord.Interaction,
        name: str,
        label: app_commands.Range[str, 1, 100],
        title: str | None = None,
        option_description: app_commands.Range[str, 0, 100] | None = None,
        emoji: str | None = None,
    ) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        panel = await storage.get_panel(interaction.guild.id, key)
        if panel is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`. Check `/panel-list`."), ephemeral=True)
            return
        if len(panel.get("options", [])) >= 25:
            await interaction.response.send_message(view=ui.error("Panel full", "A dropdown can hold at most 25 options."), ephemeral=True)
            return

        # The response text is collected in a follow-up modal (see
        # PanelOptionResponseModal) so it can actually span multiple lines.
        await interaction.response.send_modal(
            PanelOptionResponseModal(
                self, key=key, label=label, option_description=option_description, emoji=emoji, response_title=title or label
            )
        )

    async def finish_panel_add_option(
        self,
        interaction: discord.Interaction,
        *,
        key: str,
        label: str,
        option_description: str | None,
        emoji: str | None,
        response_title: str,
        response: str,
    ) -> None:
        assert interaction.guild is not None
        panel = await storage.get_panel(interaction.guild.id, key)
        if panel is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`. Check `/panel-list`."), ephemeral=True)
            return
        if len(panel.get("options", [])) >= 25:
            await interaction.response.send_message(view=ui.error("Panel full", "A dropdown can hold at most 25 options."), ephemeral=True)
            return

        await storage.add_panel_option(
            interaction.guild.id,
            key,
            label=label,
            description=option_description or "",
            emoji=emoji,
            response_title=response_title,
            response_body=response,
        )

        panel = await storage.get_panel(interaction.guild.id, key)
        updated = await self._sync_published(interaction.guild, key, panel) if panel else 0
        await interaction.response.send_message(
            view=ui.success("Option added", f"Added **{label}** to panel `{key}`.{self._sync_note(updated)}"),
            ephemeral=True,
        )

    @app_commands.command(name="panel-remove-option", description="Remove a dropdown option from a panel.")
    @app_commands.describe(name="The panel's internal name", label="The option's label to remove")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_remove_option(self, interaction: discord.Interaction, name: str, label: str) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        panel = await storage.get_panel(interaction.guild.id, key)
        if panel is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`."), ephemeral=True)
            return

        match = next((o for o in panel.get("options", []) if o["label"].lower() == label.lower()), None)
        if match is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No option labeled **{label}** on that panel."), ephemeral=True)
            return

        await storage.remove_panel_option(interaction.guild.id, key, match["key"])
        panel = await storage.get_panel(interaction.guild.id, key)
        updated = await self._sync_published(interaction.guild, key, panel) if panel else 0
        await interaction.response.send_message(
            view=ui.success("Option removed", f"Removed **{label}** from panel `{key}`.{self._sync_note(updated)}"),
            ephemeral=True,
        )

    @app_commands.command(name="panel-edit", description="Edit an existing panel's title, footer, or description.")
    @app_commands.describe(
        name="The panel's internal name",
        title="New heading (optional — leave blank to keep the current one)",
        footer="New footer text (optional — leave blank to keep it, or type - to clear it)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_edit(self, interaction: discord.Interaction, name: str, title: str | None = None, footer: str | None = None) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        panel = await storage.get_panel(interaction.guild.id, key)
        if panel is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`. Check `/panel-list`."), ephemeral=True)
            return

        new_title = title if title else panel["title"]
        if footer is None:
            new_footer = panel.get("footer")
        elif footer.strip() == "-":
            new_footer = None
        else:
            new_footer = footer

        # Description is edited in a follow-up modal, pre-filled with
        # the current text, so you're correcting it instead of
        # retyping the whole thing from memory.
        await interaction.response.send_modal(
            PanelEditModal(self, key=key, title_text=new_title, footer=new_footer, current_description=panel["description"])
        )

    async def finish_panel_edit(self, interaction: discord.Interaction, *, key: str, title: str, description: str, footer: str | None) -> None:
        assert interaction.guild is not None
        ok = await storage.update_panel(interaction.guild.id, key, title=title, description=description, footer=footer)
        if not ok:
            await interaction.response.send_message(view=ui.error("Not found", f"Panel `{key}` no longer exists."), ephemeral=True)
            return

        panel = await storage.get_panel(interaction.guild.id, key)
        updated = await self._sync_published(interaction.guild, key, panel) if panel else 0
        await interaction.response.send_message(
            view=ui.success("Panel updated", f"Panel `{key}` was updated.{self._sync_note(updated)}"),
            ephemeral=True,
        )

    @app_commands.command(name="panel-edit-option", description="Edit an existing dropdown option's label, title, caption, emoji, or response.")
    @app_commands.describe(
        name="The panel's internal name",
        label="The option's current label",
        new_label="New label text (optional — leave blank to keep the current one)",
        title="New title shown at the top of the private response (optional — leave blank to keep the current one)",
        option_description="New short dropdown caption (optional — leave blank to keep the current one)",
        emoji="New emoji (optional — leave blank to keep it, or type - to clear it)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_edit_option(
        self,
        interaction: discord.Interaction,
        name: str,
        label: str,
        new_label: app_commands.Range[str, 1, 100] | None = None,
        title: str | None = None,
        option_description: app_commands.Range[str, 0, 100] | None = None,
        emoji: str | None = None,
    ) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        panel = await storage.get_panel(interaction.guild.id, key)
        if panel is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`. Check `/panel-list`."), ephemeral=True)
            return

        match = next((o for o in panel.get("options", []) if o["label"].lower() == label.lower()), None)
        if match is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No option labeled **{label}** on that panel."), ephemeral=True)
            return

        final_label = new_label if new_label else match["label"]
        final_title = title if title else match.get("response_title") or match["label"]
        final_description = option_description if option_description is not None else match.get("description", "")
        if emoji is None:
            final_emoji = match.get("emoji")
        elif emoji.strip() == "-":
            final_emoji = None
        else:
            final_emoji = emoji

        # Response text is edited in a follow-up modal, pre-filled
        # with the current text.
        await interaction.response.send_modal(
            PanelOptionEditModal(
                self,
                key=key,
                option_key=match["key"],
                label=final_label,
                option_description=final_description,
                emoji=final_emoji,
                response_title=final_title,
                current_response=match.get("response_body", ""),
            )
        )

    async def finish_panel_edit_option(
        self,
        interaction: discord.Interaction,
        *,
        key: str,
        option_key: str,
        label: str,
        option_description: str | None,
        emoji: str | None,
        response_title: str,
        response: str,
    ) -> None:
        assert interaction.guild is not None
        ok = await storage.update_panel_option(
            interaction.guild.id,
            key,
            option_key,
            label=label,
            description=option_description or "",
            emoji=emoji,
            response_title=response_title,
            response_body=response,
        )
        if not ok:
            await interaction.response.send_message(view=ui.error("Not found", "That option no longer exists on this panel."), ephemeral=True)
            return

        panel = await storage.get_panel(interaction.guild.id, key)
        updated = await self._sync_published(interaction.guild, key, panel) if panel else 0
        await interaction.response.send_message(
            view=ui.success("Option updated", f"Updated **{label}** on panel `{key}`.{self._sync_note(updated)}"),
            ephemeral=True,
        )

    @app_commands.command(name="panel-delete", description="Delete a panel entirely.")
    @app_commands.describe(name="The panel's internal name")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_delete(self, interaction: discord.Interaction, name: str) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        deleted = await storage.delete_panel(interaction.guild.id, key)
        if not deleted:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`."), ephemeral=True)
            return
        await interaction.response.send_message(
            view=ui.success("Panel deleted", f"Panel `{key}` was deleted. Already-published messages for it will stop working."),
            ephemeral=True,
        )

    @app_commands.command(name="panel-list", description="List configured panels, or show one panel's options.")
    @app_commands.describe(name="Show details for one specific panel (optional)")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel_list(self, interaction: discord.Interaction, name: str | None = None) -> None:
        assert interaction.guild is not None
        if name:
            key = name.strip().lower().replace(" ", "-")
            panel = await storage.get_panel(interaction.guild.id, key)
            if panel is None:
                await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`."), ephemeral=True)
                return
            options = panel.get("options", [])
            if options:
                lines = "\n".join(f"• **{o['label']}** — {o.get('description') or 'no description'}" for o in options)
            else:
                lines = "No options yet — add one with `/panel-add-option`."
            await interaction.response.send_message(
                view=ui.info(f"Panel: {key}", f"**Title:** {panel['title']}\n**Options ({len(options)}):**\n{lines}"),
                ephemeral=True,
            )
            return

        panels = await storage.list_panels(interaction.guild.id)
        if not panels:
            await interaction.response.send_message(view=ui.info("No panels yet", "Create one with `/panel-create`."), ephemeral=True)
            return
        lines = "\n".join(f"• `{key}` — {len(p.get('options', []))} option(s)" for key, p in panels.items())
        await interaction.response.send_message(view=ui.info("Configured panels", lines), ephemeral=True)

    @app_commands.command(name="panel-publish", description="Post a configured panel in a channel.")
    @app_commands.describe(name="The panel's internal name", channel="Where to post it")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.checks.bot_has_permissions(send_messages=True)
    @app_commands.guild_only()
    async def panel_publish(self, interaction: discord.Interaction, name: str, channel: discord.TextChannel) -> None:
        assert interaction.guild is not None
        key = name.strip().lower().replace(" ", "-")
        panel = await storage.get_panel(interaction.guild.id, key)
        if panel is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No panel named `{key}`. Check `/panel-list`."), ephemeral=True)
            return
        if not panel.get("options"):
            await interaction.response.send_message(view=ui.error("No options yet", "Add at least one option with `/panel-add-option` before publishing."), ephemeral=True)
            return

        try:
            message = await channel.send(view=PanelView(self, key, panel))
        except discord.Forbidden:
            await interaction.response.send_message(view=ui.error("Missing permissions", f"I can't post in {channel.mention}."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(view=ui.error("Couldn't publish", str(exc)), ephemeral=True)
            return

        await storage.add_published_message(interaction.guild.id, key, channel.id, message.id)
        await interaction.response.send_message(view=ui.success("Panel published", f"`{key}` was posted in {channel.mention}."), ephemeral=True)

    # -------------------------------------------------- selection handling

    async def handle_selection(self, interaction: discord.Interaction, panel_name: str, option_key: str) -> None:
        guild = interaction.guild
        if guild is None:
            return

        if option_key == "__none__":
            await interaction.response.send_message(view=ui.error("Not configured", "This panel has no options yet."), ephemeral=True)
            return

        panel = await storage.get_panel(guild.id, panel_name)
        if panel is None:
            await interaction.response.send_message(
                view=ui.error("Panel unavailable", "This panel no longer exists."), ephemeral=True
            )
            return

        option = next((o for o in panel.get("options", []) if o["key"] == option_key), None)
        if option is None:
            await interaction.response.send_message(
                view=ui.error("Option unavailable", "That option was removed since this panel was posted."), ephemeral=True
            )
            return

        # Ephemeral = only the member who picked this sees it; nobody
        # else in the channel gets a message or notification.
        await interaction.response.send_message(
            view=ui.plain(option["response_title"], option["response_body"]),
            ephemeral=True,
        )

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        view = _friendly_error(error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(view=view, ephemeral=True)
            else:
                await interaction.response.send_message(view=view, ephemeral=True)
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    cog = Panels(bot)
    await bot.add_cog(cog)
    # Re-register a persistent select menu for every panel that already
    # exists on disk, so they keep working across restarts.
    for guild_id, panel_name, panel in await storage.all_panels():
        bot.add_view(PanelView(cog, panel_name, panel))
