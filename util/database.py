# util/database.py
from tinydb import TinyDB, Query
import os
import time

Database = TinyDB(os.getenv("DB_PATH", "db.json"))
roles_table = Database.table("roles")
message_table = Database.table("message")
schedules_table = Database.table("schedules")
anon_table = Database.table("anon")


def set_configured_message(
    guild_id: int, channel_id: int, message_id: int
) -> None:
    """Store a configured message. Multiple messages per guild are allowed."""
    Row = Query()
    message_table.upsert(
        {
            "guild_id": guild_id,
            "channel_id": channel_id,
            "configured_message_id": message_id,
            "created_at": time.time(),
        },
        (Row.guild_id == guild_id) & (Row.configured_message_id == message_id),
    )


def get_latest_configured_message(guild_id: int) -> dict | None:
    """Return the most recently configured message for a guild, or None."""
    Row = Query()
    results = message_table.search(
        (Row.guild_id == guild_id) & (Row.configured_message_id.exists())
    )
    if not results:
        return None
    # Rows written before multi-message support have no created_at.
    # Treat them as the oldest so new messages take priority.
    results.sort(key=lambda r: r.get("created_at", 0), reverse=True)
    return {
        "channel_id": results[0]["channel_id"],
        "message_id": results[0]["configured_message_id"],
    }


def get_configured_messages(guild_id: int) -> list[dict]:
    """Return all configured messages for a guild, newest first."""
    Row = Query()
    results = message_table.search(
        (Row.guild_id == guild_id) & (Row.configured_message_id.exists())
    )
    results.sort(key=lambda r: r.get("created_at", 0), reverse=True)
    return [
        {
            "channel_id": r["channel_id"],
            "message_id": r["configured_message_id"],
            "created_at": r.get("created_at", 0),
        }
        for r in results
    ]


def count_role_associations(guild_id: int, message_id: int) -> int:
    """Count how many emoji-role associations exist for a message."""
    Row = Query()
    return len(
        roles_table.search(
            (Row.guild_id == guild_id) & (Row.message_id == message_id)
        )
    )


def is_configured_message(guild_id: int, message_id: int) -> bool:
    """Check if a message is any configured reaction-role message for the guild."""
    Row = Query()
    return bool(
        message_table.search(
            (Row.guild_id == guild_id) & (Row.configured_message_id == message_id)
        )
    )


def delete_configured_message(guild_id: int, message_id: int) -> bool:
    """Delete a specific configured message and all its role associations."""
    Row = Query()
    removed = message_table.remove(
        (Row.guild_id == guild_id) & (Row.configured_message_id == message_id)
    )
    # Cascade: remove role associations tied to this message.
    roles_table.remove(
        (Row.guild_id == guild_id) & (Row.message_id == message_id)
    )
    return len(removed) > 0


def set_role_association(
    guild_id: int, message_id: int, role_id: int, emoji: str
) -> None:
    """Associate an emoji with a role on a specific message."""
    Row = Query()
    roles_table.upsert(
        {
            "guild_id": guild_id,
            "message_id": message_id,
            "role_id": role_id,
            "emoji": emoji,
        },
        (Row.guild_id == guild_id)
        & (Row.message_id == message_id)
        & (Row.emoji == emoji),
    )


def get_role_association(
    guild_id: int, message_id: int, emoji: str
) -> int | None:
    """Get the role ID for an emoji on a specific message.

    Rows written before multi-message support have no message_id.
    Those rows match any message in the guild so existing setups keep working
    until the admin re-runs !add, which writes the message_id.
    """
    Row = Query()
    # Try exact match first (new-format rows).
    result = roles_table.search(
        (Row.guild_id == guild_id)
        & (Row.message_id == message_id)
        & (Row.emoji == emoji)
    )
    if result:
        return result[0]["role_id"]
    # Fall back to legacy rows that have no message_id.
    result = roles_table.search(
        (Row.guild_id == guild_id)
        & (~Row.message_id.exists())
        & (Row.emoji == emoji)
    )
    return result[0]["role_id"] if result else None


def delete_role_association(
    guild_id: int, message_id: int, emoji: str
) -> bool:
    """Remove an emoji-role association from a specific message."""
    Row = Query()
    removed = roles_table.remove(
        (Row.guild_id == guild_id)
        & (Row.message_id == message_id)
        & (Row.emoji == emoji)
    )
    return len(removed) > 0


# --- Schedule functions ---


def add_schedule(
    guild_id: int, channel_id: int, interval_seconds: int, message_text: str
) -> int:
    """Add a recurring schedule. Returns the TinyDB document ID."""
    return schedules_table.insert(
        {
            "guild_id": guild_id,
            "channel_id": channel_id,
            "interval_seconds": interval_seconds,
            "message_text": message_text,
            "next_run": time.time() + interval_seconds,
        }
    )


def get_schedules(guild_id: int) -> list[dict]:
    """Return all schedules for a guild."""
    Row = Query()
    results = schedules_table.search(Row.guild_id == guild_id)
    return [
        {
            "doc_id": r.doc_id,
            "channel_id": r["channel_id"],
            "interval_seconds": r["interval_seconds"],
            "message_text": r["message_text"],
            "next_run": r["next_run"],
        }
        for r in results
    ]


def get_all_due_schedules() -> list[dict]:
    """Return all schedules across all guilds that are due now."""
    now = time.time()
    Row = Query()
    results = schedules_table.search(Row.next_run <= now)
    return [
        {
            "doc_id": r.doc_id,
            "guild_id": r["guild_id"],
            "channel_id": r["channel_id"],
            "interval_seconds": r["interval_seconds"],
            "message_text": r["message_text"],
        }
        for r in results
    ]


def advance_schedule(doc_id: int) -> None:
    """Move a schedule's next_run forward by its interval."""
    row = schedules_table.get(doc_id=doc_id)
    if row is None:
        return
    schedules_table.update(
        {"next_run": time.time() + row["interval_seconds"]},
        doc_ids=[doc_id],
    )


def delete_schedule(doc_id: int) -> bool:
    """Delete a schedule by its document ID."""
    removed = schedules_table.remove(doc_ids=[doc_id])
    return len(removed) > 0


# --- Anon channel functions ---


def set_anon_channels(
    guild_id: int, submit_channel_id: int, output_channel_id: int
) -> None:
    """Store the submit and output channels for anonymous posting (one pair per guild)."""
    Row = Query()
    anon_table.upsert(
        {
            "guild_id": guild_id,
            "submit_channel_id": submit_channel_id,
            "channel_id": output_channel_id,
            "delay": False,
        },
        Row.guild_id == guild_id,
    )


def set_anon_delay(guild_id: int, enabled: bool) -> bool:
    """Toggle the random repost delay for a guild. Returns False if no config exists."""
    Row = Query()
    updated = anon_table.update({"delay": enabled}, Row.guild_id == guild_id)
    return len(updated) > 0


def set_anon_channel(guild_id: int, channel_id: int) -> None:
    """Store a single anonymous posting channel for a guild (legacy/DM-only path)."""
    Row = Query()
    anon_table.upsert(
        {"guild_id": guild_id, "channel_id": channel_id},
        Row.guild_id == guild_id,
    )


def get_anon_channels(guild_id: int) -> dict | None:
    """Return submit/output channel IDs and delay flag for a guild, or None."""
    Row = Query()
    results = anon_table.search(Row.guild_id == guild_id)
    if not results:
        return None
    row = results[0]
    return {
        "submit_channel_id": row.get("submit_channel_id"),
        "channel_id": row["channel_id"],
        "delay": row.get("delay", False),
    }


def get_anon_channel(guild_id: int) -> int | None:
    """Return the output anon channel ID for a guild, or None."""
    Row = Query()
    results = anon_table.search(Row.guild_id == guild_id)
    return results[0]["channel_id"] if results else None


def get_all_anon_channels() -> list[dict]:
    """Return all configured anon channels across all guilds."""
    return [
        {
            "guild_id": r["guild_id"],
            "channel_id": r["channel_id"],
            "submit_channel_id": r.get("submit_channel_id"),
        }
        for r in anon_table.all()
    ]


def delete_anon_channel(guild_id: int) -> bool:
    """Remove the anon channel config for a guild."""
    Row = Query()
    removed = anon_table.remove(Row.guild_id == guild_id)
    return len(removed) > 0
