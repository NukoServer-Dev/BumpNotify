from __future__ import annotations

import asyncio
import datetime
import json
import os
from pathlib import Path
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

import aiofiles
import discord

JST = ZoneInfo("Asia/Tokyo")
DATA_FILE = Path("notify_list.json")
CONFIG_FILE = Path("config.json")
BUMP_INTERVAL = datetime.timedelta(hours=2)
BOTS_ID = {"disboard": 302050872383242240}
BOT_NAMES = {str(bot_id): name.title() for name, bot_id in BOTS_ID.items()}


def parse_datetime(value: Any) -> datetime.datetime:
    """JSON内の日時をJST付きdatetimeに変換する。"""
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
    """設定と通知データを一元管理する。"""

    def __init__(
        self,
        data_file: Path = DATA_FILE,
        config_file: Path = CONFIG_FILE,
    ) -> None:
        self.data_file = Path(data_file)
        self.config_file = Path(config_file)
        self.config: dict[str, Any] = {}
        self.notifications: list[dict[str, Any]] = []
        self.lock = asyncio.Lock()

    async def save(self) -> None:
        """通知リストを一時ファイル経由で保存し、途中書き込みによる破損を防ぐ。"""
        temp_file = self.data_file.with_suffix(self.data_file.suffix + ".tmp")
        data = json.dumps(self.notifications, ensure_ascii=False, indent=2)

        async with aiofiles.open(temp_file, mode="w", encoding="utf-8") as file:
            await file.write(data)

        os.replace(temp_file, self.data_file)

    async def load(self) -> None:
        try:
            async with aiofiles.open(
                self.config_file, mode="r", encoding="utf-8"
            ) as file:
                self.config = json.loads(await file.read())
            print("設定をロードしました。")
        except FileNotFoundError:
            self.config = {}
            print("config.json が見つからないため、初期設定で起動します。")
        except json.JSONDecodeError:
            self.config = {}
            print("config.json のJSON形式が不正です。初期設定で起動します。")

        try:
            async with aiofiles.open(
                self.data_file, mode="r", encoding="utf-8"
            ) as file:
                loaded = json.loads(await file.read())

            if not isinstance(loaded, list):
                raise ValueError("通知データはJSON配列である必要があります")

            valid_notifications = []
            for item in loaded:
                try:
                    raw_date = item.get("notify_date")
                    if isinstance(raw_date, dict):
                        raise ValueError("旧形式の不正な通知データ")

                    normalized = dict(item)
                    normalized["notify_date"] = parse_datetime(raw_date).isoformat()
                    normalized["bot_id"] = str(normalized["bot_id"])
                    normalized["channel_id"] = str(normalized["channel_id"])
                    if normalized.get("guild_id") is not None:
                        normalized["guild_id"] = str(normalized["guild_id"])
                    if normalized.get("message_id") is not None:
                        normalized["message_id"] = str(normalized["message_id"])
                    valid_notifications.append(normalized)
                except (AttributeError, KeyError, TypeError, ValueError) as error:
                    print(f"不正な通知データをスキップしました: {error}")

            self.notifications = valid_notifications
            print(f"{len(self.notifications)}件の通知をロードしました。")

        except FileNotFoundError:
            self.notifications = []
            print("notify_list.json が見つからないため、新規作成します。")
            await self.save()
        except (json.JSONDecodeError, ValueError):
            self.notifications = []
            print("notify_list.json が不正なため、空の通知リストで起動します。")
            await self.save()


async def _guild_matches(bot: Any, notify: dict[str, Any], guild_id: int) -> bool:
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
    async with store.lock:
        notifications = list(store.notifications)

    schedules: list[ScheduleEntry] = []
    for notify in notifications:
        bot_id = str(notify.get("bot_id", ""))
        if bot_id not in BOT_NAMES:
            continue
        if not await _guild_matches(bot, notify, guild_id):
            continue

        try:
            due_at = parse_datetime(notify["notify_date"]) + BUMP_INTERVAL
            channel_id = int(notify["channel_id"])
        except (KeyError, TypeError, ValueError):
            continue

        channel = bot.get_channel(channel_id)
        channel_label = getattr(channel, "mention", None) or f"<#{channel_id}>"
        schedules.append(ScheduleEntry(BOT_NAMES[bot_id], due_at, channel_label))

    return sorted(schedules, key=lambda entry: entry.due_at)
