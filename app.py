from __future__ import annotations

import logging
import asyncio
import itertools

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
from utils import ui, storage

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("bot")

# Message Content is required for the /autorespond keyword replies,
# because the bot must read normal chat messages. Enable "Message
# Content Intent" in the Discord Developer Portal -> Bot page, or the
# bot will fail to log in with PrivilegedIntentsRequired.
intents = discord.Intents.default()
intents.members = True  # required for kick/ban/timeout to resolve Member objects reliably
intents.message_content = True  # required for /autorespond keyword matching

INITIAL_EXTENSIONS = (
    "cogs.moderation",
    "cogs.tickets",
    "cogs.reviews",
    "cogs.panels",
    "cogs.embed",
    "cogs.embed_manage",
    "cogs.utility",
    "cogs.announce",
    "cogs.giveaways",
    "cogs.polls",
    "cogs.broadcast",
    "cogs.welcome",
    "cogs.autoresponder",
)

# The bot's "Watching ..." status cycles through these, one at a time,
# every STATUS_INTERVAL_SECONDS.
STATUSES = (
    "HectorHosting",
    "Fast • Secure • Reliable",
    "Enterprise DDoS Protection",
)
STATUS_INTERVAL_SECONDS = 15


class ModBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)
        self._status_cycle = itertools.cycle(STATUSES)

    async def setup_hook(self) -> None:
        ui.set_tagline(await storage.get_brand_tagline())

        for extension in INITIAL_EXTENSIONS:
            try:
                await self.load_extension(extension)
                log.info("Loaded extension %s", extension)
            except Exception:
                log.exception("Failed to load extension %s", extension)

        try:
            if config.DEV_GUILD_ID:
                guild_obj = discord.Object(id=config.DEV_GUILD_ID)
                self.tree.copy_global_to(guild=guild_obj)
                synced = await self.tree.sync(guild=guild_obj)
                log.info("Synced %d command(s) to dev guild %s", len(synced), config.DEV_GUILD_ID)
            else:
                synced = await self.tree.sync()
                log.info("Synced %d command(s) globally (can take up to an hour to appear everywhere)", len(synced))
        except discord.Forbidden:
            log.error(
                "Command sync was rejected with 'Missing Access'. This means either: "
                "(1) the bot was invited without the 'applications.commands' OAuth2 scope — "
                "re-invite it with both 'bot' and 'applications.commands' checked, or "
                "(2) DEV_GUILD_ID in .env doesn't match a server the bot is actually in. "
                "The bot will still start and moderation/ticket commands will keep working "
                "once you fix this and run /sync (or restart)."
            )
        except discord.HTTPException:
            log.exception("Command sync failed unexpectedly — the bot will still start.")

    async def on_ready(self) -> None:
        log.info("Logged in as %s (ID: %s)", self.user, self.user.id if self.user else "?")
        log.info("In %d server(s)", len(self.guilds))
        if not self.rotate_status.is_running():
            self.rotate_status.start()

    @tasks.loop(seconds=STATUS_INTERVAL_SECONDS)
    async def rotate_status(self) -> None:
        name = next(self._status_cycle)
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=name))

    @rotate_status.before_loop
    async def _before_rotate_status(self) -> None:
        await self.wait_until_ready()


bot = ModBot()


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    """Global fallback — cogs handle their own errors via
    cog_app_command_error, this only catches anything that slips
    through (e.g. commands not attached to a cog)."""
    if isinstance(error, app_commands.CommandNotFound):
        return

    if interaction.response.is_done():
        # A cog-level cog_app_command_error already ran for this one
        # (it always tries to respond, success or not) — without this
        # check every cog-handled error got logged and reported twice,
        # once here and once in the cog, which is exactly what shows
        # up as duplicate "Unhandled app command error" tracebacks.
        return

    embed: discord.Embed
    if isinstance(error, app_commands.MissingPermissions):
        perms = ", ".join(error.missing_permissions)
        embed = ui.error("Missing permissions", f"You need: `{perms}`.")
    elif isinstance(error, app_commands.BotMissingPermissions):
        perms = ", ".join(error.missing_permissions)
        embed = ui.error("I'm missing permissions", f"I need: `{perms}`.")
    elif isinstance(error, app_commands.NoPrivateMessage):
        embed = ui.error("Server only", "This command only works inside a server.")
    elif isinstance(error, app_commands.CommandOnCooldown):
        embed = ui.error("Slow down", f"Try again in {error.retry_after:.1f}s.")
    else:
        log.exception("Unhandled app command error", exc_info=error)
        embed = ui.error("Something went wrong", "That command hit an unexpected error and has been logged.")

    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except discord.HTTPException:
        pass


@bot.tree.command(name="sync", description="(Owner only) Re-sync slash commands.")
async def sync_command(interaction: discord.Interaction) -> None:
    is_owner = interaction.user.id in config.OWNER_IDS or await bot.is_owner(interaction.user)  # type: ignore[arg-type]
    if not is_owner:
        await interaction.response.send_message(embed=ui.error("Not allowed", "Only the bot owner can run this."), ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True)
    try:
        if config.DEV_GUILD_ID:
            guild_obj = discord.Object(id=config.DEV_GUILD_ID)
            bot.tree.copy_global_to(guild=guild_obj)
            synced = await bot.tree.sync(guild=guild_obj)
        else:
            synced = await bot.tree.sync()
    except discord.Forbidden:
        await interaction.followup.send(
            embed=ui.error(
                "Sync rejected (Missing Access)",
                "The bot was likely invited without the `applications.commands` "
                "OAuth2 scope, or DEV_GUILD_ID doesn't match this server. "
                "Re-invite the bot with both `bot` and `applications.commands` "
                "checked in the OAuth2 URL generator, then try again.",
            ),
            ephemeral=True,
        )
        return
    await interaction.followup.send(embed=ui.success("Synced", f"Synced **{len(synced)}** command(s)."), ephemeral=True)


def main() -> None:
    config.validate()
    try:
        bot.run(config.BOT_TOKEN, log_handler=None)
    except discord.LoginFailure:
        log.critical("Login failed — check that BOT_TOKEN in your .env is correct and hasn't been reset.")
    except discord.PrivilegedIntentsRequired:
        log.critical(
            "The bot needs the 'Server Members Intent' and 'Message Content Intent' enabled. Go to the "
            "Discord Developer Portal -> your application -> Bot -> "
            "enable both intents, then restart the bot."
        )


if __name__ == "__main__":
    main()
