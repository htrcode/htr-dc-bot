import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { DatabaseSync } from 'node:sqlite';

const SCHEMA = `
CREATE TABLE IF NOT EXISTS embeds (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  guild_id TEXT NOT NULL,
  name TEXT NOT NULL COLLATE NOCASE,
  title TEXT NOT NULL,
  description TEXT,
  color INTEGER NOT NULL,
  footer TEXT,
  thumbnail TEXT,
  image TEXT,
  ticket_channel_id TEXT,
  published_channel_id TEXT,
  published_message_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (guild_id, name)
);

CREATE TABLE IF NOT EXISTS buttons (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  embed_id INTEGER NOT NULL REFERENCES embeds(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  label TEXT NOT NULL,
  emoji TEXT,
  style INTEGER NOT NULL,
  level2_title TEXT NOT NULL,
  level2_description TEXT NOT NULL,
  level2_color INTEGER,
  level2_footer TEXT,
  back_label TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS options (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  button_id INTEGER NOT NULL REFERENCES buttons(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  label TEXT NOT NULL,
  emoji TEXT,
  style INTEGER NOT NULL,
  level3_title TEXT NOT NULL,
  level3_description TEXT NOT NULL,
  level3_color INTEGER,
  level3_footer TEXT,
  back_label TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  option_id INTEGER NOT NULL REFERENCES options(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  name TEXT NOT NULL,
  price TEXT NOT NULL,
  ram TEXT,
  cpu TEXT,
  storage TEXT,
  ddos TEXT,
  location TEXT,
  features TEXT,
  description TEXT,
  emoji TEXT,
  style INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_embeds_guild ON embeds(guild_id);
CREATE INDEX IF NOT EXISTS idx_buttons_embed ON buttons(embed_id, position);
CREATE INDEX IF NOT EXISTS idx_options_button ON options(button_id, position);
CREATE INDEX IF NOT EXISTS idx_plans_option ON plans(option_id, position);
`;

/**
 * Open the SQLite database, create folders/tables when needed, and enable
 * foreign keys (cascade deletes) plus WAL for safe concurrent reads.
 */
export function openDatabase(databasePath) {
  if (databasePath !== ':memory:') {
    mkdirSync(dirname(databasePath), { recursive: true });
  }
  const db = new DatabaseSync(databasePath);
  db.exec('PRAGMA foreign_keys = ON;');
  db.exec('PRAGMA busy_timeout = 5000;');
  if (databasePath !== ':memory:') db.exec('PRAGMA journal_mode = WAL;');
  db.exec(SCHEMA);
  return db;
}
