from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.announce")


class AnnounceDescriptionModal(discord.ui.Modal, title="Announcement text"):
    """The description is collected via modal (not a slash option)
    because it's the one field that genuinely needs multiple lines —
    Discord's slash-command text options are single-line only."""

    description = discord.ui.TextInput(
        label="Description",
        placeholder="The main announcement text...",
        style=discord.TextStyle.paragraph,
        max_length=3900,
        required=True,
    )

    def __init__(
        self,
        cog: "Announce",
        *,
        channel: discord.TextChannel,
        title: str,
        author_name: str | None,
        author_icon: str | None,
        image_url: str | None,
        thumbnail_url: str | None,
        footer_text: str | None,
        footer_icon: str | None,
    ) -> None:
        super().__init__()
        self.cog = cog
        self.channel = channel
        self.title_ = title
        self.author_name = author_name
        self.author_icon = author_icon
        self.image_url = image_url
        self.thumbnail_url = thumbnail_url
        self.footer_text = footer_text
        self.footer_icon = footer_icon

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.send_announcement(
            interaction,
            channel=self.channel,
            title=self.title_,
            description=str(self.description.value),
            author_name=self.author_name,
            author_icon=self.author_icon,
            image_url=self.image_url,
            thumbnail_url=self.thumbnail_url,
            footer_text=self.footer_text,
            footer_icon=self.footer_icon,
        )


class Announce(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="announce", description="Send a formatted announcement to a channel.")
    @app_commands.describe(
        channel="Channel to post the announcement in",
        title="Announcement title (required)",
        author_name="Small name shown above the title (optional)",
        author_icon="Icon URL shown next to the author name (optional)",
        image_url="Large image shown in the announcement (optional)",
        thumbnail_url="Small corner thumbnail image (optional)",
        footer_text="Small text shown at the bottom (optional)",
        footer_icon="Icon URL shown next to the footer text (optional)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def announce(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        title: str,
        author_name: str | None = None,
        author_icon: str | None = None,
        image_url: str | None = None,
        thumbnail_url: str | None = None,
        footer_text: str | None = None,
        footer_icon: str | None = None,
    ) -> None:
        for label, url in (("author_icon", author_icon), ("image_url", image_url), ("thumbnail_url", thumbnail_url), ("footer_icon", footer_icon)):
            if not ui.is_valid_url(url):
                await interaction.response.send_message(embed=ui.error("Invalid URL", f"`{label}` must be a full `http(s)://` link."), ephemeral=True)
                return

        modal = AnnounceDescriptionModal(
            self,
            channel=channel,
            title=title,
            author_name=author_name,
            author_icon=author_icon,
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            footer_text=footer_text,
            footer_icon=footer_icon,
        )
        await interaction.response.send_modal(modal)

    async def send_announcement(
        self,
        interaction: discord.Interaction,
        *,
        channel: discord.TextChannel,
        title: str,
        description: str,
        author_name: str | None,
        author_icon: str | None,
        image_url: str | None,
        thumbnail_url: str | None,
        footer_text: str | None,
        footer_icon: str | None,
    ) -> None:
        embed, view = ui.rich_card(
            title=title,
            description=description,
            author_name=author_name,
            author_icon=author_icon,
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            footer_text=footer_text,
            footer_icon=footer_icon,
        )
        try:
            await channel.send(embed=embed, view=view)
        except discord.Forbidden:
            await interaction.response.send_message(embed=ui.error("Missing permissions", f"I can't post in {channel.mention}."), ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=ui.error("Couldn't post announcement", str(exc)), ephemeral=True)
            return

        await interaction.response.send_message(embed=ui.success("Announcement posted", f"Posted in {channel.mention}."), ephemeral=True)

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
    await bot.add_cog(Announce(bot))
