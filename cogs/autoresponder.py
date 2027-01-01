"""Keyword auto-responder. Replies only in channels an admin selects."""
from __future__ import annotations

import logging
import uuid

import discord
from discord import app_commands
from discord.ext import commands

from cogs.moderation import _friendly_error
from utils import storage, ui

log = logging.getLogger("bot.autoresponder")

MAX_RULES = 100
MAX_KEYWORD_LENGTH = 100
MAX_RESPONSE_LENGTH = 1900
MAX_CHANNELS = 25
MODES = ("contains", "exact")


def _admin(func):
    func = app_commands.checks.has_permissions(administrator=True)(func)
    func = app_commands.guild_only()(func)
    return func


def normalize_keyword(raw: str) -> str:
    return " ".join((raw or "").strip().split()).lower()


def normalize_response(raw: str) -> str:
    """Turn a typed literal \\n into a real new line and trim the ends."""
    return (raw or "").replace("\\n", "\n").strip()


def _shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def find_match(rules: list[dict], content: str) -> dict | None:
    """Return the rule with the longest matching keyword, or None.

    `contains` matches anywhere in the message (case-insensitive).
    `exact` matches only when the whole message equals the keyword.
    When several rules match, the longest keyword wins so a short
    keyword cannot steal a more specific one.
    """
    text = (content or "").casefold()
    stripped = text.strip()
    best: dict | None = None
    best_len = -1
    for rule in rules:
        keyword = normalize_keyword(str(rule.get("keyword") or ""))
        if not keyword:
            continue
        mode = rule.get("mode") or "contains"
        if mode == "exact":
            matched = stripped == keyword
        else:
            matched = keyword in text
        if matched and len(keyword) > best_len:
            best = rule
            best_len = len(keyword)
    return best


def render_response(template: str, message: discord.Message) -> str:
    user = message.author
    guild = message.guild
    text = (
        template
        .replace("{user}", user.mention)
        .replace("{username}", user.display_name)
        .replace("{channel}", getattr(message.channel, "mention", ""))
        .replace("{server}", guild.name if guild else "")
    )
    return text[:2000]


class ChannelSettingSelect(discord.ui.ChannelSelect):
    def __init__(self, cog: "AutoResponder") -> None:
        super().__init__(
            channel_types=[discord.ChannelType.text],
            placeholder="Select the channels where auto-replies are allowed...",
            min_values=0,
            max_values=MAX_CHANNELS,
            custom_id=f"autorespond:channels:{uuid.uuid4().hex[:20]}",
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.save_selected_channels(interaction, list(self.values))


class ClearChannelsButton(discord.ui.Button):
    def __init__(self, cog: "AutoResponder") -> None:
        super().__init__(
            label="Clear channels",
            style=discord.ButtonStyle.danger,
            custom_id=f"autorespond:clear:{uuid.uuid4().hex[:20]}",
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.cog.save_selected_channels(interaction, [])


class AutoResponder(commands.Cog):
    """Admin-managed keyword replies that only fire in chosen channels."""

    autorespond_group = app_commands.Group(
        name="autorespond",
        description="Set keyword auto-replies and choose the channels where they work.",
        guild_only=True,
        default_permissions=discord.Permissions(administrator=True),
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # -------------------------------------------------- auto-reply listener

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        if not message.content:
            return
        try:
            g = await storage.get_guild(message.guild.id)
            channel_ids: set[int] = set()
            for value in g.get("autoresponder_channels") or []:
                try:
                    channel_ids.add(int(value))
                except (TypeError, ValueError):
                    continue
            if message.channel.id not in channel_ids:
                return
            rules = g.get("autoresponder_rules") or []
            rule = find_match(rules, message.content)
            if rule is None:
                return
            template = str(rule.get("response") or "")
            if not template:
                return
            text = render_response(template, message)
            await message.reply(
                text,
                mention_author=True,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            )
        except discord.HTTPException:
            log.warning(
                "Failed to send auto-reply in channel %s (guild %s)",
                message.channel.id,
                message.guild.id,
            )
        except Exception:
            log.exception("Auto-responder failed in guild %s", message.guild.id)

    # -------------------------------------------------- commands

    @autorespond_group.command(name="add", description="Add a keyword and the message the bot replies with.")
    @app_commands.describe(
        keyword="Word or phrase to look for, e.g. fpanel (case-insensitive)",
        response="What the bot sends. Supports {user}, {username}, {channel}, {server} and \\n for a new line.",
        mode="Contains keyword anywhere (default) or exact whole message",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="Contains keyword anywhere", value="contains"),
            app_commands.Choice(name="Exact whole message", value="exact"),
        ]
    )
    @_admin
    async def add(
        self,
        interaction: discord.Interaction,
        keyword: app_commands.Range[str, 1, MAX_KEYWORD_LENGTH],
        response: app_commands.Range[str, 1, MAX_RESPONSE_LENGTH],
        mode: str = "contains",
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        try:
            clean_keyword, clean_response, clean_mode = self._validate(keyword, response, mode)
        except ValueError as exc:
            await interaction.response.send_message(embed=ui.error("Invalid auto-reply", str(exc)), ephemeral=True)
            return

        rules = await storage.list_autoresponders(guild.id)
        if len(rules) >= MAX_RULES:
            await interaction.response.send_message(
                embed=ui.error("Too many auto-replies", f"A server can hold at most {MAX_RULES} auto-replies."),
                ephemeral=True,
            )
            return
        if any(str(r.get("keyword", "")).casefold() == clean_keyword.casefold() for r in rules):
            await interaction.response.send_message(
                embed=ui.error(
                    "Already exists",
                    f"Auto-reply `{clean_keyword}` already exists. Use `/autorespond edit` to change it.",
                ),
                ephemeral=True,
            )
            return

        created = await storage.add_autoresponder(guild.id, clean_keyword, clean_response, clean_mode)
        if not created:
            await interaction.response.send_message(
                embed=ui.error("Already exists", f"Auto-reply `{clean_keyword}` already exists."),
                ephemeral=True,
            )
            return

        channels = await storage.get_autoresponder_channels(guild.id)
        channel_note = (
            "It will only reply in the selected channels."
            if channels
            else "**No channels selected yet** — use `/autorespond channels` to pick where it is allowed."
        )
        await interaction.response.send_message(
            embed=ui.success(
                "Auto-reply added",
                f"Keyword: `{clean_keyword}`\nMatch mode: **{self._mode_label(clean_mode)}**\n"
                f"Response: {_shorten(clean_response, 300)}\n\n{channel_note}",
            ),
            ephemeral=True,
        )

    @autorespond_group.command(name="edit", description="Change a keyword, its response, or its match mode.")
    @app_commands.describe(
        keyword="The current keyword",
        new_keyword="New keyword (optional)",
        response="New response text (optional). Use \\n for a new line.",
        mode="New match mode (optional)",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="Contains keyword anywhere", value="contains"),
            app_commands.Choice(name="Exact whole message", value="exact"),
        ]
    )
    @_admin
    async def edit(
        self,
        interaction: discord.Interaction,
        keyword: str,
        new_keyword: app_commands.Range[str, 1, MAX_KEYWORD_LENGTH] | None = None,
        response: app_commands.Range[str, 1, MAX_RESPONSE_LENGTH] | None = None,
        mode: str | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None

        rules = await storage.list_autoresponders(guild.id)
        target_keyword = normalize_keyword(keyword)
        current = next(
            (r for r in rules if str(r.get("keyword", "")).casefold() == target_keyword),
            None,
        )
        if current is None:
            await interaction.response.send_message(
                embed=ui.error("Not found", f"No auto-reply with the keyword `{target_keyword}`. Check `/autorespond list`."),
                ephemeral=True,
            )
            return
        if new_keyword is None and response is None and mode is None:
            await interaction.response.send_message(
                embed=ui.error("Nothing to change", "Provide a new keyword, a new response, or a new mode."),
                ephemeral=True,
            )
            return

        updates: dict[str, str] = {}
        try:
            if new_keyword is not None:
                clean_keyword = normalize_keyword(new_keyword)
                if not clean_keyword:
                    raise ValueError("New keyword cannot be empty.")
                if clean_keyword != target_keyword and any(
                    str(r.get("keyword", "")).casefold() == clean_keyword.casefold() for r in rules
                ):
                    raise ValueError(f"Auto-reply `{clean_keyword}` already exists.")
                updates["keyword"] = clean_keyword
                final_keyword = clean_keyword
            else:
                final_keyword = str(current.get("keyword", target_keyword))

            if response is not None:
                clean_response = normalize_response(response)
                if not clean_response:
                    raise ValueError("Response cannot be empty.")
                if len(clean_response) > 2000:
                    raise ValueError("Response must be 2000 characters or fewer.")
                updates["response"] = clean_response

            if mode is not None:
                if mode not in MODES:
                    raise ValueError("Mode must be `contains` or `exact`.")
                updates["mode"] = mode
        except ValueError as exc:
            await interaction.response.send_message(embed=ui.error("Invalid auto-reply", str(exc)), ephemeral=True)
            return

        updated = await storage.update_autoresponder(guild.id, target_keyword, **updates)
        if not updated:
            await interaction.response.send_message(
                embed=ui.error("Not found", "That auto-reply no longer exists."),
                ephemeral=True,
            )
            return

        final_mode = updates.get("mode", current.get("mode") or "contains")
        final_response = updates.get("response", current.get("response") or "")
        await interaction.response.send_message(
            embed=ui.success(
                "Auto-reply updated",
                f"Keyword: `{final_keyword}`\nMatch mode: **{self._mode_label(final_mode)}**\n"
                f"Response: {_shorten(str(final_response), 300)}",
            ),
            ephemeral=True,
        )

    @autorespond_group.command(name="remove", description="Delete a keyword auto-reply.")
    @app_commands.describe(keyword="The keyword to remove")
    @_admin
    async def remove(self, interaction: discord.Interaction, keyword: str) -> None:
        guild = interaction.guild
        assert guild is not None
        clean_keyword = normalize_keyword(keyword)
        removed = await storage.remove_autoresponder(guild.id, clean_keyword)
        if not removed:
            await interaction.response.send_message(
                embed=ui.error("Not found", f"No auto-reply with the keyword `{clean_keyword}`. Check `/autorespond list`."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=ui.success("Auto-reply removed", f"Deleted the auto-reply for `{clean_keyword}`."),
            ephemeral=True,
        )

    @autorespond_group.command(name="list", description="List all keyword auto-replies and the selected channels.")
    @_admin
    async def list_rules(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        rules = await storage.list_autoresponders(guild.id)
        channels = await storage.get_autoresponder_channels(guild.id)
        channel_text = ", ".join(f"<#{cid}>" for cid in channels) or "none — use `/autorespond channels` to pick channels"

        if not rules:
            await interaction.response.send_message(
                embed=ui.info(
                    "No auto-replies yet",
                    f"**Channels:** {channel_text}\n\nAdd one with `/autorespond add keyword:... response:...`.",
                ),
                ephemeral=True,
            )
            return

        lines: list[str] = []
        for rule in rules[:25]:
            keyword = str(rule.get("keyword") or "")
            mode = self._mode_label(str(rule.get("mode") or "contains"))
            response = _shorten(str(rule.get("response") or ""), 80)
            lines.append(f"• `{keyword}` — {mode} — {response}")
        hidden = len(rules) - 25
        body = (
            f"**Channels:** {channel_text}\n\n"
            + "\n".join(lines)
            + (f"\n…and {hidden} more" if hidden > 0 else "")
        )
        await interaction.response.send_message(
            embed=ui.info(f"Auto-replies ({len(rules)})", body),
            ephemeral=True,
        )

    @autorespond_group.command(name="channels", description="Choose the channels where keyword auto-replies are sent.")
    @_admin
    async def channels(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        selected = await storage.get_autoresponder_channels(guild.id)
        view = self._channels_view(selected)
        await interaction.response.send_message(
            embed=view.embed,
            view=view,
            ephemeral=True,
        )

    # -------------------------------------------------- helpers

    @staticmethod
    def _mode_label(mode: str) -> str:
        return "Exact whole message" if mode == "exact" else "Contains keyword anywhere"

    @staticmethod
    def _validate(keyword: str, response: str, mode: str) -> tuple[str, str, str]:
        clean_keyword = normalize_keyword(keyword)
        if not clean_keyword:
            raise ValueError("Keyword cannot be empty.")
        if len(clean_keyword) > MAX_KEYWORD_LENGTH:
            raise ValueError(f"Keyword must be {MAX_KEYWORD_LENGTH} characters or fewer.")
        if mode not in MODES:
            raise ValueError("Mode must be `contains` or `exact`.")
        clean_response = normalize_response(response)
        if not clean_response:
            raise ValueError("Response cannot be empty.")
        if len(clean_response) > 2000:
            raise ValueError("Response must be 2000 characters or fewer.")
        return clean_keyword, clean_response, mode

    def _channels_view(self, selected: list[int]) -> ui.PersistentView:
        view = ui.PersistentView(timeout=300)
        channel_lines = "\n".join(f"• <#{cid}>" for cid in selected)
        if not channel_lines:
            channel_lines = "No channels selected yet. Auto-replies are off until you pick channels."
        view.embed = ui.build_embed(
            title="Auto-responder channels",
            description=(
                f"**Selected channels ({len(selected)}):**\n{channel_lines}\n\n"
                f"Pick up to {MAX_CHANNELS} text channels in the dropdown. Saving replaces the list. "
                "Use **Clear channels** to remove every selected channel. "
                "New members, bots, and messages in other channels are never answered."
            ),
        )
        view.add_item(ChannelSettingSelect(self))
        view.add_item(ClearChannelsButton(self))
        return view

    async def save_selected_channels(
        self, interaction: discord.Interaction, values: list
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        channel_ids: list[int] = []
        for value in values:
            raw_id = getattr(value, "id", value)
            try:
                channel_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, discord.TextChannel):
                continue
            if channel_id not in channel_ids:
                channel_ids.append(channel_id)
        saved = await storage.set_autoresponder_channels(guild.id, channel_ids[:MAX_CHANNELS])
        view = self._channels_view(saved)
        try:
            await interaction.response.edit_message(embed=view.embed, view=view)
        except discord.HTTPException:
            pass

    # -------------------------------------------------- errors

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        embed = _friendly_error(error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AutoResponder(bot))
