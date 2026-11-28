import asyncio
import datetime
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import aiofiles
import discord
import dotenv
from discord.ext import commands, tasks

dotenv.load_dotenv()

JST = ZoneInfo("Asia/Tokyo")
DATA_FILE = Path("notify_list.json")
CONFIG_FILE = Path("config.json")
BUMP_INTERVAL = datetime.timedelta(hours=2)

intents = discord.Intents.none()
intents.guilds = True
intents.guild_messages = True
intents.message_content = True

bot = commands.Bot(command_prefix="b!", help_command=None, intents=intents)

BOTS_ID = {
    "disboard": 302050872383242240,
}

NOTIFY_LIST = []
CONFIG = {}
notify_lock = asyncio.Lock()
data_loaded = False


def parse_datetime(value):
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


async def save_notify_list():
    """通知リストを一時ファイル経由で保存し、途中書き込みによる破損を防ぐ。"""
    temp_file = DATA_FILE.with_suffix(DATA_FILE.suffix + ".tmp")
    data = json.dumps(NOTIFY_LIST, ensure_ascii=False, indent=2)

    async with aiofiles.open(temp_file, mode="w", encoding="utf-8") as file:
        await file.write(data)

    os.replace(temp_file, DATA_FILE)


async def load_data():
    global CONFIG, NOTIFY_LIST, data_loaded

    try:
        async with aiofiles.open(CONFIG_FILE, mode="r", encoding="utf-8") as file:
            CONFIG = json.loads(await file.read())
        print("設定をロードしました。")
    except FileNotFoundError:
        CONFIG = {}
        print("config.json が見つからないため、初期設定で起動します。")
    except json.JSONDecodeError:
        CONFIG = {}
        print("config.json のJSON形式が不正です。初期設定で起動します。")

    try:
        async with aiofiles.open(DATA_FILE, mode="r", encoding="utf-8") as file:
            loaded = json.loads(await file.read())

        if not isinstance(loaded, list):
            raise ValueError("通知データはJSON配列である必要があります")

        valid_notifications = []
        for item in loaded:
            try:
                raw_date = item.get("notify_date")
                if isinstance(raw_date, dict):
                    raise ValueError("旧形式の不正な通知データ")

                item["notify_date"] = parse_datetime(raw_date).isoformat()
                item["bot_id"] = str(item["bot_id"])
                item["channel_id"] = str(item["channel_id"])
                valid_notifications.append(item)
            except (KeyError, TypeError, ValueError) as error:
                print(f"不正な通知データをスキップしました: {error}")

        NOTIFY_LIST = valid_notifications
        print(f"{len(NOTIFY_LIST)}件の通知をロードしました。")

    except FileNotFoundError:
        NOTIFY_LIST = []
        print("notify_list.json が見つからないため、新規作成します。")
        await save_notify_list()
    except (json.JSONDecodeError, ValueError):
        NOTIFY_LIST = []
        print("notify_list.json が不正なため、空の通知リストで起動します。")
        await save_notify_list()

    data_loaded = True


async def send_bump_notification(notify):
    channel_id = int(notify["channel_id"])
    channel = bot.get_channel(channel_id)

    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as error:
            print(f"通知先チャンネルを取得できませんでした ({channel_id}): {error}")
            return False

    roles = CONFIG.get("mention_roles", {})
    role_id = roles.get(str(channel.guild.id), "")
    content = f"<@&{role_id}>" if role_id else None

    try:
        await channel.send(
            content=content,
            embed=discord.Embed(
                description="DisboardのBumpが可能です！\n\n</bump:947088344167366698>",
                color=discord.Color.green(),
            ),
        )
        return True
    except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
        print(f"Bump通知の送信に失敗しました ({channel_id}): {error}")
        return False


@tasks.loop(seconds=30)
async def notify_loop():
    now = datetime.datetime.now(JST)

    async with notify_lock:
        due_notifications = []

        for notify in NOTIFY_LIST:
            try:
                notify_date = parse_datetime(notify["notify_date"])
            except (KeyError, TypeError, ValueError):
                continue

            if (
                notify.get("bot_id") == str(BOTS_ID["disboard"])
                and now - notify_date >= BUMP_INTERVAL
            ):
                due_notifications.append(notify)

        sent_notifications = []
        for notify in due_notifications:
            if await send_bump_notification(notify):
                sent_notifications.append(notify)

        if sent_notifications:
            for notify in sent_notifications:
                NOTIFY_LIST.remove(notify)
            await save_notify_list()


@notify_loop.before_loop
async def before_notify_loop():
    await bot.wait_until_ready()


@bot.event
async def setup_hook():
    await load_data()
    if not notify_loop.is_running():
        notify_loop.start()


@bot.event
async def on_ready():
    print(f"ログインしました: {bot.user} (ID: {bot.user.id})")

    activity = CONFIG.get('activity')
    if activity:
        await bot.change_presence(activity=discord.CustomActivity(name=activity))

@bot.command(name="help")
@commands.guild_only()
@commands.cooldown(1, 5, commands.BucketType.guild)
async def help(ctx: commands.Context):
    await ctx.author.send(
        embed=discord.Embed(
            title=f"{bot.user.display_name}の使い方",
            description=f"""> Bot関連
`b!help` このメッセージを表示します。
`b!ping` Botが動いてるかを確認します。

> 通知対応Bot
`Disboard`

> 現在のステータス
通知予定数: {len(NOTIFY_LIST)}個
""", color=discord.Color.blue()
        )
    )
    await ctx.message.add_reaction("🚀")

@bot.command(name="ping")
async def ping(ctx: commands.Context):
    await ctx.send("Pong!")

@bot.event
async def on_message(message: discord.Message):
    if not message.author.bot:
        await bot.process_commands(message)
        return

    if message.author.id != BOTS_ID["disboard"]:
        return

    if not message.embeds:
        return

    description = message.embeds[0].description or ""
    if "表示順をアップしたよ" not in description:
        return

    async with notify_lock:
        message_id = str(message.id)
        if any(item.get("message_id") == message_id for item in NOTIFY_LIST):
            return

        await message.channel.send(
            embed=discord.Embed(
                description="DisboardのBumpを検出しました。\n2時間後に通知します。",
                color=message.embeds[0].color or discord.Color.blurple(),
            )
        )

        NOTIFY_LIST.append(
            {
                "notify_date": datetime.datetime.now(JST).isoformat(),
                "bot_id": str(BOTS_ID["disboard"]),
                "channel_id": str(message.channel.id),
                "message_id": message_id,
            }
        )
        await save_notify_list()


token = os.environ.get("DISCORD_TOKEN")
if not token:
    raise RuntimeError("環境変数 DISCORD_TOKEN が設定されていません。")

bot.run(token)