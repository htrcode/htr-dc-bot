import { LIMITS } from '../constants.js';
import { UserError } from './errors.js';
import { parsePositiveId } from './validation.js';

const PREFIX = 'es';
const MODES = new Set(['L', 'P']);

function id(value, field) {
  return parsePositiveId(value, field);
}

function build(parts) {
  const customId = parts.join(':');
  if (customId.length > LIMITS.COMPONENT_ID) {
    throw new UserError('The generated button ID is too long for Discord.');
  }
  return customId;
}

/**
 * Custom ID format: es:<level>:<mode>:<embedId>:<buttonId>[:<optionId>][:<planId>|:back]
 * - mode L = live menu, P = ephemeral administrator preview
 * - IDs are database row IDs, so every component has a stable, unique custom ID.
 * - The handler always reloads configuration from SQLite, so IDs survive restarts.
 */
export const customIds = Object.freeze({
  mainButton(mode, embedId, buttonId) {
    return build([PREFIX, 1, mode, id(embedId, 'Embed ID'), id(buttonId, 'Button ID')]);
  },

  optionButton(mode, embedId, buttonId, optionId) {
    return build([
      PREFIX,
      2,
      mode,
      id(embedId, 'Embed ID'),
      id(buttonId, 'Button ID'),
      id(optionId, 'Option ID'),
    ]);
  },

  backFromLevel2(mode, embedId, buttonId) {
    return build([PREFIX, 2, mode, id(embedId, 'Embed ID'), id(buttonId, 'Button ID'), 'back']);
  },

  planButton(mode, embedId, buttonId, optionId, planId) {
    return build([
      PREFIX,
      3,
      mode,
      id(embedId, 'Embed ID'),
      id(buttonId, 'Button ID'),
      id(optionId, 'Option ID'),
      id(planId, 'Plan ID'),
    ]);
  },

  backFromLevel3(mode, embedId, buttonId, optionId) {
    return build([
      PREFIX,
      3,
      mode,
      id(embedId, 'Embed ID'),
      id(buttonId, 'Button ID'),
      id(optionId, 'Option ID'),
      'back',
    ]);
  },

  backFromLevel4(mode, embedId, buttonId, optionId) {
    return build([
      PREFIX,
      4,
      mode,
      id(embedId, 'Embed ID'),
      id(buttonId, 'Button ID'),
      id(optionId, 'Option ID'),
      'back',
    ]);
  },
});

function values(parts) {
  const result = [];
  for (const part of parts) {
    if (!/^[1-9]\d*$/.test(part)) return null;
    const value = Number(part);
    if (!Number.isSafeInteger(value) || value <= 0) return null;
    result.push(value);
  }
  return result;
}

/**
 * Parse one of our button custom IDs.
 * Returns null for components that do not belong to this bot, or malformed IDs.
 */
export function parseCustomId(customId) {
  if (typeof customId !== 'string' || !customId.startsWith(`${PREFIX}:`)) return null;
  const parts = customId.split(':');
  if (parts[0] !== PREFIX) return null;

  const level = Number(parts[1]);
  const mode = parts[2];
  if (![1, 2, 3, 4].includes(level) || !MODES.has(mode)) return null;

  const tail = parts.slice(3);

  if (level === 1) {
    if (tail.length !== 2) return null;
    const ids = values(tail);
    if (!ids) return null;
    return { type: 'main', level, mode, embedId: ids[0], buttonId: ids[1] };
  }

  if (level === 2) {
    if (tail.length !== 3) return null;
    const isBack = tail[2] === 'back';
    const ids = values(isBack ? tail.slice(0, 2) : tail);
    if (!ids) return null;
    return isBack
      ? { type: 'backToLevel1', level, mode, embedId: ids[0], buttonId: ids[1] }
      : { type: 'option', level, mode, embedId: ids[0], buttonId: ids[1], optionId: ids[2] };
  }

  if (level === 3) {
    if (tail.length !== 4) return null;
    const isBack = tail[3] === 'back';
    const ids = values(isBack ? tail.slice(0, 3) : tail);
    if (!ids) return null;
    return isBack
      ? { type: 'backToLevel2', level, mode, embedId: ids[0], buttonId: ids[1], optionId: ids[2] }
      : {
          type: 'plan',
          level,
          mode,
          embedId: ids[0],
          buttonId: ids[1],
          optionId: ids[2],
          planId: ids[3],
        };
  }

  // level === 4 has only a Back button.
  if (tail.length !== 4 || tail[3] !== 'back') return null;
  const ids = values(tail.slice(0, 3));
  if (!ids) return null;
  return { type: 'backToLevel3', level, mode, embedId: ids[0], buttonId: ids[1], optionId: ids[2] };
}
