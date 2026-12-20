import asyncio
import runpy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


class Cog:
    def __init__(self, bot):
        self.bot = bot

    @staticmethod
    def listener():
        return lambda fn: fn

    command = listener


# Load only the listener's dependencies, without opening the real database.
with patch.dict("sys.modules", {
    "fluxer": SimpleNamespace(Cog=Cog, Bot=object, Message=object),
    "util.admin": Mock(),
    "util.database": Mock(),
    "util.embed": SimpleNamespace(make_embed=str),
}):
    anon = runpy.run_path("cogs/anon.py")


class AnonDM(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild = Mock(fetch_member=AsyncMock(return_value=object()))
        self.cog = anon["Anon"](Mock(fetch_guild=AsyncMock(return_value=self.guild)))
        self.post = self.cog._post_anon = AsyncMock(return_value=True)
        self.channels = [dict(guild_id=1, channel_id=11), dict(guild_id=2, channel_id=22)]
        anon["get_all_anon_channels"].side_effect = lambda: self.channels

    async def dm(self, text, user=7, error=None):
        reply = AsyncMock(side_effect=error)
        await self.cog.on_message(SimpleNamespace(
            guild_id=None, author=SimpleNamespace(id=user, bot=False),
            content=text, reply=reply,
        ))
        return reply

    async def test_single_server(self):
        self.channels.pop()
        await self.dm("  hello  ")
        self.post.assert_awaited_once_with(11, "hello")
        self.assertFalse(self.cog._pending)

    async def test_original_order_retry_and_user_isolation(self):
        await self.dm("first")
        await self.dm("second", user=8)
        for invalid in ("0", "3", "oops", "!help"):
            await self.dm(invalid)
        self.post.assert_not_awaited()
        self.channels.reverse()
        await self.dm("2")
        self.post.assert_awaited_once_with(22, "first")
        self.assertEqual(list(self.cog._pending), [8])
        await self.dm("cancel", user=8)
        self.assertFalse(self.cog._pending)

    async def test_membership_revoked(self):
        await self.dm("secret")
        self.guild.fetch_member.side_effect = [object(), None]
        await self.dm("2")
        self.post.assert_not_awaited()
        self.assertFalse(self.cog._pending)

    async def test_channel_changed(self):
        await self.dm("secret")
        self.channels[0] = dict(guild_id=1, channel_id=33)
        await self.dm("1")
        self.post.assert_not_awaited()
        self.assertFalse(self.cog._pending)

    async def expire_picker(self):
        with patch.dict(self.cog.on_message.__globals__, PICK_TIMEOUT=0):
            await self.dm("secret")
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        self.assertFalse(self.cog._pending)

    async def test_timeout_without_another_dm(self):
        await self.expire_picker()
        self.post.assert_not_awaited()

    async def test_failed_prompt_and_failed_post(self):
        with self.assertRaises(RuntimeError):
            await self.dm("secret", error=RuntimeError)
        self.assertFalse(self.cog._pending)
        await self.dm("new")
        self.post.return_value = False
        reply = await self.dm("1")
        self.assertIn("Failed", reply.await_args.kwargs["embed"])
        self.assertFalse(self.cog._pending)

    async def test_late_reply_after_losing_a_server(self):
        await self.expire_picker()
        self.channels.pop()
        reply = await self.dm("2")
        self.post.assert_not_awaited()
        self.assertIn("expired", reply.await_args.kwargs["embed"])
        await self.dm("2")
        self.post.assert_awaited_once_with(11, "2")

    async def test_expired_picker_allows_fresh_text_and_other_users(self):
        await self.expire_picker()
        self.channels.pop()
        await self.dm("1", user=8)
        self.post.assert_awaited_once_with(11, "1")
        await self.dm("fresh")
        self.post.assert_awaited_with(11, "fresh")
