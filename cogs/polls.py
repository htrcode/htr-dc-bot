from __future__ import annotations

import logging
import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.polls")


class Polls(commands.Cog):
    """Wraps Discord's native poll object — it handles vote counting,
    live results, and auto-closing on its own, so there's no custom
    storage needed here."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="poll", description="Create a poll (up to 10 options).")
    @app_commands.describe(
        question="The poll question",
        option1="Option 1",
        option2="Option 2",
        option3="Option 3 (optional)",
        option4="Option 4 (optional)",
        option5="Option 5 (optional)",
        option6="Option 6 (optional)",
        option7="Option 7 (optional)",
        option8="Option 8 (optional)",
        option9="Option 9 (optional)",
        option10="Option 10 (optional)",
        duration_hours="How long the poll runs, in hours (default 24, max 768 = 32 days)",
        multiselect="Allow picking more than one option (default off)",
        channel="Channel to post it in (defaults to this channel)",
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def poll(
        self,
        interaction: discord.Interaction,
        question: str,
        option1: str,
        option2: str,
        option3: str | None = None,
        option4: str | None = None,
        option5: str | None = None,
        option6: str | None = None,
        option7: str | None = None,
        option8: str | None = None,
        option9: str | None = None,
        option10: str | None = None,
        duration_hours: app_commands.Range[int, 1, 768] = 24,
        multiselect: bool = False,
        channel: discord.TextChannel | None = None,
    ) -> None:
        options = [o for o in [option1, option2, option3, option4, option5, option6, option7, option8, option9, option10] if o]
        if len(options) < 2:
            await interaction.response.send_message(embed=ui.error("Need more options", "A poll needs at least 2 options."), ephemeral=True)
            return
        if len(set(o.strip().lower() for o in options)) != len(options):
            await interaction.response.send_message(embed=ui.error("Duplicate options", "Each option must be different."), ephemeral=True)
            return

        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(embed=ui.error("Can't post here", "Pick a normal text channel."), ephemeral=True)
            return

        native_poll = discord.Poll(
            question=question[:300],
            duration=dt.timedelta(hours=duration_hours),
            multiple=multiselect,
        )
        for option in options:
            native_poll.add_answer(text=option[:55])

        try:
            await target.send(poll=native_poll)
        except discord.Forbidden:
            await interaction.response.send_message(embed=ui.error("Missing permissions", f"I can't post in {target.mention}."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Couldn't post poll", str(exc)), ephemeral=True)
            return

        await interaction.response.send_message(embed=ui.success("Poll posted", f"Posted in {target.mention}, running for {duration_hours}h."), ephemeral=True)

    @app_commands.command(name="poll-end", description="End a poll early and finalize the results.")
    @app_commands.describe(message_id="The poll message's ID", channel="Channel the poll was posted in (defaults to this channel)")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def poll_end(self, interaction: discord.Interaction, message_id: str, channel: discord.TextChannel | None = None) -> None:
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(embed=ui.error("Can't do that here", "Pick a normal text channel."), ephemeral=True)
            return
        try:
            mid = int(message_id)
        except ValueError:
            await interaction.response.send_message(embed=ui.error("Invalid ID", "That doesn't look like a valid message ID."), ephemeral=True)
            return

        try:
            message = await target.fetch_message(mid)
        except discord.NotFound:
            await interaction.response.send_message(embed=ui.error("Not found", "No message with that ID in that channel."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Couldn't fetch message", str(exc)), ephemeral=True)
            return

        if message.poll is None:
            await interaction.response.send_message(embed=ui.error("Not a poll", "That message doesn't have a poll attached."), ephemeral=True)
            return

        try:
            await message.poll.end()
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Couldn't end poll", str(exc)), ephemeral=True)
            return

        await interaction.response.send_message(embed=ui.success("Poll ended", "Results are now finalized on the original message."), ephemeral=True)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        embed = _friendly_error(error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Polls(bot))
