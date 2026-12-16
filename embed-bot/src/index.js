import { ActivityType, Client, Events, GatewayIntentBits } from 'discord.js';
import { createEmbedCommand } from './commands/embed.js';
import { loadConfig, loadEnvFile } from './config.js';
import { openDatabase } from './db.js';
import { createButtonHandler } from './interactions/buttons.js';
import { logInteractionFailure } from './lib/interaction.js';
import { createLogger } from './lib/logger.js';
import { TicketResolver } from './lib/ticketResolver.js';
import { EmbedService } from './services/embedService.js';

let config;
try {
  loadEnvFile();
  config = loadConfig();
} catch (error) {
  console.error(`[FATAL] ${error.message}`);
  process.exit(1);
}

const logger = createLogger(config.logLevel);
const db = openDatabase(config.databasePath);
const service = new EmbedService(db);
const ticketResolver = new TicketResolver({ storePath: config.ticketStorePath, logger });

const client = new Client({ intents: [GatewayIntentBits.Guilds] });
const embedCommand = createEmbedCommand({ service, client, logger });
const handleButton = createButtonHandler({ service, ticketResolver, logger });

client.on(Events.InteractionCreate, async (interaction) => {
  try {
    if (interaction.isAutocomplete()) {
      if (interaction.commandName === 'embed') await embedCommand.autocomplete(interaction);
      return;
    }
    if (interaction.isChatInputCommand()) {
      if (interaction.commandName === 'embed') await embedCommand.execute(interaction);
      return;
    }
    if (interaction.isButton()) {
      await handleButton(interaction);
    }
  } catch (error) {
    // Every handler has its own error path; this is the last-resort guard so a
    // single bad interaction can never crash the process.
    logInteractionFailure(error, logger);
  }
});

client.once(Events.ClientReady, async (readyClient) => {
  logger.info(`Logged in as ${readyClient.user.tag} (${readyClient.user.id})`);
  logger.info(`SQLite database: ${config.databasePath}`);
  logger.info(`Ticket store: ${config.ticketStorePath}`);

  try {
    const body = [embedCommand.data.toJSON()];
    if (config.devGuildId) {
      await readyClient.application.commands.set(body, config.devGuildId);
      logger.info(`Registered /embed in dev guild ${config.devGuildId}.`);
    } else {
      await readyClient.application.commands.set(body);
      logger.info('Registered /embed globally. Global commands can take up to an hour to appear.');
    }
  } catch (error) {
    logger.error(
      'Could not register slash commands. Check the applications.commands OAuth2 scope and DEV_GUILD_ID.',
      error,
    );
  }

  readyClient.user.setPresence({
    status: 'online',
    activities: [{ name: 'interactive hosting menus', type: ActivityType.Watching }],
  });
});

client.on(Events.Warn, (message) => logger.warn(message));
client.on(Events.Error, (error) => logger.error('Discord client error', error));

let shuttingDown = false;
async function shutdown(reason, exitCode = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  logger.info(`Shutting down (${reason})...`);
  try {
    await client.destroy();
  } catch (error) {
    logger.warn('Could not close the Discord client cleanly', error);
  }
  try {
    db.close();
  } catch (error) {
    logger.warn('Could not close the SQLite database cleanly', error);
  }
  process.exit(exitCode);
}

process.on('SIGINT', () => void shutdown('SIGINT'));
process.on('SIGTERM', () => void shutdown('SIGTERM'));
process.on('unhandledRejection', (reason) => logger.error('Unhandled promise rejection', reason));
process.on('uncaughtException', (error) => {
  logger.error('Uncaught exception', error);
  void shutdown('uncaughtException', 1);
});

try {
  await client.login(config.token);
} catch (error) {
  logger.error('Discord login failed. Check DISCORD_TOKEN and the bot application settings.', error);
  await shutdown('login failure', 1);
}
