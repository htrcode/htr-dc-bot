from __future__ import annotations

import logging
import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from utils import ui, storage
from cogs.moderation import _friendly_error

log = logging.getLogger("bot.reviews")

REVIEW_SUBMIT_ID = "review:submit"


def _stars(rating: int) -> str:
    rating = max(1, min(5, rating))
    return "★" * rating + "☆" * (5 - rating)


def _build_review_card(cog: "Reviews", *, number: int, rating: int, text: str, reviewer: discord.abc.User) -> discord.ui.LayoutView:
    """Builds the same layout shown in the reference screenshots:
    title, quoted review text, star rating, reviewer, user ID, a thank-you
    footer, and a Submit Your Review button so anyone reading it can
    leave their own review too."""
    body_text = (
        f"> {text}\n\n"
        f"**Rating:** {_stars(rating)} ({rating}/5)\n"
        f"**Reviewed by:** {reviewer}\n"
        f"**User ID:** `{reviewer.id}`"
    )
    body_section = discord.ui.Section(
        body_text,
        accessory=discord.ui.Thumbnail(reviewer.display_avatar.url),
    )
    items: list[discord.ui.Item] = ui.title_and_body("New Service Review")
    items.append(body_section)
    ui.ensure_separator(items)
    items.append(discord.ui.TextDisplay(f"-# Review #{number:04d} • Thank you for your feedback! Your review helps us improve our services."))
    items.append(discord.ui.ActionRow(ReviewSubmitButton(cog)))
    container = discord.ui.Container(*items)
    view = ui.PersistentView(timeout=None)
    view.add_item(container)
    return view


# ------------------------------------------------------------------ modal

class ReviewModal(discord.ui.Modal, title="Leave a Review"):
    rating = discord.ui.TextInput(
        label="Rating (1-5)",
        placeholder="5",
        style=discord.TextStyle.short,
        max_length=1,
        required=True,
    )
    review_text = discord.ui.TextInput(
        label="Your review",
        placeholder="Tell us about your experience...",
        style=discord.TextStyle.paragraph,
        max_length=500,
        required=True,
    )

    def __init__(self, cog: "Reviews") -> None:
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw = str(self.rating.value).strip()
        if not raw.isdigit() or not (1 <= int(raw) <= 5):
            await interaction.response.send_message(
                view=ui.error("Invalid rating", "Rating must be a whole number from `1` to `5`."),
                ephemeral=True,
            )
            return
        await self.cog.submit_review(interaction, rating=int(raw), text=str(self.review_text.value))


# ------------------------------------------------------------------ buttons / views

class ReviewSubmitButton(discord.ui.Button):
    def __init__(self, cog: "Reviews") -> None:
        super().__init__(label="Submit Your Review", style=discord.ButtonStyle.primary, emoji="📝", custom_id=REVIEW_SUBMIT_ID)
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(ReviewModal(self.cog))


class ReviewPanelView(ui.PersistentView):
    """Persistent call-to-action card, posted once via /review-panel."""

    def __init__(self, cog: "Reviews") -> None:
        super().__init__(timeout=None)
        container = discord.ui.Container(
            *ui.title_and_body(
                "⭐ Enjoying our service?",
                "We'd love to hear about your experience. Click below to leave a "
                "quick rating and review — it helps us a lot and helps other "
                "members know what to expect.",
            ),
            discord.ui.ActionRow(ReviewSubmitButton(cog)),
        )
        self.add_item(container)


# ------------------------------------------------------------------ cog

class Reviews(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="review-setup", description="Set the channel where new reviews get posted.")
    @app_commands.describe(channel="The channel review cards should be posted in")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def review_setup(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        assert interaction.guild is not None
        await storage.update_guild(interaction.guild.id, reviews_channel=channel.id)
        await interaction.response.send_message(
            view=ui.success("Reviews configured", f"New reviews will now be posted in {channel.mention}.")
        )

    @app_commands.command(name="review-panel", description="Post the 'Submit Your Review' panel in this channel.")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def review_panel(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        g = await storage.get_guild(interaction.guild.id)
        if not g.get("reviews_channel"):
            await interaction.response.send_message(
                view=ui.error("Not configured yet", "Run `/review-setup` first so I know where to post new reviews."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(view=ReviewPanelView(self))

    @app_commands.command(name="review-stats", description="Show average rating and total review count.")
    @app_commands.guild_only()
    async def review_stats(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None
        reviews = await storage.get_reviews(interaction.guild.id)
        if not reviews:
            await interaction.response.send_message(view=ui.info("No reviews yet", "Be the first to leave one!"), ephemeral=True)
            return

        total = len(reviews)
        average = sum(r["rating"] for r in reviews) / total
        counts = {n: sum(1 for r in reviews if r["rating"] == n) for n in range(1, 6)}
        breakdown = "\n".join(f"{n}★ — {counts[n]}" for n in range(5, 0, -1))

        await interaction.response.send_message(
            view=ui.info(
                f"{_stars(round(average))} {average:.1f}/5",
                f"Based on **{total}** review(s)\n\n{breakdown}",
            )
        )

    async def submit_review(self, interaction: discord.Interaction, *, rating: int, text: str) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(view=ui.error("Server only", "This only works inside a server."), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        g = await storage.get_guild(guild.id)
        channel_id = g.get("reviews_channel")
        channel = guild.get_channel(channel_id) if channel_id else None
        if not isinstance(channel, discord.TextChannel):
            await interaction.followup.send(
                view=ui.error("Not configured yet", "The review system hasn't been set up on this server."),
                ephemeral=True,
            )
            return

        number = await storage.add_review(guild.id, {
            "rating": rating,
            "reviewer_id": interaction.user.id,
            "reviewer_name": str(interaction.user),
            "text": text,
            "at": dt.datetime.now(dt.timezone.utc).isoformat(),
        })

        card = _build_review_card(self, number=number, rating=rating, text=text, reviewer=interaction.user)
        try:
            await channel.send(view=card)
        except discord.Forbidden:
            await interaction.followup.send(
                view=ui.error("Missing permissions", "I can't post in the configured reviews channel."), ephemeral=True
            )
            return
        except discord.HTTPException as exc:
            await interaction.followup.send(view=ui.error("Couldn't post review", str(exc)), ephemeral=True)
            return

        await interaction.followup.send(
            view=ui.success("Review submitted", f"Thanks for the feedback! Posted in {channel.mention}."), ephemeral=True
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
    cog = Reviews(bot)
    await bot.add_cog(cog)
    bot.add_view(ReviewPanelView(cog))
