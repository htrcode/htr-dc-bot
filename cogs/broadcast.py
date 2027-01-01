from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.broadcast")

BROADCAST_CONFIRM_ID = "broadcast:confirm"
BROADCAST_CANCEL_ID = "broadcast:cancel"

# Delay between individual DMs. This is deliberately conservative —
# Discord doesn't publish an official DM-specific rate limit, but
# opening hundreds/thousands of new DM channels back-to-back is a
# classic self-bot-ban trigger (it looks identical to spam/raid
# behaviour). ~1.5s/DM keeps well clear of that while still finishing
# a 1,000-member server in well under an hour. On top of the fixed
# delay we also back off extra whenever Discord itself returns a 429.
DM_DELAY_SECONDS = 1.5
PROGRESS_EVERY = 100


class BroadcastDescriptionModal(discord.ui.Modal, title="DM broadcast text"):
    description = discord.ui.TextInput(
        label="Description",
        placeholder="The message every member will receive...",
        style=discord.TextStyle.paragraph,
        max_length=3900,
        required=True,
    )

    def __init__(self, cog: "Broadcast", *, title: str, view_kwargs: dict) -> None:
        super().__init__()
        self.cog = cog
        self.title_ = title
        self.view_kwargs = view_kwargs

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.view_kwargs["title"] = self.title_
        self.view_kwargs["description"] = str(self.description.value)
        await self.cog.show_confirmation(interaction, self.view_kwargs)


class ConfirmBroadcastButton(discord.ui.Button):
    def __init__(self, cog: "Broadcast", view_kwargs: dict) -> None:
        super().__init__(label="Send to everyone", style=discord.ButtonStyle.danger, emoji="📨", custom_id=BROADCAST_CONFIRM_ID)
        self.cog = cog
        self.view_kwargs = view_kwargs

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            embed=ui.info("Broadcast started", "Sending in the background — progress updates will be DM'd to you here."),
            view=None,
        )
        assert interaction.guild is not None
        asyncio.create_task(self.cog.run_broadcast(interaction.guild, interaction.user, self.view_kwargs))


class CancelBroadcastButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️", custom_id=BROADCAST_CANCEL_ID)

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(embed=ui.info("Cancelled", "No messages were sent."), view=None)


class ConfirmBroadcastView(ui.PersistentView):
    def __init__(self, cog: "Broadcast", *, member_count: int, view_kwargs: dict) -> None:
        super().__init__(timeout=120)
        eta_minutes = round((member_count * DM_DELAY_SECONDS) / 60, 1)
        self.embed = ui.build_embed(
            title="⚠️ Send a DM to every member?",
            description=(
                f"This will attempt to message roughly **{member_count}** member(s) "
                f"(bots are skipped). It's rate-limited to avoid Discord flagging the bot, "
                f"so it'll take about **{eta_minutes} min**. You'll get progress updates by DM.\n\n"
                f"This can't be undone once started."
            ),
        )
        self.add_item(ConfirmBroadcastButton(cog, view_kwargs))
        self.add_item(CancelBroadcastButton())


class Broadcast(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="dm-all", description="DM every member of this server with an announcement-style message.")
    @app_commands.describe(
        title="Message title (required)",
        ticket_channel="Adds a button linking to your ticket channel (optional)",
        website_url="Adds a website link button (optional)",
        website_label="Label for the website button (optional, default 'Website')",
        extra_link_1_label="Label for an additional link button (optional)",
        extra_link_1_url="URL for that additional link (optional)",
        extra_link_2_label="Label for a second additional link button (optional)",
        extra_link_2_url="URL for that second additional link (optional)",
        author_name="Small name shown above the title (optional)",
        author_icon="Icon URL shown next to the author name (optional)",
        image_url="Large image shown in the message (optional)",
        thumbnail_url="Small corner thumbnail image (optional)",
        footer_text="Small text shown at the bottom (optional)",
        footer_icon="Icon URL shown next to the footer text (optional)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def dm_all(
        self,
        interaction: discord.Interaction,
        title: str,
        ticket_channel: discord.TextChannel | None = None,
        website_url: str | None = None,
        website_label: str | None = None,
        extra_link_1_label: str | None = None,
        extra_link_1_url: str | None = None,
        extra_link_2_label: str | None = None,
        extra_link_2_url: str | None = None,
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
            ("extra_link_1_url", extra_link_1_url), ("extra_link_2_url", extra_link_2_url),
        ):
            if not ui.is_valid_url(url):
                await interaction.response.send_message(embed=ui.error("Invalid URL", f"`{label}` must be a full `http(s)://` link."), ephemeral=True)
                return

        links: list[tuple[str, str]] = []
        if ticket_channel is not None:
            links.append(("🎫 Create Ticket", f"https://discord.com/channels/{interaction.guild.id}/{ticket_channel.id}"))
        if website_url:
            links.append((website_label or "🌐 Website", website_url))
        if extra_link_1_url:
            links.append((extra_link_1_label or "Link", extra_link_1_url))
        if extra_link_2_url:
            links.append((extra_link_2_label or "Link", extra_link_2_url))

        view_kwargs = dict(
            author_name=author_name,
            author_icon=author_icon,
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            footer_text=footer_text,
            footer_icon=footer_icon,
            links=links,
        )

        modal = BroadcastDescriptionModal(self, title=title, view_kwargs=view_kwargs)
        await interaction.response.send_modal(modal)

    async def show_confirmation(self, interaction: discord.Interaction, view_kwargs: dict) -> None:
        assert interaction.guild is not None
        member_count = sum(1 for m in interaction.guild.members if not m.bot) or interaction.guild.member_count or 0
        confirm_view = ConfirmBroadcastView(self, member_count=member_count, view_kwargs=view_kwargs)
        await interaction.response.send_message(
            embed=confirm_view.embed,
            view=confirm_view,
            ephemeral=True,
        )

    async def run_broadcast(self, guild: discord.Guild, admin: discord.abc.User, view_kwargs: dict) -> None:
        sent = failed = closed_dms = 0
        total = 0

        try:
            async for member in guild.fetch_members(limit=None):
                if member.bot:
                    continue
                total += 1
                card_embed, card_view = ui.rich_card(**view_kwargs)
                try:
                    await member.send(embed=card_embed, view=card_view)
                    sent += 1
                except discord.Forbidden:
                    closed_dms += 1
                except discord.HTTPException as exc:
                    status = getattr(exc, "status", None)
                    if status == 429:
                        retry_after = getattr(exc, "retry_after", 5) or 5
                        await asyncio.sleep(retry_after + 1)
                        try:
                            retry_embed, retry_view = ui.rich_card(**view_kwargs)
                            await member.send(embed=retry_embed, view=retry_view)
                            sent += 1
                        except discord.HTTPException:
                            failed += 1
                    else:
                        failed += 1

                await asyncio.sleep(DM_DELAY_SECONDS)

                if total % PROGRESS_EVERY == 0:
                    await self._notify(admin, ui.info(
                        "Broadcast progress",
                        f"Processed **{total}** member(s) so far — {sent} sent, {closed_dms} have DMs closed, {failed} failed.",
                    ))
        except discord.HTTPException:
            log.exception("Broadcast failed while listing members for guild %s", guild.id)
            await self._notify(admin, ui.error("Broadcast interrupted", "Something went wrong while fetching the member list. Partial results may have been sent."))
            return

        await self._notify(admin, ui.success(
            "Broadcast finished",
            f"**Total processed:** {total}\n**Sent:** {sent}\n**DMs closed:** {closed_dms}\n**Failed:** {failed}",
        ))

    @staticmethod
    async def _notify(user: discord.abc.User, embed: discord.Embed) -> None:
        try:
            await user.send(embed=embed)
        except discord.HTTPException:
            log.warning("Couldn't DM broadcast progress to %s", user)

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
    await bot.add_cog(Broadcast(bot))
