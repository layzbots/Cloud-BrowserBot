import asyncio
import logging
import os
import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [bot] %(message)s")


class CloudBrowserBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self) -> None:
        for ext in ("cogs.browser", "cogs.extension", "cogs.profile", "cogs.admin"):
            await self.load_extension(ext)
        synced = await self.tree.sync()
        logging.info("Synced %d slash commands", len(synced))

    async def on_ready(self) -> None:
        logging.info("Logged in as %s (%s)", self.user, self.user.id)


async def main() -> None:
    token = os.getenv("DISCORD_BOT_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_BOT_TOKEN environment variable is required")
    bot = CloudBrowserBot()
    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
