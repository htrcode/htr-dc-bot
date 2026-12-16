import { ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder } from 'discord.js';
import { DEFAULTS, LIMITS, PLAN_FIELD_NAMES } from '../constants.js';
import { customIds } from './customIds.js';
import { formatFeatures } from './format.js';
import { toComponentEmoji } from './validation.js';

function makeButton({ customId, label, emoji, style, url }) {
  const button = new ButtonBuilder().setLabel(label).setStyle(style);
  if (customId) button.setCustomId(customId);
  if (url) button.setURL(url);
  const componentEmoji = toComponentEmoji(emoji);
  if (componentEmoji) button.setEmoji(componentEmoji);
  return button;
}

/** Discord allows at most 5 action rows with 5 components each. */
function toRows(buttons) {
  const rows = [];
  for (let index = 0; index < buttons.length; index += LIMITS.BUTTONS_PER_ROW) {
    rows.push(new ActionRowBuilder().addComponents(buttons.slice(index, index + LIMITS.BUTTONS_PER_ROW)));
  }
  return rows;
}

export function buildChannelUrl(guildId, channelId) {
  return `https://discord.com/channels/${guildId}/${channelId}`;
}

export function buildMainEmbed(embed) {
  const builder = new EmbedBuilder()
    .setTitle(embed.title)
    .setColor(embed.color ?? DEFAULTS.COLOR);

  if (embed.description) builder.setDescription(embed.description);
  if (embed.footer) builder.setFooter({ text: embed.footer });
  if (embed.thumbnail) builder.setThumbnail(embed.thumbnail);
  if (embed.image) builder.setImage(embed.image);
  return builder;
}

function buildPrivateEmbed({ title, description, color, footer }) {
  const builder = new EmbedBuilder()
    .setTitle(title)
    .setDescription(description)
    .setColor(color ?? DEFAULTS.COLOR);
  if (footer) builder.setFooter({ text: footer });
  return builder;
}

/** Public (live) or ephemeral preview copy of the main menu. */
export function buildMainPayload(embed, buttons, mode) {
  const components = buttons.map((button) =>
    makeButton({
      customId: customIds.mainButton(mode, embed.id, button.id),
      label: button.label,
      emoji: button.emoji,
      style: button.style,
    }),
  );
  return { embeds: [buildMainEmbed(embed)], components: toRows(components) };
}

/** Level 2: private category embed with option buttons and a Back button. */
export function buildLevel2Payload(embed, button, options, mode) {
  const embedBuilder = buildPrivateEmbed({
    title: button.level2_title,
    description: button.level2_description,
    color: button.level2_color ?? embed.color,
    footer: button.level2_footer,
  });

  const components = options.map((option) =>
    makeButton({
      customId: customIds.optionButton(mode, embed.id, button.id, option.id),
      label: option.label,
      emoji: option.emoji,
      style: option.style,
    }),
  );

  components.push(
    makeButton({
      customId: customIds.backFromLevel2(mode, embed.id, button.id),
      label: button.back_label || DEFAULTS.BACK_LABEL,
      style: ButtonStyle.Secondary,
    }),
  );

  return { embeds: [embedBuilder], components: toRows(components) };
}

/** Level 3: private service embed with plan buttons and a Back button. */
export function buildLevel3Payload(embed, button, option, plans, mode) {
  const embedBuilder = buildPrivateEmbed({
    title: option.level3_title,
    description: option.level3_description,
    color: option.level3_color ?? embed.color,
    footer: option.level3_footer,
  });

  const components = plans.map((plan) =>
    makeButton({
      customId: customIds.planButton(mode, embed.id, button.id, option.id, plan.id),
      label: plan.name,
      emoji: plan.emoji,
      style: plan.style,
    }),
  );

  components.push(
    makeButton({
      customId: customIds.backFromLevel3(mode, embed.id, button.id, option.id),
      label: option.back_label || DEFAULTS.BACK_LABEL,
      style: ButtonStyle.Secondary,
    }),
  );

  return { embeds: [embedBuilder], components: toRows(components) };
}

/**
 * Level 4 embed: plan title, optional custom description, pricing and specs,
 * optional selected-by line, and a mandatory ticket channel field.
 */
export function buildPlanEmbed(embed, plan, { ticketText, selectedBy = null, footer = embed.footer ?? null } = {}) {
  if (typeof ticketText !== 'string' || !ticketText.trim()) {
    throw new Error('buildPlanEmbed requires ticketText');
  }

  const builder = new EmbedBuilder()
    .setTitle(plan.name)
    .setColor(embed.color ?? DEFAULTS.COLOR);
  if (plan.description) builder.setDescription(plan.description);

  const fields = [{ name: PLAN_FIELD_NAMES.price, value: plan.price, inline: true }];
  const inlineSpecs = [
    ['ram', plan.ram],
    ['cpu', plan.cpu],
    ['storage', plan.storage],
    ['ddos', plan.ddos],
    ['location', plan.location],
  ];
  for (const [key, value] of inlineSpecs) {
    if (value) fields.push({ name: PLAN_FIELD_NAMES[key], value, inline: true });
  }
  if (plan.features) {
    fields.push({ name: PLAN_FIELD_NAMES.features, value: formatFeatures(plan.features), inline: false });
  }
  if (selectedBy) {
    fields.push({ name: PLAN_FIELD_NAMES.selectedBy, value: `<@${selectedBy}>`, inline: false });
  }
  fields.push({ name: PLAN_FIELD_NAMES.ticket, value: ticketText, inline: false });

  builder.addFields(fields);
  if (footer) builder.setFooter({ text: footer });
  return builder;
}

/**
 * Level 4 payload: private plan details, a Back button, and (when a usable
 * ticket channel exists) a clickable link button to that channel.
 */
export function buildLevel4Payload(embed, button, option, plan, { mode, ticketText, ticketChannelId = null }) {
  const embedBuilder = buildPlanEmbed(embed, plan, { ticketText, footer: embed.footer ?? null });

  const buttons = [
    makeButton({
      customId: customIds.backFromLevel4(mode, embed.id, button.id, option.id),
      label: option.back_label || DEFAULTS.BACK_LABEL,
      style: ButtonStyle.Secondary,
    }),
  ];

  if (ticketChannelId) {
    buttons.push(
      makeButton({
        label: 'Open ticket channel',
        style: ButtonStyle.Link,
        url: buildChannelUrl(embed.guild_id, ticketChannelId),
      }),
    );
  }

  return { embeds: [embedBuilder], components: [new ActionRowBuilder().addComponents(buttons)] };
}

/** Plan summary posted in the ticket channel. Mentions are rendered but never ping. */
export function buildTicketPlanMessage(embed, plan, { ticketChannelId, userId }) {
  const embedBuilder = buildPlanEmbed(embed, plan, {
    ticketText: `<#${ticketChannelId}>`,
    selectedBy: userId,
    footer: embed.footer ?? null,
  });
  return { embeds: [embedBuilder], allowedMentions: { parse: [] } };
}
