from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui, storage
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.welcome")

MAX_LINKS = 5


def _apply_placeholders(text: str | None, member: discord.Member) -> str:
    """Supported placeholders: {mention}, {member}, {member_tag},
    {server}, {member_count}."""
    if not text:
        return ""
    return (
        text
        .replace("{mention}", member.mention)
        .replace("{member_tag}", str(member))
        .replace("{member}", member.display_name)
        .replace("{server}", member.guild.name)
        .replace("{member_count}", str(member.guild.member_count))
    )


class WelcomeDescriptionModal(discord.ui.Modal, title="Welcome message text"):
    description = discord.ui.TextInput(
        label="Description",
        placeholder="Welcome {mention} to {server}! ...",
        style=discord.TextStyle.paragraph,
        max_length=3900,
        required=True,
    )

    def __init__(self, cog: "Welcome", *, title: str, view_kwargs: dict) -> None:
        super().__init__()
        self.cog = cog
        self.title_ = title
        self.view_kwargs = view_kwargs

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.cog.save_message(interaction, title=self.title_, description=str(self.description.value), **self.view_kwargs)


class Welcome(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # -------------------------------------------------- events

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot:
            return
        g = await storage.get_guild(member.guild.id)
        channel_id = g.get("welcome_channel")
        if not channel_id or not g.get("welcome_title"):
            return
        channel = member.guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        links = [(l.get("label") or "Link", l["url"]) for l in (g.get("welcome_links") or []) if l.get("url")]
        items = ui.rich_card_items(
            title=_apply_placeholders(g.get("welcome_title"), member),
            description=_apply_placeholders(g.get("welcome_description"), member),
            author_name=_apply_placeholders(g.get("welcome_author_name"), member) or None,
            author_icon=g.get("welcome_author_icon"),
            image_url=g.get("welcome_image"),
            thumbnail_url=g.get("welcome_thumbnail"),
            footer_text=_apply_placeholders(g.get("welcome_footer_text"), member) or None,
            footer_icon=g.get("welcome_footer_icon"),
            links=links,
        )
        if g.get("welcome_ping", True):
            items.insert(0, discord.ui.TextDisplay(member.mention))

        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(*items))

        try:
            await channel.send(view=view, allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException:
            log.warning("Failed to send welcome message in guild %s", member.guild.id)

    # -------------------------------------------------- setup commands

    @app_commands.command(name="welcome-setup", description="Configure where welcome messages are posted.")
    @app_commands.describe(
        channel="Channel new-member welcome messages get posted in",
        ping="Also mention the new member above the card (default on)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def welcome_setup(self, interaction: discord.Interaction, channel: discord.TextChannel, ping: bool = True) -> None:
        assert interaction.guild is not None
        await storage.update_guild(interaction.guild.id, welcome_channel=channel.id, welcome_ping=ping)
        await interaction.response.send_message(
            view=ui.success("Welcome channel set", f"New members will be greeted in {channel.mention}.\nUse `/welcome-message` to set what it says, and `/welcome-test` to preview it."),
            ephemeral=True,
        )

    @app_commands.command(name="welcome-message", description="Set (or edit) the welcome card's content and link buttons.")
    @app_commands.describe(
        title="Card title (required). Supports {mention}, {member}, {server}, {member_count}",
        ticket_channel="Adds a button linking to your ticket channel (optional)",
        ticket_label="Label for the ticket button (optional, default '🎫 Get Support')",
        website_url="Adds a website link button (optional)",
        website_label="Label for the website button (optional, default '🌐 Website')",
        link1_label="Label for an additional link button (optional)",
        link1_url="URL for that additional link (optional)",
        link2_label="Label for a second additional link button (optional)",
        link2_url="URL for that second additional link (optional)",
        link3_label="Label for a third additional link button (optional)",
        link3_url="URL for that third additional link (optional)",
        author_name="Small name shown above the title (optional). Supports the same placeholders",
        author_icon="Icon URL shown next to the author name (optional)",
        image_url="Large image shown in the card (optional)",
        thumbnail_url="Small corner thumbnail image (optional)",
        footer_text="Small text shown at the bottom (optional). Supports the same placeholders",
        footer_icon="Icon URL shown next to the footer text (optional)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def welcome_message(
        self,
        interaction: discord.Interaction,
        title: str,
        ticket_channel: discord.TextChannel | None = None,
        ticket_label: str | None = None,
        website_url: str | None = None,
        website_label: str | None = None,
        link1_label: str | None = None,
        link1_url: str | None = None,
        link2_label: str | None = None,
        link2_url: str | None = None,
        link3_label: str | None = None,
        link3_url: str | None = None,
        author_name: str | None = None,
        author_icon: str | None = None,
        image_url: str | None = None,
        thumbnail_url: str | None = None,
        footer_text: str | None = None,
        footer_icon: str | None = None,
    ) -> None:
        assert interaction.guild is not None

        for label, url in (
            ("author_icon", author_icon), ("image_url", image_url), ("thumbnail_url", thumbnail_url),
            ("footer_icon", footer_icon), ("website_url", website_url),
            ("link1_url", link1_url), ("link2_url", link2_url), ("link3_url", link3_url),
        ):
            if not ui.is_valid_url(url):
                await interaction.response.send_message(view=ui.error("Invalid URL", f"`{label}` must be a full `http(s)://` link."), ephemeral=True)
                return

        links: list[dict] = []
        if ticket_channel is not None:
            links.append({"label": ticket_label or "🎫 Get Support", "url": f"https://discord.com/channels/{interaction.guild.id}/{ticket_channel.id}"})
        if website_url:
            links.append({"label": website_label or "🌐 Website", "url": website_url})
        if link1_url:
            links.append({"label": link1_label or "Link", "url": link1_url})
        if link2_url:
            links.append({"label": link2_label or "Link", "url": link2_url})
        if link3_url:
            links.append({"label": link3_label or "Link", "url": link3_url})
        links = links[:MAX_LINKS]

        view_kwargs = dict(
            author_name=author_name,
            author_icon=author_icon,
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            footer_text=footer_text,
            footer_icon=footer_icon,
            links=links,
        )
        modal = WelcomeDescriptionModal(self, title=title, view_kwargs=view_kwargs)
        await interaction.response.send_modal(modal)

    async def save_message(
        self,
        interaction: discord.Interaction,
        *,
        title: str,
        description: str,
        author_name: str | None,
        author_icon: str | None,
        image_url: str | None,
        thumbnail_url: str | None,
        footer_text: str | None,
        footer_icon: str | None,
        links: list[dict],
    ) -> None:
        assert interaction.guild is not None
        await storage.update_guild(
            interaction.guild.id,
            welcome_title=title,
            welcome_description=description,
            welcome_author_name=author_name,
            welcome_author_icon=author_icon,
            welcome_image=image_url,
            welcome_thumbnail=thumbnail_url,
            welcome_footer_text=footer_text,
            welcome_footer_icon=footer_icon,
            welcome_links=links,
        )
        g = await storage.get_guild(interaction.guild.id)
        note = "Run `/welcome-test` to preview it." if g.get("welcome_channel") else "Run `/welcome-setup` to pick a channel for it — nothing will be posted until you do."
        await interaction.response.send_message(view=ui.success("Welcome message saved", note), ephemeral=True)

    @app_commands.command(name="welcome-test", description="Preview the welcome card as if you just joined.")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def welcome_test(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        member = interaction.user
        assert isinstance(member, discord.Member)
        g = await storage.get_guild(interaction.guild.id)
        if not g.get("welcome_title"):
            await interaction.response.send_message(view=ui.error("Not configured yet", "Run `/welcome-message` first."), ephemeral=True)
            return

        links = [(l.get("label") or "Link", l["url"]) for l in (g.get("welcome_links") or []) if l.get("url")]
        items = ui.rich_card_items(
            title=_apply_placeholders(g.get("welcome_title"), member),
            description=_apply_placeholders(g.get("welcome_description"), member),
            author_name=_apply_placeholders(g.get("welcome_author_name"), member) or None,
            author_icon=g.get("welcome_author_icon"),
            image_url=g.get("welcome_image"),
            thumbnail_url=g.get("welcome_thumbnail"),
            footer_text=_apply_placeholders(g.get("welcome_footer_text"), member) or None,
            footer_icon=g.get("welcome_footer_icon"),
            links=links,
        )
        items.insert(0, discord.ui.TextDisplay("-# Preview — only you can see this"))
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(*items))
        await interaction.response.send_message(view=view, ephemeral=True)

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
    await bot.add_cog(Welcome(bot))
