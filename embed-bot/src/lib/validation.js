import {
  BUTTON_STYLE_NAMES,
  BUTTON_STYLE_VALUES,
  COLOR_NAMES,
  LIMITS,
} from '../constants.js';
import { UserError } from './errors.js';

/** Convert a literal "\n" typed in a slash command into a real line break. */
export function toMultiline(raw) {
  return String(raw)
    .replace(/\\r\\n|\\n/g, '\n')
    .replace(/\r\n?/g, '\n')
    .trim();
}

/** True when an optional edit value asks to clear the field. */
export function isClearValue(raw) {
  return typeof raw === 'string' && raw.trim().toLowerCase() === 'none';
}

export function parsePositiveId(raw, field = 'ID') {
  const text = String(raw ?? '').trim();
  if (!/^[1-9]\d*$/.test(text)) {
    throw new UserError(`${field} must be a positive numeric ID.`);
  }
  const value = Number(text);
  if (!Number.isSafeInteger(value)) {
    throw new UserError(`${field} is not a valid ID.`);
  }
  return value;
}

export function tryParsePositiveId(raw) {
  try {
    return parsePositiveId(raw);
  } catch {
    return null;
  }
}

export function normalizeEmbedName(raw) {
  if (typeof raw !== 'string') throw new UserError('Embed name is required.');
  const name = raw.trim().toLowerCase();
  if (!name) throw new UserError('Embed name is required.');
  if (name.length > LIMITS.EMBED_NAME) {
    throw new UserError(`Embed name must be ${LIMITS.EMBED_NAME} characters or fewer.`);
  }
  if (!/^[a-z0-9][a-z0-9_-]*$/.test(name)) {
    throw new UserError(
      'Embed name may use only lowercase letters, numbers, hyphens and underscores. It must start with a letter or number.',
    );
  }
  return name;
}

/**
 * Validate and normalize a text value.
 * Single-line values collapse runs of whitespace; multi-line values keep line breaks.
 */
export function cleanText(raw, { field = 'Value', min = 1, max, multiline = false } = {}) {
  if (typeof raw !== 'string') throw new UserError(`${field} is required.`);
  const value = multiline ? toMultiline(raw) : raw.replace(/\s+/g, ' ').trim();
  if (value.length < min) throw new UserError(`${field} is required.`);
  if (max && value.length > max) {
    throw new UserError(`${field} must be ${max} characters or fewer.`);
  }
  return value;
}

/** A required single-line value. The literal "none" is treated as text, not a clear command. */
export function normalizeLine(raw, { field = 'Value', min = 1, max = 256 } = {}) {
  return cleanText(raw, { field, min, max, multiline: false });
}

/** A required multi-line value. */
export function normalizeParagraph(raw, { field = 'Description', max = LIMITS.LEVEL_DESCRIPTION } = {}) {
  return cleanText(raw, { field, min: 1, max, multiline: true });
}

/** An optional clearable text value. "none" clears it (returns null). */
export function normalizeOptionalLine(raw, { field = 'Value', max = 256 } = {}) {
  if (raw == null || isClearValue(raw)) return null;
  return cleanText(raw, { field, min: 1, max, multiline: false });
}

export function normalizeOptionalParagraph(raw, { field = 'Description', max = LIMITS.LEVEL_DESCRIPTION } = {}) {
  if (raw == null || isClearValue(raw)) return null;
  return cleanText(raw, { field, min: 1, max, multiline: true });
}

export function parseColor(raw, { field = 'Color' } = {}) {
  if (typeof raw === 'number' && Number.isInteger(raw) && raw >= 0 && raw <= 0xffffff) {
    return raw;
  }
  if (typeof raw !== 'string') {
    throw new UserError(`${field} must be a hex code like #5865F2 or a color name like blurple.`);
  }

  const text = raw.trim().toLowerCase();
  if (Object.hasOwn(COLOR_NAMES, text)) return COLOR_NAMES[text];

  let hex = text.replace(/^#/, '');
  if (/^[0-9a-f]{3}$/.test(hex)) hex = [...hex].map((char) => char + char).join('');
  if (/^[0-9a-f]{6}$/.test(hex)) return Number.parseInt(hex, 16);

  throw new UserError(
    `${field} must be a hex code like #5865F2 or a color name. Valid names: ${Object.keys(COLOR_NAMES).join(', ')}.`,
  );
}

/** Optional clearable color. "none" clears the override (returns null). */
export function parseColorOrNull(raw, { field = 'Color' } = {}) {
  if (raw == null || isClearValue(raw)) return null;
  return parseColor(raw, { field });
}

export function normalizeUrl(raw, { field = 'URL' } = {}) {
  if (typeof raw !== 'string') throw new UserError(`${field} must be a URL.`);
  const value = raw.trim();
  if (!value) throw new UserError(`${field} must be a URL.`);
  if (value.length > LIMITS.URL) throw new UserError(`${field} must be ${LIMITS.URL} characters or fewer.`);
  if (/\s/.test(value)) throw new UserError(`${field} must not contain spaces.`);

  let url;
  try {
    url = new URL(value);
  } catch {
    throw new UserError(`${field} must be a full URL starting with https:// or http://.`);
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new UserError(`${field} must start with https:// or http://.`);
  }
  return url.toString();
}

/** Optional clearable URL. "none" clears it (returns null). */
export function normalizeUrlOrNull(raw, { field = 'URL' } = {}) {
  if (raw == null || isClearValue(raw)) return null;
  return normalizeUrl(raw, { field });
}

const CUSTOM_EMOJI = /^<(a?):([A-Za-z0-9_]{2,32}):(\d{5,25})>$/;
const EMOJI_SIGNAL = /\p{Extended_Pictographic}|\p{Regional_Indicator}|\u20e3/u;

/** Accept one Unicode emoji or a custom emoji in <:name:id> / <a:name:id> form. */
export function normalizeEmoji(raw, { field = 'Emoji' } = {}) {
  if (typeof raw !== 'string') throw new UserError(`${field} must be an emoji.`);
  const value = raw.trim();
  if (!value) throw new UserError(`${field} must be an emoji.`);
  if (CUSTOM_EMOJI.test(value)) return value;

  const codePoints = [...value];
  if (codePoints.length > 8 || /\s/.test(value) || !EMOJI_SIGNAL.test(value)) {
    throw new UserError(
      `${field} must be one Unicode emoji or a custom emoji like <:name:id>.`,
    );
  }
  return value;
}

/** Optional clearable emoji. "none" clears it (returns null). */
export function normalizeEmojiOrNull(raw, { field = 'Emoji' } = {}) {
  if (raw == null || isClearValue(raw)) return null;
  return normalizeEmoji(raw, { field });
}

/** Convert a stored emoji string into what ButtonBuilder#setEmoji expects. */
export function toComponentEmoji(stored) {
  if (!stored) return undefined;
  const match = CUSTOM_EMOJI.exec(stored);
  if (match) return { animated: Boolean(match[1]), name: match[2], id: match[3] };
  return stored;
}

export function parseButtonStyle(raw, { field = 'Button style' } = {}) {
  if (typeof raw === 'number' && Number.isInteger(raw) && BUTTON_STYLE_NAMES[raw]) return raw;
  if (typeof raw === 'string') {
    const key = raw.trim().toLowerCase();
    if (Object.hasOwn(BUTTON_STYLE_VALUES, key)) return BUTTON_STYLE_VALUES[key];
  }
  throw new UserError(`${field} must be Primary, Secondary, Success or Danger.`);
}

/** Discord counts title + description + footer + field names + field values toward a 6000-character limit. */
export function assertEmbedTotal({ title = '', description = '', footer = '', fields = [] }, label = 'Embed') {
  let total = String(title ?? '').length + String(description ?? '').length + String(footer ?? '').length;
  for (const field of fields) {
    total += String(field?.name ?? '').length + String(field?.value ?? '').length;
  }
  if (total > LIMITS.EMBED_TOTAL) {
    throw new UserError(
      `${label} is too long: Discord allows ${LIMITS.EMBED_TOTAL} characters across the title, description, footer and fields. Shorten it by at least ${total - LIMITS.EMBED_TOTAL} characters.`,
    );
  }
}
