# cogs/anon.py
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


def make_anon_id() -> str:
    return f"anon{random.randint(100000, 999999)}"


class Anon(Cog):
    def __init__(self, bot: fluxer.Bot):
        super().__init__(bot)
        self._webhook_cache: dict[int, dict] = {}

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

            matches = await self._find_anon_guilds_for_user(ctx.author.id)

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

            lines = ["You're in multiple servers with anon channels. Reply with the number:\n"]
            for i, entry in enumerate(matches, 1):
                lines.append(f"{i}. <#{entry['channel_id']}> (server `{entry['guild_id']}`)")
            await ctx.reply(embed=make_embed("\n".join(lines)))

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
            "• **DM me** your message (works on all clients, definitely fully anonymous)\n"
            "• Type `/anon <message>` in this channel (only on web/desktop, mobile has typing indicators)"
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
            "1. **DM me** (the bot) with your message, and I'll post it here anonymously. "
            "This is the safest way and works everywhere (including mobile).\n"
            "2. Type `/anon <message>` in this anon channel, which only works on web/desktop. "
            "Warning: On mobile, typing indicators will still show your icon/user.\n\n"
            "Each message gets a randomly-generated ID like `anon482913`. "
            "Nothing is stored in a database or logged, so no one can see who you are.\n\n"
            "**Admin commands:**\n"
            f"`{prefix}anonsetup`: Set the current channel as the anon channel\n"
            f"`{prefix}anonremove`: Remove the anon channel"
        ))


async def setup(bot: fluxer.Bot):
    await bot.add_cog(Anon(bot))
