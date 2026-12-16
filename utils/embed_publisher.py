"""Publishing, live syncing and cleanup for public /embed messages."""
from __future__ import annotations

import logging

import discord

from utils import embed_service, storage
from utils.embed_builders import build_main_embed, build_main_view
from utils.embed_config import EmbedError

log = logging.getLogger("bot.embed")

SENDABLE_CHANNEL_TYPES = (discord.TextChannel,)


def is_sendable_text_channel(channel: object) -> bool:
    return isinstance(channel, SENDABLE_CHANNEL_TYPES)


async def _find_channel(bot: object, guild: discord.Guild | None, channel_id: object):
    if channel_id is None:
        return None
    try:
        channel_id = int(channel_id)
    except (TypeError, ValueError):
        return None
    channel = guild.get_channel(channel_id) if guild is not None else None
    if channel is None and bot is not None:
        channel = bot.get_channel(channel_id)  # type: ignore[attr-defined]
    if channel is None and bot is not None:
        try:
            channel = await bot.fetch_channel(channel_id)  # type: ignore[attr-defined]
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return None
    return channel


async def publish_embed(bot: object, guild: discord.Guild, embed_id: object, channel) -> str:
    if not is_sendable_text_channel(channel):
        raise EmbedError("Pick a normal text channel where I can send messages.")

    embed = await embed_service.get_embed_by_id(guild.id, embed_id)
    if embed is None:
        raise EmbedError("That embed no longer exists.")
    payload_embed = build_main_embed(embed)
    buttons = embed.get("buttons", [])
    view = build_main_view(embed, buttons, "L")

    message: discord.Message | None = None
    action = "posted"
    old_channel_id = embed.get("published_channel_id")
    old_message_id = embed.get("published_message_id")
    if old_channel_id == channel.id and old_message_id:
        try:
            message = await channel.fetch_message(int(old_message_id))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
            log.warning("Could not fetch published embed message %s: %s", old_message_id, exc)

    try:
        if message is not None:
            message = await message.edit(embed=payload_embed, view=view)
            action = "updated"
        else:
            message = await channel.send(embed=payload_embed, view=view)
    except discord.Forbidden:
        raise EmbedError(f"I do not have permission to send or edit messages in {channel.mention}.")
    except discord.HTTPException as exc:
        raise EmbedError(f"Discord rejected the embed: {exc}.")

    await embed_service.set_published(guild.id, embed["id"], channel.id, message.id)
    return action


async def sync_published_embed(bot: object, guild: discord.Guild, embed_id: object) -> str:
    """Refresh a live main embed after its text or main buttons changed.

    Returns: 'not_published' | 'updated' | 'missing' | 'error'. Never raises.
    """
    embed = await embed_service.get_embed_by_id(guild.id, embed_id)
    if embed is None:
        return "missing"
    channel_id = embed.get("published_channel_id")
    message_id = embed.get("published_message_id")
    if not channel_id or not message_id:
        return "not_published"

    channel = await _find_channel(bot, guild, channel_id)
    if not is_sendable_text_channel(channel):
        await embed_service.clear_published(guild.id, embed["id"])
        return "missing"

    try:
        message = await channel.fetch_message(int(message_id))
    except discord.NotFound:
        await embed_service.clear_published(guild.id, embed["id"])
        return "missing"
    except discord.HTTPException as exc:
        log.warning("Could not fetch published embed message %s: %s", message_id, exc)
        return "error"

    try:
        await message.edit(
            embed=build_main_embed(embed),
            view=build_main_view(embed, embed.get("buttons", []), "L"),
        )
        return "updated"
    except discord.NotFound:
        await embed_service.clear_published(guild.id, embed["id"])
        return "missing"
    except discord.HTTPException as exc:
        log.warning("Could not update published embed %s: %s", embed_id, exc)
        return "error"


async def delete_published_message(bot: object, guild: discord.Guild, embed: dict) -> bool:
    """Best-effort removal of a published main message. True when removed or gone."""
    channel_id = embed.get("published_channel_id")
    message_id = embed.get("published_message_id")
    if not channel_id or not message_id:
        return True
    channel = await _find_channel(bot, guild, channel_id)
    if not is_sendable_text_channel(channel):
        return True
    try:
        message = await channel.fetch_message(int(message_id))
        await message.delete()
        return True
    except discord.NotFound:
        return True
    except discord.HTTPException as exc:
        log.warning("Could not delete published message for embed %s: %s", embed.get("id"), exc)
        return False
