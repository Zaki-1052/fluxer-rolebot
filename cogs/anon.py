# cogs/anon.py
import asyncio
import random
import logging

import fluxer
from fluxer import Cog

from util.admin import is_admin
from util.database import (
    delete_anon_channel,
    get_all_anon_channels,
    get_anon_channel,
    set_anon_channel,
)
from util.embed import make_embed

logger = logging.getLogger(__name__)

ANON_PREFIX = "/anon "
PICK_TIMEOUT = 60


def make_anon_id() -> str:
    return f"anon{random.randint(100000, 999999)}"


class Anon(Cog):
    def __init__(self, bot: fluxer.Bot):
        super().__init__(bot)
        self._webhook_cache: dict[int, dict] = {}
        self._pending: dict[int, tuple[str, dict[str, dict], asyncio.TimerHandle]] = {}
        self._expired: set[int] = set()

    def _expire_picker(self, user_id: int):
        # Keep only the user ID until their next DM, never the message or choices.
        _, _, timer = self._pending.pop(user_id)
        timer.cancel()
        self._expired.add(user_id)

    async def _get_or_create_webhook(self, channel_id: int) -> dict | None:
        if channel_id in self._webhook_cache:
            return self._webhook_cache[channel_id]
        if self.bot._http is None:
            return None
        try:
            existing = await self.bot._http.get_channel_webhooks(channel_id)
            for wh in existing:
                if wh.get("user", {}).get("id") == str(getattr(self.bot.user, "id", None)):
                    self._webhook_cache[channel_id] = wh
                    return wh
            wh = await self.bot._http.create_webhook(channel_id, name="Anonymous")
            self._webhook_cache[channel_id] = wh
            return wh
        except Exception as e:
            logger.error(f"Failed to get or create webhook for channel {channel_id}: {e}")
            return None

    async def _post_anon(self, channel_id: int, text: str) -> bool:
        if self.bot._http is None:
            return False
        webhook = await self._get_or_create_webhook(channel_id)
        if webhook is None:
            return False
        token = webhook.get("token")
        if token is None:
            return False
        try:
            await self.bot._http.execute_webhook(
                webhook["id"],
                token,
                content=text,
                username=make_anon_id(),
            )
            return True
        except Exception as e:
            logger.error(f"Failed to execute anon webhook: {e}")
            return False

    async def _find_anon_guilds_for_user(self, user_id: int) -> list[dict]:
        """Find all guilds where this user is a member and an anon channel is configured."""
        all_anon = get_all_anon_channels()
        matches = []
        for entry in all_anon:
            guild_id = entry["guild_id"]
            try:
                guild = await self.bot.fetch_guild(str(guild_id))
                if guild is None:
                    continue
                member = await guild.fetch_member(user_id)
                if member is not None:
                    matches.append(entry)
            except Exception:
                continue
        return matches

    @Cog.listener()
    async def on_message(self, ctx: fluxer.Message):
        if ctx.author.bot:
            return
        if self.bot._http is None:
            return

        # --- In-channel /anon path ---
        if ctx.guild_id is not None and ctx.content.startswith(ANON_PREFIX):
            anon_channel_id = get_anon_channel(ctx.guild_id)
            if anon_channel_id is None or ctx.channel_id != anon_channel_id:
                return

            text = ctx.content[len(ANON_PREFIX):].strip()
            if not text:
                return

            try:
                await self.bot._http.delete_message(ctx.channel_id, ctx.id)
            except Exception as e:
                logger.error(f"Failed to delete original anon message: {e}")
                return

            if not await self._post_anon(anon_channel_id, text):
                logger.error("Failed to post anonymous message via webhook")
            return

        # --- DM path ---
        if ctx.guild_id is None:
            text = ctx.content.strip()
            if not text:
                return
            if text.startswith("!"):
                return

            user_id = ctx.author.id
            pending = self._pending.get(user_id)
            if pending and asyncio.get_running_loop().time() >= pending[2].when():
                self._expire_picker(user_id)
                pending = None

            if user_id in self._expired:
                self._expired.remove(user_id)
                if text.isdecimal() or text.lower() == "cancel":
                    await ctx.reply(embed=make_embed("Selection expired. Nothing posted. Send your message again."))
                    return

            if pending:
                original, choices, timer = pending
                if text.lower() != "cancel" and text not in choices:
                    await ctx.reply(embed=make_embed("Reply with a listed number or cancel."))
                    return

                # Consume before awaiting membership checks or posting.
                del self._pending[user_id]
                timer.cancel()
                if text.lower() == "cancel":
                    await ctx.reply(embed=make_embed("Cancelled."))
                    return

                selected = choices[text]
                if selected not in await self._find_anon_guilds_for_user(user_id):
                    await ctx.reply(embed=make_embed("That destination is no longer available. Nothing posted."))
                    return
                matches = [selected]
                text = original
            else:
                matches = await self._find_anon_guilds_for_user(user_id)
                if user_id in self._pending:
                    await ctx.reply(embed=make_embed("Finish the previous selection first."))
                    return

            if not matches:
                await ctx.reply(embed=make_embed(
                    "You're not in any server that has an anonymous channel set up."
                ))
                return

            if len(matches) == 1:
                channel_id = matches[0]["channel_id"]
                if await self._post_anon(channel_id, text):
                    await ctx.reply(embed=make_embed("Posted anonymously."))
                else:
                    await ctx.reply(embed=make_embed("Failed to post. The anon channel may be misconfigured."))
                return

            choices = {str(i): entry for i, entry in enumerate(matches, 1)}
            lines = [f"Reply with a number or cancel within {PICK_TIMEOUT} seconds:\n"]
            for i, entry in choices.items():
                lines.append(f"{i}. <#{entry['channel_id']}> (server `{entry['guild_id']}`)")
            timer = asyncio.get_running_loop().call_later(PICK_TIMEOUT, self._expire_picker, user_id)
            self._pending[user_id] = request = (text, choices, timer)
            try:
                await ctx.reply(embed=make_embed("\n".join(lines)))
            except (Exception, asyncio.CancelledError):
                timer.cancel()
                if self._pending.get(user_id) is request:
                    del self._pending[user_id]
                raise

    @Cog.command()
    async def anonsetup(self, ctx: fluxer.Message):
        """Designate the current channel as the anonymous posting channel for this server."""
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return
        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        set_anon_channel(ctx.guild_id, ctx.channel_id)

        webhook = await self._get_or_create_webhook(ctx.channel_id)
        if webhook is None:
            await ctx.reply(embed=make_embed(
                "Set <#{0}> as the anon channel, but failed to create a webhook. "
                "Make sure I have the Manage Webhooks permission.".format(ctx.channel_id)
            ))
            return

        logger.info(f"Anon channel set for guild {ctx.guild_id}: channel {ctx.channel_id}")
        await ctx.reply(embed=make_embed(
            f"<#{ctx.channel_id}> is now the anonymous channel.\n\n"
            "**How to post anonymously:**\n"
            "• **DM me** your message (works on all clients, fully anonymous)\n"
            "• Type `/anon <message>` in this channel (web/desktop only — mobile leaks typing indicators)"
        ))

    @Cog.command()
    async def anonremove(self, ctx: fluxer.Message):
        """Remove the anonymous posting channel for this server."""
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return
        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        if not delete_anon_channel(ctx.guild_id):
            await ctx.reply(embed=make_embed("No anonymous channel is configured for this server."))
            return

        self._webhook_cache.pop(ctx.channel_id, None)
        logger.info(f"Anon channel removed for guild {ctx.guild_id}")
        await ctx.reply(embed=make_embed("Anonymous channel removed."))

    @Cog.command()
    async def anonhelp(self, ctx: fluxer.Message):
        """Show help for anonymous posting."""
        prefix = self.bot.command_prefix

        anon_channel_id = get_anon_channel(ctx.guild_id) if ctx.guild_id else None
        channel_line = f"Anon channel: <#{anon_channel_id}>" if anon_channel_id else "No anon channel configured."

        await ctx.reply(embed=make_embed(
            "**Anonymous Posting**\n\n"
            f"{channel_line}\n\n"
            "**How to post:**\n"
            "1. **DM me** with your message — I'll post it anonymously. "
            "This is the safest method and works on every client.\n"
            "2. Type `/anon <message>` in the anon channel — works on web/desktop. "
            "⚠️ On mobile, typing indicators may still show your name.\n\n"
            "Each message gets a random ID like `anon482913`. "
            "Nothing is stored — not even I can tell who sent what.\n\n"
            "**Admin commands:**\n"
            f"`{prefix}anonsetup` — Set the current channel as the anon channel\n"
            f"`{prefix}anonremove` — Remove the anon channel"
        ))


async def setup(bot: fluxer.Bot):
    await bot.add_cog(Anon(bot))

