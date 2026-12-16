import { MessageFlags } from 'discord.js';
import { isAlreadyAcknowledged, isUnknownInteraction } from './errors.js';

export const EPHEMERAL = MessageFlags.Ephemeral;

export function logInteractionFailure(error, logger) {
  if (isUnknownInteraction(error)) {
    // Discord invalidates an interaction after ~3 seconds without an acknowledgement,
    // or after ~15 minutes of a deferred response. Nothing can answer it any more.
    logger.warn?.('A Discord interaction expired before the bot could answer (10062).');
    return;
  }
  if (isAlreadyAcknowledged(error)) {
    logger.warn?.('A Discord interaction was already acknowledged (40060); skipped the duplicate reply.');
    return;
  }
  logger.error?.('Could not send an interaction response', error);
}

/** Reply privately, or follow up privately if the interaction was already acknowledged. */
export async function replyWithError(interaction, message, logger) {
  const content = `❌ ${message}`;
  try {
    if (interaction.isAutocomplete?.()) return;
    if (interaction.deferred) {
      if (interaction.isButton?.() || interaction.isAnySelectMenu?.() || interaction.isModalSubmit?.()) {
        // A component was acknowledged with deferUpdate. Keep the old menu on screen
        // and show the error as a separate private message.
        await interaction.followUp({ content, flags: EPHEMERAL });
      } else {
        await interaction.editReply({ content });
      }
    } else if (interaction.replied) {
      await interaction.followUp({ content, flags: EPHEMERAL });
    } else {
      await interaction.reply({ content, flags: EPHEMERAL });
    }
  } catch (error) {
    logInteractionFailure(error, logger);
  }
}
