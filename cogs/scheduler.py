# cogs/scheduler.py
import asyncio

import fluxer
from fluxer import Cog

from util.admin import is_admin
from util.database import (
    add_schedule,
    advance_schedule,
    delete_schedule,
    get_all_due_schedules,
    get_schedules,
)
from util.embed import make_embed

from logging import getLogger

logger = getLogger(__name__)


class Scheduler(Cog):
    def __init__(self, bot: fluxer.Bot):
        super().__init__(bot)
        self._loop_task: asyncio.Task | None = None
        self._started = False

    @Cog.listener()
    async def on_ready(self):
        """Start the scheduler loop once the bot is connected."""
        if not self._started:
            self._started = True
            self._loop_task = asyncio.create_task(self._scheduler_loop())
            logger.info("Scheduler loop started.")

    async def _scheduler_loop(self):
        """Check for due schedules every 30 seconds."""
        while True:
            try:
                await asyncio.sleep(30)
                await self._run_due_schedules()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scheduler loop error: {e}")

    async def _run_due_schedules(self):
        """Send messages for all schedules that are past their next_run."""
        if self.bot._http is None:
            return
        due = get_all_due_schedules()
        for schedule in due:
            try:
                await self.bot._http.send_message(
                    schedule["channel_id"],
                    embed=make_embed(schedule["message_text"]),
                )
                advance_schedule(schedule["doc_id"])
                logger.info(
                    f"Sent scheduled message in channel {schedule['channel_id']} "
                    f"(guild {schedule['guild_id']})"
                )
            except Exception as e:
                logger.error(
                    f"Failed to send scheduled message (doc_id={schedule['doc_id']}): {e}"
                )
                # Still advance so we don't spam retries on a persistent error.
                advance_schedule(schedule["doc_id"])

    @Cog.command()
    async def schedule(self, ctx: fluxer.Message):
        """
        Schedule a recurring message in the current channel.
        Usage: `schedule <hours> <message>`
        """
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return

        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        after_cmd = ctx.content.split("schedule", 1)[-1].strip()
        parts = after_cmd.split(None, 1)
        if len(parts) < 2:
            await ctx.reply(embed=make_embed("Usage: `schedule <hours> <message>`"))
            return

        try:
            hours = float(parts[0])
            if hours <= 0:
                raise ValueError
        except ValueError:
            await ctx.reply(embed=make_embed("The interval must be a positive number of hours."))
            return

        message_text = parts[1]
        interval_seconds = int(hours * 3600)

        doc_id = add_schedule(ctx.guild_id, ctx.channel_id, interval_seconds, message_text)
        await ctx.reply(embed=make_embed(
            f"Scheduled message every {hours}h in <#{ctx.channel_id}> (ID: {doc_id})."
        ))

    @Cog.command()
    async def listschedules(self, ctx: fluxer.Message):
        """List all scheduled messages for the server."""
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return

        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        schedules = get_schedules(ctx.guild_id)
        if not schedules:
            await ctx.reply(embed=make_embed("No scheduled messages for this server."))
            return

        lines = ["**Scheduled messages:**\n"]
        for s in schedules:
            hours = s["interval_seconds"] / 3600
            preview = s["message_text"][:60]
            if len(s["message_text"]) > 60:
                preview += "..."
            lines.append(
                f"ID `{s['doc_id']}` — every {hours}h in <#{s['channel_id']}>\n> {preview}"
            )

        await ctx.reply(embed=make_embed("\n".join(lines)))

    @Cog.command()
    async def unschedule(self, ctx: fluxer.Message):
        """
        Remove a scheduled message by its ID.
        Usage: `unschedule <id>`
        """
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return

        if not await is_admin(self.bot, ctx):
            await ctx.reply(embed=make_embed("You need administrator permissions to use this command."))
            return

        after_cmd = ctx.content.split("unschedule", 1)[-1].strip()
        if not after_cmd or not after_cmd.isdigit():
            await ctx.reply(embed=make_embed("Usage: `unschedule <id>` (get IDs from `listschedules`)"))
            return

        doc_id = int(after_cmd)
        if not delete_schedule(doc_id):
            await ctx.reply(embed=make_embed("No schedule found with that ID."))
            return

        await ctx.reply(embed=make_embed(f"Removed schedule `{doc_id}`."))


async def setup(bot: fluxer.Bot):
    await bot.add_cog(Scheduler(bot))
