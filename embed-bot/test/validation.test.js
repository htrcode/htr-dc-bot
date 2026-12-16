import assert from 'node:assert/strict';
import test from 'node:test';
import {
  assertEmbedTotal,
  isClearValue,
  normalizeEmbedName,
  normalizeEmoji,
  normalizeEmojiOrNull,
  normalizeLine,
  normalizeOptionalLine,
  normalizeParagraph,
  normalizeUrlOrNull,
  parseButtonStyle,
  parseColor,
  toComponentEmoji,
  toMultiline,
} from '../src/lib/validation.js';
import { UserError } from '../src/lib/errors.js';

test('multiline input converts literal \\n and normalizes line endings', () => {
  assert.equal(toMultiline('one\\ntwo\\r\\nthree'), 'one\ntwo\nthree');
});

test('embed names are normalized and validated', () => {
  assert.equal(normalizeEmbedName('  VPS-Plans  '), 'vps-plans');
  assert.throws(() => normalizeEmbedName('bad name'), UserError);
  assert.throws(() => normalizeEmbedName('-leading'), UserError);
});

test('colors accept hex, short hex and names', () => {
  assert.equal(parseColor('#5865F2'), 0x5865f2);
  assert.equal(parseColor('#abc'), 0xaabbcc);
  assert.equal(parseColor('blurple'), 0x5865f2);
  assert.throws(() => parseColor('not-a-color'), UserError);
});

test('text helpers trim, collapse single lines and clear with none', () => {
  assert.equal(normalizeLine('  Hello   world  '), 'Hello world');
  assert.equal(normalizeParagraph('a\\nb'), 'a\nb');
  assert.equal(normalizeOptionalLine('none'), null);
  assert.equal(isClearValue(' NONE '), true);
  assert.throws(() => normalizeLine('   '), UserError);
});

test('URLs require http or https and can be cleared', () => {
  assert.equal(normalizeUrlOrNull('none'), null);
  assert.equal(normalizeUrlOrNull('https://example.com/a.png'), 'https://example.com/a.png');
  assert.throws(() => normalizeUrlOrNull('ftp://example.com/a.png'), UserError);
  assert.throws(() => normalizeUrlOrNull('not a url'), UserError);
});

test('emoji validation accepts Unicode and custom emoji', () => {
  assert.equal(normalizeEmoji('✅'), '✅');
  assert.equal(normalizeEmoji('<:host:123456789012345678>'), '<:host:123456789012345678>');
  assert.equal(normalizeEmojiOrNull('none'), null);
  assert.throws(() => normalizeEmoji('hello'), UserError);
  assert.deepEqual(toComponentEmoji('<a:host:123456789012345678>'), {
    animated: true,
    name: 'host',
    id: '123456789012345678',
  });
  assert.equal(toComponentEmoji('✅'), '✅');
});

test('button styles accept names and numbers', () => {
  assert.equal(parseButtonStyle('success'), 3);
  assert.equal(parseButtonStyle(4), 4);
  assert.throws(() => parseButtonStyle('link'), UserError);
});

test('embed total limit is enforced', () => {
  assert.doesNotThrow(() => assertEmbedTotal({ title: 'a', description: 'b' }));
  assert.throws(
    () => assertEmbedTotal({ title: 'a', description: 'x'.repeat(6000) }),
    /too long/,
  );
});
