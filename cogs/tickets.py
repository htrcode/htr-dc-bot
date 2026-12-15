from __future__ import annotations

import io
import logging
import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui, storage
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.tickets")

TICKET_CREATE_ID = "ticket:create"
TICKET_TYPE_SELECT_ID = "ticket:type_select"
TICKET_CLAIM_ID = "ticket:claim"
TICKET_CLOSE_ID = "ticket:close"
TICKET_CLOSE_CONFIRM_ID = "ticket:close_confirm"
TICKET_CLOSE_CANCEL_ID = "ticket:close_cancel"


def _parse_emoji(raw: str | None) -> discord.PartialEmoji | None:
    if not raw:
        return None
    try:
        return discord.PartialEmoji.from_str(raw)
    except Exception:
        return None


# ------------------------------------------------------------------ modal

class TicketReasonModal(discord.ui.Modal, title="Open a Support Ticket"):
    subject = discord.ui.TextInput(
        label="What do you need help with?",
        placeholder="e.g. Server won't start / billing question / general question",
        style=discord.TextStyle.paragraph,
        max_length=500,
        required=True,
    )

    def __init__(self, cog: "Tickets", type_key: str | None = None) -> None:
        super().__init__()
        self.cog = cog
        self.type_key = type_key

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.create_ticket(interaction, reason=str(self.subject.value), type_key=self.type_key)


class TicketPanelDescriptionModal(discord.ui.Modal, title="Ticket panel description"):
    description = discord.ui.TextInput(
        label="Description",
        placeholder="Body text shown under the heading...",
        style=discord.TextStyle.paragraph,
        max_length=3900,
        required=True,
    )

    def __init__(self, cog: "Tickets", *, title: str, footer: str | None) -> None:
        super().__init__()
        self.cog = cog
        self.title_ = title
        self.footer = footer

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.save_panel_text(interaction, title=self.title_, description=str(self.description.value), footer=self.footer)


# ------------------------------------------------------------------ panel view (persistent)
# The panel comes in two shapes depending on whether the server has
# configured any menu options with /ticket-menu-add:
#   - no types configured -> the original single "Open Ticket" button
#   - 1+ types configured -> a dropdown listing each section (title,
#     description, emoji), matching the reference screenshot, where
#     picking one opens a ticket routed to that section's category/role

class TicketOpenButton(discord.ui.Button):
    def __init__(self, cog: "Tickets") -> None:
        super().__init__(
            label="Open Ticket",
            style=discord.ButtonStyle.success,
            emoji="🎫",
            custom_id=TICKET_CREATE_ID,
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(TicketReasonModal(self.cog))


class TicketTypeSelect(discord.ui.Select):
    """Dropdown of configured ticket menu options. Like PanelSelect, the
    custom_id only encodes the component's purpose (not the guild), so
    the callback re-reads whichever types are currently configured for
    *this* guild fresh from storage every time — safe across restarts
    and across however many guilds use the bot."""

    def __init__(self, cog: "Tickets", ticket_types: list[dict]) -> None:
        if ticket_types:
            options = [
                discord.SelectOption(
                    label=t["label"][:100],
                    description=((t.get("description") or "")[:100] or None),
                    value=t["key"],
                    emoji=_parse_emoji(t.get("emoji")),
                )
                for t in ticket_types[:25]
            ]
            disabled = False
        else:
            options = [discord.SelectOption(label="No ticket types configured yet", value="__none__")]
            disabled = True

        super().__init__(
            custom_id=TICKET_TYPE_SELECT_ID,
            placeholder="Make a selection",
            min_values=1,
            max_values=1,
            options=options,
            disabled=disabled,
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.values[0] == "__none__":
            await interaction.response.send_message(view=ui.error("Not configured", "No ticket types are set up yet."), ephemeral=True)
            return
        await interaction.response.send_modal(TicketReasonModal(self.cog, type_key=self.values[0]))


def _build_panel_view(cog: "Tickets", g: dict) -> discord.ui.LayoutView:
    """Builds the panel card from whatever is currently configured for
    the guild — used both when publishing and when re-registering
    persistent views on startup."""
    items: list[discord.ui.Item] = ui.title_and_body(
        g.get("ticket_panel_title") or "🎫 Need a hand?",
        g.get("ticket_panel_description") or "",
    )
    if g.get("ticket_panel_footer"):
        if not isinstance(items[-1], discord.ui.Separator):
            items.append(discord.ui.Separator())
        items.append(discord.ui.TextDisplay(f"-# {g['ticket_panel_footer']}"))

    ticket_types = g.get("ticket_types") or []
    if ticket_types:
        items.append(discord.ui.ActionRow(TicketTypeSelect(cog, ticket_types)))
    else:
        items.append(discord.ui.ActionRow(TicketOpenButton(cog)))

    view = ui.PersistentView(timeout=None)
    view.add_item(discord.ui.Container(*items))
    return view


# ------------------------------------------------------------------ ticket channel controls (persistent)

class TicketClaimButton(discord.ui.Button):
    def __init__(self, cog: "Tickets") -> None:
        super().__init__(label="Claim", style=discord.ButtonStyle.primary, emoji="🙋", custom_id=TICKET_CLAIM_ID)
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.claim_ticket(interaction)


class TicketCloseButton(discord.ui.Button):
    def __init__(self, cog: "Tickets") -> None:
        super().__init__(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id=TICKET_CLOSE_ID)
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.prompt_close(interaction)


class TicketControlView(ui.PersistentView):
    def __init__(self, cog: "Tickets") -> None:
        super().__init__(timeout=None)
        container = discord.ui.Container(
            *ui.title_and_body("Ticket controls", "Staff can claim this ticket or close it once resolved.", level="###"),
            discord.ui.ActionRow(TicketClaimButton(cog), TicketCloseButton(cog)),
        )
        self.add_item(container)


# ------------------------------------------------------------------ close confirmation (short-lived, not persistent)

class ConfirmCloseButton(discord.ui.Button):
    def __init__(self, cog: "Tickets") -> None:
        super().__init__(label="Confirm Close", style=discord.ButtonStyle.danger, emoji="✅", custom_id=TICKET_CLOSE_CONFIRM_ID)
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.close_ticket(interaction)


class CancelCloseButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️", custom_id=TICKET_CLOSE_CANCEL_ID)

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(view=ui.info("Cancelled", "This ticket will stay open."))


class ConfirmCloseView(ui.PersistentView):
    def __init__(self, cog: "Tickets") -> None:
        super().__init__(timeout=60)
        container = discord.ui.Container(
            *ui.title_and_body("Close this ticket?", "A transcript will be saved before the channel is deleted.", level="###"),
            discord.ui.ActionRow(ConfirmCloseButton(cog), CancelCloseButton()),
        )
        self.add_item(container)


# ------------------------------------------------------------------ cog

class Tickets(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # -------------------------------------------------- setup commands

    @app_commands.command(name="ticket-setup", description="Configure the default ticket destination for this server.")
    @app_commands.describe(
        category="Default category new ticket channels are created under",
        support_role="Default role that can see and manage tickets",
        log_channel="Default channel where closed-ticket transcripts are sent",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def ticket_setup(
        self,
        interaction: discord.Interaction,
        category: discord.CategoryChannel,
        support_role: discord.Role,
        log_channel: discord.TextChannel,
    ) -> None:
        assert interaction.guild is not None
        await storage.update_guild(
            interaction.guild.id,
            ticket_category=category.id,
            ticket_support_role=support_role.id,
            ticket_log_channel=log_channel.id,
        )
        await interaction.response.send_message(
            view=ui.success(
                "Ticket system configured",
                f"**Default category:** {category.mention}\n"
                f"**Default support role:** {support_role.mention}\n"
                f"**Default transcript log:** {log_channel.mention}\n\n"
                "Optionally add menu options with `/ticket-menu-add` (each can override the "
                "category/role/log channel), then run `/ticket-panel` where you want the panel to appear.",
            )
        )

    @app_commands.command(name="ticket-panel-edit", description="Set or edit the ticket panel's title/description/footer text.")
    @app_commands.describe(
        title="Heading shown at the top of the panel",
        footer="Small text shown at the bottom (optional)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def ticket_panel_edit(
        self,
        interaction: discord.Interaction,
        title: str,
        footer: str | None = None,
    ) -> None:
        # Description is collected via modal (same pattern as /announce)
        # so it can actually span multiple lines — a slash-command
        # string option is single-line only.
        await interaction.response.send_modal(TicketPanelDescriptionModal(self, title=title, footer=footer))

    async def save_panel_text(self, interaction: discord.Interaction, *, title: str, description: str, footer: str | None) -> None:
        assert interaction.guild is not None
        guild = interaction.guild
        await storage.set_ticket_panel_text(guild.id, title=title, description=description, footer=footer)
        g = await storage.get_guild(guild.id)

        # If a panel is already live, push the edit straight to that
        # message instead of making the admin re-publish (which would
        # create a duplicate and break the old message's link).
        edited_live = False
        channel_id = g.get("ticket_panel_channel")
        message_id = g.get("ticket_panel_message")
        if channel_id and message_id:
            channel = guild.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel):
                try:
                    message = await channel.fetch_message(message_id)
                    await message.edit(view=_build_panel_view(self, g))
                    edited_live = True
                except discord.HTTPException:
                    pass

        note = "The live panel message was updated in place." if edited_live else "Run `/ticket-panel` to publish it."
        await interaction.response.send_message(view=ui.success("Ticket panel text saved", note), ephemeral=True)

    @app_commands.command(name="ticket-menu-add", description="Add a menu option to the ticket panel (e.g. Bug Report) — members pick one to open a ticket.")
    @app_commands.describe(
        label="Name shown in the dropdown, e.g. 'Bug Report'",
        description="Description shown under the label in the dropdown",
        emoji="Emoji shown next to the label (optional)",
        category="Category tickets from this option are created under (optional — defaults to /ticket-setup's category)",
        support_role="Role that can see tickets from this option (optional — defaults to /ticket-setup's role)",
        log_channel="Where transcripts from this option go (optional — defaults to /ticket-setup's log channel)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def ticket_menu_add(
        self,
        interaction: discord.Interaction,
        label: app_commands.Range[str, 1, 100],
        description: app_commands.Range[str, 1, 100],
        emoji: str | None = None,
        category: discord.CategoryChannel | None = None,
        support_role: discord.Role | None = None,
        log_channel: discord.TextChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        key = await storage.add_ticket_type(
            interaction.guild.id,
            label=label,
            description=description,
            emoji=emoji,
            category=category.id if category else None,
            support_role=support_role.id if support_role else None,
            log_channel=log_channel.id if log_channel else None,
        )
        if key is None:
            await interaction.response.send_message(view=ui.error("Menu full", "A ticket panel can hold at most 25 menu options."), ephemeral=True)
            return

        await interaction.response.send_message(
            view=ui.success(
                "Menu option added",
                f"Added **{label}** to the ticket panel's menu.\n"
                f"As soon as you have at least one menu option, `/ticket-panel` shows a dropdown "
                f"instead of a single button — run it (or `/ticket-panel-edit`, if already published) "
                f"to update the live message.",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="ticket-menu-remove", description="Remove a menu option from the ticket panel.")
    @app_commands.describe(label="The menu option's label to remove")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def ticket_menu_remove(self, interaction: discord.Interaction, label: str) -> None:
        assert interaction.guild is not None
        types = await storage.list_ticket_types(interaction.guild.id)
        match = next((t for t in types if t["label"].lower() == label.lower()), None)
        if match is None:
            await interaction.response.send_message(view=ui.error("Not found", f"No menu option labeled **{label}**."), ephemeral=True)
            return
        await storage.remove_ticket_type(interaction.guild.id, match["key"])
        await interaction.response.send_message(
            view=ui.success("Menu option removed", f"Removed **{label}** from the ticket panel's menu.\nRe-publish or edit the panel to update the live message."),
            ephemeral=True,
        )

    @app_commands.command(name="ticket-menu-list", description="List the ticket panel's configured menu options.")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def ticket_menu_list(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        types = await storage.list_ticket_types(interaction.guild.id)
        if not types:
            await interaction.response.send_message(
                view=ui.info("No menu options configured", "The panel currently shows a single Open Ticket button. Add options with `/ticket-menu-add`."),
                ephemeral=True,
            )
            return
        lines = "\n".join(f"• **{t['label']}** — {t.get('description') or 'no description'}" for t in types)
        await interaction.response.send_message(view=ui.info(f"Ticket menu options ({len(types)})", lines), ephemeral=True)

    @app_commands.command(name="ticket-panel", description="Post (or re-post) the ticket panel.")
    @app_commands.describe(channel="Channel to post the panel in (defaults to this channel)")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def ticket_panel(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None) -> None:
        assert interaction.guild is not None
        g = await storage.get_guild(interaction.guild.id)
        has_types = bool(g.get("ticket_types"))
        if not has_types and (not g.get("ticket_category") or not g.get("ticket_support_role")):
            await interaction.response.send_message(
                view=ui.error("Not configured yet", "Run `/ticket-setup` first so I know where to create tickets."),
                ephemeral=True,
            )
            return

        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(view=ui.error("Can't post here", "Pick a normal text channel."), ephemeral=True)
            return

        try:
            msg = await target.send(view=_build_panel_view(self, g))
        except discord.Forbidden:
            await interaction.response.send_message(view=ui.error("Missing permissions", f"I can't post in {target.mention}."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(view=ui.error("Couldn't post panel", str(exc)), ephemeral=True)
            return

        await storage.set_ticket_panel_location(interaction.guild.id, channel_id=target.id, message_id=msg.id)
        await interaction.response.send_message(view=ui.success("Panel posted", f"Posted in {target.mention}."), ephemeral=True)

    @app_commands.command(name="ticket-add", description="Add a member to the current ticket.")
    @app_commands.describe(member="The member to add")
    @app_commands.guild_only()
    async def ticket_add(self, interaction: discord.Interaction, member: discord.Member) -> None:
        assert interaction.guild is not None
        ticket = await storage.get_ticket(interaction.guild.id, interaction.channel.id)  # type: ignore[union-attr]
        if ticket is None:
            await interaction.response.send_message(view=ui.error("Not a ticket", "This isn't a ticket channel."), ephemeral=True)
            return
        if not await self._is_staff_or_opener(interaction, ticket):
            await interaction.response.send_message(view=ui.error("Not allowed", "Only staff or the ticket opener can do that."), ephemeral=True)
            return

        channel = interaction.channel
        assert isinstance(channel, discord.TextChannel)
        try:
            await channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True)
        except discord.Forbidden:
            await interaction.response.send_message(view=ui.error("Missing permissions", "I can't edit permissions here."), ephemeral=True)
            return

        await interaction.response.send_message(view=ui.success("Member added", f"{member.mention} can now see this ticket."))

    @app_commands.command(name="ticket-remove", description="Remove a member from the current ticket.")
    @app_commands.describe(member="The member to remove")
    @app_commands.guild_only()
    async def ticket_remove(self, interaction: discord.Interaction, member: discord.Member) -> None:
        assert interaction.guild is not None
        ticket = await storage.get_ticket(interaction.guild.id, interaction.channel.id)  # type: ignore[union-attr]
        if ticket is None:
            await interaction.response.send_message(view=ui.error("Not a ticket", "This isn't a ticket channel."), ephemeral=True)
            return
        if not await self._is_staff_or_opener(interaction, ticket):
            await interaction.response.send_message(view=ui.error("Not allowed", "Only staff or the ticket opener can do that."), ephemeral=True)
            return

        channel = interaction.channel
        assert isinstance(channel, discord.TextChannel)
        try:
            await channel.set_permissions(member, overwrite=None)
        except discord.Forbidden:
            await interaction.response.send_message(view=ui.error("Missing permissions", "I can't edit permissions here."), ephemeral=True)
            return

        await interaction.response.send_message(view=ui.success("Member removed", f"{member.mention} can no longer see this ticket."))

    # -------------------------------------------------- core flows

    async def create_ticket(self, interaction: discord.Interaction, reason: str, type_key: str | None = None) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(view=ui.error("Server only", "This only works inside a server."), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        g = await storage.get_guild(guild.id)

        ticket_type = None
        type_label = None
        if type_key:
            ticket_type = next((t for t in g.get("ticket_types", []) if t["key"] == type_key), None)
            type_label = ticket_type["label"] if ticket_type else None

        category_id = (ticket_type or {}).get("category") or g.get("ticket_category")
        support_role_id = (ticket_type or {}).get("support_role") or g.get("ticket_support_role")
        log_channel_id = (ticket_type or {}).get("log_channel") or g.get("ticket_log_channel")

        if not category_id or not support_role_id:
            await interaction.followup.send(view=ui.error("Not configured yet", "The ticket system hasn't been set up on this server."), ephemeral=True)
            return

        existing = await storage.user_has_open_ticket(guild.id, interaction.user.id)
        if existing:
            channel = guild.get_channel(existing)
            mention = channel.mention if channel else f"`#{existing}`"
            await interaction.followup.send(view=ui.warn("Ticket already open", f"You already have an open ticket: {mention}"), ephemeral=True)
            return

        category = guild.get_channel(category_id)
        support_role = guild.get_role(support_role_id)
        if not isinstance(category, discord.CategoryChannel) or support_role is None:
            await interaction.followup.send(
                view=ui.error("Configuration broken", "The configured category or support role no longer exists. Ask an admin to run `/ticket-setup` again."),
                ephemeral=True,
            )
            return

        number = await storage.next_ticket_number(guild.id)
        channel_name = f"ticket-{number:04d}"

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True),
            support_role: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True, read_message_history=True),
        }

        topic = f"Ticket opened by {interaction.user} ({interaction.user.id}) | {reason}"
        if type_label:
            topic = f"[{type_label}] {topic}"

        try:
            channel = await guild.create_text_channel(
                channel_name,
                category=category,
                overwrites=overwrites,
                topic=topic,
                reason=f"Ticket opened by {interaction.user}",
            )
        except discord.Forbidden:
            await interaction.followup.send(
                view=ui.error("Missing permissions", "I don't have permission to create channels in that category."), ephemeral=True
            )
            return
        except discord.HTTPException as exc:
            await interaction.followup.send(view=ui.error("Couldn't create ticket", str(exc)), ephemeral=True)
            return

        await storage.add_ticket(guild.id, channel.id, {
            "opener": interaction.user.id,
            "claimed_by": None,
            "status": "open",
            "reason": reason,
            "type": type_label,
            "log_channel": log_channel_id,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        })

        # NOTE: Components V2 messages can't mix a `content` field with
        # components, so the mention ping lives inside the TextDisplay
        # itself — allowed_mentions still controls whether it actually pings.
        title_text = f"🎫 Ticket #{number:04d}"
        if type_label:
            title_text += f" • {type_label}"
        welcome = discord.ui.Container(
            *ui.title_and_body(
                title_text,
                f"{interaction.user.mention} • {support_role.mention}\n\n**Reason:**\n{reason}",
            ),
        )
        combined = discord.ui.LayoutView(timeout=None)
        combined.add_item(welcome)
        try:
            await channel.send(
                view=combined,
                allowed_mentions=discord.AllowedMentions(users=True, roles=True),
            )
        except discord.HTTPException:
            pass
        try:
            await channel.send(view=TicketControlView(self))
        except discord.HTTPException:
            pass

        await interaction.followup.send(view=ui.success("Ticket created", f"Your ticket is ready: {channel.mention}"), ephemeral=True)

    async def claim_ticket(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        ticket = await storage.get_ticket(guild.id, interaction.channel.id)  # type: ignore[union-attr]
        if ticket is None:
            await interaction.response.send_message(view=ui.error("Not a ticket", "This channel isn't tracked as a ticket."), ephemeral=True)
            return

        g = await storage.get_guild(guild.id)
        support_role = guild.get_role(g.get("ticket_support_role")) if g.get("ticket_support_role") else None
        member = interaction.user
        assert isinstance(member, discord.Member)
        if support_role is not None and support_role not in member.roles and not member.guild_permissions.manage_channels:
            await interaction.response.send_message(view=ui.error("Not allowed", "Only support staff can claim tickets."), ephemeral=True)
            return

        if ticket.get("claimed_by"):
            claimer = guild.get_member(ticket["claimed_by"])
            claimer_text = claimer.mention if claimer else f"<@{ticket['claimed_by']}>"
            await interaction.response.send_message(view=ui.warn("Already claimed", f"This ticket is already claimed by {claimer_text}."), ephemeral=True)
            return

        await storage.update_ticket(guild.id, interaction.channel.id, claimed_by=member.id)  # type: ignore[union-attr]
        await interaction.response.send_message(view=ui.success("Ticket claimed", f"{member.mention} is now handling this ticket."))

    async def prompt_close(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        ticket = await storage.get_ticket(guild.id, interaction.channel.id)  # type: ignore[union-attr]
        if ticket is None:
            await interaction.response.send_message(view=ui.error("Not a ticket", "This channel isn't tracked as a ticket."), ephemeral=True)
            return
        if not await self._is_staff_or_opener(interaction, ticket):
            await interaction.response.send_message(view=ui.error("Not allowed", "Only staff or the ticket opener can close this."), ephemeral=True)
            return

        await interaction.response.send_message(view=ConfirmCloseView(self), ephemeral=True)

    async def close_ticket(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        channel = interaction.channel
        if guild is None or not isinstance(channel, discord.TextChannel):
            return

        ticket = await storage.get_ticket(guild.id, channel.id)
        if ticket is None:
            await interaction.response.edit_message(view=ui.error("Not a ticket", "This channel isn't tracked as a ticket."))
            return

        await interaction.response.edit_message(view=ui.info("Closing ticket…", "Generating transcript and deleting the channel."))

        transcript_file = await self._build_transcript(channel)
        await storage.update_ticket(guild.id, channel.id, status="closed", closed_by=interaction.user.id)

        g = await storage.get_guild(guild.id)
        log_channel_id = ticket.get("log_channel") or g.get("ticket_log_channel")
        if log_channel_id:
            log_channel = guild.get_channel(log_channel_id)
            if isinstance(log_channel, discord.TextChannel):
                opener = guild.get_member(ticket["opener"])
                # Components V2 messages hide plain attachments by default —
                # a File component referencing attachment://<name> is what
                # actually makes the transcript visible/downloadable inline.
                summary = discord.ui.Container(
                    *ui.title_and_body(
                        f"Ticket closed: #{channel.name}",
                        f"**Type:** {ticket.get('type') or 'n/a'}\n"
                        f"**Opened by:** {opener.mention if opener else ticket['opener']}\n"
                        f"**Closed by:** {interaction.user.mention}\n"
                        f"**Reason for opening:** {ticket.get('reason', 'n/a')}",
                        level="###",
                    ),
                    discord.ui.File(f"attachment://{transcript_file.filename}"),
                )
                view = discord.ui.LayoutView(timeout=None)
                view.add_item(summary)
                try:
                    await log_channel.send(view=view, files=[transcript_file])
                except discord.HTTPException:
                    log.warning("Failed to send ticket transcript in guild %s", guild.id)

        await storage.remove_ticket(guild.id, channel.id)
        try:
            await channel.delete(reason=f"Ticket closed by {interaction.user}")
        except discord.HTTPException:
            log.warning("Failed to delete ticket channel %s", channel.id)

    # -------------------------------------------------- helpers

    async def _is_staff_or_opener(self, interaction: discord.Interaction, ticket: dict) -> bool:
        guild = interaction.guild
        member = interaction.user
        assert guild is not None and isinstance(member, discord.Member)
        if member.id == ticket.get("opener"):
            return True
        if member.guild_permissions.manage_channels:
            return True
        g = await storage.get_guild(guild.id)
        role_id = g.get("ticket_support_role")
        if role_id:
            role = guild.get_role(role_id)
            if role is not None and role in member.roles:
                return True
        return False

    async def _build_transcript(self, channel: discord.TextChannel) -> discord.File:
        lines: list[str] = [f"Transcript for #{channel.name} ({channel.id})", "=" * 40, ""]
        try:
            async for message in channel.history(limit=1000, oldest_first=True):
                timestamp = message.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
                content = message.content or "[no text content]"
                lines.append(f"[{timestamp}] {message.author} ({message.author.id}): {content}")
                for attachment in message.attachments:
                    lines.append(f"    [attachment] {attachment.url}")
        except discord.HTTPException:
            lines.append("[Could not fetch full message history]")

        buffer = io.BytesIO("\n".join(lines).encode("utf-8"))
        return discord.File(buffer, filename=f"transcript-{channel.name}.txt")

    # -------------------------------------------------- error handler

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
    cog = Tickets(bot)
    await bot.add_cog(cog)
    # Register persistent views once so buttons/selects keep working
    # after restarts. Both shapes are registered generically (fixed
    # custom_ids, placeholder options) since discord.py only needs the
    # custom_id to match on dispatch — callbacks re-read real data from
    # storage every time. We additionally re-register each guild's
    # *actual* panel (real options) so the dropdown looks right even
    # right after a restart, before anyone has touched it.
    generic_button_view = ui.PersistentView(timeout=None)
    generic_button_view.add_item(discord.ui.Container(discord.ui.ActionRow(TicketOpenButton(cog))))
    bot.add_view(generic_button_view)

    generic_select_view = ui.PersistentView(timeout=None)
    generic_select_view.add_item(discord.ui.Container(discord.ui.ActionRow(TicketTypeSelect(cog, []))))
    bot.add_view(generic_select_view)

    bot.add_view(TicketControlView(cog))

    for guild_id, guild_data in await storage.all_guilds():
        if guild_data.get("ticket_types"):
            bot.add_view(_build_panel_view(cog, guild_data))
