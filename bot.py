import asyncio
import json
import logging
import sys
from pathlib import Path

import discord
from discord.ext import commands

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("modpack-bot")


class ModpackBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
        )

    async def setup_hook(self):
        from database import Database

        self.db = Database()
        await self.db.initialize()

        await self.load_extension("cogs.admin")
        await self.load_extension("cogs.submissao")

        # Sincroniza comandos slash globalmente
        await self.tree.sync()
        logger.info("Comandos slash sincronizados.")

    async def on_ready(self):
        logger.info(f"Bot online como {self.user} (ID: {self.user.id})")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="submissões de mods 📦",
            )
        )

    async def on_guild_join(self, guild: discord.Guild):
        logger.info(f"Entrei no servidor: {guild.name} (ID: {guild.id})")


async def main():
    config_path = Path("config.json")

    if not config_path.exists():
        template = {
            "token": "SEU_TOKEN_AQUI",
        }
        config_path.write_text(json.dumps(template, indent=2, ensure_ascii=False))
        logger.error(
            "Arquivo config.json criado. "
            "Preencha o token do bot e reinicie."
        )
        return

    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        logger.error(f"config.json com formato inválido: {e}")
        return

    token = config.get("token", "")
    if not token or token == "SEU_TOKEN_AQUI":
        logger.error("Token inválido em config.json. Insira o token do bot.")
        return

    async with ModpackBot() as bot:
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())