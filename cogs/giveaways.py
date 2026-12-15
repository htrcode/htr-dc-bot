from __future__ import annotations

import random
import logging
import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands, tasks

from utils import ui, storage
from utils.time_parse import parse_duration, DurationError
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.giveaways")

GIVEAWAY_ENTER_ID = "giveaway:enter"


def _giveaway_card(giveaway: dict, *, ended: bool = False, winners_text: str | None = None) -> discord.ui.LayoutView:
    end_ts = int(dt.datetime.fromisoformat(giveaway["ends_at"]).timestamp())
    entries = len(giveaway.get("entries", []))

    if ended:
        status_line = f"**Status:** Ended\n**Winner(s):** {winners_text or 'No valid entries'}"
    else:
        status_line = f"**Ends:** <t:{end_ts}:R> (<t:{end_ts}:f>)"

    title_text = f"🎉 Giveaway: {giveaway['prize']}"
    body = (
        f"{status_line}\n"
        f"**Winners:** {giveaway['winners']}\n"
        f"**Hosted by:** <@{giveaway['host_id']}>\n"
        f"**Entries:** {entries}"
    )
    items: list[discord.ui.Item] = ui.title_and_body(title_text, body)
    if not ended:
        items.append(discord.ui.ActionRow(GiveawayEnterButton()))

    view = ui.PersistentView(timeout=None)
    view.add_item(discord.ui.Container(*items))
    return view


class GiveawayEnterButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(label="Enter Giveaway", style=discord.ButtonStyle.success, emoji="🎉", custom_id=GIVEAWAY_ENTER_ID)

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None or interaction.message is None:
            return
        giveaway = await storage.get_giveaway(guild.id, interaction.message.id)
        if giveaway is None or giveaway.get("ended"):
            await interaction.response.send_message(view=ui.error("Giveaway unavailable", "This giveaway has ended or no longer exists."), ephemeral=True)
            return

        added = await storage.add_giveaway_entry(guild.id, interaction.message.id, interaction.user.id)
        if not added:
            await interaction.response.send_message(view=ui.info("Already entered", "You're already in this giveaway — good luck!"), ephemeral=True)
            return

        giveaway = await storage.get_giveaway(guild.id, interaction.message.id)
        await interaction.response.send_message(view=ui.success("Entered!", f"You're in for **{giveaway['prize']}**. Good luck!"), ephemeral=True)
        try:
            await interaction.message.edit(view=_giveaway_card(giveaway))
        except discord.HTTPException:
            pass


class GenericGiveawayView(ui.PersistentView):
    """Registered once at startup purely so the fixed custom_id keeps
    dispatching after a restart — the callback re-reads real giveaway
    data by message id every time."""

    def __init__(self) -> None:
        super().__init__(timeout=None)
        self.add_item(discord.ui.Container(discord.ui.TextDisplay("​"), discord.ui.ActionRow(GiveawayEnterButton())))


class Giveaways(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.check_giveaways.start()

    def cog_unload(self) -> None:
        self.check_giveaways.cancel()

    @tasks.loop(seconds=30)
    async def check_giveaways(self) -> None:
        try:
            active = await storage.all_active_giveaways()
        except Exception:
            log.exception("Failed to load active giveaways")
            return
        now = dt.datetime.now(dt.timezone.utc)
        for guild_id, message_id, giveaway in active:
            ends_at = dt.datetime.fromisoformat(giveaway["ends_at"])
            if ends_at <= now:
                await self._end_giveaway(guild_id, message_id)

    @check_giveaways.before_loop
    async def _before_check_giveaways(self) -> None:
        await self.bot.wait_until_ready()

    # -------------------------------------------------- commands

    @app_commands.command(name="giveaway-start", description="Start a giveaway.")
    @app_commands.describe(
        prize="What's being given away",
        duration="How long it runs, e.g. 10m, 1h, 2d",
        winners="How many winners to draw (default 1)",
        channel="Channel to post it in (defaults to this channel)",
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def giveaway_start(
        self,
        interaction: discord.Interaction,
        prize: str,
        duration: str,
        winners: app_commands.Range[int, 1, 20] = 1,
        channel: discord.TextChannel | None = None,
    ) -> None:
        assert interaction.guild is not None
        try:
            delta = parse_duration(duration)
        except DurationError as exc:
            await interaction.response.send_message(view=ui.error("Invalid duration", str(exc)), ephemeral=True)
            return

        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(view=ui.error("Can't post here", "Pick a normal text channel."), ephemeral=True)
            return

        ends_at = dt.datetime.now(dt.timezone.utc) + delta
        giveaway = {
            "prize": prize,
            "winners": winners,
            "host_id": interaction.user.id,
            "channel_id": target.id,
            "entries": [],
            "ends_at": ends_at.isoformat(),
            "ended": False,
        }

        try:
            msg = await target.send(view=_giveaway_card(giveaway))
        except discord.Forbidden:
            await interaction.response.send_message(view=ui.error("Missing permissions", f"I can't post in {target.mention}."), ephemeral=True)
            return

        await storage.add_giveaway(interaction.guild.id, msg.id, giveaway)
        await interaction.response.send_message(view=ui.success("Giveaway started", f"Posted in {target.mention}."), ephemeral=True)

    @app_commands.command(name="giveaway-end", description="End a giveaway early and draw winner(s) now.")
    @app_commands.describe(message_id="The giveaway message's ID")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def giveaway_end(self, interaction: discord.Interaction, message_id: str) -> None:
        assert interaction.guild is not None
        try:
            mid = int(message_id)
        except ValueError:
            await interaction.response.send_message(view=ui.error("Invalid ID", "That doesn't look like a valid message ID."), ephemeral=True)
            return

        giveaway = await storage.get_giveaway(interaction.guild.id, mid)
        if giveaway is None:
            await interaction.response.send_message(view=ui.error("Not found", "No giveaway with that message ID."), ephemeral=True)
            return
        if giveaway.get("ended"):
            await interaction.response.send_message(view=ui.warn("Already ended", "That giveaway already ended."), ephemeral=True)
            return

        await self._end_giveaway(interaction.guild.id, mid)
        await interaction.response.send_message(view=ui.success("Giveaway ended", "Winners have been drawn."), ephemeral=True)

    @app_commands.command(name="giveaway-reroll", description="Reroll winner(s) for a giveaway that already ended.")
    @app_commands.describe(message_id="The giveaway message's ID")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def giveaway_reroll(self, interaction: discord.Interaction, message_id: str) -> None:
        assert interaction.guild is not None
        try:
            mid = int(message_id)
        except ValueError:
            await interaction.response.send_message(view=ui.error("Invalid ID", "That doesn't look like a valid message ID."), ephemeral=True)
            return

        giveaway = await storage.get_giveaway(interaction.guild.id, mid)
        if giveaway is None:
            await interaction.response.send_message(view=ui.error("Not found", "No giveaway with that message ID."), ephemeral=True)
            return
        if not giveaway.get("ended"):
            await interaction.response.send_message(view=ui.error("Still running", "End the giveaway first with `/giveaway-end`."), ephemeral=True)
            return

        entries = giveaway.get("entries", [])
        if not entries:
            await interaction.response.send_message(view=ui.warn("No entries", "There were no entries to reroll from."), ephemeral=True)
            return

        picks = random.sample(entries, k=min(giveaway["winners"], len(entries)))
        winners_text = ", ".join(f"<@{uid}>" for uid in picks)

        channel = interaction.guild.get_channel(giveaway["channel_id"])
        if isinstance(channel, discord.TextChannel):
            reroll_view = discord.ui.LayoutView(timeout=None)
            reroll_title = f"🎉 Giveaway reroll: {giveaway['prize']}"
            reroll_view.add_item(discord.ui.Container(
                *ui.title_and_body(reroll_title, f"New winner(s): {winners_text}")
            ))
            try:
                await channel.send(view=reroll_view, allowed_mentions=discord.AllowedMentions(users=True))
            except discord.HTTPException:
                pass

        await interaction.response.send_message(view=ui.success("Rerolled", f"New winner(s): {winners_text}"), ephemeral=True)

    # -------------------------------------------------- internals

    async def _end_giveaway(self, guild_id: int, message_id: int) -> None:
        giveaway = await storage.get_giveaway(guild_id, message_id)
        if giveaway is None or giveaway.get("ended"):
            return

        entries = giveaway.get("entries", [])
        picks = random.sample(entries, k=min(giveaway["winners"], len(entries))) if entries else []
        winners_text = ", ".join(f"<@{uid}>" for uid in picks) if picks else None

        await storage.update_giveaway(guild_id, message_id, ended=True, winner_ids=picks)
        giveaway = await storage.get_giveaway(guild_id, message_id)

        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return
        channel = guild.get_channel(giveaway["channel_id"])
        if not isinstance(channel, discord.TextChannel):
            return

        try:
            message = await channel.fetch_message(message_id)
            await message.edit(view=_giveaway_card(giveaway, ended=True, winners_text=winners_text))
        except discord.HTTPException:
            pass

        announce_view = discord.ui.LayoutView(timeout=None)
        end_title = f"🎉 Giveaway ended: {giveaway['prize']}"
        if picks:
            body_text = f"Congratulations {winners_text}! You won **{giveaway['prize']}**."
        else:
            body_text = "Nobody entered, so no winner could be drawn."
        announce_view.add_item(discord.ui.Container(*ui.title_and_body(end_title, body_text)))
        try:
            await channel.send(view=announce_view, allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException:
            pass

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
    cog = Giveaways(bot)
    await bot.add_cog(cog)
    bot.add_view(GenericGiveawayView())
