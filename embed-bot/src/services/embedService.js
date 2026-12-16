import {
  DEFAULTS,
  LIMITS,
  MENU_UNAVAILABLE,
  PLAN_FIELD_NAMES,
} from '../constants.js';
import { UserError } from '../lib/errors.js';
import { formatFeatures } from '../lib/format.js';
import {
  assertEmbedTotal,
  normalizeEmojiOrNull,
  normalizeEmbedName,
  normalizeLine,
  normalizeOptionalLine,
  normalizeOptionalParagraph,
  normalizeParagraph,
  normalizeUrlOrNull,
  parseButtonStyle,
  parseColor,
  parseColorOrNull,
  parsePositiveId,
  tryParsePositiveId,
} from '../lib/validation.js';

const now = () => new Date().toISOString();
const plain = (row) => (row ? { ...row } : null);
const plainAll = (rows) => rows.map((row) => ({ ...row }));

function requireChanges(patch, allowed) {
  const keys = Object.keys(patch).filter((key) => allowed.includes(key) && patch[key] !== undefined);
  if (keys.length === 0) throw new UserError('Provide at least one field to change.');
  return keys;
}

function nextPosition(db, table, foreignKey, parentId) {
  const row = db
    .prepare(`SELECT COALESCE(MAX(position), 0) + 1 AS next FROM ${table} WHERE ${foreignKey} = ?`)
    .get(parentId);
  return Number(row.next);
}

/**
 * All embed configuration lives here. Every method is synchronous (SQLite via
 * node:sqlite); Discord network calls stay outside this service.
 */
export class EmbedService {
  constructor(db) {
    this.db = db;
  }

  // ------------------------------------------------------------------ embeds

  getEmbedByName(guildId, name) {
    let normalized;
    try {
      normalized = normalizeEmbedName(name);
    } catch {
      return null;
    }
    return plain(
      this.db
        .prepare('SELECT * FROM embeds WHERE guild_id = ? AND name = ?')
        .get(String(guildId), normalized),
    );
  }

  requireEmbedByName(guildId, name) {
    const embed = this.getEmbedByName(guildId, name);
    if (!embed) {
      throw new UserError(`No embed named "${String(name ?? '').trim()}" exists. Use /embed list to see saved embeds.`);
    }
    return embed;
  }

  getEmbedById(guildId, embedId) {
    const id = tryParsePositiveId(embedId);
    if (!id) return null;
    return plain(
      this.db.prepare('SELECT * FROM embeds WHERE id = ? AND guild_id = ?').get(id, String(guildId)),
    );
  }

  _requireEmbedId(embedId) {
    const id = tryParsePositiveId(embedId);
    const row = id ? this.db.prepare('SELECT * FROM embeds WHERE id = ?').get(id) : null;
    if (!row) throw new UserError(MENU_UNAVAILABLE);
    return plain(row);
  }

  listEmbeds(guildId) {
    return plainAll(
      this.db
        .prepare('SELECT * FROM embeds WHERE guild_id = ? ORDER BY name COLLATE NOCASE ASC')
        .all(String(guildId)),
    );
  }

  createEmbed(guildId, data) {
    const name = normalizeEmbedName(data.name);
    if (this.getEmbedByName(guildId, name)) {
      throw new UserError(`An embed named "${name}" already exists. Use /embed edit to change it.`);
    }

    const title = normalizeLine(data.title, { field: 'Embed title', max: LIMITS.EMBED_TITLE });
    const description = normalizeParagraph(data.description, {
      field: 'Embed description',
      max: LIMITS.EMBED_DESCRIPTION,
    });
    const color = data.color == null ? DEFAULTS.COLOR : parseColor(data.color, { field: 'Embed color' });
    const footer = normalizeOptionalParagraph(data.footer, { field: 'Embed footer', max: LIMITS.EMBED_FOOTER });
    const thumbnail = normalizeUrlOrNull(data.thumbnail, { field: 'Thumbnail URL' });
    const image = normalizeUrlOrNull(data.image, { field: 'Image URL' });
    const ticketChannelId = data.ticket_channel_id == null
      ? null
      : String(parsePositiveId(data.ticket_channel_id, 'Ticket channel'));

    assertEmbedTotal({ title, description, footer: footer ?? '' }, 'Main embed');

    const timestamp = now();
    const result = this.db
      .prepare(
        `INSERT INTO embeds
          (guild_id, name, title, description, color, footer, thumbnail, image, ticket_channel_id, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(String(guildId), name, title, description, color, footer, thumbnail, image, ticketChannelId, timestamp, timestamp);

    return this._requireEmbedId(Number(result.lastInsertRowid));
  }

  updateEmbed(guildId, embedId, patch) {
    const current = this.getEmbedById(guildId, embedId);
    if (!current) throw new UserError(`That embed no longer exists.`);

    const keys = requireChanges(patch, [
      'title', 'description', 'color', 'footer', 'thumbnail', 'image', 'ticket_channel_id',
    ]);
    const next = { ...current };

    if (keys.includes('title')) {
      next.title = normalizeLine(patch.title, { field: 'Embed title', max: LIMITS.EMBED_TITLE });
    }
    if (keys.includes('description')) {
      next.description = normalizeOptionalParagraph(patch.description, {
        field: 'Embed description',
        max: LIMITS.EMBED_DESCRIPTION,
      });
    }
    if (keys.includes('color')) next.color = parseColor(patch.color, { field: 'Embed color' });
    if (keys.includes('footer')) {
      next.footer = normalizeOptionalParagraph(patch.footer, { field: 'Embed footer', max: LIMITS.EMBED_FOOTER });
    }
    if (keys.includes('thumbnail')) {
      next.thumbnail = normalizeUrlOrNull(patch.thumbnail, { field: 'Thumbnail URL' });
    }
    if (keys.includes('image')) next.image = normalizeUrlOrNull(patch.image, { field: 'Image URL' });
    if (keys.includes('ticket_channel_id')) {
      next.ticket_channel_id = patch.ticket_channel_id == null
        ? null
        : String(parsePositiveId(patch.ticket_channel_id, 'Ticket channel'));
    }

    assertEmbedTotal(
      { title: next.title, description: next.description ?? '', footer: next.footer ?? '' },
      'Main embed',
    );

    const setSql = keys.map((key) => `${key} = ?`).join(', ');
    this.db
      .prepare(`UPDATE embeds SET ${setSql}, updated_at = ? WHERE id = ? AND guild_id = ?`)
      .run(...keys.map((key) => next[key] ?? null), now(), current.id, String(guildId));

    return this.getEmbedById(guildId, current.id);
  }

  setPublished(embedId, channelId, messageId) {
    this.db
      .prepare('UPDATE embeds SET published_channel_id = ?, published_message_id = ? WHERE id = ?')
      .run(channelId == null ? null : String(channelId), messageId == null ? null : String(messageId), embedId);
  }

  clearPublished(embedId) {
    this.setPublished(embedId, null, null);
  }

  deleteEmbed(guildId, embedId) {
    const current = this.getEmbedById(guildId, embedId);
    if (!current) throw new UserError('That embed no longer exists.');
    this.db.prepare('DELETE FROM embeds WHERE id = ? AND guild_id = ?').run(current.id, String(guildId));
    return current;
  }

  getStructureSummary(embedId) {
    const count = (sql, ...params) => Number(this.db.prepare(sql).get(...params).count);
    const buttons = count('SELECT COUNT(*) AS count FROM buttons WHERE embed_id = ?', embedId);
    const options = count(
      'SELECT COUNT(*) AS count FROM options o JOIN buttons b ON b.id = o.button_id WHERE b.embed_id = ?',
      embedId,
    );
    const plans = count(
      `SELECT COUNT(*) AS count FROM plans p
       JOIN options o ON o.id = p.option_id
       JOIN buttons b ON b.id = o.button_id
       WHERE b.embed_id = ?`,
      embedId,
    );
    const buttonsWithoutOptions = count(
      `SELECT COUNT(*) AS count FROM buttons b
       WHERE b.embed_id = ? AND NOT EXISTS (SELECT 1 FROM options o WHERE o.button_id = b.id)`,
      embedId,
    );
    const optionsWithoutPlans = count(
      `SELECT COUNT(*) AS count FROM options o
       JOIN buttons b ON b.id = o.button_id
       WHERE b.embed_id = ? AND NOT EXISTS (SELECT 1 FROM plans p WHERE p.option_id = o.id)`,
      embedId,
    );
    return { buttons, options, plans, buttonsWithoutOptions, optionsWithoutPlans };
  }

  // ------------------------------------------------------------------ buttons

  getButton(embedId, buttonId) {
    const id = tryParsePositiveId(buttonId);
    const owner = tryParsePositiveId(embedId);
    if (!id || !owner) return null;
    return plain(this.db.prepare('SELECT * FROM buttons WHERE id = ? AND embed_id = ?').get(id, owner));
  }

  requireButton(embedId, buttonId) {
    const button = this.getButton(embedId, buttonId);
    if (!button) {
      throw new UserError(
        `Button ID "${String(buttonId ?? '').trim()}" was not found in this embed. Pick one from autocomplete.`,
      );
    }
    return button;
  }

  listButtons(embedId) {
    return plainAll(
      this.db.prepare('SELECT * FROM buttons WHERE embed_id = ? ORDER BY position ASC, id ASC').all(embedId),
    );
  }

  _validatedButton(next, backLabelFallback) {
    const value = {
      label: normalizeLine(next.label, { field: 'Button label', max: LIMITS.BUTTON_LABEL }),
      emoji: normalizeEmojiOrNull(next.emoji, { field: 'Button emoji' }),
      style: parseButtonStyle(next.style, { field: 'Button style' }),
      level2_title: normalizeLine(next.level2_title, { field: 'Level 2 title', max: LIMITS.LEVEL_TITLE }),
      level2_description: normalizeParagraph(next.level2_description, {
        field: 'Level 2 description',
        max: LIMITS.LEVEL_DESCRIPTION,
      }),
      level2_color: parseColorOrNull(next.level2_color, { field: 'Level 2 color' }),
      level2_footer: normalizeOptionalParagraph(next.level2_footer, {
        field: 'Level 2 footer',
        max: LIMITS.LEVEL_FOOTER,
      }),
      back_label: normalizeLine(next.back_label ?? backLabelFallback, {
        field: 'Back button label',
        max: LIMITS.BACK_LABEL,
      }),
    };
    assertEmbedTotal(
      {
        title: value.level2_title,
        description: value.level2_description,
        footer: value.level2_footer ?? '',
      },
      'Level 2 embed',
    );
    return value;
  }

  addButton(embedId, data) {
    const embed = this._requireEmbedId(embedId);
    const count = Number(this.db.prepare('SELECT COUNT(*) AS count FROM buttons WHERE embed_id = ?').get(embed.id).count);
    if (count >= LIMITS.MAX_MAIN_BUTTONS) {
      throw new UserError(
        `This embed already has ${LIMITS.MAX_MAIN_BUTTONS} main buttons, the Discord maximum (5 rows of 5). Remove one first.`,
      );
    }

    const value = this._validatedButton(
      {
        label: data.label,
        emoji: data.emoji,
        style: data.style ?? DEFAULTS.MAIN_STYLE,
        level2_title: data.level2_title,
        level2_description: data.level2_description,
        level2_color: data.level2_color,
        level2_footer: data.level2_footer,
        back_label: data.back_label,
      },
      DEFAULTS.BACK_LABEL,
    );

    const timestamp = now();
    const result = this.db
      .prepare(
        `INSERT INTO buttons
          (embed_id, position, label, emoji, style, level2_title, level2_description, level2_color, level2_footer, back_label, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(
        embed.id,
        nextPosition(this.db, 'buttons', 'embed_id', embed.id),
        value.label,
        value.emoji,
        value.style,
        value.level2_title,
        value.level2_description,
        value.level2_color,
        value.level2_footer,
        value.back_label,
        timestamp,
        timestamp,
      );
    return this.getButton(embed.id, Number(result.lastInsertRowid));
  }

  updateButton(embedId, buttonId, patch) {
    const current = this.requireButton(embedId, buttonId);
    const keys = requireChanges(patch, [
      'label', 'emoji', 'style', 'level2_title', 'level2_description',
      'level2_color', 'level2_footer', 'back_label',
    ]);
    const candidate = { ...current };
    for (const key of keys) candidate[key] = patch[key];

    const value = this._validatedButton(candidate, current.back_label);
    const setSql = keys.map((key) => `${key} = ?`).join(', ');
    this.db
      .prepare(`UPDATE buttons SET ${setSql}, updated_at = ? WHERE id = ? AND embed_id = ?`)
      .run(...keys.map((key) => value[key] ?? null), now(), current.id, current.embed_id);

    return this.getButton(current.embed_id, current.id);
  }

  deleteButton(embedId, buttonId) {
    const button = this.requireButton(embedId, buttonId);
    const removedOptions = Number(
      this.db.prepare('SELECT COUNT(*) AS count FROM options WHERE button_id = ?').get(button.id).count,
    );
    const removedPlans = Number(
      this.db
        .prepare(
          `SELECT COUNT(*) AS count FROM plans p
           JOIN options o ON o.id = p.option_id
           WHERE o.button_id = ?`,
        )
        .get(button.id).count,
    );
    this.db.prepare('DELETE FROM buttons WHERE id = ?').run(button.id);
    return { button, removedOptions, removedPlans };
  }

  // ------------------------------------------------------------------ options

  getOption(embedId, buttonId, optionId) {
    const option = tryParsePositiveId(optionId);
    const button = tryParsePositiveId(buttonId);
    const owner = tryParsePositiveId(embedId);
    if (!option || !button || !owner) return null;
    return plain(
      this.db
        .prepare(
          `SELECT o.* FROM options o
           JOIN buttons b ON b.id = o.button_id
           WHERE o.id = ? AND o.button_id = ? AND b.embed_id = ?`,
        )
        .get(option, button, owner),
    );
  }

  requireOption(embedId, buttonId, optionId) {
    const option = this.getOption(embedId, buttonId, optionId);
    if (!option) {
      throw new UserError(
        `Option ID "${String(optionId ?? '').trim()}" was not found under that button. Pick one from autocomplete.`,
      );
    }
    return option;
  }

  listOptions(buttonId) {
    return plainAll(
      this.db.prepare('SELECT * FROM options WHERE button_id = ? ORDER BY position ASC, id ASC').all(buttonId),
    );
  }

  _validatedOption(next, backLabelFallback) {
    const value = {
      label: normalizeLine(next.label, { field: 'Option button label', max: LIMITS.BUTTON_LABEL }),
      emoji: normalizeEmojiOrNull(next.emoji, { field: 'Option button emoji' }),
      style: parseButtonStyle(next.style, { field: 'Option button style' }),
      level3_title: normalizeLine(next.level3_title, { field: 'Level 3 title', max: LIMITS.LEVEL_TITLE }),
      level3_description: normalizeParagraph(next.level3_description, {
        field: 'Level 3 description',
        max: LIMITS.LEVEL_DESCRIPTION,
      }),
      level3_color: parseColorOrNull(next.level3_color, { field: 'Level 3 color' }),
      level3_footer: normalizeOptionalParagraph(next.level3_footer, {
        field: 'Level 3 footer',
        max: LIMITS.LEVEL_FOOTER,
      }),
      back_label: normalizeLine(next.back_label ?? backLabelFallback, {
        field: 'Back button label',
        max: LIMITS.BACK_LABEL,
      }),
    };
    assertEmbedTotal(
      {
        title: value.level3_title,
        description: value.level3_description,
        footer: value.level3_footer ?? '',
      },
      'Level 3 embed',
    );
    return value;
  }

  addOption(embedId, buttonId, data) {
    const button = this.requireButton(embedId, buttonId);
    const count = Number(
      this.db.prepare('SELECT COUNT(*) AS count FROM options WHERE button_id = ?').get(button.id).count,
    );
    if (count >= LIMITS.MAX_OPTIONS_PER_BUTTON) {
      throw new UserError(
        `This category already has ${LIMITS.MAX_OPTIONS_PER_BUTTON} options. That is the maximum, because the Back button uses the 25th Discord button slot. Remove one first.`,
      );
    }

    const value = this._validatedOption(
      {
        label: data.label,
        emoji: data.emoji,
        style: data.style ?? DEFAULTS.OPTION_STYLE,
        level3_title: data.level3_title,
        level3_description: data.level3_description,
        level3_color: data.level3_color,
        level3_footer: data.level3_footer,
        back_label: data.back_label,
      },
      DEFAULTS.BACK_LABEL,
    );

    const timestamp = now();
    const result = this.db
      .prepare(
        `INSERT INTO options
          (button_id, position, label, emoji, style, level3_title, level3_description, level3_color, level3_footer, back_label, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(
        button.id,
        nextPosition(this.db, 'options', 'button_id', button.id),
        value.label,
        value.emoji,
        value.style,
        value.level3_title,
        value.level3_description,
        value.level3_color,
        value.level3_footer,
        value.back_label,
        timestamp,
        timestamp,
      );
    return this.requireOption(embedId, button.id, Number(result.lastInsertRowid));
  }

  updateOption(embedId, buttonId, optionId, patch) {
    const current = this.requireOption(embedId, buttonId, optionId);
    const keys = requireChanges(patch, [
      'label', 'emoji', 'style', 'level3_title', 'level3_description',
      'level3_color', 'level3_footer', 'back_label',
    ]);
    const candidate = { ...current };
    for (const key of keys) candidate[key] = patch[key];

    const value = this._validatedOption(candidate, current.back_label);
    const setSql = keys.map((key) => `${key} = ?`).join(', ');
    this.db
      .prepare(`UPDATE options SET ${setSql}, updated_at = ? WHERE id = ?`)
      .run(...keys.map((key) => value[key] ?? null), now(), current.id);

    return this.requireOption(embedId, buttonId, current.id);
  }

  deleteOption(embedId, buttonId, optionId) {
    const option = this.requireOption(embedId, buttonId, optionId);
    const removedPlans = Number(
      this.db.prepare('SELECT COUNT(*) AS count FROM plans WHERE option_id = ?').get(option.id).count,
    );
    this.db.prepare('DELETE FROM options WHERE id = ?').run(option.id);
    return { option, removedPlans };
  }

  // ------------------------------------------------------------------ plans

  getPlan(embedId, buttonId, optionId, planId) {
    const plan = tryParsePositiveId(planId);
    const option = tryParsePositiveId(optionId);
    const button = tryParsePositiveId(buttonId);
    const owner = tryParsePositiveId(embedId);
    if (!plan || !option || !button || !owner) return null;
    return plain(
      this.db
        .prepare(
          `SELECT p.* FROM plans p
           JOIN options o ON o.id = p.option_id
           JOIN buttons b ON b.id = o.button_id
           WHERE p.id = ? AND p.option_id = ? AND o.button_id = ? AND b.embed_id = ?`,
        )
        .get(plan, option, button, owner),
    );
  }

  requirePlan(embedId, buttonId, optionId, planId) {
    const plan = this.getPlan(embedId, buttonId, optionId, planId);
    if (!plan) {
      throw new UserError(
        `Plan ID "${String(planId ?? '').trim()}" was not found under that option. Pick one from autocomplete.`,
      );
    }
    return plan;
  }

  listPlans(optionId) {
    return plainAll(
      this.db.prepare('SELECT * FROM plans WHERE option_id = ? ORDER BY position ASC, id ASC').all(optionId),
    );
  }

  _embedFooterForOption(optionId) {
    const row = this.db
      .prepare(
        `SELECT e.footer AS footer FROM options o
         JOIN buttons b ON b.id = o.button_id
         JOIN embeds e ON e.id = b.embed_id
         WHERE o.id = ?`,
      )
      .get(optionId);
    return row?.footer ?? null;
  }

  _validatedPlan(next, optionId) {
    const value = {
      name: normalizeLine(next.name, { field: 'Plan name (button label)', max: LIMITS.PLAN_NAME }),
      price: normalizeLine(next.price, { field: 'Monthly price', max: LIMITS.PLAN_PRICE }),
      ram: normalizeOptionalLine(next.ram, { field: 'RAM', max: LIMITS.PLAN_RAM }),
      cpu: normalizeOptionalLine(next.cpu, { field: 'CPU', max: LIMITS.PLAN_CPU }),
      storage: normalizeOptionalLine(next.storage, { field: 'Storage', max: LIMITS.PLAN_STORAGE }),
      ddos: normalizeOptionalLine(next.ddos, { field: 'DDoS protection', max: LIMITS.PLAN_DDOS }),
      location: normalizeOptionalLine(next.location, { field: 'Server location', max: LIMITS.PLAN_LOCATION }),
      features: normalizeOptionalParagraph(next.features, {
        field: 'Additional features',
        max: LIMITS.PLAN_FEATURES,
      }),
      description: normalizeOptionalParagraph(next.description, {
        field: 'Plan description',
        max: LIMITS.PLAN_DESCRIPTION,
      }),
      emoji: normalizeEmojiOrNull(next.emoji, { field: 'Plan button emoji' }),
      style: parseButtonStyle(next.style, { field: 'Plan button style' }),
    };

    const formattedFeatures = formatFeatures(value.features);
    if (formattedFeatures.length > 1024) {
      throw new UserError(
        'Additional features are too long for one Discord field (1024 characters after bullets). Use fewer or shorter lines.',
      );
    }

    // Reserve room for the ticket field (value limit 1024) and the "Selected by"
    // field used in the ticket-channel copy, so both embeds stay under 6000 chars.
    const field = (key, valueText) =>
      valueText ? PLAN_FIELD_NAMES[key].length + valueText.length : 0;
    const total =
      value.name.length +
      (value.description?.length ?? 0) +
      (this._embedFooterForOption(optionId)?.length ?? 0) +
      field('price', value.price) +
      field('ram', value.ram) +
      field('cpu', value.cpu) +
      field('storage', value.storage) +
      field('ddos', value.ddos) +
      field('location', value.location) +
      (value.features ? PLAN_FIELD_NAMES.features.length + formattedFeatures.length : 0) +
      PLAN_FIELD_NAMES.ticket.length + 1024 +
      PLAN_FIELD_NAMES.selectedBy.length + 40;

    if (total > LIMITS.EMBED_TOTAL) {
      throw new UserError(
        `Plan details are too long for one Discord embed (about ${total} characters with the ticket field; the limit is ${LIMITS.EMBED_TOTAL}). Shorten the description, features or specifications.`,
      );
    }
    return value;
  }

  addPlan(embedId, buttonId, optionId, data) {
    const option = this.requireOption(embedId, buttonId, optionId);
    const count = Number(
      this.db.prepare('SELECT COUNT(*) AS count FROM plans WHERE option_id = ?').get(option.id).count,
    );
    if (count >= LIMITS.MAX_PLANS_PER_OPTION) {
      throw new UserError(
        `This option already has ${LIMITS.MAX_PLANS_PER_OPTION} plans. That is the maximum, because the Back button uses the 25th Discord button slot. Remove one first.`,
      );
    }

    const value = this._validatedPlan(
      {
        name: data.name,
        price: data.price,
        ram: data.ram,
        cpu: data.cpu,
        storage: data.storage,
        ddos: data.ddos,
        location: data.location,
        features: data.features,
        description: data.description,
        emoji: data.emoji,
        style: data.style ?? DEFAULTS.PLAN_STYLE,
      },
      option.id,
    );

    const timestamp = now();
    const result = this.db
      .prepare(
        `INSERT INTO plans
          (option_id, position, name, price, ram, cpu, storage, ddos, location, features, description, emoji, style, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(
        option.id,
        nextPosition(this.db, 'plans', 'option_id', option.id),
        value.name,
        value.price,
        value.ram,
        value.cpu,
        value.storage,
        value.ddos,
        value.location,
        value.features,
        value.description,
        value.emoji,
        value.style,
        timestamp,
        timestamp,
      );
    return this.requirePlan(embedId, buttonId, option.id, Number(result.lastInsertRowid));
  }

  updatePlan(embedId, buttonId, optionId, planId, patch) {
    const current = this.requirePlan(embedId, buttonId, optionId, planId);
    const keys = requireChanges(patch, [
      'name', 'price', 'ram', 'cpu', 'storage', 'ddos', 'location',
      'features', 'description', 'emoji', 'style',
    ]);
    const candidate = { ...current };
    for (const key of keys) candidate[key] = patch[key];

    const value = this._validatedPlan(candidate, current.option_id);
    const setSql = keys.map((key) => `${key} = ?`).join(', ');
    this.db
      .prepare(`UPDATE plans SET ${setSql}, updated_at = ? WHERE id = ?`)
      .run(...keys.map((key) => value[key] ?? null), now(), current.id);

    return this.requirePlan(embedId, buttonId, optionId, current.id);
  }

  deletePlan(embedId, buttonId, optionId, planId) {
    const plan = this.requirePlan(embedId, buttonId, optionId, planId);
    this.db.prepare('DELETE FROM plans WHERE id = ?').run(plan.id);
    return plan;
  }
}
