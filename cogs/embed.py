# cogs/embed.py
import json
import re

import fluxer
from fluxer import Cog

from util.embed import make_embed

from logging import getLogger

logger = getLogger(__name__)

EMBED_KEYS = [
    "title",
    "description",
    "color",
    "url",
    "timestamp",
    "footer",
    "image",
    "thumbnail",
    "author",
    "fields",
]

NESTED_KEYS = {"footer", "author", "fields"}
URL_KEYS = {"image", "thumbnail"}


def parse_color(value) -> int:
    """Normalize a color value (hex string, 0x-prefixed string, or int) to an int."""
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("#"):
            return int(value[1:], 16)
        if value.lower().startswith("0x"):
            return int(value, 16)
        try:
            return int(value)
        except ValueError:
            return int(value, 16)
    raise ValueError(f"Cannot parse color: {value!r}")


def parse_embed_json(raw: str) -> dict:
    """Parse a JSON string into a validated embed dict."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Embed JSON must be an object, not a list or scalar.")
    if "color" in data:
        data["color"] = parse_color(data["color"])
    if "image" in data and isinstance(data["image"], str):
        data["image"] = {"url": data["image"]}
    if "thumbnail" in data and isinstance(data["thumbnail"], str):
        data["thumbnail"] = {"url": data["thumbnail"]}
    return data


def parse_embed_keyvalue(raw: str) -> tuple[dict, list[str]]:
    """Parse a key=value string into an embed dict.

    Returns (embed_dict, unknown_keys). Unknown keys are collected
    so the caller can report them.
    """
    pattern = re.compile(
        r"(?:^|\s)(" + "|".join(re.escape(k) for k in EMBED_KEYS) + r")=",
        re.IGNORECASE,
    )

    tokens: list[tuple[str, int]] = []
    for match in pattern.finditer(raw):
        tokens.append((match.group(1).lower(), match.end()))

    if not tokens:
        bare_pattern = re.compile(r"(?:^|\s)(\w+)=")
        unknown = [m.group(1) for m in bare_pattern.finditer(raw)]
        return {}, unknown

    embed: dict = {}
    unknown_keys: list[str] = []

    for i, (key, start) in enumerate(tokens):
        end = tokens[i + 1][1] - len(tokens[i + 1][0]) - 1 if i + 1 < len(tokens) else len(raw)
        value = raw[start:end].strip()

        if key == "color":
            embed["color"] = parse_color(value)
        elif key in NESTED_KEYS:
            if value.startswith("{") or value.startswith("["):
                embed[key] = json.loads(value)
            elif key == "footer":
                embed[key] = {"text": value}
            elif key == "author":
                embed[key] = {"name": value}
            elif key == "fields":
                raise ValueError(
                    "fields= in key=value mode requires JSON, "
                    'e.g. fields=[{"name":"A","value":"B"}]'
                )
        elif key in URL_KEYS:
            embed[key] = {"url": value}
        else:
            embed[key] = value

    stray = re.compile(r"(?:^|\s)(\w+)=")
    all_found = {m.group(1).lower() for m in stray.finditer(raw)}
    known = {k.lower() for k in EMBED_KEYS}
    unknown_keys = sorted(all_found - known)

    return embed, unknown_keys


def build_embed_dict(raw: str) -> tuple[dict, list[str]]:
    """Dispatch to JSON or key=value parser. Returns (embed_dict, warnings)."""
    stripped = raw.strip()
    if stripped.startswith("{"):
        return parse_embed_json(stripped), []
    return parse_embed_keyvalue(stripped)


class EmbedCommand(Cog):
    def __init__(self, bot: fluxer.Bot):
        super().__init__(bot)

    @Cog.command()
    async def embed(self, ctx: fluxer.Message):
        """
        Send a rich embed in the current channel.

        JSON mode:
            !embed {"title":"Hello","description":"World","color":"#5865f2"}

        Key=value mode:
            !embed title=Hello World description=A test color=#5865f2
        """
        if ctx.guild_id is None:
            await ctx.reply(embed=make_embed("This command can only be used in a server."))
            return

        if self.bot._http is None:
            await ctx.reply(embed=make_embed("HTTP client is not available."))
            return

        after_cmd = ctx.content.split("embed", 1)[-1].strip()
        if not after_cmd:
            prefix = self.bot.command_prefix
            await ctx.reply(embed=make_embed(
                "**Usage:**\n"
                f'`{prefix}embed {{"title":"Hello","description":"World","color":"#5865f2"}}`\n'
                f"`{prefix}embed title=Hello description=World color=#5865f2`"
            ))
            return

        try:
            embed_data, warnings = build_embed_dict(after_cmd)
        except json.JSONDecodeError as e:
            await ctx.reply(embed=make_embed(f"Invalid JSON: {e}"))
            return
        except ValueError as e:
            await ctx.reply(embed=make_embed(str(e)))
            return

        if not embed_data.get("title") and not embed_data.get("description"):
            await ctx.reply(embed=make_embed(
                "An embed needs at least a `title` or `description`."
            ))
            return

        if warnings:
            note = "Unknown keys ignored: " + ", ".join(f"`{k}`" for k in warnings)
            await ctx.reply(embed=make_embed(note))

        try:
            await self.bot._http.send_message(ctx.channel_id, embed=embed_data)
        except Exception as e:
            try:
                await ctx.reply(embed=make_embed(f"Failed to send embed: {e}"))
            except Exception:
                await ctx.reply(f"Failed to send embed: {e}")


async def setup(bot: fluxer.Bot):
    await bot.add_cog(EmbedCommand(bot))
