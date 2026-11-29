import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from discord.ext import commands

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


if __name__ == "__main__":
    unittest.main()
