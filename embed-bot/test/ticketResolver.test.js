import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { TicketResolver, findOpenTicketChannelId } from '../src/lib/ticketResolver.js';
import { fakeGuild, fakeTextChannel, silentLogger } from './helpers.js';

const STORE = {
  guilds: {
    g1: {
      tickets: {
        111: { opener: 'user-1', status: 'open', created_at: '2026-01-01T00:00:00Z' },
        222: { opener: 'user-1', status: 'open', created_at: '2026-02-01T00:00:00Z' },
        333: { opener: 'user-1', status: 'closed', created_at: '2026-03-01T00:00:00Z' },
        444: { opener: 'user-2', status: 'open', created_at: '2026-01-15T00:00:00Z' },
      },
    },
  },
};

test('findOpenTicketChannelId picks the newest open ticket for the user', () => {
  assert.equal(findOpenTicketChannelId(STORE, 'g1', 'user-1'), '222');
  assert.equal(findOpenTicketChannelId(STORE, 'g1', 'user-2'), '444');
  assert.equal(findOpenTicketChannelId(STORE, 'g1', 'user-3'), null);
  assert.equal(findOpenTicketChannelId(STORE, 'g2', 'user-1'), null);
  assert.equal(findOpenTicketChannelId(null, 'g1', 'user-1'), null);
});

test('resolver prefers a personal ticket, then the configured fallback', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'embed-bot-ticket-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const storePath = join(dir, 'store.json');
  writeFileSync(storePath, JSON.stringify(STORE));

  const personal = fakeTextChannel('222');
  const configured = fakeTextChannel('999');
  const guild = fakeGuild('g1', [personal, configured]);
  const resolver = new TicketResolver({ storePath, logger: silentLogger });

  const personalResult = await resolver.resolve({
    guild,
    userId: 'user-1',
    configuredChannelId: '999',
  });
  assert.equal(personalResult.source, 'ticket');
  assert.equal(personalResult.channel.id, '222');

  const fallbackResult = await resolver.resolve({
    guild,
    userId: 'user-3',
    configuredChannelId: '999',
  });
  assert.equal(fallbackResult.source, 'configured');
  assert.equal(fallbackResult.channel.id, '999');

  const noneResult = await resolver.resolve({
    guild,
    userId: 'user-3',
    configuredChannelId: '888',
  });
  assert.equal(noneResult.source, 'none');
  assert.equal(noneResult.channel, null);
});

test('a stale personal ticket falls back to the configured channel', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'embed-bot-ticket-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const storePath = join(dir, 'store.json');
  writeFileSync(storePath, JSON.stringify(STORE));

  const configured = fakeTextChannel('999');
  const guild = fakeGuild('g1', [configured]);
  const resolver = new TicketResolver({ storePath, logger: silentLogger });

  const result = await resolver.resolve({
    guild,
    userId: 'user-1',
    configuredChannelId: '999',
  });
  assert.equal(result.source, 'configured');
  assert.equal(result.channel.id, '999');
});

test('missing ticket store is handled without throwing', async () => {
  const resolver = new TicketResolver({
    storePath: join(tmpdir(), 'does-not-exist-embed-bot-store.json'),
    logger: silentLogger,
  });
  const result = await resolver.resolve({
    guild: fakeGuild('g1', []),
    userId: 'user-1',
    configuredChannelId: null,
  });
  assert.equal(result.source, 'none');
});
