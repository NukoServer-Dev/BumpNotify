import datetime
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from cogs.store import JST, NotificationStore, get_guild_schedules


class NotificationStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        self.db_file = root / "db.sqlite3"
        self.data_file = root / "notify_list.json"
        self.config_file = root / "config.json"
        self.store = NotificationStore(
            self.db_file, self.data_file, self.config_file
        )
        self.addAsyncCleanup(self.store.close)

    @staticmethod
    def write_json(path: Path, data: object) -> None:
        path.write_text(json.dumps(data), encoding="utf-8")

    async def test_migrates_existing_json_once(self) -> None:
        bumped_at = datetime.datetime.now(JST) - datetime.timedelta(hours=3)
        self.write_json(
            self.data_file,
            [
                {
                    "notify_date": bumped_at.isoformat(),
                    "bot_id": "302050872383242240",
                    "channel_id": "123",
                    "message_id": "m1",
                },
                {"notify_date": {"invalid": True}},
            ],
        )
        self.write_json(
            self.config_file,
            {"mention_roles": {"100": "200"}, "activity": "b!help"},
        )

        await self.store.connect()

        due = await self.store.get_due_notifications(datetime.datetime.now(JST))
        self.assertEqual([item["message_id"] for item in due], ["m1"])
        self.assertIsNone(due[0]["guild_id"])
        self.assertEqual(await self.store.get_mention_role(100), "200")
        self.assertEqual(await self.store.get_setting("activity"), "b!help")

        await self.store.set_mention_role(100, "999")
        await self.store.close()

        reopened = NotificationStore(self.db_file, self.data_file, self.config_file)
        self.addAsyncCleanup(reopened.close)
        await reopened.connect()

        self.assertEqual(await reopened.get_mention_role(100), "999")
        self.assertEqual(
            len(await reopened.get_notifications_for_guild(100)), 1
        )

    async def test_saves_notifications_to_sqlite(self) -> None:
        await self.store.connect()
        now = datetime.datetime.now(JST)

        self.assertTrue(
            await self.store.add_notification(
                notify_date=now - datetime.timedelta(hours=3),
                bot_id=302050872383242240,
                channel_id=123,
                message_id="m1",
                guild_id=100,
            )
        )
        self.assertFalse(
            await self.store.add_notification(
                notify_date=now,
                bot_id=302050872383242240,
                channel_id=123,
                message_id="m1",
            )
        )
        await self.store.add_notification(
            notify_date=now - datetime.timedelta(minutes=30),
            bot_id=302050872383242240,
            channel_id=123,
            message_id="m2",
        )

        due = await self.store.get_due_notifications(now)
        self.assertEqual([item["message_id"] for item in due], ["m1"])

        await self.store.delete_notifications(["m1"])
        self.assertEqual(await self.store.get_due_notifications(now), [])
        self.assertTrue(await self.store.has_notification("m2"))

    async def test_role_and_setting_writes(self) -> None:
        await self.store.connect()

        await self.store.set_mention_role("100", "200")
        self.assertEqual(await self.store.get_mention_role("100"), "200")
        await self.store.set_mention_role(100, 300)
        self.assertEqual(await self.store.get_mention_role("100"), "300")
        await self.store.set_mention_role(100, None)
        self.assertIsNone(await self.store.get_mention_role(100))

        await self.store.set_setting("activity", "b!help")
        self.assertEqual(await self.store.get_setting("activity"), "b!help")
        await self.store.set_setting("activity", None)
        self.assertIsNone(await self.store.get_setting("activity"))

    async def test_schedule_for_legacy_notification(self) -> None:
        self.write_json(
            self.data_file,
            [
                {
                    "notify_date": (
                        datetime.datetime.now(JST) - datetime.timedelta(minutes=30)
                    ).isoformat(),
                    "bot_id": "302050872383242240",
                    "channel_id": "123",
                    "message_id": "m1",
                }
            ],
        )
        await self.store.connect()

        guild = SimpleNamespace(id=100)
        channel = SimpleNamespace(id=123, guild=guild, mention="#general")
        bot = SimpleNamespace(
            get_channel=lambda channel_id: channel if channel_id == 123 else None
        )

        entries = await get_guild_schedules(bot, self.store, 100)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].bot_name, "Disboard")
        self.assertEqual(entries[0].channel_label, "#general")
        self.assertEqual(await get_guild_schedules(bot, self.store, 999), [])


if __name__ == "__main__":
    unittest.main()
