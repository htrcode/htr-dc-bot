# Interactive Embed Bot

A Discord.js v14 bot for administrator-built, multi-level embed menus. It is a
separate Node.js app in `embed-bot/`. It does not change the Python bot in the
repository root.

Administrators create every title, description, button, option, plan, price and
specification with slash commands. The bot starts with an empty database and no
hardcoded hosting content.

## What it does

- Public main embed with up to 25 administrator-made buttons.
- Each main button opens a private Level 2 embed with its own text and buttons.
- Each Level 2 button opens a private Level 3 embed with plan buttons.
- Each plan button opens a private Level 4 embed with price, RAM, CPU, storage,
  DDoS protection, location, features, custom description and ticket reference.
- Every Level 2, Level 3 and Level 4 response is ephemeral.
- The final plan is also sent to the user's open ticket channel, or to the
  embed's configured fallback ticket channel.
- Preview mode lets an administrator click through the whole flow before
  publishing. Preview never sends to a ticket channel.
- Configuration is stored in SQLite and survives restarts.
- Buttons use persistent custom IDs, not collectors, so they keep working after
  a restart and many users can use them at the same time.

## Requirements

- Node.js 24 or newer. The bot uses the built-in `node:sqlite` module without an experimental flag.
- A Discord application with a bot token.
- Discord.js 14.28.1 (installed by `npm install`).

No privileged gateway intents are needed. The bot only requests the Guilds
intent.

## Setup

```bash
cd embed-bot
npm install
cp .env.example .env
```

Edit `.env`:

```dotenv
DISCORD_TOKEN=your-bot-token
DEV_GUILD_ID=your-server-id
```

`DEV_GUILD_ID` is optional. When set, `/embed` is registered in that server
immediately. When blank, it is registered globally and can take up to an hour to
appear.

Start the bot:

```bash
npm start
```

### Invite the bot

Use OAuth2 scopes `bot` and `applications.commands`. Give the bot at least:

- View Channels
- Send Messages
- Embed Links
- Read Message History
- Use Application Commands

The bot must be able to see and send messages in the ticket channels it uses.
Administrators who run `/embed` need the **Administrator** permission.

## Ticket integration

The bot looks for the user's open ticket in the Python ticket bot's store:

```text
../data/store.json
```

The default path is relative to `embed-bot/`. Set `TICKET_STORE_PATH` if the
Python bot's data file is somewhere else. The Node bot only reads this file; it
does not write to it.

The final plan response uses this order:

1. The user's newest open ticket channel from the ticket store.
2. The embed's configured fallback ticket channel (`/embed ticket set`).
3. No channel. The private response then says that no ticket channel was found
   and does not show a broken channel mention.

When a channel is found, the bot sends the plan summary there and keeps the
user's response private. If the send fails because of permissions, the private
response says so and still gives a clickable channel link.

If you run this bot without the Python ticket bot, leave `TICKET_STORE_PATH`
blank or point it at a missing file. The configured fallback channel still
works.

## Commands

All commands are under `/embed` and are administrator-only.

| Command | Purpose |
| --- | --- |
| `/embed create` | Create the main embed: name, title, description, color, footer, thumbnail, image, fallback ticket channel. |
| `/embed edit` | Change main embed text, color, images or fallback ticket channel. |
| `/embed delete` | Delete the embed, its menus and its published message. |
| `/embed list` | Show saved embeds and their button/option/plan counts. |
| `/embed preview` | Open a private, fully clickable preview. |
| `/embed publish` | Post the public embed, or update it if it is already in that channel. |
| `/embed help` | Show the quick workflow. |
| `/embed button add` | Add a main button and its Level 2 title/description/color/footer. |
| `/embed button edit` | Rename, restyle, re-emoji or edit a main button and its Level 2 embed. |
| `/embed button remove` | Remove a main button and its options and plans. |
| `/embed option add` | Add a Level 2 option button and its Level 3 embed. |
| `/embed option edit` | Rename, restyle, re-emoji or edit an option and its Level 3 embed. |
| `/embed option remove` | Remove an option and its plans. |
| `/embed plan add` | Add a plan with price, RAM, CPU, storage, DDoS, location, features and description. |
| `/embed plan edit` | Change any plan field. |
| `/embed plan remove` | Remove a plan. |
| `/embed ticket set` | Set the fallback ticket channel. |
| `/embed ticket clear` | Remove the fallback ticket channel. |

Button, option and plan IDs come from autocomplete. You do not need to remember
numeric IDs.

## Example workflow

The names and content below are only an example. Nothing is preloaded.

```text
/embed create name:vps title:"VPS Hosting" description:"Choose a service.\nThen pick a plan." color:blurple footer:"HectorHosting" ticket_channel:#tickets

/embed button add embed:vps label:"VPS Hosting" level2_title:"VPS Hosting" level2_description:"Choose a location." emoji:🖥️

/embed option add embed:vps button:1 label:"India" title:"India VPS" description:"Plans hosted in Mumbai."

/embed plan add embed:vps button:1 option:1 name:"Starter" price:"$5/mo" ram:"4 GB" cpu:"2 vCPU" storage:"50 GB NVMe" ddos:"1 Tbps" location:"Mumbai" features:"Daily backups\nDDoS protection" description:"A fast starter plan."

/embed preview embed:vps
/embed publish embed:vps channel:#vps-hosting
```

Use the IDs shown by autocomplete in place of `1` in the example.

## Input rules

- Use the literal characters `\n` for a new line. Discord slash-command text
  boxes are single-line.
- In edit commands, use `none` to clear an optional field such as footer,
  thumbnail, image, emoji, color override or plan specification.
- Colors accept hex codes such as `#5865F2` or names such as `blurple`, `blue`,
  `green`, `red`, `purple`, `orange`, `teal`, `gray`, `black` and `white`.
- Emojis accept one Unicode emoji or a custom emoji such as
  `<:name:123456789012345678>`.
- Button styles are `Primary`, `Secondary`, `Success` and `Danger`. Link buttons
  are not used for menu choices.

## Limits

The bot validates these before saving, so Discord does not reject a live menu:

- 25 main buttons per embed (5 rows of 5).
- 24 options per main button and 24 plans per option. The Back button uses the
  25th slot.
- 80 characters per button label and plan name.
- 256 characters per embed title.
- 4000 characters for the main description.
- 3500 characters for Level 2 and Level 3 descriptions.
- 1500 characters for the main footer and 1000 for Level 2/3 footers.
- 1024 characters for the formatted features field.
- 6000 total characters per embed, as Discord requires.

## Privacy and reliability

- Level 2, Level 3 and Level 4 responses use Discord ephemeral messages.
- The main embed is public only when an administrator publishes it.
- Preview messages are ephemeral and never send to ticket channels.
- No user session is stored in memory. Every click reloads the current
  configuration from SQLite, so two users cannot overwrite each other's flow.
- Navigation and plan clicks call `deferUpdate()` immediately. Slow ticket
  delivery cannot cause a 3-second "Unknown interaction" error.
- Expired interactions (10062) and duplicate acknowledgements (40060) are caught
  and logged once, without a stack-trace crash.
- If an administrator removes a button while someone has an old menu open, the
  click gets a friendly "menu no longer available" message.

## Storage

The default database is:

```text
embed-bot/data/embed-bot.sqlite
```

Set `DATABASE_PATH` to change it. The database uses WAL mode and foreign keys.
Deleting a button cascades to its options and plans. Deleting an embed cascades
to everything under it.

Tables:

- `embeds` — main embed text, images, fallback ticket channel and published
  message location.
- `buttons` — main buttons and their Level 2 embeds.
- `options` — Level 2 buttons and their Level 3 embeds.
- `plans` — Level 3 plan buttons and all plan details.

Back up the SQLite file while the bot is stopped, or use SQLite's backup tools.

## Project structure

```text
embed-bot/
  src/
    index.js                 login, command registration, interaction routing
    config.js                .env loading and path validation
    db.js                    SQLite schema and connection
    commands/embed.js        the /embed command tree and admin actions
    interactions/buttons.js  persistent button router and plan delivery
    services/embedService.js validation, CRUD and hierarchy rules
    lib/
      builders.js            embeds and action rows for every level
      customIds.js           unique persistent component IDs
      ticketResolver.js      reads the Python ticket store
      publisher.js           publish, update and delete public messages
      validation.js          text, color, URL, emoji and limit checks
      format.js              feature bullet formatting
      interaction.js         safe ephemeral replies and error handling
      channels.js            text-channel checks
      errors.js              user-facing and Discord error helpers
      logger.js              small timestamped logger
  test/                      Node test suite
```

## Tests

```bash
npm test
npm run check
```

The tests use an in-memory SQLite database and fake Discord objects. They cover
validation, custom IDs, CRUD, limits, ticket lookup, publishing, preview mode,
ticket delivery, no-ticket behavior, back navigation, concurrent users, stale
configuration and expired interactions. They do not connect to Discord.

## Troubleshooting

**`/embed` does not appear**

- Set `DEV_GUILD_ID` for instant registration in one server.
- Check that the bot was invited with the `applications.commands` scope.
- Global commands can take up to an hour on first registration.

**"Unknown interaction" (10062)**

Discord gives a bot about 3 seconds to acknowledge an interaction. This bot
defers component clicks immediately, so occasional 10062 errors usually mean
host or network lag. Check the host's CPU and network.

**The plan says no ticket channel was found**

- Check `TICKET_STORE_PATH`.
- Check that the Python bot has an open ticket for that user.
- Check that the Node bot can see the ticket channel.
- Set a fallback with `/embed ticket set`.

**The plan could not be sent to the ticket channel**

Give the bot View Channel, Send Messages and Embed Links in that channel. The
private response still shows the plan and a channel link.

**The published message was not updated**

Check the bot's View Channel, Read Message History and Send Messages permissions
in the published channel. If the old message was deleted, run `/embed publish`
again.

## Deployment

This is a separate Node.js process. It does not open a port. On a panel such as
Pterodactyl, use a Node.js egg with Node 24 or newer, upload the `embed-bot`
folder, run `npm install`, and set the start command to `npm start`.

Keep `.env` out of version control. The included `.gitignore` excludes it,
`node_modules` and the SQLite files.
