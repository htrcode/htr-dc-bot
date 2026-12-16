import assert from 'node:assert/strict';
import test from 'node:test';
import { ChannelType } from 'discord.js';
import {
  deletePublishedMessage,
  publishEmbed,
  syncPublishedEmbed,
} from '../src/lib/publisher.js';
import { makeService, seedFlow, silentLogger } from './helpers.js';

function fakePublisherChannel() {
  const messages = new Map();
  const channel = {
    id: 'channel-1',
    type: ChannelType.GuildText,
    sent: [],
    messages: {
      async fetch(messageId) {
        if (!messages.has(messageId)) {
          const error = new Error('Unknown Message');
          error.code = 10008;
          throw error;
        }
        return messages.get(messageId);
      },
    },
    async send(payload) {
      const message = {
        id: `message-${messages.size + 1}`,
        payload,
        edits: [],
        deleted: false,
        async edit(nextPayload) {
          this.payload = nextPayload;
          this.edits.push(nextPayload);
          return this;
        },
        async delete() {
          this.deleted = true;
          messages.delete(this.id);
        },
      };
      messages.set(message.id, message);
      channel.sent.push(message);
      return message;
    },
  };
  return { channel, messages };
}

test('publish posts once, then edits the same message on republish', async (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const { embed } = seedFlow(service);
  const { channel, messages } = fakePublisherChannel();

  const first = await publishEmbed({
    client: {},
    service,
    embed,
    channel,
    logger: silentLogger,
  });
  assert.equal(first.action, 'posted');
  assert.equal(channel.sent.length, 1);
  assert.equal(messages.size, 1);

  const fresh = service.getEmbedById('g1', embed.id);
  assert.equal(fresh.published_channel_id, 'channel-1');
  assert.equal(fresh.published_message_id, 'message-1');

  const second = await publishEmbed({
    client: {},
    service,
    embed: fresh,
    channel,
    logger: silentLogger,
  });
  assert.equal(second.action, 'updated');
  assert.equal(channel.sent.length, 1);
  assert.equal(messages.get('message-1').edits.length, 1);
});

test('sync updates a live main embed after an edit', async (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const { embed } = seedFlow(service);
  const { channel } = fakePublisherChannel();
  await publishEmbed({ client: {}, service, embed, channel, logger: silentLogger });

  const updated = service.updateEmbed('g1', embed.id, { title: 'Updated title' });
  const client = { channels: { async fetch() { return channel; } } };
  const result = await syncPublishedEmbed({ client, service, embed: updated, logger: silentLogger });
  assert.equal(result, 'updated');
  assert.equal(channel.sent[0].payload.embeds[0].data.title, 'Updated title');
});

test('delete removes the published message', async (t) => {
  const { db, service } = makeService();
  t.after(() => db.close());
  const { embed } = seedFlow(service);
  const { channel, messages } = fakePublisherChannel();
  await publishEmbed({ client: {}, service, embed, channel, logger: silentLogger });
  const fresh = service.getEmbedById('g1', embed.id);
  const client = { channels: { async fetch() { return channel; } } };

  assert.equal(await deletePublishedMessage({ client, embed: fresh, logger: silentLogger }), true);
  assert.equal(messages.size, 0);
});
