"""
Cog de submissão de mods pelos usuários.

Comandos:
  /submeter-mod  — Submete um mod via link/slug do Modrinth (validado)
  /meus-mods     — Lista os mods que o usuário já submeteu
  /remover-mod   — Remove uma submissão do usuário
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from modrinth import extract_slug, fetch_mod_info

logger = logging.getLogger("modpack-bot.submissao")


class SubmissaoCog(commands.Cog, name="Submissão"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ── /submeter-mod ────────────────────────────────────────────────────

    @app_commands.command(
        name="submeter-mod",
        description="Submete um mod do Modrinth para o modpack",
    )
    @app_commands.describe(
        link="Link do mod no Modrinth ou slug (ex: sodium / https://modrinth.com/mod/sodium)"
    )
    async def submeter_mod(self, interaction: discord.Interaction, link: str):
        await interaction.response.defer(ephemeral=True)

        # ── 1. Configuração existe? ───────────────────────────────────────
        config = await self.bot.db.get_config(interaction.guild_id)
        if not config:
            await interaction.followup.send(
                "❌ O modpack ainda não foi configurado. Aguarde o administrador.",
                ephemeral=True,
            )
            return

        # ── 2. Período aberto? ────────────────────────────────────────────
        if not config["submission_open"]:
            await interaction.followup.send(
                "🔒 As submissões estão fechadas no momento.", ephemeral=True
            )
            return

        # ── 3. Limite do usuário ──────────────────────────────────────────
        count = await self.bot.db.count_user_submissions(
            interaction.guild_id, interaction.user.id
        )
        max_mods = config["max_mods_per_user"]
        if count >= max_mods:
            await interaction.followup.send(
                f"❌ Você já atingiu o limite de **{max_mods} mod(s)**.\n"
                "Use `/remover-mod` para liberar uma vaga.",
                ephemeral=True,
            )
            return

        # ── 4. Extração do slug ───────────────────────────────────────────
        slug = extract_slug(link)
        if not slug:
            await interaction.followup.send(
                "❌ Link ou slug inválido.\n"
                "Exemplos válidos:\n"
                "• `https://modrinth.com/mod/sodium`\n"
                "• `sodium`",
                ephemeral=True,
            )
            return

        # ── 5. Consulta e validação no Modrinth ───────────────────────────
        await interaction.edit_original_response(content="🔍 Consultando o Modrinth…")

        mod_info, error = await fetch_mod_info(
            slug,
            config["mc_version"],
            config["modloader"],
        )

        if error:
            await interaction.edit_original_response(content=f"❌ {error}")
            return

        # ── 6. Compatibilidade ────────────────────────────────────────────
        if not mod_info.compatible:
            embed = discord.Embed(
                title="❌ Mod Incompatível",
                description=mod_info.incompatibility_reason,
                color=discord.Color.red(),
            )
            embed.add_field(
                name="Mod",
                value=f"[{mod_info.name}]({mod_info.project_url})",
                inline=False,
            )
            embed.add_field(name="Minecraft", value=f"`{config['mc_version']}`", inline=True)
            embed.add_field(
                name="Modloader",
                value=f"`{config['modloader'].capitalize()}`",
                inline=True,
            )
            if mod_info.icon_url:
                embed.set_thumbnail(url=mod_info.icon_url)
            await interaction.edit_original_response(content=None, embed=embed)
            return

        # ── 7. Duplicata (mesmo mod, usuário diferente) ───────────────────
        existing = await self.bot.db.get_submission_by_project(
            interaction.guild_id, mod_info.project_id
        )
        if existing:
            member = interaction.guild.get_member(existing["user_id"])
            who = member.display_name if member else "outro usuário"
            await interaction.edit_original_response(
                content=f"⚠️ **{mod_info.name}** já foi submetido por **{who}**."
            )
            return

        # ── 8. Persiste no banco ──────────────────────────────────────────
        await self.bot.db.add_submission(
            guild_id=interaction.guild_id,
            user_id=interaction.user.id,
            project_id=mod_info.project_id,
            project_slug=mod_info.slug,
            project_name=mod_info.name,
            project_url=mod_info.project_url,
            icon_url=mod_info.icon_url,
            description=mod_info.description,
        )

        # ── 9. Resposta privada de sucesso ────────────────────────────────
        desc_preview = mod_info.description[:250]
        if len(mod_info.description) > 250:
            desc_preview += "…"

        embed = discord.Embed(
            title="✅ Mod Submetido!",
            color=discord.Color.green(),
        )
        embed.add_field(
            name="📦 Mod",
            value=f"[{mod_info.name}]({mod_info.project_url})",
            inline=False,
        )
        embed.add_field(name="🎮 Minecraft", value=f"`{config['mc_version']}`", inline=True)
        embed.add_field(
            name="⚙️ Modloader",
            value=f"`{config['modloader'].capitalize()}`",
            inline=True,
        )
        embed.add_field(
            name="📊 Seus mods",
            value=f"`{count + 1}/{max_mods}`",
            inline=True,
        )
        if desc_preview:
            embed.add_field(name="📝 Descrição", value=desc_preview, inline=False)
        if mod_info.icon_url:
            embed.set_thumbnail(url=mod_info.icon_url)
        embed.set_footer(text=f"Submetido por {interaction.user.display_name}")

        await interaction.edit_original_response(content=None, embed=embed)

        # ── 10. Anúncio público no canal configurado ──────────────────────
        sub_channel = interaction.guild.get_channel(config["submission_channel_id"])
        if sub_channel and sub_channel.id != interaction.channel_id:
            pub = discord.Embed(
                title=f"📦 {mod_info.name}",
                description=desc_preview or "Sem descrição disponível.",
                url=mod_info.project_url,
                color=discord.Color.blurple(),
            )
            pub.add_field(
                name="Submetido por", value=interaction.user.mention, inline=True
            )
            pub.add_field(
                name="Minecraft", value=f"`{config['mc_version']}`", inline=True
            )
            pub.add_field(
                name="Modloader",
                value=f"`{config['modloader'].capitalize()}`",
                inline=True,
            )
            if mod_info.icon_url:
                pub.set_thumbnail(url=mod_info.icon_url)
            await sub_channel.send(embed=pub)

        logger.info(
            f"[{interaction.guild.name}] {interaction.user} submeteu: "
            f"{mod_info.name} ({mod_info.project_id})"
        )

    # ── /meus-mods ───────────────────────────────────────────────────────

    @app_commands.command(
        name="meus-mods",
        description="Lista os mods que você submeteu para o modpack",
    )
    async def meus_mods(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        config = await self.bot.db.get_config(interaction.guild_id)
        if not config:
            await interaction.followup.send(
                "❌ Nenhum modpack configurado.", ephemeral=True
            )
            return

        mods = await self.bot.db.get_user_submissions(
            interaction.guild_id, interaction.user.id
        )
        max_mods = config["max_mods_per_user"]

        if not mods:
            await interaction.followup.send(
                f"📭 Você ainda não submeteu nenhum mod. (`0/{max_mods}`)\n"
                "Use `/submeter-mod` para adicionar um.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title=f"Seus mods ({len(mods)}/{max_mods})",
            color=discord.Color.blurple(),
        )
        for i, mod in enumerate(mods, 1):
            embed.add_field(
                name=f"{i}. {mod['project_name']}",
                value=(
                    f"[Ver no Modrinth]({mod['project_url']}) "
                    f"• slug: `{mod['project_slug']}`\n"
                    f"Submetido em `{mod['submitted_at']}`"
                ),
                inline=False,
            )

        if len(mods) < max_mods:
            embed.set_footer(
                text=f"Você ainda pode submeter {max_mods - len(mods)} mod(s)."
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    # ── /remover-mod ─────────────────────────────────────────────────────

    @app_commands.command(
        name="remover-mod",
        description="Remove um dos seus mods submetidos",
    )
    @app_commands.describe(
        slug="Slug do mod a remover (use /meus-mods para consultar)"
    )
    async def remover_mod(self, interaction: discord.Interaction, slug: str):
        await interaction.response.defer(ephemeral=True)

        config = await self.bot.db.get_config(interaction.guild_id)
        if not config:
            await interaction.followup.send(
                "❌ Nenhum modpack configurado.", ephemeral=True
            )
            return

        if not config["submission_open"]:
            await interaction.followup.send(
                "🔒 Não é possível remover mods com as submissões fechadas.",
                ephemeral=True,
            )
            return

        mods = await self.bot.db.get_user_submissions(
            interaction.guild_id, interaction.user.id
        )
        target = next(
            (m for m in mods if m["project_slug"].lower() == slug.lower().strip()),
            None,
        )

        if not target:
            slugs = ", ".join(f"`{m['project_slug']}`" for m in mods) or "nenhum"
            await interaction.followup.send(
                f"❌ Mod `{slug}` não encontrado nas suas submissões.\n"
                f"Seus slugs: {slugs}",
                ephemeral=True,
            )
            return

        removed = await self.bot.db.remove_submission(
            interaction.guild_id, interaction.user.id, target["project_id"]
        )

        if removed:
            await interaction.followup.send(
                f"✅ **{target['project_name']}** foi removido das suas submissões.",
                ephemeral=True,
            )
            logger.info(
                f"[{interaction.guild.name}] {interaction.user} removeu: "
                f"{target['project_name']} ({target['project_id']})"
            )
        else:
            await interaction.followup.send(
                "❌ Não foi possível remover o mod. Tente novamente.",
                ephemeral=True,
            )

    # ── Tratamento de erros ───────────────────────────────────────────────

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ):
        logger.error(f"Erro em comando de submissão: {error}", exc_info=True)
        msg = "❌ Ocorreu um erro inesperado. Tente novamente."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(SubmissaoCog(bot))