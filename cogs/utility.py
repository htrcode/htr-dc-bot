from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui, storage


class Utility(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ping", description="Check the bot's latency.")
    async def ping(self, interaction: discord.Interaction) -> None:
        latency_ms = round(self.bot.latency * 1000)
        await interaction.response.send_message(embed=ui.info("Pong! 🏓", f"Gateway latency: **{latency_ms}ms**"), ephemeral=True)

    @app_commands.command(name="serverinfo", description="Show information about this server.")
    @app_commands.guild_only()
    async def serverinfo(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        created = int(guild.created_at.timestamp())
        description = (
            f"**Owner:** <@{guild.owner_id}>\n"
            f"**Members:** {guild.member_count}\n"
            f"**Created:** <t:{created}:D> (<t:{created}:R>)\n"
            f"**Roles:** {len(guild.roles)}\n"
            f"**Channels:** {len(guild.channels)}\n"
            f"**Boosts:** {guild.premium_subscription_count or 0} (level {guild.premium_tier})"
        )
        await interaction.response.send_message(embed=ui.info(guild.name, description))

    @app_commands.command(name="userinfo", description="Show information about a member.")
    @app_commands.describe(member="The member to look up (defaults to you)")
    @app_commands.guild_only()
    async def userinfo(self, interaction: discord.Interaction, member: discord.Member | None = None) -> None:
        target = member or interaction.user
        assert isinstance(target, discord.Member)
        created = int(target.created_at.timestamp())
        joined = int(target.joined_at.timestamp()) if target.joined_at else None
        roles = ", ".join(r.mention for r in target.roles if not r.is_default()) or "None"

        description = (
            f"**ID:** `{target.id}`\n"
            f"**Account created:** <t:{created}:D> (<t:{created}:R>)\n"
        )
        if joined:
            description += f"**Joined server:** <t:{joined}:D> (<t:{joined}:R>)\n"
        description += f"**Roles:** {roles}"

        await interaction.response.send_message(embed=ui.info(str(target), description))

    @app_commands.command(name="branding-tagline", description="Set (or clear) the small line shown under every embed's title, bot-wide.")
    @app_commands.describe(text="The tagline text, e.g. 'HectorHosting • Fast • Secure • Reliable'. Leave empty to remove it.")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def branding_tagline(self, interaction: discord.Interaction, text: str | None = None) -> None:
        await storage.set_brand_tagline(text)
        ui.set_tagline(text)
        if text:
            await interaction.response.send_message(
                embed=ui.success("Tagline updated", f"Every embed will now show:\n-# {text}"),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(embed=ui.success("Tagline cleared", "Embeds will no longer show a tagline."), ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Utility(bot))
