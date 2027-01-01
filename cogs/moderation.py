from __future__ import annotations

import logging
import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui, storage, checks
from utils.time_parse import parse_duration, DurationError

log = logging.getLogger("bot.moderation")


async def _log_action(bot: commands.Bot, guild: discord.Guild, embed: discord.Embed) -> None:
    """Best-effort mirror of a moderation action into the configured mod-log channel."""
    g = await storage.get_guild(guild.id)
    channel_id = g.get("mod_log_channel")
    if not channel_id:
        return
    channel = guild.get_channel(channel_id)
    if channel is None:
        return
    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        log.warning("Failed to write mod-log entry in guild %s", guild.id)


class Moderation(commands.Cog):
    """Core moderation tools: kick, ban, timeout, warnings, purge, channel locks."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ---------------------------------------------------------- helpers

    def _bot_member(self, guild: discord.Guild) -> discord.Member:
        member = guild.me
        assert member is not None
        return member

    # ---------------------------------------------------------- /kick

    @app_commands.command(name="kick", description="Kick a member from the server.")
    @app_commands.describe(member="The member to kick", reason="Why they're being kicked")
    @app_commands.checks.has_permissions(kick_members=True)
    @app_commands.checks.bot_has_permissions(kick_members=True)
    @app_commands.guild_only()
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided") -> None:
        assert interaction.guild is not None
        err = checks.can_act_on(interaction.user, member, self._bot_member(interaction.guild))  # type: ignore[arg-type]
        if err:
            await interaction.response.send_message(embed=ui.error("Can't do that", err), ephemeral=True)
            return

        try:
            await member.send(embed=ui.warn(
                f"You were kicked from {interaction.guild.name}",
                f"**Reason:** {reason}",
            ))
        except discord.HTTPException:
            pass  # DMs closed — not fatal.

        try:
            await member.kick(reason=f"{interaction.user} ({interaction.user.id}): {reason}")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=ui.error("Missing permissions", "I don't have permission to kick that member."),
                ephemeral=True,
            )
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Kick failed", str(exc)), ephemeral=True)
            return

        result = ui.success("Member kicked", f"{member.mention} (`{member.id}`) was kicked.\n**Reason:** {reason}")
        await interaction.response.send_message(embed=result)
        await _log_action(self.bot, interaction.guild, ui.info(
            "Kick", f"**Target:** {member} (`{member.id}`)\n**Moderator:** {interaction.user}\n**Reason:** {reason}"
        ))

    # ---------------------------------------------------------- /ban

    @app_commands.command(name="ban", description="Ban a member from the server.")
    @app_commands.describe(
        member="The member to ban",
        reason="Why they're being banned",
        delete_message_days="Delete this many days of their recent messages (0-7)",
    )
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.guild_only()
    async def ban(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = "No reason provided",
        delete_message_days: app_commands.Range[int, 0, 7] = 0,
    ) -> None:
        assert interaction.guild is not None
        err = checks.can_act_on(interaction.user, member, self._bot_member(interaction.guild))  # type: ignore[arg-type]
        if err:
            await interaction.response.send_message(embed=ui.error("Can't do that", err), ephemeral=True)
            return

        try:
            await member.send(embed=ui.error(
                f"You were banned from {interaction.guild.name}",
                f"**Reason:** {reason}",
            ))
        except discord.HTTPException:
            pass

        try:
            await member.ban(reason=f"{interaction.user} ({interaction.user.id}): {reason}", delete_message_seconds=delete_message_days * 86400)
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=ui.error("Missing permissions", "I don't have permission to ban that member."),
                ephemeral=True,
            )
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Ban failed", str(exc)), ephemeral=True)
            return

        result = ui.success("Member banned", f"{member.mention} (`{member.id}`) was banned.\n**Reason:** {reason}")
        await interaction.response.send_message(embed=result)
        await _log_action(self.bot, interaction.guild, ui.info(
            "Ban", f"**Target:** {member} (`{member.id}`)\n**Moderator:** {interaction.user}\n**Reason:** {reason}"
        ))

    # ---------------------------------------------------------- /unban

    @app_commands.command(name="unban", description="Unban a user by their ID.")
    @app_commands.describe(user_id="The Discord user ID to unban", reason="Why they're being unbanned")
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.guild_only()
    async def unban(self, interaction: discord.Interaction, user_id: str, reason: str = "No reason provided") -> None:
        assert interaction.guild is not None
        try:
            uid = int(user_id)
        except ValueError:
            await interaction.response.send_message(embed=ui.error("Invalid ID", "That doesn't look like a valid user ID."), ephemeral=True)
            return

        try:
            ban_entry = await interaction.guild.fetch_ban(discord.Object(id=uid))
        except discord.NotFound:
            await interaction.response.send_message(embed=ui.error("Not banned", "That user isn't banned here."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Lookup failed", str(exc)), ephemeral=True)
            return

        try:
            await interaction.guild.unban(ban_entry.user, reason=f"{interaction.user} ({interaction.user.id}): {reason}")
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Unban failed", str(exc)), ephemeral=True)
            return

        await interaction.response.send_message(
            embed=ui.success("User unbanned", f"{ban_entry.user} (`{uid}`) was unbanned.\n**Reason:** {reason}")
        )
        await _log_action(self.bot, interaction.guild, ui.info(
            "Unban", f"**Target:** {ban_entry.user} (`{uid}`)\n**Moderator:** {interaction.user}\n**Reason:** {reason}"
        ))

    # ---------------------------------------------------------- /timeout

    @app_commands.command(name="timeout", description="Time out a member so they can't send messages or join voice.")
    @app_commands.describe(member="The member to time out", duration="e.g. 10m, 2h, 1d, 1h30m", reason="Why they're being timed out")
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def timeout(self, interaction: discord.Interaction, member: discord.Member, duration: str, reason: str = "No reason provided") -> None:
        assert interaction.guild is not None
        err = checks.can_act_on(interaction.user, member, self._bot_member(interaction.guild))  # type: ignore[arg-type]
        if err:
            await interaction.response.send_message(embed=ui.error("Can't do that", err), ephemeral=True)
            return

        try:
            delta = parse_duration(duration)
        except DurationError as exc:
            await interaction.response.send_message(embed=ui.error("Invalid duration", str(exc)), ephemeral=True)
            return

        try:
            await member.timeout(delta, reason=f"{interaction.user} ({interaction.user.id}): {reason}")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=ui.error("Missing permissions", "I don't have permission to time out that member."),
                ephemeral=True,
            )
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Timeout failed", str(exc)), ephemeral=True)
            return

        until = discord.utils.utcnow() + delta
        result = ui.success(
            "Member timed out",
            f"{member.mention} (`{member.id}`) is timed out until <t:{int(until.timestamp())}:F>.\n**Reason:** {reason}",
        )
        await interaction.response.send_message(embed=result)
        await _log_action(self.bot, interaction.guild, ui.info(
            "Timeout", f"**Target:** {member} (`{member.id}`)\n**Duration:** {duration}\n**Moderator:** {interaction.user}\n**Reason:** {reason}"
        ))

    # ---------------------------------------------------------- /untimeout

    @app_commands.command(name="untimeout", description="Remove an active timeout from a member.")
    @app_commands.describe(member="The member to remove the timeout from")
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def untimeout(self, interaction: discord.Interaction, member: discord.Member) -> None:
        assert interaction.guild is not None
        try:
            await member.timeout(None, reason=f"Timeout removed by {interaction.user} ({interaction.user.id})")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=ui.error("Missing permissions", "I don't have permission to do that."), ephemeral=True
            )
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Failed", str(exc)), ephemeral=True)
            return

        await interaction.response.send_message(embed=ui.success("Timeout removed", f"{member.mention}'s timeout was cleared."))

    # ---------------------------------------------------------- /warn

    @app_commands.command(name="warn", description="Log a warning against a member.")
    @app_commands.describe(member="The member to warn", reason="Why they're being warned")
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def warn(self, interaction: discord.Interaction, member: discord.Member, reason: str) -> None:
        assert interaction.guild is not None
        warning = {
            "reason": reason,
            "moderator_id": interaction.user.id,
            "moderator_name": str(interaction.user),
            "at": discord.utils.utcnow().isoformat(),
        }
        total = await storage.add_warning(interaction.guild.id, member.id, warning)

        try:
            await member.send(embed=ui.warn(
                f"You were warned in {interaction.guild.name}", f"**Reason:** {reason}",
            ))
        except discord.HTTPException:
            pass

        await interaction.response.send_message(
            embed=ui.success("Warning logged", f"{member.mention} now has **{total}** warning(s).\n**Reason:** {reason}")
        )
        await _log_action(self.bot, interaction.guild, ui.info(
            "Warn", f"**Target:** {member} (`{member.id}`)\n**Moderator:** {interaction.user}\n**Reason:** {reason}\n**Total warnings:** {total}"
        ))

    # ---------------------------------------------------------- /warnings

    @app_commands.command(name="warnings", description="List a member's warnings.")
    @app_commands.describe(member="The member to check")
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def warnings(self, interaction: discord.Interaction, member: discord.Member) -> None:
        assert interaction.guild is not None
        entries = await storage.get_warnings(interaction.guild.id, member.id)
        if not entries:
            await interaction.response.send_message(
                embed=ui.info("No warnings", f"{member.mention} has no warnings on record."), ephemeral=True
            )
            return

        lines = []
        for i, w in enumerate(entries[-10:], start=max(1, len(entries) - 9)):
            lines.append(f"**#{i}** — {w['reason']}\n-# by {w['moderator_name']} • {w['at'][:10]}")
        description = "\n\n".join(lines)
        if len(entries) > 10:
            description += f"\n\n-# ...and {len(entries) - 10} more not shown."

        await interaction.response.send_message(
            embed=ui.info(f"Warnings for {member}", description, footer=f"{len(entries)} total"),
            ephemeral=True,
        )

    # ---------------------------------------------------------- /clearwarnings

    @app_commands.command(name="clearwarnings", description="Clear all warnings for a member.")
    @app_commands.describe(member="The member to clear warnings for")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def clearwarnings(self, interaction: discord.Interaction, member: discord.Member) -> None:
        assert interaction.guild is not None
        removed = await storage.clear_warnings(interaction.guild.id, member.id)
        await interaction.response.send_message(
            embed=ui.success("Warnings cleared", f"Removed **{removed}** warning(s) for {member.mention}.")
        )

    # ---------------------------------------------------------- /purge

    @app_commands.command(name="purge", description="Bulk delete recent messages in this channel.")
    @app_commands.describe(amount="How many messages to delete (1-100)", member="Only delete messages from this member")
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True, read_message_history=True)
    @app_commands.guild_only()
    async def purge(self, interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100], member: discord.Member | None = None) -> None:
        if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(embed=ui.error("Can't purge here", "This isn't a text channel."), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        def check(msg: discord.Message) -> bool:
            return member is None or msg.author.id == member.id

        try:
            deleted = await interaction.channel.purge(limit=amount, check=check)
        except discord.Forbidden:
            await interaction.followup.send(embed=ui.error("Missing permissions", "I can't delete messages here."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.followup.send(embed=ui.error("Purge failed", str(exc)), ephemeral=True)
            return

        who = f" from {member.mention}" if member else ""
        await interaction.followup.send(embed=ui.success("Messages purged", f"Deleted **{len(deleted)}** message(s){who}."), ephemeral=True)

    # ---------------------------------------------------------- /lock & /unlock

    @app_commands.command(name="lock", description="Prevent @everyone from sending messages in this channel.")
    @app_commands.describe(reason="Why the channel is being locked")
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def lock(self, interaction: discord.Interaction, reason: str = "No reason provided") -> None:
        assert interaction.guild is not None
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(embed=ui.error("Can't lock here", "This isn't a standard text channel."), ephemeral=True)
            return

        everyone = interaction.guild.default_role
        overwrite = channel.overwrites_for(everyone)
        overwrite.send_messages = False
        try:
            await channel.set_permissions(everyone, overwrite=overwrite, reason=reason)
        except discord.Forbidden:
            await interaction.response.send_message(embed=ui.error("Missing permissions", "I can't edit this channel's permissions."), ephemeral=True)
            return

        await interaction.response.send_message(embed=ui.success("Channel locked", f"🔒 Only staff can send messages here now.\n**Reason:** {reason}"))

    @app_commands.command(name="unlock", description="Allow @everyone to send messages in this channel again.")
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def unlock(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(embed=ui.error("Can't unlock here", "This isn't a standard text channel."), ephemeral=True)
            return

        everyone = interaction.guild.default_role
        overwrite = channel.overwrites_for(everyone)
        overwrite.send_messages = None
        try:
            await channel.set_permissions(everyone, overwrite=overwrite, reason=f"Unlocked by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(embed=ui.error("Missing permissions", "I can't edit this channel's permissions."), ephemeral=True)
            return

        await interaction.response.send_message(embed=ui.success("Channel unlocked", "🔓 Everyone can send messages here again."))

    # ---------------------------------------------------------- /slowmode

    @app_commands.command(name="slowmode", description="Set slowmode delay for this channel.")
    @app_commands.describe(seconds="Delay in seconds (0 to disable, max 21600)")
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def slowmode(self, interaction: discord.Interaction, seconds: app_commands.Range[int, 0, 21600]) -> None:
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(embed=ui.error("Can't set slowmode here", "This isn't a standard text channel."), ephemeral=True)
            return

        try:
            await channel.edit(slowmode_delay=seconds)
        except discord.Forbidden:
            await interaction.response.send_message(embed=ui.error("Missing permissions", "I can't edit this channel."), ephemeral=True)
            return

        if seconds == 0:
            await interaction.response.send_message(embed=ui.success("Slowmode disabled", "Members can send messages freely again."))
        else:
            await interaction.response.send_message(embed=ui.success("Slowmode set", f"Members must now wait **{seconds}s** between messages."))

    # ---------------------------------------------------------- /nickname

    @app_commands.command(name="nickname", description="Change a member's nickname.")
    @app_commands.describe(member="The member to rename", new_nickname="Leave empty to reset to their username")
    @app_commands.checks.has_permissions(manage_nicknames=True)
    @app_commands.checks.bot_has_permissions(manage_nicknames=True)
    @app_commands.guild_only()
    async def nickname(self, interaction: discord.Interaction, member: discord.Member, new_nickname: str | None = None) -> None:
        assert interaction.guild is not None
        err = checks.can_act_on(interaction.user, member, self._bot_member(interaction.guild))  # type: ignore[arg-type]
        if err:
            await interaction.response.send_message(embed=ui.error("Can't do that", err), ephemeral=True)
            return

        try:
            await member.edit(nick=new_nickname, reason=f"Changed by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(embed=ui.error("Missing permissions", "I can't rename that member."), ephemeral=True)
            return

        if new_nickname:
            await interaction.response.send_message(embed=ui.success("Nickname changed", f"{member.mention} is now **{new_nickname}**."))
        else:
            await interaction.response.send_message(embed=ui.success("Nickname reset", f"{member.mention}'s nickname was reset."))

    # ---------------------------------------------------------- /modlog-setup

    @app_commands.command(name="modlog-setup", description="Set the channel where moderation actions get logged.")
    @app_commands.describe(channel="The channel to send mod-log entries to")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def modlog_setup(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        assert interaction.guild is not None
        await storage.update_guild(interaction.guild.id, mod_log_channel=channel.id)
        await interaction.response.send_message(embed=ui.success("Mod-log configured", f"Moderation actions will now be logged in {channel.mention}."))

    # ---------------------------------------------------------- error handler

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        embed = _friendly_error(error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            pass


def _friendly_error(error: app_commands.AppCommandError) -> discord.Embed:
    if isinstance(error, app_commands.MissingPermissions):
        perms = ", ".join(error.missing_permissions)
        return ui.error("Missing permissions", f"You need the following permission(s): `{perms}`.")
    if isinstance(error, app_commands.BotMissingPermissions):
        perms = ", ".join(error.missing_permissions)
        return ui.error("I'm missing permissions", f"I need the following permission(s): `{perms}`.")
    if isinstance(error, app_commands.NoPrivateMessage):
        return ui.error("Server only", "This command can only be used in a server.")
    if isinstance(error, app_commands.CommandOnCooldown):
        return ui.error("Slow down", f"Try again in {error.retry_after:.1f}s.")
    log.exception("Unhandled app command error", exc_info=error)
    return ui.error("Something went wrong", "That command hit an unexpected error and has been logged.")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))
