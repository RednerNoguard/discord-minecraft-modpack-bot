import logging
from typing import Optional

import aiosqlite

logger = logging.getLogger("modpack-bot.database")

DB_PATH = "modpack.db"


class Database:
    """Camada de acesso ao banco SQLite. Thread-safe via aiosqlite."""

    def __init__(self, path: str = DB_PATH):
        self.path = path

    async def initialize(self):
        """Cria as tabelas se ainda não existirem."""
        async with aiosqlite.connect(self.path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS modpack_config (
                    guild_id             INTEGER PRIMARY KEY,
                    mc_version           TEXT    NOT NULL,
                    modloader            TEXT    NOT NULL,
                    max_mods_per_user    INTEGER NOT NULL DEFAULT 3,
                    submission_open      INTEGER NOT NULL DEFAULT 0,
                    submission_channel_id INTEGER,
                    created_by           INTEGER,
                    updated_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS mod_submissions (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id      INTEGER NOT NULL,
                    user_id       INTEGER NOT NULL,
                    project_id    TEXT    NOT NULL,
                    project_slug  TEXT    NOT NULL,
                    project_name  TEXT    NOT NULL,
                    project_url   TEXT    NOT NULL,
                    icon_url      TEXT,
                    description   TEXT,
                    submitted_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(guild_id, project_id)
                )
            """)
            await db.commit()
        logger.info("Banco de dados inicializado.")

    # ─────────────────────────── Configuração ────────────────────────────

    async def get_config(self, guild_id: int) -> Optional[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM modpack_config WHERE guild_id = ?", (guild_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def set_config(
        self,
        guild_id: int,
        mc_version: str,
        modloader: str,
        max_mods: int,
        channel_id: int,
        created_by: int,
    ):
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO modpack_config
                    (guild_id, mc_version, modloader, max_mods_per_user,
                     submission_channel_id, created_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(guild_id) DO UPDATE SET
                    mc_version            = excluded.mc_version,
                    modloader             = excluded.modloader,
                    max_mods_per_user     = excluded.max_mods_per_user,
                    submission_channel_id = excluded.submission_channel_id,
                    created_by            = excluded.created_by,
                    updated_at            = CURRENT_TIMESTAMP
                """,
                (guild_id, mc_version, modloader, max_mods, channel_id, created_by),
            )
            await db.commit()

    async def set_submission_status(self, guild_id: int, is_open: bool):
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                UPDATE modpack_config
                SET submission_open = ?, updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ?
                """,
                (1 if is_open else 0, guild_id),
            )
            await db.commit()

    # ─────────────────────────── Submissões ──────────────────────────────

    async def count_user_submissions(self, guild_id: int, user_id: int) -> int:
        async with aiosqlite.connect(self.path) as db:
            async with db.execute(
                "SELECT COUNT(*) FROM mod_submissions WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ) as cur:
                row = await cur.fetchone()
                return row[0] if row else 0

    async def get_submission_by_project(
        self, guild_id: int, project_id: str
    ) -> Optional[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM mod_submissions WHERE guild_id = ? AND project_id = ?",
                (guild_id, project_id),
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def add_submission(
        self,
        guild_id: int,
        user_id: int,
        project_id: str,
        project_slug: str,
        project_name: str,
        project_url: str,
        icon_url: Optional[str],
        description: Optional[str],
    ):
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO mod_submissions
                    (guild_id, user_id, project_id, project_slug,
                     project_name, project_url, icon_url, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    guild_id, user_id, project_id, project_slug,
                    project_name, project_url, icon_url, description,
                ),
            )
            await db.commit()

    async def remove_submission(
        self, guild_id: int, user_id: int, project_id: str
    ) -> bool:
        """Remove uma submissão. Retorna True se algo foi deletado."""
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                """
                DELETE FROM mod_submissions
                WHERE guild_id = ? AND user_id = ? AND project_id = ?
                """,
                (guild_id, user_id, project_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def get_user_submissions(self, guild_id: int, user_id: int) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM mod_submissions
                WHERE guild_id = ? AND user_id = ?
                ORDER BY submitted_at ASC
                """,
                (guild_id, user_id),
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_all_submissions(self, guild_id: int) -> list[dict]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM mod_submissions
                WHERE guild_id = ?
                ORDER BY submitted_at ASC
                """,
                (guild_id,),
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def clear_submissions(self, guild_id: int) -> int:
        """Remove todas as submissões do servidor. Retorna quantas foram removidas."""
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                "DELETE FROM mod_submissions WHERE guild_id = ?", (guild_id,)
            )
            await db.commit()
            return cur.rowcount