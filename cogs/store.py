from __future__ import annotations

import asyncio
import datetime
import json
from pathlib import Path
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

import aiosqlite
import discord

JST = ZoneInfo("Asia/Tokyo")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_FILE = PROJECT_ROOT / "db.sqlite3"
DATA_FILE = PROJECT_ROOT / "notify_list.json"
CONFIG_FILE = PROJECT_ROOT / "config.json"
BUMP_INTERVAL = datetime.timedelta(hours=2)
BOTS_ID = {"disboard": 302050872383242240}
BOT_NAMES = {str(bot_id): name.title() for name, bot_id in BOTS_ID.items()}
MIGRATED_KEY = "legacy_json_migrated"

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    message_id TEXT PRIMARY KEY,
    notify_date TEXT NOT NULL,
    notify_at REAL NOT NULL,
    bot_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    guild_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_due
    ON notifications (bot_id, notify_at);
CREATE TABLE IF NOT EXISTS role_settings (
    guild_id TEXT PRIMARY KEY,
    role_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

NOTIFICATION_COLUMNS = (
    "message_id",
    "notify_date",
    "notify_at",
    "bot_id",
    "channel_id",
    "guild_id",
)
NOTIFICATION_COLUMNS_SQL = ", ".join(NOTIFICATION_COLUMNS)


def parse_datetime(value: Any) -> datetime.datetime:
    """日時をJST付きdatetimeに変換する。"""
    if isinstance(value, datetime.datetime):
        result = value
    elif isinstance(value, str):
        result = datetime.datetime.fromisoformat(value)
    else:
        raise ValueError("日時の形式が不正です")

    if result.tzinfo is None:
        result = result.replace(tzinfo=JST)

    return result.astimezone(JST)


class ScheduleEntry(NamedTuple):
    bot_name: str
    due_at: datetime.datetime
    channel_label: str


class NotificationStore:
    """通知と設定を非同期SQLiteで一元管理する。"""

    def __init__(
        self,
        db_file: Path = DB_FILE,
        data_file: Path = DATA_FILE,
        config_file: Path = CONFIG_FILE,
    ) -> None:
        self.db_file = Path(db_file)
        self.data_file = Path(data_file)
        self.config_file = Path(config_file)
        self.db: aiosqlite.Connection | None = None
        self.lock = asyncio.Lock()

    def _connection(self) -> aiosqlite.Connection:
        if self.db is None:
            raise RuntimeError(
                "データベースに接続されていません。先に connect() を呼び出してください。"
            )
        return self.db

    async def connect(self) -> None:
        """DBを開き、スキーマ作成と既存JSONの移行を行う。"""
        if self.db is not None:
            return

        self.db_file.parent.mkdir(parents=True, exist_ok=True)
        db = await aiosqlite.connect(self.db_file)
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA busy_timeout=5000")
        await db.executescript(SCHEMA)
        await db.commit()

        self.db = db
        try:
            await self._migrate_legacy_json(db)
        except Exception:
            self.db = None
            await db.close()
            raise

    async def load(self) -> None:
        """旧API互換の別名。"""
        await self.connect()

    async def close(self) -> None:
        if self.db is None:
            return

        async with self.lock:
            db, self.db = self.db, None
            await db.close()

    @staticmethod
    async def _read_json(path: Path) -> Any | None:
        try:
            text = await asyncio.to_thread(path.read_text, encoding="utf-8")
        except FileNotFoundError:
            return None

        try:
            return json.loads(text)
        except json.JSONDecodeError as error:
            print(f"{path.name} のJSON形式が不正なため、移行をスキップします: {error}")
            return None

    @staticmethod
    def _normalize_notification(item: Any) -> dict[str, Any] | None:
        try:
            raw_date = item.get("notify_date")
            if isinstance(raw_date, dict):
                raise ValueError("旧形式の不正な通知データ")

            message_id = item.get("message_id")
            if message_id is None:
                raise ValueError("message_id がありません")

            notify_date = parse_datetime(raw_date)
            return {
                "message_id": str(message_id),
                "notify_date": notify_date.isoformat(),
                "notify_at": notify_date.timestamp(),
                "bot_id": str(item["bot_id"]),
                "channel_id": str(item["channel_id"]),
                "guild_id": (
                    None if item.get("guild_id") is None else str(item["guild_id"])
                ),
            }
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            print(f"不正な通知データをスキップしました: {error}")
            return None

    async def _migrate_legacy_json(self, db: aiosqlite.Connection) -> None:
        cursor = await db.execute(
            "SELECT value FROM meta WHERE key = ?", (MIGRATED_KEY,)
        )
        migrated = await cursor.fetchone()
        await cursor.close()
        if migrated is not None:
            return

        notification_count = 0
        role_count = 0
        setting_count = 0

        loaded = await self._read_json(self.data_file)
        if isinstance(loaded, list):
            rows = []
            for item in loaded:
                normalized = self._normalize_notification(item)
                if normalized is not None:
                    rows.append(
                        tuple(normalized[column] for column in NOTIFICATION_COLUMNS)
                    )

            if rows:
                cursor = await db.executemany(
                    "INSERT OR IGNORE INTO notifications "
                    f"({NOTIFICATION_COLUMNS_SQL}) VALUES (?, ?, ?, ?, ?, ?)",
                    rows,
                )
                notification_count = max(cursor.rowcount, 0)
                await cursor.close()

        config = await self._read_json(self.config_file)
        if isinstance(config, dict):
            roles = config.get("mention_roles", {})
            if isinstance(roles, dict):
                role_rows = [
                    (str(guild_id), str(role_id))
                    for guild_id, role_id in roles.items()
                    if guild_id is not None and role_id
                ]
                if role_rows:
                    cursor = await db.executemany(
                        "INSERT OR REPLACE INTO role_settings (guild_id, role_id) "
                        "VALUES (?, ?)",
                        role_rows,
                    )
                    role_count = len(role_rows)
                    await cursor.close()

            for key, value in config.items():
                if key == "mention_roles" or value is None or isinstance(
                    value, (dict, list)
                ):
                    continue
                await db.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (str(key), str(value)),
                )
                setting_count += 1

        await db.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (MIGRATED_KEY, "1"),
        )
        await db.commit()
        print(
            f"JSONからSQLiteへ移行しました: 通知{notification_count}件 / "
            f"ロール設定{role_count}件 / その他設定{setting_count}件"
        )

    async def has_notification(self, message_id: int | str) -> bool:
        db = self._connection()
        cursor = await db.execute(
            "SELECT 1 FROM notifications WHERE message_id = ?", (str(message_id),)
        )
        found = await cursor.fetchone() is not None
        await cursor.close()
        return found

    async def add_notification(
        self,
        *,
        notify_date: datetime.datetime,
        bot_id: int | str,
        channel_id: int | str,
        message_id: int | str,
        guild_id: int | str | None = None,
    ) -> bool:
        """通知を保存する。message_id が重複する場合は保存せず False を返す。"""
        db = self._connection()
        when = parse_datetime(notify_date)
        cursor = await db.execute(
            "INSERT OR IGNORE INTO notifications "
            f"({NOTIFICATION_COLUMNS_SQL}) VALUES (?, ?, ?, ?, ?, ?)",
            (
                str(message_id),
                when.isoformat(),
                when.timestamp(),
                str(bot_id),
                str(channel_id),
                None if guild_id is None else str(guild_id),
            ),
        )
        inserted = cursor.rowcount > 0
        await cursor.close()
        await db.commit()
        return inserted

    async def get_due_notifications(
        self,
        now: datetime.datetime,
        bot_id: int | str = BOTS_ID["disboard"],
        interval: datetime.timedelta = BUMP_INTERVAL,
    ) -> list[dict[str, Any]]:
        """指定時刻までに通知時刻が到来した行を返す。"""
        db = self._connection()
        cutoff = (parse_datetime(now) - interval).timestamp()
        cursor = await db.execute(
            f"SELECT {NOTIFICATION_COLUMNS_SQL} FROM notifications "
            "WHERE bot_id = ? AND notify_at <= ? ORDER BY notify_at",
            (str(bot_id), cutoff),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [dict(row) for row in rows]

    async def delete_notifications(self, message_ids: list[str]) -> None:
        if not message_ids:
            return

        db = self._connection()
        await db.executemany(
            "DELETE FROM notifications WHERE message_id = ?",
            [(str(message_id),) for message_id in message_ids],
        )
        await db.commit()

    async def get_notifications_for_guild(
        self, guild_id: int | str
    ) -> list[dict[str, Any]]:
        """サーバーの通知を返す。旧データの guild_id なし行も対象にする。"""
        db = self._connection()
        cursor = await db.execute(
            f"SELECT {NOTIFICATION_COLUMNS_SQL} FROM notifications "
            "WHERE guild_id = ? OR guild_id IS NULL ORDER BY notify_at",
            (str(guild_id),),
        )
        rows = await cursor.fetchall()
        await cursor.close()
        return [dict(row) for row in rows]

    async def get_mention_role(self, guild_id: int | str) -> str | None:
        db = self._connection()
        cursor = await db.execute(
            "SELECT role_id FROM role_settings WHERE guild_id = ?", (str(guild_id),)
        )
        row = await cursor.fetchone()
        await cursor.close()
        return str(row["role_id"]) if row is not None else None

    async def set_mention_role(
        self, guild_id: int | str, role_id: str | None
    ) -> None:
        """ロール設定を保存する。role_id が空なら削除する。"""
        db = self._connection()
        if role_id:
            await db.execute(
                "INSERT INTO role_settings (guild_id, role_id) VALUES (?, ?) "
                "ON CONFLICT(guild_id) DO UPDATE SET role_id = excluded.role_id",
                (str(guild_id), str(role_id)),
            )
        else:
            await db.execute(
                "DELETE FROM role_settings WHERE guild_id = ?", (str(guild_id),)
            )
        await db.commit()

    async def get_setting(self, key: str) -> str | None:
        db = self._connection()
        cursor = await db.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        await cursor.close()
        return str(row["value"]) if row is not None else None

    async def set_setting(self, key: str, value: str | None) -> None:
        """一般設定を保存する。value が空なら削除する。"""
        db = self._connection()
        if value:
            await db.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
        else:
            await db.execute("DELETE FROM settings WHERE key = ?", (key,))
        await db.commit()


async def _guild_matches(
    bot: Any, notify: dict[str, Any], guild_id: int
) -> bool:
    """通知が指定サーバーのものか判定する。旧データはチャンネルから解決する。"""
    stored_guild_id = notify.get("guild_id")
    if stored_guild_id is not None:
        return str(stored_guild_id) == str(guild_id)

    try:
        channel_id = int(notify["channel_id"])
    except (KeyError, TypeError, ValueError):
        return False

    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except discord.HTTPException:
            return False

    guild = getattr(channel, "guild", None)
    return guild is not None and guild.id == guild_id


async def get_guild_schedules(
    bot: Any, store: NotificationStore, guild_id: int
) -> list[ScheduleEntry]:
    """指定サーバーの通知予定を通知時刻順に返す。"""
    notifications = await store.get_notifications_for_guild(guild_id)

    schedules: list[ScheduleEntry] = []
    for notify in notifications:
        bot_id = str(notify.get("bot_id", ""))
        if bot_id not in BOT_NAMES:
            continue
        if not await _guild_matches(bot, notify, guild_id):
            continue

        try:
            due_at = datetime.datetime.fromtimestamp(
                float(notify["notify_at"]), JST
            ) + BUMP_INTERVAL
            channel_id = int(notify["channel_id"])
        except (KeyError, TypeError, ValueError):
            continue

        channel = bot.get_channel(channel_id)
        channel_label = getattr(channel, "mention", None) or f"<#{channel_id}>"
        schedules.append(ScheduleEntry(BOT_NAMES[bot_id], due_at, channel_label))

    return sorted(schedules, key=lambda entry: entry.due_at)
