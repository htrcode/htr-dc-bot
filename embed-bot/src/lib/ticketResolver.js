import { existsSync, readFileSync, statSync } from 'node:fs';
import { isSendableTextChannel, resolveTextChannel } from './channels.js';

/**
 * Find the newest open ticket channel for a user in the ticket store written by
 * the existing Python tickets cog (data/store.json):
 *   { guilds: { "<guildId>": { tickets: { "<channelId>": { opener, status, created_at } } } } }
 *
 * Exported separately so the parsing rules can be tested without Discord.
 */
export function findOpenTicketChannelId(store, guildId, userId) {
  const guild = store?.guilds?.[String(guildId)];
  const tickets = guild?.tickets;
  if (!tickets || typeof tickets !== 'object') return null;

  const target = String(userId);
  let best = null;
  for (const [channelId, ticket] of Object.entries(tickets)) {
    if (!ticket || typeof ticket !== 'object') continue;
    if (String(ticket.opener ?? '') !== target) continue;
    if (ticket.status !== 'open') continue;
    if (!/^\d+$/.test(channelId)) continue;
    if (
      !best ||
      String(ticket.created_at ?? '') >= String(best.ticket.created_at ?? '') ||
      best.ticket.created_at == null
    ) {
      best = { channelId, ticket };
    }
  }
  return best ? best.channelId : null;
}

/**
 * Resolve which ticket channel a plan response should use:
 *   1. The user's own open ticket channel (from the ticket store).
 *   2. The embed's configured ticket channel, if no usable personal ticket exists.
 *   3. None, so the caller can show a clear "no ticket channel" message.
 */
export class TicketResolver {
  constructor({ storePath, logger = console } = {}) {
    this.storePath = storePath || null;
    this.logger = logger;
    this._cache = { mtimeMs: -1, data: null };
  }

  _readStore() {
    if (!this.storePath || !existsSync(this.storePath)) {
      this._cache = { mtimeMs: -1, data: null };
      return null;
    }
    try {
      const stat = statSync(this.storePath);
      if (this._cache.mtimeMs !== stat.mtimeMs) {
        const parsed = JSON.parse(readFileSync(this.storePath, 'utf8'));
        this._cache = { mtimeMs: stat.mtimeMs, data: parsed };
      }
      return this._cache.data;
    } catch (error) {
      this.logger.warn?.(`Could not read ticket store at ${this.storePath}: ${error.message}`);
      return null;
    }
  }

  findOpenTicketChannelId(guildId, userId) {
    return findOpenTicketChannelId(this._readStore(), guildId, userId);
  }

  async resolve({ guild, userId, configuredChannelId = null }) {
    const personalId = this.findOpenTicketChannelId(guild?.id, userId);
    if (personalId) {
      const channel = await resolveTextChannel(guild, personalId);
      if (isSendableTextChannel(channel)) {
        return { channel, source: 'ticket' };
      }
    }

    if (configuredChannelId) {
      const channel = await resolveTextChannel(guild, configuredChannelId);
      if (isSendableTextChannel(channel)) {
        return { channel, source: 'configured' };
      }
    }

    return { channel: null, source: 'none' };
  }
}
