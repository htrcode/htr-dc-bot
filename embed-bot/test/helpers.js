import { ChannelType, MessageFlags } from 'discord.js';
import { openDatabase } from '../src/db.js';
import { EmbedService } from '../src/services/embedService.js';

export const silentLogger = {
  debug() {},
  info() {},
  warn() {},
  error() {},
};

export function makeService() {
  const db = openDatabase(':memory:');
  return { db, service: new EmbedService(db) };
}

export function seedFlow(service, guildId = 'g1') {
  const embed = service.createEmbed(guildId, {
    name: 'vps',
    title: 'VPS Hosting',
    description: 'Choose a service to see plans.',
    color: '#5865F2',
    footer: 'HectorHosting',
  });
  const button = service.addButton(embed.id, {
    label: 'VPS',
    level2_title: 'VPS Plans',
    level2_description: 'Pick a location to continue.',
  });
  const option = service.addOption(embed.id, button.id, {
    label: 'India',
    level3_title: 'India VPS',
    level3_description: 'Plans hosted in Mumbai.',
  });
  const plan = service.addPlan(embed.id, button.id, option.id, {
    name: 'Starter',
    price: '$5/mo',
    ram: '4 GB',
    cpu: '2 vCPU',
    storage: '50 GB NVMe',
    ddos: '1 Tbps',
    location: 'Mumbai',
    features: 'Daily backups\\nDDoS protection',
    description: 'A fast starter plan.',
  });
  return { embed, button, option, plan };
}

export function fakeTextChannel(id = 'ticket-1', { send } = {}) {
  const sent = [];
  return {
    id,
    type: ChannelType.GuildText,
    sent,
    async send(payload) {
      sent.push(payload);
      if (send) return send(payload);
      return { id: `message-${sent.length}` };
    },
  };
}

export function fakeGuild(id = 'g1', channels = []) {
  const map = new Map(channels.map((channel) => [channel.id, channel]));
  return {
    id,
    channels: {
      cache: map,
      async fetch(channelId) {
        return map.get(channelId) ?? null;
      },
    },
  };
}

export function fakeInteraction({ customId, userId = 'user-1', guild, guildId = 'g1', deferError = null }) {
  const calls = [];
  return {
    customId,
    user: { id: userId },
    guild,
    guildId,
    deferred: false,
    replied: false,
    calls,
    async reply(payload) {
      this.replied = true;
      calls.push({ type: 'reply', payload });
    },
    async deferUpdate() {
      calls.push({ type: 'deferUpdate' });
      if (deferError) throw deferError;
      this.deferred = true;
    },
    async editReply(payload) {
      this.replied = true;
      calls.push({ type: 'editReply', payload });
    },
    async followUp(payload) {
      calls.push({ type: 'followUp', payload });
    },
  };
}

export function embedTitle(payload) {
  return payload.embeds[0].data.title;
}

export function fieldValue(payload, name) {
  return payload.embeds[0].data.fields.find((field) => field.name === name)?.value;
}

export function buttonCustomIds(payload) {
  return payload.components.flatMap((row) => row.components.map((button) => button.data.custom_id));
}

export { MessageFlags };
