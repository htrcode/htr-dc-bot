import { ChannelType } from 'discord.js';

/** Channel types the bot can post embeds in. */
const SENDABLE_TYPES = new Set([
  ChannelType.GuildText,
  ChannelType.GuildAnnouncement,
  ChannelType.AnnouncementThread,
  ChannelType.PublicThread,
  ChannelType.PrivateThread,
]);

export function isSendableTextChannel(channel) {
  return Boolean(channel && SENDABLE_TYPES.has(channel.type) && typeof channel.send === 'function');
}

/** Read a channel from cache first, then fetch it from Discord. Never throws. */
export async function resolveTextChannel(guild, channelId) {
  if (!guild || !channelId) return null;
  try {
    const cached = guild.channels?.cache?.get(channelId);
    if (cached) return cached;
    if (typeof guild.channels?.fetch === 'function') return await guild.channels.fetch(channelId);
  } catch {
    return null;
  }
  return null;
}
