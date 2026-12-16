import assert from 'node:assert/strict';
import test from 'node:test';
import { customIds, parseCustomId } from '../src/lib/customIds.js';
import { LIMITS } from '../src/constants.js';

test('all custom IDs round-trip and stay under Discord limit', () => {
  const ids = [
    customIds.mainButton('L', 1, 2),
    customIds.optionButton('L', 1, 2, 3),
    customIds.backFromLevel2('L', 1, 2),
    customIds.planButton('L', 1, 2, 3, 4),
    customIds.backFromLevel3('L', 1, 2, 3),
    customIds.backFromLevel4('L', 1, 2, 3),
  ];
  assert.equal(new Set(ids).size, ids.length);
  for (const id of ids) assert.ok(id.length <= LIMITS.COMPONENT_ID);

  assert.deepEqual(parseCustomId(ids[0]), {
    type: 'main', level: 1, mode: 'L', embedId: 1, buttonId: 2,
  });
  assert.deepEqual(parseCustomId(ids[1]), {
    type: 'option', level: 2, mode: 'L', embedId: 1, buttonId: 2, optionId: 3,
  });
  assert.deepEqual(parseCustomId(ids[2]), {
    type: 'backToLevel1', level: 2, mode: 'L', embedId: 1, buttonId: 2,
  });
  assert.deepEqual(parseCustomId(ids[3]), {
    type: 'plan', level: 3, mode: 'L', embedId: 1, buttonId: 2, optionId: 3, planId: 4,
  });
  assert.deepEqual(parseCustomId(ids[4]), {
    type: 'backToLevel2', level: 3, mode: 'L', embedId: 1, buttonId: 2, optionId: 3,
  });
  assert.deepEqual(parseCustomId(ids[5]), {
    type: 'backToLevel3', level: 4, mode: 'L', embedId: 1, buttonId: 2, optionId: 3,
  });
});

test('preview IDs are distinct from live IDs', () => {
  assert.notEqual(customIds.mainButton('L', 1, 2), customIds.mainButton('P', 1, 2));
});

test('foreign and malformed IDs are rejected', () => {
  for (const value of [
    null,
    '',
    'other:1:L:1:2',
    'es:1:X:1:2',
    'es:1:L:0:2',
    'es:1:L:1',
    'es:1:L:1:2:3',
    'es:2:L:1:2',
    'es:2:L:1:2:nope',
    'es:3:L:1:2:3',
    'es:4:L:1:2:3',
    'es:4:L:1:2:3:nope',
  ]) {
    assert.equal(parseCustomId(value), null, String(value));
  }
});
