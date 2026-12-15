"""Hierarchy / safety checks used before any moderation action.

These exist to turn what would otherwise be a raw discord.Forbidden
exception (or an embarrassing "bot banned its own owner") into a
clean, friendly error message.
"""
from __future__ import annotations

import discord


def can_act_on(actor: discord.Member, target: discord.Member, bot_member: discord.Member) -> str | None:
    """Returns an error message string if `actor` should NOT be able
    to moderate `target` right now, or None if the action is allowed."""
    guild = actor.guild

    if target.id == actor.id:
        return "You can't do that to yourself."

    if target.id == bot_member.id:
        return "I can't do that to myself."

    if target.id == guild.owner_id:
        return "That member is the server owner."

    if actor.id != guild.owner_id and target.top_role >= actor.top_role:
        return "That member has an equal or higher role than you."

    if target.top_role >= bot_member.top_role:
        return "That member has an equal or higher role than me — move my role higher and try again."

    return None
