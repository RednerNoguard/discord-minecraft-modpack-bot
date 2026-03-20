"""
Cog de administração do modpack.

Comandos disponíveis (requerem permissão de Administrador):
  /configurar-modpack  — Define versão de MC, modloader, limite de mods e canal
  /abrir-submissao     — Abre o período de submissão e anuncia no canal
  /fechar-submissao    — Fecha o período e exibe resumo
  /ver-config          — Exibe a configuração atual
  /listar-mods         — Lista todos os mods submetidos (paginado)
  /limpar-submissoes   — Remove todas as submissões (com confirmação)
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger("modpack-bot.admin")


def _admin_check():
    async def predicate(interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.administrator  # type: ignore[union-attr]

    return app_commands.check(predicate)


# ─────────────────────────── Views ───────────────────────────────────────────


class ConfirmLimparView(discord.ui.View):
    """Botões de confirmação para o comando /limpar-submissoes."""

    def __init__(self, db, guild_id: int, total: int):
        super().__init__(timeout=30)
        self.db = db
        self.guild_id = guild_id
        self.total = total
        self.confirmed = False

    @discord.ui.button(
        label="Confirmar exclusão",
        style=discord.ButtonStyle.danger,
        emoji="🗑️",
    )
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.confirmed = True
        removidos = await self.db.clear_submissions(self.guild_id)
        self.stop()
        await interaction.response.edit_message(
            content=f"✅ **{removidos}** submissão(ões) removida(s) com sucesso.",
            embed=None,
            view=None,
        )
        logger.info(
            f"[{interaction.guild.name}] {removidos} submissões removidas "
            f"por {interaction.user}."
        )

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.stop()
        await interaction.response.edit_message(
            content="❌ Operação cancelada.", embed=None, view=None
        )

    async def on_timeout(self):
        # Desabilita os botões após o timeout
        for item in self.children:
            item.disabled = True  # type: ignore[union-attr]


# ─────────────────────────── Cog ─────────────────────────────────────────────


class AdminCog(commands.Cog, name="Admin"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ── /configurar-modpack ──────────────────────────────────────────────

    @app_commands.command(
        name="configurar-modpack",
        description="[Admin] Configura versão do MC, modloader, limite de mods e canal de submissão",
    )
    @app_commands.describe(
        mc_version="Versão do Minecraft (ex: 1.21.1)",
        modloader="Modloader utilizado no modpack",
        max_mods="Quantos mods cada usuário pode submeter (1–20)",
        canal="Canal onde novas submissões serão anunciadas",
    )
    @app_commands.choices(
        modloader=[
            app_commands.Choice(name="Fabric", value="fabric"),
            app_commands.Choice(name="Forge", value="forge"),
            app_commands.Choice(name="NeoForge", value="neoforge"),
            app_commands.Choice(name="Quilt", value="quilt"),
        ]
    )
    @_admin_check()
    async def configurar_modpack(
        self,
        interaction: discord.Interaction,
        mc_version: str,
        modloader: app_commands.Choice[str],
        max_mods: app_commands.Range[int, 1, 20],
        canal: discord.TextChannel,
    ):
        await interaction.response.defer(ephemeral=True)

        await self.bot.db.set_config(
            guild_id=interaction.guild_id,
            mc_version=mc_version.strip(),
            modloader=modloader.value,
            max_mods=max_mods,
            channel_id=canal.id,
            created_by=interaction.user.id,
        )

        embed = discord.Embed(
            title="✅ Modpack Configurado",
            color=discord.Color.green(),
        )
        embed.add_field(name="🎮 Minecraft", value=f"`{mc_version.strip()}`", inline=True)
        embed.add_field(name="⚙️ Modloader", value=f"`{modloader.name}`", inline=True)
        embed.add_field(name="📦 Mods por usuário", value=f"`{max_mods}`", inline=True)
        embed.add_field(name="📢 Canal", value=canal.mention, inline=True)
        embed.set_footer(text=f"Configurado por {interaction.user.display_name}")

        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(
            f"[{interaction.guild.name}] Modpack configurado: "
            f"MC {mc_version.strip()} + {modloader.value}, {max_mods} mods/usuário."
        )

    # ── /abrir-submissao ─────────────────────────────────────────────────

    @app_commands.command(
        name="abrir-submissao",
        description="[Admin] Abre o período de submissão de mods",
    )
    @_admin_check()
    async def abrir_submissao(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        config = await self.bot.db.get_config(interaction.guild_id)
        if not config:
            await interaction.followup.send(
                "❌ Configure o modpack primeiro com `/configurar-modpack`.",
                ephemeral=True,
            )
            return

        if config["submission_open"]:
            await interaction.followup.send(
                "⚠️ As submissões já estão abertas.", ephemeral=True
            )
            return

        await self.bot.db.set_submission_status(interaction.guild_id, True)

        # Anúncio público no canal configurado
        channel = interaction.guild.get_channel(config["submission_channel_id"])
        if channel:
            embed = discord.Embed(
                title="📬 Submissões Abertas!",
                description=(
                    "As submissões de mods para o modpack estão abertas.\n\n"
                    f"Use `/submeter-mod` com o link do mod no Modrinth.\n"
                    f"Cada usuário pode submeter até "
                    f"**{config['max_mods_per_user']} mod(s)**."
                ),
                color=discord.Color.green(),
            )
            embed.add_field(
                name="🎮 Minecraft", value=f"`{config['mc_version']}`", inline=True
            )
            embed.add_field(
                name="⚙️ Modloader",
                value=f"`{config['modloader'].capitalize()}`",
                inline=True,
            )
            embed.set_footer(text=f"Aberto por {interaction.user.display_name}")
            await channel.send(embed=embed)

        await interaction.followup.send("✅ Submissões abertas com sucesso!", ephemeral=True)
        logger.info(
            f"[{interaction.guild.name}] Submissões abertas por {interaction.user}."
        )

    # ── /fechar-submissao ────────────────────────────────────────────────

    @app_commands.command(
        name="fechar-submissao",
        description="[Admin] Encerra o período de submissão de mods",
    )
    @_admin_check()
    async def fechar_submissao(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        config = await self.bot.db.get_config(interaction.guild_id)
        if not config:
            await interaction.followup.send(
                "❌ Nenhum modpack configurado.", ephemeral=True
            )
            return

        if not config["submission_open"]:
            await interaction.followup.send(
                "⚠️ As submissões já estão fechadas.", ephemeral=True
            )
            return

        await self.bot.db.set_submission_status(interaction.guild_id, False)

        all_mods = await self.bot.db.get_all_submissions(interaction.guild_id)
        total = len(all_mods)

        channel = interaction.guild.get_channel(config["submission_channel_id"])
        if channel:
            embed = discord.Embed(
                title="🔒 Submissões Encerradas",
                description=(
                    f"O período de submissão foi encerrado.\n"
                    f"Total de mods recebidos: **{total}**"
                ),
                color=discord.Color.red(),
            )
            embed.set_footer(text=f"Fechado por {interaction.user.display_name}")
            await channel.send(embed=embed)

        await interaction.followup.send(
            f"✅ Submissões fechadas. Total recebido: **{total} mod(s)**.",
            ephemeral=True,
        )
        logger.info(
            f"[{interaction.guild.name}] Submissões fechadas por "
            f"{interaction.user}. Total: {total}."
        )

    # ── /ver-config ──────────────────────────────────────────────────────

    @app_commands.command(
        name="ver-config",
        description="[Admin] Exibe a configuração atual do modpack",
    )
    @_admin_check()
    async def ver_config(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        config = await self.bot.db.get_config(interaction.guild_id)
        if not config:
            await interaction.followup.send(
                "❌ Nenhum modpack configurado. Use `/configurar-modpack`.",
                ephemeral=True,
            )
            return

        channel = interaction.guild.get_channel(config["submission_channel_id"])
        status = "🟢 Abertas" if config["submission_open"] else "🔴 Fechadas"

        total = len(await self.bot.db.get_all_submissions(interaction.guild_id))

        embed = discord.Embed(title="⚙️ Configuração do Modpack", color=discord.Color.blurple())
        embed.add_field(name="🎮 Minecraft", value=f"`{config['mc_version']}`", inline=True)
        embed.add_field(
            name="⚙️ Modloader",
            value=f"`{config['modloader'].capitalize()}`",
            inline=True,
        )
        embed.add_field(
            name="📦 Limite por usuário",
            value=f"`{config['max_mods_per_user']}`",
            inline=True,
        )
        embed.add_field(
            name="📢 Canal",
            value=channel.mention if channel else "`não configurado`",
            inline=True,
        )
        embed.add_field(name="📬 Submissões", value=status, inline=True)
        embed.add_field(name="📊 Total submetido", value=f"`{total} mod(s)`", inline=True)
        embed.add_field(
            name="🕐 Última atualização",
            value=f"`{config['updated_at']}`",
            inline=False,
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

    # ── /listar-mods ─────────────────────────────────────────────────────

    @app_commands.command(
        name="listar-mods",
        description="[Admin] Lista todos os mods submetidos no servidor",
    )
    @_admin_check()
    async def listar_mods(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        mods = await self.bot.db.get_all_submissions(interaction.guild_id)

        if not mods:
            await interaction.followup.send(
                "📭 Nenhum mod foi submetido ainda.", ephemeral=True
            )
            return

        embeds = []
        lines = []
        for mod in mods:
            member = interaction.guild.get_member(mod["user_id"])
            who = member.display_name if member else f"ID {mod['user_id']}"
            lines.append(
                f"• **[{mod['project_name']}]({mod['project_url']})** — {who}"
            )

        # Divide em embeds de no máximo 4096 caracteres de description
        current = ""
        page = 1
        for line in lines:
            if len(current) + len(line) + 1 > 4000:
                e = discord.Embed(
                    title=f"📦 Mods Submetidos — pág. {page} ({len(mods)} total)",
                    description=current.strip(),
                    color=discord.Color.blurple(),
                )
                embeds.append(e)
                current = line + "\n"
                page += 1
            else:
                current += line + "\n"

        if current.strip():
            title = (
                f"📦 Mods Submetidos ({len(mods)} total)"
                if page == 1
                else f"📦 Mods Submetidos — pág. {page} ({len(mods)} total)"
            )
            embeds.append(
                discord.Embed(
                    title=title,
                    description=current.strip(),
                    color=discord.Color.blurple(),
                )
            )

        # Envia até 10 embeds por mensagem (limite do Discord)
        for batch_start in range(0, len(embeds), 10):
            batch = embeds[batch_start : batch_start + 10]
            await interaction.followup.send(embeds=batch, ephemeral=True)

    # ── /limpar-submissoes ───────────────────────────────────────────────

    @app_commands.command(
        name="limpar-submissoes",
        description="[Admin] Remove TODAS as submissões do servidor (requer confirmação)",
    )
    @_admin_check()
    async def limpar_submissoes(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        total = len(await self.bot.db.get_all_submissions(interaction.guild_id))

        if total == 0:
            await interaction.followup.send(
                "📭 Não há submissões para remover.", ephemeral=True
            )
            return

        embed = discord.Embed(
            title="⚠️ Confirmar exclusão",
            description=(
                f"Você está prestes a remover **{total} submissão(ões)**.\n"
                "**Esta ação não pode ser desfeita.**"
            ),
            color=discord.Color.orange(),
        )
        view = ConfirmLimparView(self.bot.db, interaction.guild_id, total)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    # ── Tratamento de erros ──────────────────────────────────────────────

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ):
        if isinstance(error, app_commands.CheckFailure):
            msg = "❌ Você precisa ser **Administrador** do servidor para usar este comando."
        else:
            logger.error(f"Erro em comando admin: {error}", exc_info=True)
            msg = "❌ Ocorreu um erro inesperado. Tente novamente."

        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(AdminCog(bot))