import {
  ChannelType,
  EmbedBuilder,
  MessageFlags,
  PermissionFlagsBits,
  SlashCommandBuilder,
} from 'discord.js';
import {
  BUTTON_STYLE_CHOICES,
  DEFAULTS,
  LIMITS,
  PREVIEW_NOTICE,
} from '../constants.js';
import { buildMainPayload } from '../lib/builders.js';
import { isSendableTextChannel } from '../lib/channels.js';
import { UserError } from '../lib/errors.js';
import {
  logInteractionFailure,
  replyWithError,
} from '../lib/interaction.js';
import {
  deletePublishedMessage,
  publishEmbed,
  syncPublishedEmbed,
} from '../lib/publisher.js';

// ------------------------------------------------------------------ option helpers

function text(option, name, description, { required = false, maxLength, choices, autocomplete = false } = {}) {
  option.setName(name).setDescription(description);
  if (required) option.setRequired(true);
  if (autocomplete) {
    option.setAutocomplete(true);
  } else {
    option.setMinLength(1);
  }
  if (maxLength) option.setMaxLength(maxLength);
  if (choices) option.setChoices(...choices.map((choice) => ({ ...choice })));
  return option;
}

function channelOption(option, name, description, { required = false } = {}) {
  option
    .setName(name)
    .setDescription(description)
    .addChannelTypes(ChannelType.GuildText, ChannelType.GuildAnnouncement);
  if (required) option.setRequired(true);
  return option;
}

function addEmbedRef(subcommand) {
  return subcommand.addStringOption((option) =>
    text(option, 'embed', 'Saved embed name (autocomplete)', {
      required: true,
      autocomplete: true,
      maxLength: LIMITS.EMBED_NAME,
    }),
  );
}

function addButtonRef(subcommand, required = true) {
  return subcommand.addStringOption((option) =>
    text(option, 'button', 'Main button (autocomplete)', {
      required,
      autocomplete: true,
      maxLength: 32,
    }),
  );
}

function addOptionRef(subcommand, required = true) {
  return subcommand.addStringOption((option) =>
    text(option, 'option', 'Option button under the selected main button (autocomplete)', {
      required,
      autocomplete: true,
      maxLength: 32,
    }),
  );
}

function addPlanRef(subcommand) {
  return subcommand.addStringOption((option) =>
    text(option, 'plan', 'Plan under the selected option (autocomplete)', {
      required: true,
      autocomplete: true,
      maxLength: 32,
    }),
  );
}

function addStyle(subcommand, description) {
  return subcommand.addStringOption((option) =>
    text(option, 'style', description, { choices: BUTTON_STYLE_CHOICES }),
  );
}

function addBackLabel(subcommand, description) {
  return subcommand.addStringOption((option) =>
    text(option, 'back_label', description, { maxLength: LIMITS.BACK_LABEL }),
  );
}

// ------------------------------------------------------------------ slash command data

export function buildCommandData() {
  return new SlashCommandBuilder()
    .setName('embed')
    .setDescription('Build and manage interactive multi-level embed menus.')
    .setDefaultMemberPermissions(PermissionFlagsBits.Administrator)
    .setDMPermission(false)

    // ---------------------------------------------------------------- create
    .addSubcommand((sub) =>
      sub
        .setName('create')
        .setDescription('Create a new interactive embed.')
        .addStringOption((option) =>
          text(option, 'name', 'Unique name: letters, numbers, hyphens and underscores', {
            required: true,
            maxLength: LIMITS.EMBED_NAME,
          }),
        )
        .addStringOption((option) =>
          text(option, 'title', 'Main embed title', {
            required: true,
            maxLength: LIMITS.EMBED_TITLE,
          }),
        )
        .addStringOption((option) =>
          text(option, 'description', 'Main embed description. Use \\n for a new line.', {
            required: true,
            maxLength: LIMITS.EMBED_DESCRIPTION,
          }),
        )
        .addStringOption((option) =>
          text(option, 'color', 'Hex code (#5865F2) or color name (blurple). Default: blurple.', {
            maxLength: 32,
          }),
        )
        .addStringOption((option) =>
          text(option, 'footer', 'Small footer text. Use \\n for a new line.', {
            maxLength: LIMITS.EMBED_FOOTER,
          }),
        )
        .addStringOption((option) =>
          text(option, 'thumbnail', 'Optional thumbnail image URL', { maxLength: LIMITS.URL }),
        )
        .addStringOption((option) =>
          text(option, 'image', 'Optional large image URL', { maxLength: LIMITS.URL }),
        )
        .addChannelOption((option) =>
          channelOption(option, 'ticket_channel', 'Fallback ticket channel when a user has no open ticket'),
        ),
    )

    // ---------------------------------------------------------------- edit
    .addSubcommand((sub) => {
      sub
        .setName('edit')
        .setDescription('Edit an existing embed. Use none to clear an optional text or URL field.');
      addEmbedRef(sub);
      return sub
        .addStringOption((option) =>
          text(option, 'title', 'New main embed title', { maxLength: LIMITS.EMBED_TITLE }),
        )
        .addStringOption((option) =>
          text(option, 'description', 'New description. Use \\n for a new line; use none to clear.', {
            maxLength: LIMITS.EMBED_DESCRIPTION,
          }),
        )
        .addStringOption((option) =>
          text(option, 'color', 'New hex code or color name', { maxLength: 32 }),
        )
        .addStringOption((option) =>
          text(option, 'footer', 'New footer, or none to clear.', { maxLength: LIMITS.EMBED_FOOTER }),
        )
        .addStringOption((option) =>
          text(option, 'thumbnail', 'New thumbnail URL, or none to clear.', { maxLength: LIMITS.URL }),
        )
        .addStringOption((option) =>
          text(option, 'image', 'New image URL, or none to clear.', { maxLength: LIMITS.URL }),
        )
        .addChannelOption((option) =>
          channelOption(option, 'ticket_channel', 'Set the fallback ticket channel'),
        );
    })

    // ---------------------------------------------------------------- delete / list
    .addSubcommand((sub) =>
      addEmbedRef(
        sub.setName('delete').setDescription('Delete an embed, its menus and its published message.'),
      ),
    )
    .addSubcommand((sub) =>
      sub.setName('list').setDescription('List saved embeds with button, option and plan counts.'),
    )

    // ---------------------------------------------------------------- preview / publish
    .addSubcommand((sub) =>
      addEmbedRef(
        sub
          .setName('preview')
          .setDescription('Open a private, clickable preview of the complete menu before publishing.'),
      ),
    )
    .addSubcommand((sub) => {
      sub
        .setName('publish')
        .setDescription('Post the main embed in a channel, or update it if already posted there.');
      addEmbedRef(sub);
      return sub.addChannelOption((option) =>
        channelOption(option, 'channel', 'Channel where the public embed is posted', { required: true }),
      );
    })
    .addSubcommand((sub) =>
      sub.setName('help').setDescription('Show the quick workflow for building an embed.'),
    )

    // ---------------------------------------------------------------- ticket group
    .addSubcommandGroup((group) =>
      group
        .setName('ticket')
        .setDescription('Set or clear the fallback ticket channel for an embed.')
        .addSubcommand((sub) => {
          sub
            .setName('set')
            .setDescription('Set the fallback ticket channel used when a user has no open ticket.');
          addEmbedRef(sub);
          return sub.addChannelOption((option) =>
            channelOption(option, 'channel', 'Ticket channel', { required: true }),
          );
        })
        .addSubcommand((sub) =>
          addEmbedRef(
            sub
              .setName('clear')
              .setDescription('Remove the fallback ticket channel from an embed.'),
          ),
        ),
    )

    // ---------------------------------------------------------------- button group
    .addSubcommandGroup((group) =>
      group
        .setName('button')
        .setDescription('Add, edit or remove main buttons and their Level 2 embeds.')
        .addSubcommand((sub) => {
          sub.setName('add').setDescription('Add a main button with its own private Level 2 embed.');
          addEmbedRef(sub);
          return sub
            .addStringOption((option) =>
              text(option, 'label', 'Text shown on the main button', {
                required: true,
                maxLength: LIMITS.BUTTON_LABEL,
              }),
            )
            .addStringOption((option) =>
              text(option, 'level2_title', 'Title of the private Level 2 embed', {
                required: true,
                maxLength: LIMITS.LEVEL_TITLE,
              }),
            )
            .addStringOption((option) =>
              text(option, 'level2_description', 'Level 2 description. Use \\n for a new line.', {
                required: true,
                maxLength: LIMITS.LEVEL_DESCRIPTION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'emoji', 'Optional button emoji (Unicode or <:name:id>)', {
                maxLength: LIMITS.BUTTON_EMOJI,
              }),
            )
            .addStringOption((option) =>
              text(option, 'style', 'Button style (default: Primary)', {
                choices: BUTTON_STYLE_CHOICES,
              }),
            )
            .addStringOption((option) =>
              text(option, 'level2_color', 'Level 2 color, or none. Default: main embed color.', {
                maxLength: 32,
              }),
            )
            .addStringOption((option) =>
              text(option, 'level2_footer', 'Optional Level 2 footer text.', {
                maxLength: LIMITS.LEVEL_FOOTER,
              }),
            )
            .addStringOption((option) =>
              text(option, 'back_label', 'Label for the Back button inside Level 2 (default: Back)', {
                maxLength: LIMITS.BACK_LABEL,
              }),
            );
        })
        .addSubcommand((sub) => {
          sub
            .setName('edit')
            .setDescription('Rename, restyle or edit a main button and its Level 2 embed.');
          addEmbedRef(sub);
          addButtonRef(sub);
          return sub
            .addStringOption((option) =>
              text(option, 'label', 'New main button text', { maxLength: LIMITS.BUTTON_LABEL }),
            )
            .addStringOption((option) =>
              text(option, 'emoji', 'New emoji, or none to clear.', { maxLength: LIMITS.BUTTON_EMOJI }),
            )
            .addStringOption((option) =>
              text(option, 'style', 'New button style', { choices: BUTTON_STYLE_CHOICES }),
            )
            .addStringOption((option) =>
              text(option, 'level2_title', 'New Level 2 title', { maxLength: LIMITS.LEVEL_TITLE }),
            )
            .addStringOption((option) =>
              text(option, 'level2_description', 'New Level 2 description. Use \\n for a new line.', {
                maxLength: LIMITS.LEVEL_DESCRIPTION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'level2_color', 'New Level 2 color, or none to use the main color.', {
                maxLength: 32,
              }),
            )
            .addStringOption((option) =>
              text(option, 'level2_footer', 'New Level 2 footer, or none to clear.', {
                maxLength: LIMITS.LEVEL_FOOTER,
              }),
            )
            .addStringOption((option) =>
              text(option, 'back_label', 'New Back button label', { maxLength: LIMITS.BACK_LABEL }),
            );
        })
        .addSubcommand((sub) =>
          addButtonRef(
            addEmbedRef(
              sub
                .setName('remove')
                .setDescription('Remove a main button and all of its options and plans.'),
            ),
          ),
        ),
    )

    // ---------------------------------------------------------------- option group
    .addSubcommandGroup((group) =>
      group
        .setName('option')
        .setDescription('Add, edit or remove Level 2 option buttons and their Level 3 embeds.')
        .addSubcommand((sub) => {
          sub
            .setName('add')
            .setDescription('Add an option button under a main button, with its own Level 3 embed.');
          addEmbedRef(sub);
          addButtonRef(sub);
          return sub
            .addStringOption((option) =>
              text(option, 'label', 'Text shown on the option button', {
                required: true,
                maxLength: LIMITS.BUTTON_LABEL,
              }),
            )
            .addStringOption((option) =>
              text(option, 'title', 'Title of the private Level 3 embed', {
                required: true,
                maxLength: LIMITS.LEVEL_TITLE,
              }),
            )
            .addStringOption((option) =>
              text(option, 'description', 'Level 3 description. Use \\n for a new line.', {
                required: true,
                maxLength: LIMITS.LEVEL_DESCRIPTION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'emoji', 'Optional option button emoji', { maxLength: LIMITS.BUTTON_EMOJI }),
            )
            .addStringOption((option) =>
              text(option, 'style', 'Option button style (default: Primary)', {
                choices: BUTTON_STYLE_CHOICES,
              }),
            )
            .addStringOption((option) =>
              text(option, 'color', 'Level 3 color, or none. Default: main embed color.', {
                maxLength: 32,
              }),
            )
            .addStringOption((option) =>
              text(option, 'footer', 'Optional Level 3 footer text.', { maxLength: LIMITS.LEVEL_FOOTER }),
            )
            .addStringOption((option) =>
              text(option, 'back_label', 'Back button label for Level 3 and Level 4 (default: Back)', {
                maxLength: LIMITS.BACK_LABEL,
              }),
            );
        })
        .addSubcommand((sub) => {
          sub
            .setName('edit')
            .setDescription('Rename, restyle or edit an option button and its Level 3 embed.');
          addEmbedRef(sub);
          addButtonRef(sub);
          addOptionRef(sub);
          return sub
            .addStringOption((option) =>
              text(option, 'label', 'New option button text', { maxLength: LIMITS.BUTTON_LABEL }),
            )
            .addStringOption((option) =>
              text(option, 'emoji', 'New emoji, or none to clear.', { maxLength: LIMITS.BUTTON_EMOJI }),
            )
            .addStringOption((option) =>
              text(option, 'style', 'New button style', { choices: BUTTON_STYLE_CHOICES }),
            )
            .addStringOption((option) =>
              text(option, 'title', 'New Level 3 title', { maxLength: LIMITS.LEVEL_TITLE }),
            )
            .addStringOption((option) =>
              text(option, 'description', 'New Level 3 description. Use \\n for a new line.', {
                maxLength: LIMITS.LEVEL_DESCRIPTION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'color', 'New Level 3 color, or none to use the main color.', {
                maxLength: 32,
              }),
            )
            .addStringOption((option) =>
              text(option, 'footer', 'New Level 3 footer, or none to clear.', {
                maxLength: LIMITS.LEVEL_FOOTER,
              }),
            )
            .addStringOption((option) =>
              text(option, 'back_label', 'New Back button label', { maxLength: LIMITS.BACK_LABEL }),
            );
        })
        .addSubcommand((sub) =>
          addOptionRef(
            addButtonRef(
              addEmbedRef(
                sub
                  .setName('remove')
                  .setDescription('Remove an option button and all of its plans.'),
              ),
            ),
          ),
        ),
    )

    // ---------------------------------------------------------------- plan group
    .addSubcommandGroup((group) =>
      group
        .setName('plan')
        .setDescription('Add, edit or remove hosting plans and their pricing and specifications.')
        .addSubcommand((sub) => {
          sub
            .setName('add')
            .setDescription('Add a plan button under an option with its own details response.');
          addEmbedRef(sub);
          addButtonRef(sub);
          addOptionRef(sub);
          return sub
            .addStringOption((option) =>
              text(option, 'name', 'Plan name (shown on the button and as the details title)', {
                required: true,
                maxLength: LIMITS.PLAN_NAME,
              }),
            )
            .addStringOption((option) =>
              text(option, 'price', 'Monthly price text, e.g. $9.99/mo', {
                required: true,
                maxLength: LIMITS.PLAN_PRICE,
              }),
            )
            .addStringOption((option) =>
              text(option, 'ram', 'RAM specification', { maxLength: LIMITS.PLAN_RAM }),
            )
            .addStringOption((option) =>
              text(option, 'cpu', 'CPU specification', { maxLength: LIMITS.PLAN_CPU }),
            )
            .addStringOption((option) =>
              text(option, 'storage', 'Storage specification', { maxLength: LIMITS.PLAN_STORAGE }),
            )
            .addStringOption((option) =>
              text(option, 'ddos', 'DDoS protection specification', { maxLength: LIMITS.PLAN_DDOS }),
            )
            .addStringOption((option) =>
              text(option, 'location', 'Server location', { maxLength: LIMITS.PLAN_LOCATION }),
            )
            .addStringOption((option) =>
              text(option, 'features', 'Additional features. Use \\n between items.', {
                maxLength: LIMITS.PLAN_FEATURES,
              }),
            )
            .addStringOption((option) =>
              text(option, 'description', 'Custom plan description. Use \\n for a new line.', {
                maxLength: LIMITS.PLAN_DESCRIPTION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'emoji', 'Optional plan button emoji', { maxLength: LIMITS.BUTTON_EMOJI }),
            )
            .addStringOption((option) =>
              text(option, 'style', 'Plan button style (default: Success)', {
                choices: BUTTON_STYLE_CHOICES,
              }),
            );
        })
        .addSubcommand((sub) => {
          sub
            .setName('edit')
            .setDescription('Edit a plan. Use none to clear an optional specification or text.');
          addEmbedRef(sub);
          addButtonRef(sub);
          addOptionRef(sub);
          addPlanRef(sub);
          return sub
            .addStringOption((option) =>
              text(option, 'name', 'New plan name', { maxLength: LIMITS.PLAN_NAME }),
            )
            .addStringOption((option) =>
              text(option, 'price', 'New monthly price text', { maxLength: LIMITS.PLAN_PRICE }),
            )
            .addStringOption((option) =>
              text(option, 'ram', 'RAM, or none to clear.', { maxLength: LIMITS.PLAN_RAM }),
            )
            .addStringOption((option) =>
              text(option, 'cpu', 'CPU, or none to clear.', { maxLength: LIMITS.PLAN_CPU }),
            )
            .addStringOption((option) =>
              text(option, 'storage', 'Storage, or none to clear.', { maxLength: LIMITS.PLAN_STORAGE }),
            )
            .addStringOption((option) =>
              text(option, 'ddos', 'DDoS protection, or none to clear.', { maxLength: LIMITS.PLAN_DDOS }),
            )
            .addStringOption((option) =>
              text(option, 'location', 'Server location, or none to clear.', {
                maxLength: LIMITS.PLAN_LOCATION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'features', 'Features. Use \\n between items; none clears.', {
                maxLength: LIMITS.PLAN_FEATURES,
              }),
            )
            .addStringOption((option) =>
              text(option, 'description', 'Custom description, or none to clear.', {
                maxLength: LIMITS.PLAN_DESCRIPTION,
              }),
            )
            .addStringOption((option) =>
              text(option, 'emoji', 'New emoji, or none to clear.', { maxLength: LIMITS.BUTTON_EMOJI }),
            )
            .addStringOption((option) =>
              text(option, 'style', 'New plan button style', { choices: BUTTON_STYLE_CHOICES }),
            );
        })
        .addSubcommand((sub) =>
          addPlanRef(
            addOptionRef(
              addButtonRef(
                addEmbedRef(
                  sub.setName('remove').setDescription('Remove a hosting plan from an option.'),
                ),
              ),
            ),
          ),
        ),
    );
}

// ------------------------------------------------------------------ helpers

const HELP_TEXT = [
  '**Interactive embed builder — quick workflow**',
  '1. `/embed create name title description color` — make the public main embed.',
  '2. `/embed button add embed label level2_title level2_description` — add a main button and its private Level 2 embed.',
  '3. `/embed option add embed button label title description` — add a button inside Level 2 and its private Level 3 embed.',
  '4. `/embed plan add embed button option name price` — add a plan button inside Level 3, then edit it to add RAM, CPU, storage, DDoS, location, features and description.',
  '5. `/embed preview embed` — click through the whole flow privately. Nothing is sent to ticket channels in preview.',
  '6. `/embed publish embed channel` — post the public main embed.',
  '',
  '**Manage:** `/embed edit`, `/embed button edit|remove`, `/embed option edit|remove`, `/embed plan edit|remove`, `/embed ticket set|clear`, `/embed delete`, `/embed list`.',
  '',
  '**Input tips:** use `\\n` for a new line. In edit commands, use `none` to clear an optional field.',
  `**Limits:** ${LIMITS.MAX_MAIN_BUTTONS} main buttons; ${LIMITS.MAX_OPTIONS_PER_BUTTON} options per button and ${LIMITS.MAX_PLANS_PER_OPTION} plans per option (the Back button uses one of Discord's 25 button slots).`,
].join('\n');

function syncNote(result, embedName) {
  switch (result) {
    case 'updated':
      return ' The published message was updated in place.';
    case 'missing':
      return ' The old published message no longer exists. Run `/embed publish` to post it again.';
    case 'error':
      return ' I could not update the published message. Check my Send Messages permission there.';
    default:
      return ` It is not published yet. Use \`/embed publish embed:${embedName} channel:#...\`.`;
  }
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`;
}

function readChannelOption(interaction, name, required) {
  const channel = interaction.options.getChannel(name, required);
  if (!channel) return null;
  const channelGuildId = channel.guildId ?? channel.guild?.id;
  if (channelGuildId && channelGuildId !== interaction.guildId) {
    throw new UserError('Pick a channel from this server.');
  }
  if (!isSendableTextChannel(channel)) {
    throw new UserError('Pick a normal text channel where I can send messages.');
  }
  return channel;
}

function planFieldsFromOptions(options, { includeRequired }) {
  const patch = {};
  const keys = [
    'name', 'price', 'ram', 'cpu', 'storage', 'ddos', 'location',
    'features', 'description', 'emoji', 'style',
  ];
  for (const key of keys) {
    const value = options.getString(key);
    if (value !== null) patch[key] = value;
  }
  if (includeRequired) {
    patch.name = options.getString('name', true);
    patch.price = options.getString('price', true);
  }
  return patch;
}

// ------------------------------------------------------------------ command

export function createEmbedCommand({ service, client, logger }) {
  const data = buildCommandData();

  async function dispatch(interaction) {
    const guildId = interaction.guildId;
    const options = interaction.options;
    const group = options.getSubcommandGroup(false);
    const sub = options.getSubcommand(false);
    const key = group ? `${group}:${sub}` : sub;

    switch (key) {
      // ------------------------------------------------------------ create
      case 'create': {
        const channel = readChannelOption(interaction, 'ticket_channel', false);
        const embed = service.createEmbed(guildId, {
          name: options.getString('name', true),
          title: options.getString('title', true),
          description: options.getString('description', true),
          color: options.getString('color') ?? undefined,
          footer: options.getString('footer') ?? undefined,
          thumbnail: options.getString('thumbnail') ?? undefined,
          image: options.getString('image') ?? undefined,
          ticket_channel_id: channel?.id ?? null,
        });
        return [
          `✅ Created embed **${embed.name}**.`,
          `Next: add a button with \`/embed button add embed:${embed.name} label:... level2_title:... level2_description:...\`.`,
          `Then add options and plans, run \`/embed preview embed:${embed.name}\`, and publish with \`/embed publish embed:${embed.name} channel:#...\`.`,
        ].join('\n');
      }

      // ------------------------------------------------------------ edit
      case 'edit': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const patch = {};
        for (const field of ['title', 'description', 'color', 'footer', 'thumbnail', 'image']) {
          const value = options.getString(field);
          if (value !== null) patch[field] = value;
        }
        const channel = readChannelOption(interaction, 'ticket_channel', false);
        if (channel) patch.ticket_channel_id = channel.id;
        if (Object.keys(patch).length === 0) {
          throw new UserError(
            'Provide at least one field to change. To remove the ticket channel, use `/embed ticket clear`.',
          );
        }
        const updated = service.updateEmbed(guildId, embed.id, patch);
        const sync = await syncPublishedEmbed({ client, service, embed: updated, logger });
        return `✅ Updated embed **${updated.name}**.${syncNote(sync, updated.name)}`;
      }

      // ------------------------------------------------------------ delete
      case 'delete': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const deleted = service.deleteEmbed(guildId, embed.id);
        const removedMessage = await deletePublishedMessage({ client, embed: deleted, logger });
        let message = `✅ Deleted embed **${deleted.name}** and all of its buttons, options and plans.`;
        if (deleted.published_message_id) {
          message += removedMessage
            ? ' I also removed the published message.'
            : ' I could not remove the published message; delete it in Discord if it is still there.';
        }
        return message;
      }

      // ------------------------------------------------------------ list
      case 'list': {
        const embeds = service.listEmbeds(guildId);
        if (embeds.length === 0) {
          return 'No interactive embeds yet. Start with `/embed create`, or run `/embed help` for the full workflow.';
        }
        const blocks = [];
        let shown = 0;
        for (const embed of embeds) {
          const summary = service.getStructureSummary(embed.id);
          const block = [
            `**${embed.name}** — ${embed.title}`,
            `Buttons: ${summary.buttons} · Options: ${summary.options} · Plans: ${summary.plans}`,
            `Published: ${embed.published_channel_id ? `<#${embed.published_channel_id}>` : 'not published'} · Ticket channel: ${embed.ticket_channel_id ? `<#${embed.ticket_channel_id}>` : 'not set'}`,
          ].join('\n');
          if (blocks.length > 0 && [...blocks, block].join('\n\n').length > 3900) break;
          blocks.push(block);
          shown += 1;
        }
        const listEmbed = new EmbedBuilder()
          .setTitle(`Interactive embeds (${embeds.length})`)
          .setColor(DEFAULTS.COLOR)
          .setDescription(blocks.join('\n\n'));
        if (shown < embeds.length) {
          listEmbed.setFooter({ text: `Showing ${shown} of ${embeds.length}. Delete old embeds to shorten this list.` });
        }
        return { embeds: [listEmbed] };
      }

      // ------------------------------------------------------------ preview
      case 'preview': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const buttons = service.listButtons(embed.id);
        if (buttons.length === 0) {
          return `⚠️ **${embed.name}** has no main buttons yet. Add one with \`/embed button add embed:${embed.name} ...\`, then preview again.`;
        }
        const summary = service.getStructureSummary(embed.id);
        const payload = buildMainPayload(embed, buttons, 'P');
        let note = PREVIEW_NOTICE;
        const setupNotes = [];
        if (summary.buttonsWithoutOptions > 0) {
          setupNotes.push(`${plural(summary.buttonsWithoutOptions, 'button')} without options`);
        }
        if (summary.optionsWithoutPlans > 0) {
          setupNotes.push(`${plural(summary.optionsWithoutPlans, 'option')} without plans`);
        }
        if (setupNotes.length > 0) note += ` Setup notes: ${setupNotes.join('; ')}.`;
        return { content: note, embeds: payload.embeds, components: payload.components };
      }

      // ------------------------------------------------------------ publish
      case 'publish': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const channel = readChannelOption(interaction, 'channel', true);
        if (service.listButtons(embed.id).length === 0) {
          throw new UserError(
            `Add at least one main button before publishing. Use \`/embed button add embed:${embed.name} ...\`.`,
          );
        }
        const previousChannelId = embed.published_channel_id;
        const { action } = await publishEmbed({ client, service, embed, channel, logger });
        const summary = service.getStructureSummary(embed.id);
        const parts = [
          `✅ ${action === 'updated' ? 'Updated' : 'Published'} embed **${embed.name}** in <#${channel.id}>.`,
        ];
        if (action === 'posted' && previousChannelId && previousChannelId !== channel.id) {
          parts.push(
            `The older post in <#${previousChannelId}> was left in place. Its buttons still open this menu, but future live edits update only the new post.`,
          );
        }
        const warnings = [];
        if (summary.buttonsWithoutOptions > 0) {
          warnings.push(`${plural(summary.buttonsWithoutOptions, 'button')} without options`);
        }
        if (summary.optionsWithoutPlans > 0) {
          warnings.push(`${plural(summary.optionsWithoutPlans, 'option')} without plans`);
        }
        if (warnings.length > 0) parts.push(`Setup note: ${warnings.join('; ')}.`);
        return parts.join(' ');
      }

      // ------------------------------------------------------------ help
      case 'help':
        return HELP_TEXT;

      // ------------------------------------------------------------ ticket
      case 'ticket:set': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const channel = readChannelOption(interaction, 'channel', true);
        service.updateEmbed(guildId, embed.id, { ticket_channel_id: channel.id });
        return `✅ Fallback ticket channel for **${embed.name}** set to <#${channel.id}>. It is used when a user has no open ticket of their own.`;
      }
      case 'ticket:clear': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        service.updateEmbed(guildId, embed.id, { ticket_channel_id: null });
        return `✅ Fallback ticket channel removed from **${embed.name}**. Users with no open ticket will see a clear "no ticket channel" message.`;
      }

      // ------------------------------------------------------------ button
      case 'button:add': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.addButton(embed.id, {
          label: options.getString('label', true),
          level2_title: options.getString('level2_title', true),
          level2_description: options.getString('level2_description', true),
          emoji: options.getString('emoji') ?? undefined,
          style: options.getString('style') ?? undefined,
          level2_color: options.getString('level2_color') ?? undefined,
          level2_footer: options.getString('level2_footer') ?? undefined,
          back_label: options.getString('back_label') ?? undefined,
        });
        const sync = await syncPublishedEmbed({ client, service, embed, logger });
        return `✅ Added button **${button.label}** (ID ${button.id}) to **${embed.name}**. Add options with \`/embed option add embed:${embed.name} button:${button.id} label:... title:... description:...\`.${syncNote(sync, embed.name)}`;
      }
      case 'button:edit': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const patch = {};
        for (const field of [
          'label', 'emoji', 'style', 'level2_title', 'level2_description',
          'level2_color', 'level2_footer', 'back_label',
        ]) {
          const value = options.getString(field);
          if (value !== null) patch[field] = value;
        }
        const button = service.updateButton(embed.id, options.getString('button', true), patch);
        const sync = await syncPublishedEmbed({ client, service, embed, logger });
        return `✅ Updated button **${button.label}** (ID ${button.id}) in **${embed.name}**.${syncNote(sync, embed.name)}`;
      }
      case 'button:remove': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const result = service.deleteButton(embed.id, options.getString('button', true));
        const sync = await syncPublishedEmbed({ client, service, embed, logger });
        const nested = result.removedOptions > 0 || result.removedPlans > 0
          ? ` It also removed ${plural(result.removedOptions, 'option')} and ${plural(result.removedPlans, 'plan')}.`
          : '';
        return `✅ Removed button **${result.button.label}** (ID ${result.button.id}) from **${embed.name}**.${nested}${syncNote(sync, embed.name)}`;
      }

      // ------------------------------------------------------------ option
      case 'option:add': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.requireButton(embed.id, options.getString('button', true));
        const option = service.addOption(embed.id, button.id, {
          label: options.getString('label', true),
          level3_title: options.getString('title', true),
          level3_description: options.getString('description', true),
          emoji: options.getString('emoji') ?? undefined,
          style: options.getString('style') ?? undefined,
          level3_color: options.getString('color') ?? undefined,
          level3_footer: options.getString('footer') ?? undefined,
          back_label: options.getString('back_label') ?? undefined,
        });
        return `✅ Added option **${option.label}** (ID ${option.id}) under button **${button.label}** (ID ${button.id}) in **${embed.name}**. Add plans with \`/embed plan add embed:${embed.name} button:${button.id} option:${option.id} name:... price:...\`. The live menu updates immediately.`;
      }
      case 'option:edit': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.requireButton(embed.id, options.getString('button', true));
        const patch = {};
        const fieldMap = {
          label: 'label',
          emoji: 'emoji',
          style: 'style',
          title: 'level3_title',
          description: 'level3_description',
          color: 'level3_color',
          footer: 'level3_footer',
          back_label: 'back_label',
        };
        for (const [optionName, field] of Object.entries(fieldMap)) {
          const value = options.getString(optionName);
          if (value !== null) patch[field] = value;
        }
        const option = service.updateOption(embed.id, button.id, options.getString('option', true), patch);
        return `✅ Updated option **${option.label}** (ID ${option.id}) under button **${button.label}** in **${embed.name}**. The live menu updates immediately.`;
      }
      case 'option:remove': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.requireButton(embed.id, options.getString('button', true));
        const result = service.deleteOption(embed.id, button.id, options.getString('option', true));
        const nested = result.removedPlans > 0 ? ` It also removed ${plural(result.removedPlans, 'plan')}.` : '';
        return `✅ Removed option **${result.option.label}** (ID ${result.option.id}) from button **${button.label}** in **${embed.name}**.${nested} The live menu updates immediately.`;
      }

      // ------------------------------------------------------------ plan
      case 'plan:add': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.requireButton(embed.id, options.getString('button', true));
        const option = service.requireOption(embed.id, button.id, options.getString('option', true));
        const plan = service.addPlan(embed.id, button.id, option.id, planFieldsFromOptions(options, { includeRequired: true }));
        return `✅ Added plan **${plan.name}** (ID ${plan.id}) under option **${option.label}** (ID ${option.id}) in **${embed.name}**. It appears on the Level 3 menu immediately. Edit it with \`/embed plan edit embed:${embed.name} button:${button.id} option:${option.id} plan:${plan.id} ...\`.`;
      }
      case 'plan:edit': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.requireButton(embed.id, options.getString('button', true));
        const option = service.requireOption(embed.id, button.id, options.getString('option', true));
        const plan = service.updatePlan(
          embed.id,
          button.id,
          option.id,
          options.getString('plan', true),
          planFieldsFromOptions(options, { includeRequired: false }),
        );
        return `✅ Updated plan **${plan.name}** (ID ${plan.id}) under option **${option.label}** in **${embed.name}**. The live menu shows the new details immediately.`;
      }
      case 'plan:remove': {
        const embed = service.requireEmbedByName(guildId, options.getString('embed', true));
        const button = service.requireButton(embed.id, options.getString('button', true));
        const option = service.requireOption(embed.id, button.id, options.getString('option', true));
        const plan = service.deletePlan(embed.id, button.id, option.id, options.getString('plan', true));
        return `✅ Removed plan **${plan.name}** (ID ${plan.id}) from option **${option.label}** in **${embed.name}**. The live menu updates immediately.`;
      }

      default:
        throw new UserError('Unknown /embed subcommand. Run `/embed help` to see the available options.');
    }
  }

  async function execute(interaction) {
    if (!interaction.guild || !interaction.guildId) {
      await replyWithError(interaction, 'This command works only inside a server.', logger);
      return;
    }
    if (!interaction.memberPermissions?.has(PermissionFlagsBits.Administrator)) {
      await replyWithError(interaction, 'You need the Administrator permission to manage interactive embeds.', logger);
      return;
    }

    try {
      await interaction.deferReply({ flags: MessageFlags.Ephemeral });
    } catch (error) {
      logInteractionFailure(error, logger);
      return;
    }

    try {
      const result = await dispatch(interaction);
      await interaction.editReply(result);
    } catch (error) {
      if (error instanceof UserError) {
        try {
          await interaction.editReply({ content: `❌ ${error.message}` });
        } catch (replyError) {
          logInteractionFailure(replyError, logger);
        }
        return;
      }
      logger.error?.(`/embed command failed in guild ${interaction.guildId}`, error);
      try {
        await interaction.editReply({
          content: '❌ Something went wrong while saving or publishing this embed. The error has been logged.',
        });
      } catch (replyError) {
        logInteractionFailure(replyError, logger);
      }
    }
  }

  async function respond(interaction, choices) {
    try {
      await interaction.respond(choices);
    } catch (error) {
      logInteractionFailure(error, logger);
    }
  }

  async function autocomplete(interaction) {
    try {
      const focused = interaction.options.getFocused(true);
      const guildId = interaction.guildId;
      if (!guildId) return await respond(interaction, []);
      const rawQuery = String(focused.value ?? '');
      const query = rawQuery.trim().toLowerCase();
      const matches = (value) => String(value ?? '').toLowerCase().includes(query);

      if (focused.name === 'embed') {
        const choices = service
          .listEmbeds(guildId)
          .filter((embed) => matches(embed.name) || matches(embed.title))
          .slice(0, 25)
          .map((embed) => ({
            name: `${embed.name} — ${embed.title}`.slice(0, 100),
            value: embed.name,
          }));
        return await respond(interaction, choices);
      }

      if (focused.name === 'button') {
        const embed = service.getEmbedByName(guildId, interaction.options.getString('embed') ?? '');
        if (!embed) return await respond(interaction, []);
        const choices = service
          .listButtons(embed.id)
          .filter((button) => matches(button.label) || String(button.id).startsWith(query))
          .slice(0, 25)
          .map((button) => ({
            name: `${button.emoji ? `${button.emoji} ` : ''}${button.label} (ID ${button.id})`.slice(0, 100),
            value: String(button.id),
          }));
        return await respond(interaction, choices);
      }

      if (focused.name === 'option') {
        const embed = service.getEmbedByName(guildId, interaction.options.getString('embed') ?? '');
        if (!embed) return await respond(interaction, []);
        const button = service.getButton(embed.id, interaction.options.getString('button') ?? '');
        if (!button) return await respond(interaction, []);
        const choices = service
          .listOptions(button.id)
          .filter((option) => matches(option.label) || String(option.id).startsWith(query))
          .slice(0, 25)
          .map((option) => ({
            name: `${option.emoji ? `${option.emoji} ` : ''}${option.label} (ID ${option.id})`.slice(0, 100),
            value: String(option.id),
          }));
        return await respond(interaction, choices);
      }

      if (focused.name === 'plan') {
        const embed = service.getEmbedByName(guildId, interaction.options.getString('embed') ?? '');
        if (!embed) return await respond(interaction, []);
        const button = service.getButton(embed.id, interaction.options.getString('button') ?? '');
        if (!button) return await respond(interaction, []);
        const option = service.getOption(embed.id, button.id, interaction.options.getString('option') ?? '');
        if (!option) return await respond(interaction, []);
        const choices = service
          .listPlans(option.id)
          .filter((plan) => matches(plan.name) || String(plan.id).startsWith(query))
          .slice(0, 25)
          .map((plan) => ({
            name: `${plan.name} — ${plan.price} (ID ${plan.id})`.slice(0, 100),
            value: String(plan.id),
          }));
        return await respond(interaction, choices);
      }

      return await respond(interaction, []);
    } catch (error) {
      logger.warn?.(`Autocomplete failed: ${error.message}`);
      // Always close the autocomplete interaction, even after an error.
      if (!interaction.responded) {
        try {
          await interaction.respond([]);
        } catch {
          // The interaction may have expired; nothing else to do.
        }
      }
    }
  }

  return { data, execute, autocomplete };
}
