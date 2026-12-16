import { MessageFlags } from 'discord.js';
import { MENU_UNAVAILABLE, PREVIEW_NOTICE } from '../constants.js';
import {
  buildLevel2Payload,
  buildLevel3Payload,
  buildLevel4Payload,
  buildMainPayload,
  buildTicketPlanMessage,
} from '../lib/builders.js';
import { parseCustomId } from '../lib/customIds.js';
import { UserError, isAlreadyAcknowledged, isUnknownInteraction } from '../lib/errors.js';
import { replyWithError } from '../lib/interaction.js';

const stale = () => new UserError(MENU_UNAVAILABLE);

function withPreviewNotice(payload, mode) {
  return mode === 'P' ? { content: PREVIEW_NOTICE, ...payload } : payload;
}

/**
 * Create the persistent button router. No collectors or in-memory sessions are
 * used: every click re-reads the configuration from SQLite. That makes the
 * menus restart-safe, keeps each user's flow independent, and lets many users
 * click at the same time without sharing state.
 */
export function createButtonHandler({ service, ticketResolver, logger }) {
  async function acknowledge(interaction) {
    try {
      await interaction.deferUpdate();
      return true;
    } catch (error) {
      if (isUnknownInteraction(error) || isAlreadyAcknowledged(error)) {
        logger.warn?.(`Button ${interaction.customId} could not be acknowledged: ${error.code ?? error.message}`);
      } else {
        logger.error?.('Failed to acknowledge button interaction', error);
      }
      return false;
    }
  }

  function loadEmbedButton(interaction, parsed) {
    const guildId = interaction.guildId ?? interaction.guild?.id;
    const embed = service.getEmbedById(guildId, parsed.embedId);
    if (!embed) throw stale();
    const button = service.getButton(embed.id, parsed.buttonId);
    if (!button) throw stale();
    return { embed, button };
  }

  function loadOption(embed, parsed) {
    const option = service.getOption(embed.id, parsed.buttonId, parsed.optionId);
    if (!option) throw stale();
    return option;
  }

  async function sendPlan(interaction, parsed, mode) {
    const guild = interaction.guild;
    if (!guild) throw stale();

    const { embed, button } = loadEmbedButton(interaction, parsed);
    const option = loadOption(embed, parsed);
    const plan = service.getPlan(embed.id, parsed.buttonId, parsed.optionId, parsed.planId);
    if (!plan) throw stale();

    const resolved = await ticketResolver.resolve({
      guild,
      userId: interaction.user.id,
      configuredChannelId: embed.ticket_channel_id,
    });

    const preview = mode === 'P';
    let ticketText;

    if (!resolved.channel) {
      ticketText =
        'No ticket channel was found. Open a ticket, then select this plan again, or contact our staff team.';
    } else if (preview) {
      const kind = resolved.source === 'ticket' ? 'your open ticket' : 'the configured ticket channel';
      ticketText = `Preview: your plan details would be sent to <#${resolved.channel.id}> (${kind}). Nothing was sent.`;
    } else {
      let sent = true;
      try {
        await resolved.channel.send(
          buildTicketPlanMessage(embed, plan, {
            ticketChannelId: resolved.channel.id,
            userId: interaction.user.id,
          }),
        );
      } catch (error) {
        sent = false;
        logger.warn?.(
          `Could not send plan ${plan.id} to ticket channel ${resolved.channel.id} in guild ${guild.id}: ${error.message}`,
        );
      }

      const mention = `<#${resolved.channel.id}>`;
      if (!sent) {
        ticketText = `${resolved.source === 'ticket' ? 'Your open ticket' : 'Configured ticket channel'}: ${mention}\nI could not send your plan there. Open the channel and share this plan with staff.`;
      } else if (resolved.source === 'ticket') {
        ticketText = `Your open ticket: ${mention}\nYour plan details were sent there.`;
      } else {
        ticketText = `No open ticket was found, so your plan details were sent to ${mention} (the configured ticket channel).`;
      }
    }

    const payload = buildLevel4Payload(embed, button, option, plan, {
      mode,
      ticketText,
      ticketChannelId: resolved.channel?.id ?? null,
    });
    await interaction.editReply(withPreviewNotice(payload, mode));
  }

  return async function handleButton(interaction) {
    const parsed = parseCustomId(interaction.customId);
    if (!parsed) return; // Not one of our components.

    const { mode } = parsed;

    try {
      // First click on a public (or preview) main embed: answer with a new private menu.
      if (parsed.type === 'main') {
        const { embed, button } = loadEmbedButton(interaction, parsed);
        const options = service.listOptions(button.id);
        const payload = buildLevel2Payload(embed, button, options, mode);
        await interaction.reply({
          ...withPreviewNotice(payload, mode),
          flags: MessageFlags.Ephemeral,
        });
        return;
      }

      // Navigation and level 3/4 clicks happen inside an ephemeral message.
      // Acknowledge immediately, then edit that same message so slow ticket
      // delivery can never push the response past Discord's 3-second window.
      const acknowledged = await acknowledge(interaction);
      if (!acknowledged) return;

      switch (parsed.type) {
        case 'backToLevel1': {
          const { embed } = loadEmbedButton(interaction, parsed);
          const buttons = service.listButtons(embed.id);
          await interaction.editReply(withPreviewNotice(buildMainPayload(embed, buttons, mode), mode));
          return;
        }

        case 'option': {
          const { embed, button } = loadEmbedButton(interaction, parsed);
          const option = loadOption(embed, parsed);
          const plans = service.listPlans(option.id);
          const payload = buildLevel3Payload(embed, button, option, plans, mode);
          await interaction.editReply(withPreviewNotice(payload, mode));
          return;
        }

        case 'backToLevel2': {
          const { embed, button } = loadEmbedButton(interaction, parsed);
          const options = service.listOptions(button.id);
          const payload = buildLevel2Payload(embed, button, options, mode);
          await interaction.editReply(withPreviewNotice(payload, mode));
          return;
        }

        case 'plan': {
          await sendPlan(interaction, parsed, mode);
          return;
        }

        case 'backToLevel3': {
          const { embed, button } = loadEmbedButton(interaction, parsed);
          const option = loadOption(embed, parsed);
          const plans = service.listPlans(option.id);
          const payload = buildLevel3Payload(embed, button, option, plans, mode);
          await interaction.editReply(withPreviewNotice(payload, mode));
          return;
        }

        default:
          throw stale();
      }
    } catch (error) {
      if (error instanceof UserError) {
        await replyWithError(interaction, error.message, logger);
        return;
      }
      logger.error?.(`Button handler failed for custom ID ${interaction.customId}`, error);
      await replyWithError(interaction, 'Something went wrong while opening this menu. Please try again.', logger);
    }
  };
}
