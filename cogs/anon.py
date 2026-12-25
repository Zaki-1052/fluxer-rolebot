# cogs/anon.py
import asyncio
import random
import re
import logging

import fluxer
from fluxer import Cog

from util.admin import is_admin
from util.database import (
    delete_anon_channel,
    get_all_anon_channels,
    get_anon_channels,
    set_anon_channels,
    set_anon_delay,
)
from util.embed import make_embed

logger = logging.getLogger(__name__)

ANON_PREFIX = "/anon "
SPOILER_RE = re.compile(r"\|\|(.+?)\|\|", re.DOTALL)
CHANNEL_MENTION_RE = re.compile(r"<#(\d+)>")


def make_anon_id() -> str:
    return f"anon{random.randint(100000, 999999)}"


def strip_spoilers(text: str) -> str:
    return SPOILER_RE.sub(r"\1", text)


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

    async def _delayed_post(self, channel_id: int, text: str) -> None:
        delay = random.randint(60, 180)
        logger.info(f"Scheduling anon post in {delay}s to channel {channel_id}")
        await asyncio.sleep(delay)
        if not await self._post_anon(channel_id, text):
            logger.error("Delayed anon post failed for channel %d", channel_id)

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

        # --- Submission channel path ---
        if ctx.guild_id is not None and ctx.content.startswith(ANON_PREFIX):
            config = get_anon_channels(ctx.guild_id)
            if config is None:
                return
            submit_id = config.get("submit_channel_id")
            output_id = config["channel_id"]
            if submit_id is None or ctx.channel_id != submit_id:
                return

            text = ctx.content[len(ANON_PREFIX):].strip()
            if not text:
                return
            text = strip_spoilers(text)

            try:
                await self.bot._http.delete_message(ctx.channel_id, ctx.id)
            except Exception as e:
                logger.error(f"Failed to delete original anon message: {e}")
                return

            if config.get("delay"):
                asyncio.create_task(self._delayed_post(output_id, text))
            else:
                if not await self._post_anon(output_id, text):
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
        """Set up anonymous posting: !anonsetup #submit-channel #output-channel"""
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return
        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        mentions = CHANNEL_MENTION_RE.findall(ctx.content)
        if len(mentions) < 2:
            prefix = self.bot.command_prefix
            await ctx.reply(embed=make_embed(
                f"Usage: `{prefix}anonsetup #submit-channel #output-channel`\n\n"
                "The submit channel is where people type `/anon <message>`. "
                "The output channel is where the bot posts it anonymously."
            ))
            return

        submit_channel_id = int(mentions[0])
        output_channel_id = int(mentions[1])

        set_anon_channels(ctx.guild_id, submit_channel_id, output_channel_id)

        webhook = await self._get_or_create_webhook(output_channel_id)
        if webhook is None:
            await ctx.reply(embed=make_embed(
                f"Saved <#{submit_channel_id}> → <#{output_channel_id}>, "
                "but I couldn't create a webhook on the output channel. "
                "Make sure I have Manage Webhooks permission there."
            ))
            return

        logger.info(
            f"Anon channels set for guild {ctx.guild_id}: "
            f"submit={submit_channel_id}, output={output_channel_id}"
        )
        await ctx.reply(embed=make_embed(
            f"Anonymous posting is live.\n\n"
            f"**Submit channel:** <#{submit_channel_id}>\n"
            f"**Output channel:** <#{output_channel_id}>\n\n"
            "People type `/anon <message>` in the submit channel. "
            "The bot deletes it and reposts anonymously in the output channel.\n\n"
            "DMs to the bot still work too."
        ))

    @Cog.command()
    async def anonremove(self, ctx: fluxer.Message):
        """Remove the anonymous posting channels for this server."""
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return
        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        config = get_anon_channels(ctx.guild_id)
        if not delete_anon_channel(ctx.guild_id):
            await ctx.reply(embed=make_embed("No anonymous channel is configured for this server."))
            return

        if config:
            self._webhook_cache.pop(config["channel_id"], None)
            if config.get("submit_channel_id"):
                self._webhook_cache.pop(config["submit_channel_id"], None)
        logger.info(f"Anon channels removed for guild {ctx.guild_id}")
        await ctx.reply(embed=make_embed("Anonymous posting disabled. Both channels cleared."))

    @Cog.command()
    async def anondelay(self, ctx: fluxer.Message):
        """Toggle the random 1-3 minute repost delay (off by default)."""
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return
        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        config = get_anon_channels(ctx.guild_id)
        if config is None:
            await ctx.reply(embed=make_embed("No anonymous channels configured. Run `!anonsetup` first."))
            return

        new_state = not config.get("delay", False)
        set_anon_delay(ctx.guild_id, new_state)

        if new_state:
            await ctx.reply(embed=make_embed(
                "Delay **on**. Anonymous reposts will wait 1-3 minutes before appearing."
            ))
        else:
            await ctx.reply(embed=make_embed(
                "Delay **off**. Anonymous reposts appear immediately."
            ))

    @Cog.command()
    async def anonhelp(self, ctx: fluxer.Message):
        """Show help for anonymous posting."""
        prefix = self.bot.command_prefix

        config = get_anon_channels(ctx.guild_id) if ctx.guild_id else None
        if config:
            submit_id = config.get("submit_channel_id")
            output_id = config["channel_id"]
            if submit_id:
                channel_line = f"Submit in <#{submit_id}>, posts appear in <#{output_id}>"
            else:
                channel_line = f"Output channel: <#{output_id}>"
        else:
            channel_line = "No anon channels configured."

        await ctx.reply(embed=make_embed(
            "**Anonymous posting**\n\n"
            f"{channel_line}\n\n"
            "**Two ways to post:**\n"
            "1. Type `/anon <message>` in the submit channel. The bot deletes your message "
            "and reposts it in the output channel. "
            "Spoiler bars are optional and get stripped automatically.\n"
            "2. **DM the bot** directly. Your message goes to the output channel instantly. "
            "This is the safest option (no typing indicator, no message flash).\n\n"
            "Each message gets a random ID like `anon482913`. "
            "The bot doesn't store who sent what.\n\n"
            "**Admin commands:**\n"
            f"`{prefix}anonsetup #submit #output` — configure both channels\n"
            f"`{prefix}anondelay` — toggle a random 1-3 min delay on reposts (off by default)\n"
            f"`{prefix}anonremove` — disable anonymous posting"
        ))


async def setup(bot: fluxer.Bot):
    await bot.add_cog(Anon(bot))
