import discord
from discord.ext import commands

from .store import get_guild_schedules


class GeneralCog(commands.Cog, name="General"):
    """一般コマンドとBotステータスを担当するCog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        print(f"ログインしました: {self.bot.user} (ID: {self.bot.user.id})")

        activity = await self.bot.store.get_setting("activity")
        if activity:
            await self.bot.change_presence(activity=discord.CustomActivity(name=activity))

    @commands.command(name="help")
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.guild)
    async def help(self, ctx: commands.Context) -> None:
        schedules = await get_guild_schedules(self.bot, self.bot.store, ctx.guild.id)

        await ctx.send(
            embed=discord.Embed(
                title=f"{self.bot.user.display_name}の使い方",
                description=f"""> Bot関連
`b!help` このメッセージを表示します。
`b!ping` Botが動いてるかを確認します。
`b!schedule` このサーバーの通知予定時刻を表示します。

> 設定コマンド
`b!role <ロール>` 通知でメンションするロールを設定します。
`b!role clear` 通知ロールの設定を解除します。

> Botオーナー専用
`b!activity <テキスト>` Botのアクティビティを設定します。

> 通知対応Bot
`Disboard`

> 現在のステータス
このサーバーの通知予定数: {len(schedules)}個
""",
                color=discord.Color.blue(),
            )
        )
        await ctx.message.add_reaction("🚀")

    @commands.command(name="ping")
    async def ping(self, ctx: commands.Context) -> None:
        await ctx.send("Pong!")

        await ctx.message.add_reaction("🚀")

    @commands.command(name="activity", aliases=["setactivity"])
    @commands.is_owner()
    async def activity(
        self, ctx: commands.Context, *, value: str | None = None
    ) -> None:
        await ctx.message.add_reaction("🚀")
        
        """Botのアクティビティを設定する（オーナー専用）。"""
        if value is None or not value.strip():
            current = await self.bot.store.get_setting("activity")
            description = (
                f"現在のアクティビティ: `{current}`"
                if current
                else "アクティビティは未設定です。"
            )
            await ctx.send(
                embed=discord.Embed(
                    title="アクティビティの設定",
                    description=description,
                    color=discord.Color.blue(),
                )
            )
            return

        argument = value.strip()
        if argument.lower() in {"clear", "remove", "off", "unset", "解除", "なし"}:
            await self.bot.store.set_setting("activity", None)
            await self.bot.change_presence(activity=None)
            await ctx.send(
                embed=discord.Embed(
                    title="アクティビティの設定",
                    description="アクティビティを解除しました。",
                    color=discord.Color.green(),
                )
            )
            return

        if len(argument) > 128:
            await ctx.send(
                embed=discord.Embed(
                    title="アクティビティの設定",
                    description="アクティビティは128文字以内で指定してください。",
                    color=discord.Color.orange(),
                )
            )
            return

        await self.bot.store.set_setting("activity", argument)
        await self.bot.change_presence(activity=discord.CustomActivity(name=argument))
        await ctx.send(
            embed=discord.Embed(
                title="アクティビティの設定",
                description=f"アクティビティを `{argument}` に設定しました。",
                color=discord.Color.green(),
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GeneralCog(bot))
