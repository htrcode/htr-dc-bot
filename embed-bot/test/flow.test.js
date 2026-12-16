import assert from 'node:assert/strict';
import test from 'node:test';
import { MessageFlags } from 'discord.js';
import { PREVIEW_NOTICE } from '../src/constants.js';
import { customIds } from '../src/lib/customIds.js';
import { createButtonHandler } from '../src/interactions/buttons.js';
import {
  buttonCustomIds,
  embedTitle,
  fakeGuild,
  fakeInteraction,
  fakeTextChannel,
  fieldValue,
  makeService,
  seedFlow,
  silentLogger,
} from './helpers.js';

function setup() {
  const { db, service } = makeService();
  const flow = seedFlow(service);
  const ticketChannel = fakeTextChannel('ticket-1');
  const guild = fakeGuild('g1', [ticketChannel]);
  const resolver = {
    async resolve() {
      return { channel: ticketChannel, source: 'ticket' };
    },
  };
  const handler = createButtonHandler({ service, ticketResolver: resolver, logger: silentLogger });
  return { db, service, flow, ticketChannel, guild, handler };
}

test('live flow: main -> level 2 -> level 3 -> plan details + ticket delivery', async (t) => {
  const { db, flow, ticketChannel, guild, handler } = setup();
  t.after(() => db.close());

  const main = fakeInteraction({
    customId: customIds.mainButton('L', flow.embed.id, flow.button.id),
    guild,
  });
  await handler(main);
  assert.equal(main.calls.length, 1);
  assert.equal(main.calls[0].type, 'reply');
  assert.equal(main.calls[0].payload.flags, MessageFlags.Ephemeral);
  assert.equal(embedTitle(main.calls[0].payload), 'VPS Plans');
  assert.equal(buttonCustomIds(main.calls[0].payload).length, 2); // option + Back

  const option = fakeInteraction({
    customId: customIds.optionButton('L', flow.embed.id, flow.button.id, flow.option.id),
    guild,
  });
  await handler(option);
  assert.deepEqual(option.calls.map((call) => call.type), ['deferUpdate', 'editReply']);
  assert.equal(embedTitle(option.calls[1].payload), 'India VPS');

  const plan = fakeInteraction({
    customId: customIds.planButton('L', flow.embed.id, flow.button.id, flow.option.id, flow.plan.id),
    guild,
  });
  await handler(plan);
  assert.deepEqual(plan.calls.map((call) => call.type), ['deferUpdate', 'editReply']);
  const finalPayload = plan.calls[1].payload;
  assert.equal(embedTitle(finalPayload), 'Starter');
  assert.match(fieldValue(finalPayload, '💰 Monthly price'), /\$5\/mo/);
  assert.match(fieldValue(finalPayload, '🎫 Ticket channel'), /Your open ticket: <#ticket-1>/);
  assert.equal(ticketChannel.sent.length, 1);
  assert.equal(ticketChannel.sent[0].embeds[0].data.title, 'Starter');
  assert.deepEqual(ticketChannel.sent[0].allowedMentions, { parse: [] });
  assert.ok(finalPayload.components[0].components.some((button) => button.data.style === 5));
});

test('preview flow never sends to a ticket channel', async (t) => {
  const { db, flow, ticketChannel, guild, handler } = setup();
  t.after(() => db.close());

  const plan = fakeInteraction({
    customId: customIds.planButton('P', flow.embed.id, flow.button.id, flow.option.id, flow.plan.id),
    guild,
  });
  await handler(plan);
  assert.equal(ticketChannel.sent.length, 0);
  assert.equal(plan.calls[1].payload.content, PREVIEW_NOTICE);
  assert.match(fieldValue(plan.calls[1].payload, '🎫 Ticket channel'), /Preview:/);
});

test('no ticket channel shows a clear message and no broken mention', async (t) => {
  const { db, service, flow, guild } = setup();
  t.after(() => db.close());
  const handler = createButtonHandler({
    service,
    ticketResolver: { async resolve() { return { channel: null, source: 'none' }; } },
    logger: silentLogger,
  });

  const plan = fakeInteraction({
    customId: customIds.planButton('L', flow.embed.id, flow.button.id, flow.option.id, flow.plan.id),
    guild,
  });
  await handler(plan);
  const ticketText = fieldValue(plan.calls[1].payload, '🎫 Ticket channel');
  assert.match(ticketText, /No ticket channel was found/);
  assert.doesNotMatch(ticketText, /<#/);
});

test('a failed ticket-channel send still returns the private plan and a link', async (t) => {
  const { db, service, flow, guild } = setup();
  t.after(() => db.close());
  const failingChannel = fakeTextChannel('ticket-2', {
    send: async () => {
      const error = new Error('Missing Permissions');
      error.code = 50013;
      throw error;
    },
  });
  const handler = createButtonHandler({
    service,
    ticketResolver: { async resolve() { return { channel: failingChannel, source: 'ticket' }; } },
    logger: silentLogger,
  });

  const plan = fakeInteraction({
    customId: customIds.planButton('L', flow.embed.id, flow.button.id, flow.option.id, flow.plan.id),
    guild,
  });
  await handler(plan);
  const ticketText = fieldValue(plan.calls[1].payload, '🎫 Ticket channel');
  assert.match(ticketText, /could not send/i);
  assert.match(ticketText, /<#ticket-2>/);
  assert.ok(plan.calls[1].payload.components[0].components.some((button) => button.data.style === 5));
});

test('back navigation returns to the previous private level', async (t) => {
  const { db, flow, guild, handler } = setup();
  t.after(() => db.close());

  const back = fakeInteraction({
    customId: customIds.backFromLevel3('L', flow.embed.id, flow.button.id, flow.option.id),
    guild,
  });
  await handler(back);
  assert.equal(embedTitle(back.calls[1].payload), 'VPS Plans');

  const backToMain = fakeInteraction({
    customId: customIds.backFromLevel2('L', flow.embed.id, flow.button.id),
    guild,
  });
  await handler(backToMain);
  assert.equal(embedTitle(backToMain.calls[1].payload), 'VPS Hosting');
});

test('two users can click at the same time without sharing state', async (t) => {
  const { db, flow, guild, handler } = setup();
  t.after(() => db.close());

  const first = fakeInteraction({
    customId: customIds.mainButton('L', flow.embed.id, flow.button.id),
    userId: 'user-a',
    guild,
  });
  const second = fakeInteraction({
    customId: customIds.mainButton('L', flow.embed.id, flow.button.id),
    userId: 'user-b',
    guild,
  });
  await Promise.all([handler(first), handler(second)]);
  assert.equal(first.calls[0].payload.flags, MessageFlags.Ephemeral);
  assert.equal(second.calls[0].payload.flags, MessageFlags.Ephemeral);
  assert.equal(embedTitle(first.calls[0].payload), 'VPS Plans');
  assert.equal(embedTitle(second.calls[0].payload), 'VPS Plans');
});

test('removed configuration gives a friendly error instead of crashing', async (t) => {
  const { db, service, flow, guild, handler } = setup();
  t.after(() => db.close());
  service.deleteButton(flow.embed.id, flow.button.id);

  const main = fakeInteraction({
    customId: customIds.mainButton('L', flow.embed.id, flow.button.id),
    guild,
  });
  await handler(main);
  assert.equal(main.calls[0].type, 'reply');
  assert.match(main.calls[0].payload.content, /no longer available/);
});

test('an expired interaction is logged and ignored', async (t) => {
  const { db, service, flow, guild } = setup();
  t.after(() => db.close());
  const warnings = [];
  const logger = { ...silentLogger, warn: (message) => warnings.push(message) };
  const handler = createButtonHandler({
    service,
    ticketResolver: { async resolve() { return { channel: null, source: 'none' }; } },
    logger,
  });
  const expired = fakeInteraction({
    customId: customIds.optionButton('L', flow.embed.id, flow.button.id, flow.option.id),
    guild,
    deferError: Object.assign(new Error('Unknown interaction'), { code: 10062 }),
  });
  await handler(expired);
  assert.equal(expired.calls.filter((call) => call.type === 'editReply').length, 0);
  assert.ok(warnings.some((message) => /expired|could not be acknowledged/i.test(message)));
});
