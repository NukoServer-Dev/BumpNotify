import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from discord.ext import commands

from cogs.general import GeneralCog
from cogs.notifications import NotificationCog
from cogs.store import NotificationStore


class RoleCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        self.store = NotificationStore(
            root / "db.sqlite3", root / "notify_list.json", root / "config.json"
        )
        await self.store.connect()
        self.addAsyncCleanup(self.store.close)

        self.cog = NotificationCog(SimpleNamespace(store=self.store))
        self.ctx = SimpleNamespace(
            guild=SimpleNamespace(id=100), send=AsyncMock()
        )

    async def test_set_role(self) -> None:
        role = SimpleNamespace(id=200, mention="<@&200>")
        with patch.object(
            commands.RoleConverter, "convert", new=AsyncMock(return_value=role)
        ):
            await NotificationCog.role.callback(self.cog, self.ctx, value="200")

        self.assertEqual(await self.store.get_mention_role(100), "200")
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("設定しました", embed.description)

    async def test_show_current_role(self) -> None:
        await self.store.set_mention_role(100, 200)

        await NotificationCog.role.callback(self.cog, self.ctx, value=None)

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("<@&200>", embed.description)

    async def test_clear_role(self) -> None:
        await self.store.set_mention_role(100, 200)

        await NotificationCog.role.callback(self.cog, self.ctx, value="clear")

        self.assertIsNone(await self.store.get_mention_role(100))
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("解除しました", embed.description)

    async def test_invalid_role(self) -> None:
        with patch.object(
            commands.RoleConverter,
            "convert",
            new=AsyncMock(side_effect=commands.RoleNotFound("unknown")),
        ):
            await NotificationCog.role.callback(self.cog, self.ctx, value="unknown")

        self.assertIsNone(await self.store.get_mention_role(100))
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("特定できませんでした", embed.description)


class ActivityCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        store = NotificationStore(
            root / "db.sqlite3", root / "notify_list.json", root / "config.json"
        )
        await store.connect()
        self.addAsyncCleanup(store.close)

        self.bot = SimpleNamespace(
            store=store,
            change_presence=AsyncMock(),
            is_owner=AsyncMock(return_value=True),
        )
        self.cog = GeneralCog(self.bot)
        self.ctx = SimpleNamespace(
            bot=self.bot,
            author=SimpleNamespace(id=1),
            send=AsyncMock(),
        )

    async def test_set_activity(self) -> None:
        await GeneralCog.activity.callback(self.cog, self.ctx, value="b!help")

        self.assertEqual(await self.bot.store.get_setting("activity"), "b!help")
        activity = self.bot.change_presence.await_args.kwargs["activity"]
        self.assertEqual(activity.name, "b!help")

    async def test_show_current_activity(self) -> None:
        await self.bot.store.set_setting("activity", "b!help")

        await GeneralCog.activity.callback(self.cog, self.ctx, value=None)

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("b!help", embed.description)

    async def test_clear_activity(self) -> None:
        await self.bot.store.set_setting("activity", "b!help")

        await GeneralCog.activity.callback(self.cog, self.ctx, value="clear")

        self.assertIsNone(await self.bot.store.get_setting("activity"))
        self.assertIsNone(self.bot.change_presence.await_args.kwargs["activity"])

    async def test_owner_only_check(self) -> None:
        check = GeneralCog.activity.checks[0]

        self.assertTrue(await check(self.ctx))

        self.bot.is_owner.return_value = False
        with self.assertRaises(commands.NotOwner):
            await check(self.ctx)


if __name__ == "__main__":
    unittest.main()
