import os

import discord
import dotenv
from discord.ext import commands

from cogs.store import NotificationStore

dotenv.load_dotenv()

EXTENSIONS = ("cogs.general", "cogs.notifications")

intents = discord.Intents.none()
intents.guilds = True
intents.guild_messages = True
intents.message_content = True


class BumpNotifyBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(command_prefix="b!", help_command=None, intents=intents)
        self.store = NotificationStore()

    async def setup_hook(self) -> None:
        await self.store.connect()
        for extension in EXTENSIONS:
            await self.load_extension(extension)

    async def close(self) -> None:
        await super().close()
        await self.store.close()


bot = BumpNotifyBot()

if __name__ == "__main__":
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("環境変数 DISCORD_TOKEN が設定されていません。")

    bot.run(token)
