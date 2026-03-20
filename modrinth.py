"""
Cliente assíncrono para a API pública do Modrinth (v2).

Responsabilidades:
  - Extrair slug/ID de URLs do Modrinth ou de slugs crus
  - Consultar metadados do projeto
  - Verificar compatibilidade com versão de MC + modloader
  - Retornar dados tipados sem efeitos colaterais
"""

import logging
import re
from dataclasses import dataclass
from typing import Optional

import aiohttp

logger = logging.getLogger("modpack-bot.modrinth")

BASE_URL = "https://api.modrinth.com/v2"

# User-Agent obrigatório pela política de uso da API do Modrinth
HEADERS = {
    "User-Agent": "ModpackBot/1.0 (discord-modpack-manager)",
    "Accept": "application/json",
}

# Tipos de projeto aceitos como "mod"
ACCEPTED_PROJECT_TYPES = {"mod"}

# Padrões de URL aceitos (modrinth.com/<tipo>/<slug>)
_URL_PATTERNS = [
    re.compile(r"https?://modrinth\.com/mod/([a-zA-Z0-9_\-]+)(?:[/?#].*)?$"),
    re.compile(r"https?://modrinth\.com/plugin/([a-zA-Z0-9_\-]+)(?:[/?#].*)?$"),
    re.compile(r"https?://modrinth\.com/datapack/([a-zA-Z0-9_\-]+)(?:[/?#].*)?$"),
]

# Slug válido: 3–64 caracteres alfanuméricos, hífens ou underscores
_SLUG_RE = re.compile(r"^[a-zA-Z0-9_\-]{3,64}$")


@dataclass
class ModInfo:
    project_id: str
    slug: str
    name: str
    description: str
    icon_url: Optional[str]
    project_url: str
    downloads: int
    # Resultado da validação
    compatible: bool
    incompatibility_reason: Optional[str]


def extract_slug(raw: str) -> Optional[str]:
    """
    Extrai o slug de uma URL do Modrinth ou valida a string como slug direto.
    Retorna None se o input não for reconhecível.
    """
    raw = raw.strip()

    for pattern in _URL_PATTERNS:
        m = pattern.match(raw)
        if m:
            return m.group(1)

    if _SLUG_RE.match(raw):
        return raw

    return None


async def fetch_mod_info(
    slug_or_id: str,
    mc_version: str,
    modloader: str,
) -> tuple[Optional[ModInfo], Optional[str]]:
    """
    Consulta a API do Modrinth e valida compatibilidade.

    Retorna:
      (ModInfo, None)         — sucesso
      (None, mensagem_erro)   — qualquer falha
    """
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            # ── 1. Dados gerais do projeto ────────────────────────────────
            async with session.get(
                f"{BASE_URL}/project/{slug_or_id}",
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 404:
                    return None, (
                        "Mod não encontrado no Modrinth. "
                        "Verifique o link ou o slug e tente novamente."
                    )
                if resp.status == 429:
                    return None, "Limite de requisições atingido. Aguarde alguns segundos e tente novamente."
                if resp.status != 200:
                    return None, f"Erro ao consultar o Modrinth (HTTP {resp.status})."

                project = await resp.json()

            # ── 2. Tipo de projeto ────────────────────────────────────────
            project_type = project.get("project_type", "")
            if project_type not in ACCEPTED_PROJECT_TYPES:
                tipo_pt = {
                    "modpack": "modpack",
                    "resourcepack": "resource pack",
                    "shader": "shader",
                    "datapack": "data pack",
                }.get(project_type, project_type)
                return None, (
                    f"Este projeto é do tipo **{tipo_pt}**, não um mod. "
                    "Apenas mods são aceitos."
                )

            project_id: str = project["id"]
            slug: str = project["slug"]
            project_url = f"https://modrinth.com/mod/{slug}"

            # ── 3. Versões compatíveis ────────────────────────────────────
            # A API aceita os parâmetros como arrays JSON em query string
            params = {
                "loaders": f'["{modloader}"]',
                "game_versions": f'["{mc_version}"]',
            }
            async with session.get(
                f"{BASE_URL}/project/{project_id}/version",
                params=params,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    return None, f"Erro ao consultar versões do mod (HTTP {resp.status})."
                versions: list = await resp.json()

            compatible = len(versions) > 0
            reason = None if compatible else (
                f"Nenhuma versão compatível com "
                f"**Minecraft {mc_version}** + **{modloader.capitalize()}** foi encontrada."
            )

            return (
                ModInfo(
                    project_id=project_id,
                    slug=slug,
                    name=project.get("title", slug),
                    description=project.get("description", ""),
                    icon_url=project.get("icon_url"),
                    project_url=project_url,
                    downloads=project.get("downloads", 0),
                    compatible=compatible,
                    incompatibility_reason=reason,
                ),
                None,
            )

    except aiohttp.ClientConnectorError:
        logger.warning("Falha de conexão ao Modrinth.")
        return None, "Não foi possível conectar ao Modrinth. Verifique sua conexão e tente novamente."
    except aiohttp.ServerTimeoutError:
        logger.warning("Timeout na requisição ao Modrinth.")
        return None, "O Modrinth demorou muito para responder. Tente novamente em instantes."
    except Exception as exc:
        logger.exception(f"Erro inesperado ao consultar Modrinth: {exc}")
        return None, "Erro inesperado ao consultar o Modrinth. Tente novamente."