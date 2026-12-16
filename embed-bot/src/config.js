import { existsSync } from 'node:fs';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const packageRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const LOG_LEVELS = new Set(['debug', 'info', 'warn', 'error']);

function resolvePath(value, fallback) {
  const chosen = value && value.trim() ? value.trim() : fallback;
  return isAbsolute(chosen) ? chosen : resolve(packageRoot, chosen);
}

/** Load embed-bot/.env when it exists. Existing process environment variables win. */
export function loadEnvFile(envPath = join(packageRoot, '.env')) {
  if (!existsSync(envPath)) return;
  if (typeof process.loadEnvFile === 'function') {
    process.loadEnvFile(envPath);
    return;
  }
  throw new Error('This bot needs Node.js 22.5 or newer (process.loadEnvFile is missing).');
}

export function loadConfig(env = process.env) {
  const token = String(env.DISCORD_TOKEN ?? '').trim();
  if (!token) {
    throw new Error(
      'DISCORD_TOKEN is missing. Copy .env.example to .env and set DISCORD_TOKEN to your bot token.',
    );
  }

  const devGuildId = String(env.DEV_GUILD_ID ?? '').trim() || null;
  if (devGuildId && !/^\d{5,25}$/.test(devGuildId)) {
    throw new Error('DEV_GUILD_ID must be a Discord server ID (numbers only), or leave it blank.');
  }

  const logLevel = String(env.LOG_LEVEL ?? 'info').trim().toLowerCase() || 'info';
  if (!LOG_LEVELS.has(logLevel)) {
    throw new Error('LOG_LEVEL must be one of: debug, info, warn, error.');
  }

  return {
    token,
    devGuildId,
    logLevel,
    databasePath: resolvePath(env.DATABASE_PATH, 'data/embed-bot.sqlite'),
    // Default points at the Python ticket bot's store in the repository root.
    ticketStorePath: resolvePath(env.TICKET_STORE_PATH, '../data/store.json'),
  };
}
