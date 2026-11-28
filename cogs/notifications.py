import datetime
from typing import Any

import discord
from discord.ext import commands, tasks

from .store import (
    BOTS_ID,
    BUMP_INTERVAL,
    JST,
    NotificationStore,
    get_guild_schedules,
    parse_datetime,
)


class NotificationCog(commands.Cog, name="Notifications"):
    """Bumpの検出・通知と予定時刻の表示を担当するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store: NotificationStore = bot.store

    async def cog_load(self) -> None:
        await self.store.load()
        self.notify_loop.start()

    async def cog_unload(self) -> None:
        self.notify_loop.cancel()

    @tasks.loop(seconds=30)
    async def notify_loop(self) -> None:
        now = datetime.datetime.now(JST)

        async with self.store.lock:
            due_notifications = []
            for notify in self.store.notifications:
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
                if await self.send_bump_notification(notify):
                    sent_notifications.append(notify)

            for notify in sent_notifications:
                self.store.notifications.remove(notify)

            if sent_notifications:
                await self.store.save()

    @notify_loop.before_loop
    async def before_notify_loop(self) -> None:
        await self.bot.wait_until_ready()

    async def send_bump_notification(self, notify: dict[str, Any]) -> bool:
        channel_id = int(notify["channel_id"])
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except discord.HTTPException as error:
                print(f"通知先チャンネルを取得できませんでした ({channel_id}): {error}")
                return False

        roles = self.store.config.get("mention_roles", {})
        guild = getattr(channel, "guild", None)
        role_id = roles.get(str(guild.id), "") if guild is not None else ""
        content = f"<@&{role_id}>" if role_id else None

        try:
            await channel.send(
                content=content,
                embed=discord.Embed(
                    title="DisboardのBumpが可能です！",
                    description="</bump:947088344167366698>",
                    color=discord.Color.green(),
                ),
            )
            return True
        except discord.HTTPException as error:
            print(f"Bump通知の送信に失敗しました ({channel_id}): {error}")
            return False

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.id != BOTS_ID["disboard"]:
            return
        if not message.embeds:
            return

        embed = message.embeds[0]
        if "表示順をアップしたよ" not in (embed.description or ""):
            return

        async with self.store.lock:
            message_id = str(message.id)
            if any(
                item.get("message_id") == message_id
                for item in self.store.notifications
            ):
                return

            await message.channel.send(
                embed=discord.Embed(
                    description="DisboardのBumpを検出しました。\n2時間後に通知します。",
                    color=embed.color or discord.Color.blurple(),
                )
            )

            notify: dict[str, Any] = {
                "notify_date": datetime.datetime.now(JST).isoformat(),
                "bot_id": str(BOTS_ID["disboard"]),
                "channel_id": str(message.channel.id),
                "message_id": message_id,
            }
            if message.guild is not None:
                notify["guild_id"] = str(message.guild.id)

            self.store.notifications.append(notify)
            await self.store.save()

    @commands.command(name="schedule", aliases=["notify"])
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.guild)
    async def schedule(self, ctx: commands.Context) -> None:
        await ctx.message.add_reaction("🚀")

        entries = await get_guild_schedules(self.bot, self.store, ctx.guild.id)

        if not entries:
            await ctx.send(
                embed=discord.Embed(
                    title=f"{ctx.guild.name} の通知予定時刻",
                    description="このサーバーには通知予定がありません。",
                    color=discord.Color.blue(),
                )
            )
            return

        now = datetime.datetime.now(JST)
        lines = []
        for entry in entries:
            remaining = entry.due_at - now
            if remaining.total_seconds() <= 0:
                wait = "まもなく通知"
            else:
                total_seconds = int(remaining.total_seconds())
                hours, remainder = divmod(total_seconds, 3600)
                minutes = remainder // 60
                wait = f"残り {hours}時間{minutes}分"

            lines.append(
                f"• {entry.bot_name} — {entry.due_at:%Y/%m/%d %H:%M} JST "
                f"({entry.channel_label}) / {wait}"
            )

        await ctx.send(
            embed=discord.Embed(
                title=f"{ctx.guild.name} の通知予定時刻",
                description="\n".join(lines),
                color=discord.Color.blue(),
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(NotificationCog(bot))
