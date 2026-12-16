import { UserError, describeDiscordError, isUnknownChannel, isUnknownMessage } from './errors.js';
import { isSendableTextChannel } from './channels.js';
import { buildMainPayload } from './builders.js';

function livePayload(service, embed) {
  return buildMainPayload(embed, service.listButtons(embed.id), 'L');
}

/**
 * Publish (or refresh) the public main embed.
 * - Same channel with an existing message: edits that message in place.
 * - New channel, first publish, or deleted old message: sends a new message.
 */
export async function publishEmbed({ client, service, embed, channel, logger }) {
  if (!isSendableTextChannel(channel)) {
    throw new UserError('Pick a normal text channel where I can send messages.');
  }

  const payload = livePayload(service, embed);
  let message = null;
  let action = 'posted';

  if (embed.published_channel_id === channel.id && embed.published_message_id) {
    try {
      message = await channel.messages.fetch(embed.published_message_id);
    } catch (error) {
      if (!isUnknownMessage(error)) {
        logger.warn?.(`Could not fetch published message ${embed.published_message_id}: ${error.message}`);
      }
    }
  }

  try {
    if (message) {
      message = await message.edit(payload);
      action = 'updated';
    } else {
      message = await channel.send(payload);
    }
  } catch (error) {
    if (error?.code === 50013 || error?.code === 50001) {
      throw new UserError(`I do not have permission to send or edit messages in <#${channel.id}>.`);
    }
    throw new UserError(`Discord rejected the embed: ${describeDiscordError(error)}.`);
  }

  await service.setPublished(embed.id, channel.id, message.id);
  return { action, message };
}

/**
 * Refresh a live main embed after its text or buttons changed.
 * Returns: 'not_published' | 'updated' | 'missing' | 'error'. Never throws.
 */
export async function syncPublishedEmbed({ client, service, embed, logger }) {
  if (!embed.published_channel_id || !embed.published_message_id) return 'not_published';

  try {
    const channel = await client.channels.fetch(embed.published_channel_id);
    if (!isSendableTextChannel(channel)) {
      await service.clearPublished(embed.id);
      return 'missing';
    }
    const message = await channel.messages.fetch(embed.published_message_id);
    await message.edit(livePayload(service, embed));
    return 'updated';
  } catch (error) {
    if (isUnknownMessage(error) || isUnknownChannel(error)) {
      await service.clearPublished(embed.id).catch(() => {});
      return 'missing';
    }
    logger.warn?.(`Could not update published embed ${embed.id}: ${error.message}`);
    return 'error';
  }
}

/** Best-effort removal of a published main message. Returns true when removed or already gone. */
export async function deletePublishedMessage({ client, embed, logger }) {
  if (!embed.published_channel_id || !embed.published_message_id) return true;
  try {
    const channel = await client.channels.fetch(embed.published_channel_id);
    if (!isSendableTextChannel(channel)) return true;
    const message = await channel.messages.fetch(embed.published_message_id);
    await message.delete();
    return true;
  } catch (error) {
    if (isUnknownMessage(error) || isUnknownChannel(error)) return true;
    logger.warn?.(`Could not delete published message for embed ${embed.id}: ${error.message}`);
    return false;
  }
}
