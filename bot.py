import os, re, asyncio, logging, random
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
DB_PATH = os.getenv("DATABASE_PATH", "data/og_finder.db")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL_SECONDS", "300"))
MAX_CHECKS_PER_CYCLE = int(os.getenv("MAX_CHECKS_PER_CYCLE", "40"))
REQUEST_CONCURRENCY = int(os.getenv("REQUEST_CONCURRENCY", "4"))
PAGE_SIZE = 12
VALID = re.compile(r"^[A-Za-z0-9_]{3,16}$")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("minecraft-og-finder")
intents = discord.Intents.default()
# Prefix commands need Message Content Intent enabled in the Discord Developer Portal.
intents.message_content = True
bot = commands.Bot(command_prefix=["M!", "m!"], case_insensitive=True,
                   intents=intents, help_command=None)

# These are examples of recognizable, meaningful words / name styles.
# This is a curated seed list, not a claim that each name is rare or available.
SEED_WORDS = [
    "aero","angel","apex","aqua","aura","azure","blaze","bloom","brisk",
    "calm","cipher","cloud","comet","coral","crest","crisp","crypt","dawn",
    "demon","drift","dusk","echo","ember","eon","fable","fawn","fern",
    "flare","flint","flux","frost","ghost","glint","glow","glyph","haven",
    "haze","hollow","indigo","ivory","jade","jolt","kairo","karma","keen",
    "lilac","lunar","mellow","mercy","mist","moss","myth","neo","nova",
    "nyx","onyx","orbit","pearl","pixel","pluto","prism","pulse","quartz",
    "quest","raven","relic","rune","sage","shard","silk","solar","sol",
    "spark","spire","storm","sugar","tempo","terra","thorn","umbra","vapor",
    "velvet","vex","void","wisp","zen","zephyr"
]

def status_text(status):
    return {
        "taken": "🔴 TAKEN",
        "not_found_verify": "🟡 NOT FOUND · VERIFY",
        "invalid": "⚪ INVALID",
        "unknown": "⚪ UNKNOWN"
    }.get(status, "⚪ UNKNOWN")

async def db():
    return await aiosqlite.connect(DB_PATH)

async def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    async with await db() as conn:
        await conn.execute("""CREATE TABLE IF NOT EXISTS names(
            username TEXT PRIMARY KEY COLLATE NOCASE,
            source TEXT NOT NULL DEFAULT 'curated',
            category TEXT NOT NULL DEFAULT 'clean',
            status TEXT NOT NULL DEFAULT 'unknown',
            checked_at TEXT
        )""")
        await conn.execute("""CREATE TABLE IF NOT EXISTS panels(
            kind TEXT PRIMARY KEY, guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL, message_id INTEGER NOT NULL
        )""")
        await conn.commit()

    path = Path("data/names.txt")
    if not path.exists():
        path.write_text("\n".join(SEED_WORDS) + "\n", encoding="utf-8")
    words = [line.strip().lower() for line in path.read_text(encoding="utf-8").splitlines()]
    async with await db() as conn:
        for word in words:
            if VALID.fullmatch(word):
                category = "short" if len(word) <= 4 else "dictionary"
                await conn.execute(
                    "INSERT OR IGNORE INTO names(username,source,category) VALUES(?,?,?)",
                    (word, "curated", category)
                )
        await conn.commit()

async def check_profile(session, name):
    """Profile lookup only. A missing profile is not authoritative proof of claimability."""
    try:
        async with session.get(
            f"https://api.mojang.com/users/profiles/minecraft/{name}"
        ) as response:
            if response.status == 200:
                return "taken"
            if response.status in (204, 404):
                return "not_found_verify"
            if response.status == 400:
                return "invalid"
            return "unknown"
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return "unknown"

async def refresh_names():
    timeout = aiohttp.ClientTimeout(total=10)
    connector = aiohttp.TCPConnector(limit=REQUEST_CONCURRENCY, limit_per_host=REQUEST_CONCURRENCY)
    semaphore = asyncio.Semaphore(REQUEST_CONCURRENCY)
    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        async with await db() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                "SELECT username FROM names WHERE status IN ('unknown','not_found_verify') LIMIT ?",
                (MAX_CHECKS_PER_CYCLE,)
            )
            names = [r["username"] for r in await cur.fetchall()]

        async def one(name):
            async with semaphore:
                status = await check_profile(session, name)
                async with await db() as conn:
                    await conn.execute(
                        "UPDATE names SET status=?, checked_at=? WHERE username=?",
                        (status, datetime.now(timezone.utc).isoformat(), name)
                    )
                    await conn.commit()

        await asyncio.gather(*(one(name) for name in names))

async def get_page(kind, offset=0):
    async with await db() as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute(
            "SELECT username,category,status FROM names ORDER BY "
            "CASE WHEN category='short' THEN 0 WHEN category='dictionary' THEN 1 ELSE 2 END, username "
            "LIMIT ? OFFSET ?", (PAGE_SIZE, offset)
        )
        rows = await cur.fetchall()
    heading = "Minecraft OG Username Generator" if kind == "gen" else "OG Username Discovery"
    if not rows:
        lines = "No usernames in the database yet. Add names to `data/names.txt`."
    else:
        lines = "\n".join(
            f"**`{r['username']}`** · {r['category'].title()} · {status_text(r['status'])}"
            for r in rows
        )
    note = "A missing public profile is NOT confirmation that a name can be claimed."
    return f"# {heading}\n{lines}\n\n-# {note}"

async def update_saved_panels():
    async with await db() as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute("SELECT kind,channel_id,message_id FROM panels")
        panels = await cur.fetchall()
    for panel in panels:
        channel = bot.get_channel(panel["channel_id"])
        if channel is None:
            continue
        try:
            message = await channel.fetch_message(panel["message_id"])
            view = make_panel(panel["kind"])
            # V2 content is refreshed by replacing the complete LayoutView.
            view.clear_items()
            view.add_item(discord.ui.Container(
                discord.ui.TextDisplay(await get_page(panel["kind"])),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    discord.ui.Button(
                        label="Generate batch" if panel["kind"] == "gen" else "Refresh names",
                        style=discord.ButtonStyle.primary,
                        custom_id=f"og:{panel['kind']}:refresh"
                    ),
                    discord.ui.Button(
                        label="Next page", style=discord.ButtonStyle.secondary,
                        custom_id=f"og:{panel['kind']}:next"
                    )
                ),
                accent_colour=discord.Colour.blurple()
            ))
            await message.edit(view=view)
        except (discord.NotFound, discord.Forbidden):
            log.warning("Saved %s panel cannot be edited", panel["kind"])
        except Exception:
            log.exception("Panel refresh failed")

class PanelView(discord.ui.LayoutView):
    def __init__(self, kind, offset=0):
        super().__init__(timeout=None)
        self.kind = kind
        self.offset = offset
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(
                f"# {'Minecraft OG Username Generator' if kind == 'gen' else 'OG Username Discovery'}\n"
                f"{'Generate meaningful short names and inspect their profile status.' if kind == 'gen' else 'Browse clean, short and rare-looking names from the configured discovery list.'}\n\n"
                "Use the buttons below to refresh the list or move to the next page."
            ),
            discord.ui.Separator(),
            discord.ui.TextDisplay("🟡 NOT FOUND is provisional. Confirm claimability through the official Minecraft account flow."),
            discord.ui.ActionRow(
                discord.ui.Button(
                    label="Generate batch" if kind == "gen" else "Refresh names",
                    style=discord.ButtonStyle.primary,
                    custom_id=f"og:{kind}:refresh"
                ),
                discord.ui.Button(
                    label="Next page", style=discord.ButtonStyle.secondary,
                    custom_id=f"og:{kind}:next"
                )
            ),
            accent_colour=discord.Colour.blurple()
        ))

def make_panel(kind):
    return PanelView(kind)

class PanelButton(discord.ui.DynamicItem[discord.ui.Button],
                  template=r"og:(?P<kind>gen|names):(?P<action>refresh|next)"):
    def __init__(self, item):
        super().__init__(item)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(item)

    async def callback(self, interaction: discord.Interaction):
        match = re.fullmatch(r"og:(gen|names):(refresh|next)", self.item.custom_id)
        kind, action = match.group(1), match.group(2)
        offset = PAGE_SIZE if action == "next" else 0
        view = PanelView(kind)
        view.clear_items()
        view.add_item(discord.ui.Container(
            discord.ui.TextDisplay(await get_page(kind, offset)),
            discord.ui.Separator(),
            discord.ui.ActionRow(
                discord.ui.Button(
                    label="Generate batch" if kind == "gen" else "Refresh names",
                    style=discord.ButtonStyle.primary, custom_id=f"og:{kind}:refresh"
                ),
                discord.ui.Button(label="Next page", style=discord.ButtonStyle.secondary,
                                  custom_id=f"og:{kind}:next")
            ),
            accent_colour=discord.Colour.blurple()
        ))
        await interaction.response.edit_message(view=view)

@bot.event
async def on_ready():
    await init_db()
    try:
        bot.add_dynamic_items(PanelButton)
    except Exception:
        pass
    try:
        synced = await bot.tree.sync()
        log.info("Synced %d slash commands globally", len(synced))
    except Exception:
        log.exception("Slash command sync failed")
    if not periodic_refresh.is_running():
        periodic_refresh.start()
    log.info("Connected as %s", bot.user)


# Slash-command groups: these appear in Discord's "/" command menu.
username_group = app_commands.Group(name="username", description="Minecraft username tools")
setup_group = app_commands.Group(name="setup", description="Set up username panels")

@setup_group.command(name="gen", description="Post the OG username generator panel")
@app_commands.checks.has_permissions(manage_guild=True)
async def slash_setup_gen(interaction: discord.Interaction, channel: discord.TextChannel):
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        message = await channel.send(view=make_panel("gen"))
        async with await db() as conn:
            await conn.execute(
                "INSERT OR REPLACE INTO panels VALUES('gen',?,?,?)",
                (interaction.guild_id, channel.id, message.id)
            )
            await conn.commit()
        await interaction.followup.send(
            f"Generator panel posted in {channel.mention}.", ephemeral=True
        )
    except Exception:
        log.exception("Slash /username setup gen failed")
        await interaction.followup.send(
            "I couldn't post the generator panel. Check Railway logs and confirm I have View Channel, Send Messages and Embed Links permissions.",
            ephemeral=True
        )

@setup_group.command(name="names", description="Post the OG names discovery panel")
@app_commands.checks.has_permissions(manage_guild=True)
async def slash_setup_names(interaction: discord.Interaction, channel: discord.TextChannel):
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        message = await channel.send(view=make_panel("names"))
        async with await db() as conn:
            await conn.execute(
                "INSERT OR REPLACE INTO panels VALUES('names',?,?,?)",
                (interaction.guild_id, channel.id, message.id)
            )
            await conn.commit()
        await interaction.followup.send(
            f"Names panel posted in {channel.mention}.", ephemeral=True
        )
    except Exception:
        log.exception("Slash /username setup names failed")
        await interaction.followup.send(
            "I couldn't post the names panel. Check Railway logs and confirm I have View Channel, Send Messages and Embed Links permissions.",
            ephemeral=True
        )

username_group.add_command(setup_group)

@username_group.command(name="check", description="Check a Minecraft username's public profile status")
async def slash_username_check(interaction: discord.Interaction, name: str):
    if not VALID.fullmatch(name):
        await interaction.response.send_message(
            "Username must be 3–16 letters, numbers or underscores.", ephemeral=True
        )
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        status = await check_profile(session, name)
    await interaction.followup.send(
        f"**{name}** — {status_text(status)}\n-# Public profile lookup is not authoritative proof of claimability.",
        ephemeral=True
    )

bot.tree.add_command(username_group)

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    log.error("Application command failed", exc_info=(type(error), error, error.__traceback__))
    message = "Command failed. Check Railway logs."
    if isinstance(error, app_commands.MissingPermissions):
        message = "You need **Manage Server** permission to set up panels."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        log.exception("Could not send application-command error response")



# ---------------- PREFIX COMMANDS (M! / m!) ----------------
@bot.command(name="help")
async def prefix_help(ctx: commands.Context):
    embed = discord.Embed(
        title="Minecraft OG Finder — Help",
        description="Use these commands to manage the two username panels and check names.",
        colour=discord.Colour.blurple()
    )
    embed.add_field(name="Setup", value=(
        "`M!username_setup_gen #channel` — Post the generator panel\n"
        "`M!username_setup_names #channel` — Post the discovery panel"
    ), inline=False)
    embed.add_field(name="Username", value=(
        "`M!username_check <name>` — Check a Minecraft profile\n"
        "Example: `M!username_check Notch`"
    ), inline=False)
    embed.add_field(
        name="Slash menu",
        value="`/username setup gen` · `/username setup names` · `/username check`",
        inline=False
    )
    embed.add_field(name="Help", value="`M!help` — Show this help message", inline=False)
    embed.set_footer(text="M! and m! both work. Profile lookup does not prove a name is claimable.")
    await ctx.send(embed=embed)


@bot.command(name="username_setup_gen")
@commands.has_guild_permissions(manage_guild=True)
async def prefix_setup_gen(ctx: commands.Context, channel: discord.TextChannel):
    message = await channel.send(view=make_panel("gen"))
    async with await db() as conn:
        await conn.execute("INSERT OR REPLACE INTO panels VALUES('gen',?,?,?)",
                           (ctx.guild.id, channel.id, message.id))
        await conn.commit()
    await ctx.send(f"Generator panel posted in {channel.mention}.")


@bot.command(name="username_setup_names")
@commands.has_guild_permissions(manage_guild=True)
async def prefix_setup_names(ctx: commands.Context, channel: discord.TextChannel):
    message = await channel.send(view=make_panel("names"))
    async with await db() as conn:
        await conn.execute("INSERT OR REPLACE INTO panels VALUES('names',?,?,?)",
                           (ctx.guild.id, channel.id, message.id))
        await conn.commit()
    await ctx.send(f"Names panel posted in {channel.mention}.")


@bot.command(name="username_check")
async def prefix_username_check(ctx: commands.Context, name: str):
    if not VALID.fullmatch(name):
        await ctx.reply("Username must be 3–16 letters, numbers or underscores.", mention_author=False)
        return
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        status = await check_profile(session, name)
    await ctx.reply(
        f"**{name}** — {status_text(status)}\n"
        "-# Public profile lookup is not authoritative proof of claimability.",
        mention_author=False
    )


@prefix_setup_gen.error
@prefix_setup_names.error
async def prefix_setup_error(ctx: commands.Context, error: commands.CommandError):
    if isinstance(error, commands.MissingPermissions):
        await ctx.reply("You need **Manage Server** permission to set up panels.", mention_author=False)
    elif isinstance(error, commands.BadArgument):
        await ctx.reply("Please mention a valid text channel. Example: `M!username_setup_gen #og-generator`", mention_author=False)
    else:
        log.error("Prefix setup command failed", exc_info=(type(error), error, error.__traceback__))
        await ctx.reply(
            "Command failed. Check Railway logs. Make sure the bot has View Channel, Send Messages and Embed Links permissions.",
            mention_author=False
        )


@tasks.loop(seconds=CHECK_INTERVAL)
async def periodic_refresh():
    await refresh_names()
    await update_saved_panels()

@periodic_refresh.before_loop
async def before_periodic_refresh():
    await bot.wait_until_ready()

if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Set DISCORD_TOKEN in environment variables.")
    bot.run(TOKEN)
