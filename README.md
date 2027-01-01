# Hosting Support Bot

A Python Discord bot built on **discord.py 2.6+**, using slash commands and
**Components V2** for every bot reply, including the configurable
multi-level `/embed` menus (real divider lines inside purple cards). Built for a game/web hosting
server: moderation tools, a full
multi-section ticket system, reviews, configurable dropdown panels,
announcements, a rate-limited DM broadcast tool, giveaways, and polls.

## Features

**Interactive embed menus** (`cogs/embed.py`, `cogs/embed_manage.py`)
- **One-command full menu:** `/embed-manage build [ticket_channel]` opens a private wizard and builds the whole menu in one save: main buttons (for example Performance, Standard, Budget), location buttons under every category (for example India, Germany, UK, France, Singapore), and CPU/machine buttons under every location. Each machine line stores a USD base price and an INR base price, so the Level 4 plan card shows both prices and the ticket channel link.
  - Categories: one per line, `Name | Level 2 description`.
  - Locations: one per line, `Name | Level 3 description`.
  - Machines: one per line, `Category | Locations | CPU name | USD | INR | RAM | Storage | DDoS | Features`. Use `all` for Category or Locations, commas for several names, and `-` for an empty optional column.
- **Edit a saved menu:** `/embed-manage edit embed:<name>` opens a private edit card for a menu you already built. Pick only the part you want to change: **Main embed** (title, description, footer, color), **Categories** (main button names and Level 2 messages), **Locations** (location buttons and Level 3 messages) or **Machines & prices** (CPU/plan names, USD and INR prices, RAM, storage, DDoS, features). Every popup opens with the current saved text. Click **Save changes** to update the saved menu in place, without rebuilding it from the start. Unchanged sections, colors, emojis, custom fields and active discounts are kept, and the published message updates in place. Menus are saved in `data/store.json` as soon as `/embed-manage build` finishes, so they are ready to edit later, even after a bot restart.
- **Discounts:** `/embed-manage discount embed:<name> percent:<0-100> [category] [location] [cpu]` applies a discount to matching plans and recalculates both USD and INR prices in every targeted Level 4 plan card. Leave a filter empty for all, or use commas for several names/IDs. `percent:0` removes the discount. A new percent always recalculates from the base prices, so discounts never stack. Plans with manually typed price text are skipped.
- `/embed` command group for administrator-built multi-level menus:
  public main embed → private Level 2 buttons → private Level 3 plans →
  private plan details with RAM, CPU, storage, DDoS, location, features,
  price and description
- `/embed create`, `edit`, `delete`, `list`, `preview`, `publish`, `help`
- Every embed title is optional: leave it empty, or clear it with `none` in edit
  commands. Put `## Your heading` in the description for a large heading, since
  Discord embed titles are small and do not support `##`.
- `/embed-edit` — one command to change the main embed content, any main or
  option button name, a Level 2/3 embed, or machine/plan details. Pick the
  section, then fill only the fields for that section.
- `/embed button add|edit|remove` — main buttons and their Level 2 embeds
- `/embed option add|edit|remove` — option buttons and their Level 3 embeds
- `/embed machine add|edit|remove` — buttons on the Level 3 embed for each machine,
  with optional specs, price, description and a private details card
- `/embed plan add|edit|remove` — same Level 3 buttons with plan pricing and specs
- `/embed ticket set|clear` — optional fallback ticket channel per embed
- Premium embed color names with autocomplete (midnight, sapphire, emerald,
  gold, crimson, violet, rose, platinum and more), plus any 6-digit hex code.
  Every button, including Back buttons, uses Discord's four allowed styles: Blurple, Gray, Green, Red.
  Link buttons keep Discord's fixed link style.
  Each machine/plan details card can set its own embed color.
- Picking a plan sends its details to the user's newest open ticket channel
  (from the existing ticket system), or to the configured fallback channel.
  If neither exists, the user sees a clear "no ticket channel" message.
- Every Level 2–4 reply is private to the clicking user. Buttons use
  persistent custom IDs and read fresh configuration from storage, so they
  survive restarts and work for many users at the same time.
- Configuration is saved in `data/store.json`; up to 25 main buttons and
  24 machine/plan buttons per option (the Back button uses one of Discord's
  25 slots). Multiple machines under one option show as buttons inside the
  third (Level 3) embed.

**Branding** (`cogs/utility.py`)
- `/branding-tagline [text]` — sets a short line (e.g. `HectorHosting •
  Fast • Secure • Reliable`) that automatically appears directly under
  the title of **every** Components V2 message the bot sends, across
  every command — success/error/info replies, ticket panels, ticket
  channels, reviews, giveaways, announcements, DM broadcasts, and the
  dropdown panels cog. Bot-wide (not per-server), takes effect
  immediately, and persists across restarts. Run it with no text to
  clear it.

**Keyword auto-responder** (`cogs/autoresponder.py`)
- `/autorespond add keyword response [mode]` — when a member writes the keyword in a selected channel, the bot replies with the response text. Example: keyword `fpanel`, response `https://your-freepanel-link.example`. Mode is `contains` (keyword anywhere in the message, default) or `exact` (whole message equals the keyword). Matching ignores upper/lower case. If several keywords match, the longest keyword wins.
- `/autorespond edit keyword [new_keyword] [response] [mode]`, `/autorespond remove keyword`, `/autorespond list`
- `/autorespond channels` — opens a private picker to select the text channels where auto-replies are allowed. No other channel gets an auto-reply. Up to 25 channels.
- Response text can include `{user}` (mention), `{username}`, `{channel}` (mention), `{server}`, and `\n` for a new line. Bots are ignored. The reply is a Discord reply to the member's message, so it mentions the author but never `@everyone` or roles.
- This feature reads normal chat messages, so **Message Content Intent** must be enabled in the Discord Developer Portal (Bot page). See section 1 below.

**Welcome messages** (`cogs/welcome.py`)
- `/welcome-setup channel [ping]` — pick the channel new members get greeted
  in (nothing is sent until this is set); `ping` toggles a mention above
  the card (on by default)
- `/welcome-message title [ticket_channel] [website_url] [...] [footer_icon]`
  — same Components V2 card style as `/announce`/`/dm-all`: title
  required (a modal collects the required description), everything else
  optional — author, image, thumbnail, footer, plus up to 5 link
  buttons (a ticket-channel jump link, a website link, and 3 more custom
  links). Supports `{mention}`, `{member}`, `{server}`, `{member_count}`
  placeholders in the title, description, author name, and footer text.
  Re-running it overwrites the previous settings, so it doubles as the
  edit command.
- `/welcome-test` — posts an ephemeral preview of the current welcome
  card as if you'd just joined, so you can check formatting without
  needing someone to actually join
- Ships with a sensible default title/description out of the box —
  just run `/welcome-setup` and it works immediately

**Moderation** (`cogs/moderation.py`)
- `/kick`, `/ban`, `/unban`
- `/timeout`, `/untimeout` (accepts durations like `10m`, `2h`, `1d`, `1h30m`)
- `/warn`, `/warnings`, `/clearwarnings` (persisted per-member)
- `/purge` (bulk delete, optionally filtered to one member)
- `/lock`, `/unlock`, `/slowmode`
- `/nickname`
- `/modlog-setup` — pick a channel and every action above gets logged there
- Role-hierarchy safety checks (can't kick/ban/timeout someone with an
  equal/higher role than you or the bot, can't touch the owner, etc.)

**Tickets** (`cogs/tickets.py`)
- `/ticket-setup` — configure the *default* ticket category, support
  role, and transcript log channel (no restart needed, saved to disk)
- `/ticket-menu-add` — add an option to the panel's dropdown menu
  (label, description, emoji, and optionally its own category/support
  role/log channel that override the defaults) — this is what lets the
  panel show multiple ticket types in one menu, like the reference
  screenshot (General Support / Bug Report / Player Report, etc.)
- `/ticket-menu-remove`, `/ticket-menu-list`
- `/ticket-panel [channel]` — posts the panel: a single "🎫 Open Ticket"
  button if no menu options are configured, or a dropdown menu if
  you've added any with `/ticket-menu-add`. Posts in the current
  channel by default, or wherever `channel` points. Picking a
  button/menu option opens a modal asking what they need help with,
  then creates a private channel visible only to the opener + that
  option's support role
- `/ticket-panel-edit title [footer]` — change the panel's title/footer
  text at any time; description is collected via a modal (same as
  `/announce`) so it can span multiple lines. If the panel is already
  posted, the live message is edited in place instead of needing a
  re-publish
- Claim / Close buttons in every ticket channel
- Close asks for confirmation, then generates a `.txt` transcript and
  posts it to the right log channel before deleting the ticket channel
- `/ticket-add` / `/ticket-remove` to pull other people into a ticket
- One open ticket per user at a time (prevents spam)
- Buttons/dropdowns are **persistent** — they keep working after a bot restart

**Reviews** (`cogs/reviews.py`)
- `/review-setup` — pick the channel new review cards get posted in
- `/review-panel` — posts a persistent "⭐ Enjoying our service?" card with a
  **Submit Your Review** button (same style as the reference screenshots)
- Clicking it opens a modal asking for a 1-5 rating and a short write-up;
  submitting posts a card with the review quoted, star rating, reviewer
  name, and Discord user ID — with its own Submit Your Review button so
  anyone reading it can leave one too. The reviewer's name is shown as
  plain text, not a mention/ping.
- `/review-stats` — average rating + a per-star breakdown, all-time

**Announcements** (`cogs/announce.py`)
- `/announce channel title [author_name] [author_icon] [image_url]
  [thumbnail_url] [footer_text] [footer_icon]` — title is required (and
  a modal collects the required, multi-line description); everything
  else is optional. Renders as a flat, embed-style Components V2 card
  with no colored side bar.

**DM broadcast** (`cogs/broadcast.py`)
- `/dm-all title [ticket_channel] [website_url] [website_label]
  [extra_link_1_label/url] [extra_link_2_label/url] [author_name]
  [author_icon] [image_url] [thumbnail_url] [footer_text]
  [footer_icon]` — same card style as `/announce`, plus optional link
  buttons (a jump link to your ticket channel, a website link, and up
  to two more custom links). Title required, a modal collects the
  required description.
- Shows a confirmation card (with an ETA) before sending anything —
  nothing goes out until an admin explicitly confirms.
- Runs in the background and DMs the invoking admin progress updates
  every 100 members plus a final summary (sent/closed-DMs/failed).
- **Rate-limited on purpose** (~1.5s between DMs, with extra backoff on
  Discord 429s) so mass-DMing 1,000+ members doesn't look like spam/raid
  behaviour to Discord's anti-abuse systems and risk the bot getting
  banned. Members with DMs off are skipped, not retried forever.

**Giveaways** (`cogs/giveaways.py`)
- `/giveaway-start prize duration [winners] [channel]` — posts a
  persistent "🎉 Enter Giveaway" card; a background loop ends it
  automatically at the configured time (restart-safe — it's re-derived
  from disk, not from an in-memory timer)
- `/giveaway-end message_id` — end early and draw winners now
- `/giveaway-reroll message_id` — redraw winner(s) after it's ended

**Polls** (`cogs/polls.py`)
- `/poll question option1 option2 [...up to option10] [duration_hours]
  [multiselect] [channel]` — uses Discord's native poll object, so vote
  counting, live results, and auto-closing are all handled by Discord
  itself
- `/poll-end message_id [channel]` — finalize a poll's results early

**Panels** (`cogs/panels.py`) — configurable select-menu cards, e.g. a
"choose a hosting location" dropdown
- `/panel-create name title footer` — opens a popup to type the panel's
  description as a real multi-line paragraph (same idea as `/announce`
  below — slash-command text options can't hold line breaks, which is
  why descriptions used to come out squished into one run-on line;
  the popup fixes that)
- `/panel-add-option name label title option_description emoji` — opens a
  popup for the private message shown when someone picks this option
  (also multi-line). `label` is only the dropdown text — `title` is a
  separate, optional heading shown at the top of that private response
  (defaults to the label if you don't set one, so the dropdown text
  never gets forced into being the response's title). `option_description`
  stays a normal short option since it's just the one-line caption
  Discord shows under the label in the dropdown itself
- `/panel-remove-option`, `/panel-delete`, `/panel-list`
- `/panel-edit name title footer` — fix a panel's title/footer inline,
  and its description via the same kind of popup, pre-filled with the
  current text so you're correcting a typo instead of retyping the
  whole thing
- `/panel-edit-option name label new_label title option_description emoji`
  — same idea for one dropdown option, including its response title;
  its private response text opens pre-filled in a popup too
- Editing (title/footer/description, adding an option, removing an
  option, or editing an option) automatically updates every place the
  panel is already posted — no need to manually re-run `/panel-publish`
  after a fix. That said, `/panel-publish` still works fine any time
  you want to post it somewhere new
- `/panel-publish name channel` — post the panel anywhere, any number
  of times, in any channel
- Picking an option replies **ephemerally** — only the person who
  picked it sees the response; nobody else in the channel sees anything
- Selections survive a bot restart (persistent dropdowns, same as the
  ticket buttons)

**Utility** (`cogs/utility.py`)
- `/ping`, `/serverinfo`, `/userinfo`
- `/branding-tagline` — see the Branding section above

**Presence** (`main.py`)
- The bot's "Watching ..." status rotates every 15s through: `HectorHosting`
  → `Fast • Secure • Reliable` → `Enterprise DDoS Protection`, then loops.
  Edit the `STATUSES` tuple and `STATUS_INTERVAL_SECONDS` near the top of
  `main.py` to change the text or timing.

Everything replies with **Components V2** cards (`utils/ui.py`) instead
of classic embeds. Cards are flat/neutral — no colored side bar — with
status communicated through the ✅/❌/⚠️/ℹ️ prefix instead. Permission
and API errors are caught everywhere and turned into a friendly
ephemeral message instead of a stack trace or a silent failure.

## 1. Create the bot application

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) → **New Application**.
2. **Bot** tab → **Reset Token** → copy it. This goes in `.env` as `BOT_TOKEN`, never share it.
3. On the same **Bot** page, enable **Server Members Intent** (required — the
   bot uses it to reliably resolve members for kick/ban/timeout/tickets) and
   **Message Content Intent** (required — the bot reads chat messages for the
   `/autorespond` keyword replies).
4. **OAuth2 → URL Generator**: scopes `bot` + `applications.commands`.
   Under bot permissions tick at least: Kick Members, Ban Members,
   Moderate Members, Manage Channels, Manage Messages, Manage Nicknames,
   Manage Roles, Read Message History, Send Messages, Embed Links,
   Attach Files, Use Slash Commands. Copy the generated URL and invite
   the bot to your server.

## 2. Configure `.env`

Copy `.env.example` to `.env` and fill it in:

```
BOT_TOKEN=your-bot-token-here
DEV_GUILD_ID=your-server-id     # optional, makes slash commands appear instantly while testing
OWNER_IDS=your-user-id          # optional, comma separated
```

`.env` is already listed in `.gitignore`-style practice — **never** upload
or commit it anywhere. Everything else (ticket category, support role,
log channels) is configured *in Discord* with `/ticket-setup` and
`/modlog-setup` after the bot is online — no code or redeploy needed.

## 3. Run it locally (optional, for testing)

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

If `DEV_GUILD_ID` is set, commands sync to that server within seconds.
Without it, a global sync is used, which can take up to an hour to
show up everywhere the first time.

## 4. Deploy on Pterodactyl

1. Create a new server using a **Generic Python egg** (or any egg with
   Python 3.11+). If your panel doesn't have one, ask your host to add
   the "Generic Python" egg, or use the "Python Generic" egg from
   [parkervcp's egg repo](https://github.com/parkervcp/eggs).
2. Upload this whole project into the server's file manager (or connect
   via SFTP and copy it over) so `main.py` sits at the root next to
   `requirements.txt`.
3. In the **Startup** tab, set:
   - **Startup Command**: `python main.py` (or `pip install -r requirements.txt && python main.py` if your egg doesn't auto-install requirements — most Generic Python eggs do this automatically on boot via a `requirements.txt` check)
4. In the **Variables/Startup Parameters** tab, do **not** put your
   token there — instead go to the file manager and create a `.env`
   file at the root (copy from `.env.example`) with your real
   `BOT_TOKEN`. Some Python eggs also expose a `.env` upload/edit box
   directly — either works, since `config.py` loads `.env` automatically.
5. Start the server. Watch the console — on a healthy boot you'll see:
   ```
   Loaded extension cogs.moderation
   Loaded extension cogs.tickets
   Loaded extension cogs.utility
   Synced N command(s) ...
   Logged in as YourBot#0000 (ID: ...)
   ```
6. `data/store.json` is created automatically on first run and holds
   all ticket/warning/config state — it lives on the server's disk and
   survives restarts as long as you don't wipe the volume/reinstall.

### Notes for Pterodactyl specifically
- The bot doesn't open any ports or need port allocation — it only
  makes outbound connections to Discord, so you can ignore the
  panel's port/allocation settings for this egg.
- If the console shows `PrivilegedIntentsRequired`, go back to the
  Developer Portal → Bot → enable **Server Members Intent**, then
  restart the server.
- If commands don't show up in Discord, run `/sync` (owner-only) once
  you're in the server, or just wait — global syncs can take up to an
  hour on first deploy.

## First-time setup in Discord

Once the bot is online and commands have synced:

1. `/modlog-setup channel:#mod-log`
2. `/ticket-setup category:"Tickets" support_role:@Support log_channel:#ticket-logs`
3. (Optional) `/ticket-menu-add label:"General Support" description:"..."` for each menu option you want — skip this if you just want a single "Open Ticket" button
4. `/ticket-panel channel:#support` — posts the panel there (or wherever you run it, if you leave `channel` out)
5. `/review-setup channel:#reviews`
6. `/review-panel` in whatever channel you want the "Submit Your Review" button in
7. Example panel: `/panel-create name:vps-plans title:"Ztexx Node" footer:"Select a location to get started"` (then type the description in the popup), then `/panel-add-option name:vps-plans label:INDIA` (then type the response in the popup), then `/panel-publish name:vps-plans channel:#vps-plans`

That's it — moderation commands work immediately for anyone with the
relevant Discord permission (kick/ban/timeout/manage messages/etc.),
no extra config needed.

## Project structure

```
main.py               entry point: intents, cog loading, command sync, global error handler
config.py              loads & validates .env
utils/storage.py       JSON-backed persistence (per-guild config, tickets, warnings)
utils/ui.py             shared Components V2 status-card builder
utils/time_parse.py    "10m" / "2h" / "1d" duration parsing for /timeout
utils/checks.py        role-hierarchy safety checks
cogs/moderation.py      kick/ban/timeout/warn/purge/lock/etc.
cogs/tickets.py         ticket panel, modal, claim/close, transcripts
cogs/reviews.py          review submission cards + stats
cogs/panels.py           configurable select-menu panels
cogs/embed.py            configurable multi-level embed and button menus
cogs/autoresponder.py    keyword auto-replies limited to selected channels
utils/embed_config.py    embed validation, limits and persistent custom IDs
utils/embed_service.py   embed/button/option/plan CRUD in data/store.json
utils/embed_builders.py  Components V2 menu cards and button views
utils/embed_publisher.py public embed publishing and live syncing
cogs/utility.py         ping/serverinfo/userinfo
data/store.json         auto-created at runtime, don't edit by hand while the bot is running
```

## Extending it

- Want more moderation commands (softban, role add/remove, mass-ban)?
  Follow the pattern in `cogs/moderation.py` — permission decorator,
  hierarchy check via `utils/checks.can_act_on`, `ui.success`/`ui.error`
  reply, optional `_log_action` call.
- Want ticket categories (e.g. "Billing" / "Technical" / "Abuse")?
  Swap the single button in `TicketPanelView` for a
  `discord.ui.ActionRow` of several buttons (one per category), each
  with its own `custom_id`, opening the modal with a category tag
  passed through.

## Troubleshooting: "Unknown interaction" (error code 10062)

Discord gives a bot **~3 seconds** to send the *first* response to a
click/command before it invalidates the interaction — there's no way
to respond to it after that, from any bot. If you occasionally see
`discord.errors.NotFound: 404 ... Unknown interaction` in the logs
(e.g. after clicking the ticket dropdown), it means the reply didn't
reach Discord within that window, almost always because of a slow
moment on the host/network, not a logic bug — the bot's own storage
reads/writes already run off the event loop (`utils/storage.py`) so
they can't be the cause.

The bot is built to not crash or spam duplicate tracebacks over this:
`utils/ui.py`'s `PersistentView` (used by every view with clickable
buttons/menus — ticket panels, ticket controls, giveaways, reviews)
logs one short warning line for this specific case instead of a full
traceback, and `main.py`'s global error handler no longer re-logs
errors a cog's own handler already dealt with. If it happens often
rather than rarely, it's worth checking your host's CPU/network
headroom (a Pterodactyl node under heavy load is the usual cause).
