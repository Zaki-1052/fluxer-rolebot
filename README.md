# fluxer-rolebot

A reaction role bot for [Fluxer](https://fluxer.app). Administrators configure one or more messages and associate emojis with roles on each. When users react, they automatically receive or lose the corresponding role.

Want to use this without hosting?

[Invite Here](https://web.fluxer.app/oauth2/authorize?client_id=1472276231307042825&scope=bot&permissions=1342377024)

[Support Server](https://fluxer.gg/kOPptC9Q)

## Setup

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/).

1. Copy `.env.example` to `.env` and fill in your bot token:

   ```
   cp .env.example .env
   ```

2. Install dependencies:

   ```
   uv sync
   ```

3. Run the bot:
   ```
   uv run main.py
   ```

### Docker

```
make build
make run
```

The bot stores data in a `data/` directory mounted as a volume. See the [Makefile](Makefile) for details.

## Commands

Most commands require administrator permissions. The default prefix is `!` (configurable via `COMMAND_PREFIX`).

| Command                                | Description                                                             |
| -------------------------------------- | ----------------------------------------------------------------------- |
| `!sendmessage <text>`                  | Send a message as the bot and configure it as a role react message      |
| `!setmessage <message_link>`           | Set an existing message as a role react message                         |
| `!editmessage [message_link] <text>`   | Edit the text of a configured role react message                        |
| `!listmessages`                        | List all configured role react messages                                 |
| `!removemessage [link or ID]`          | Remove a role react message and its associations (defaults to latest)   |
| `!add @Role <emoji>`                   | Add an emoji-role association to the most recently configured message   |
| `!remove <emoji>`                      | Remove an emoji-role association from the most recently configured message |
| `!schedule <hours> <message>`          | Schedule a recurring message in the current channel                     |
| `!listschedules`                       | List all scheduled messages                                             |
| `!unschedule <id>`                     | Remove a scheduled message                                              |
| `!embed <json or key=value>`           | Send a rich embed in the current channel (all users)                    |
| `!anonsetup`                           | Set the current channel as the anonymous posting channel (admin)        |
| `!anonremove`                          | Remove the anonymous posting channel (admin)                            |
| `!anonhelp`                            | Show help for anonymous posting (all users)                             |
| `/anon <message>`                      | Post anonymously in the anon channel (web/desktop)                      |
| DM the bot                             | Post anonymously (all clients, recommended)                             |

### Anonymous posting

An admin runs `!anonsetup` in a channel to make it the anonymous channel. After that, anyone can post anonymously.

**DM the bot** with your message. The bot posts it in the anon channel under a random pseudonym like `anon482913`. This is the safest method: works on every client, and no typing indicator ever appears in the anon channel.

**Type `/anon <message>` in the anon channel.** The bot deletes your message and reposts it via webhook under a random pseudonym. On web and desktop, the fluxer client suppresses typing indicators for input starting with `/`, so nobody sees you type. **On mobile, typing indicators still show your name.** Use the DM method on mobile.

Each message gets a different random ID. The bot stores nothing about who sent what. The only thing in the database is which channel is the anon channel.

### Embed Command

The `!embed` command lets any user send a rich embed. It supports two input formats.

**JSON mode:** pass a JSON object directly:

```
!embed {"title":"Hello","description":"World","color":"#5865f2"}
```

**Key=value mode:** write `key=value` pairs separated by spaces. Multi-word values run until the next key:

```
!embed title=Hello World description=A short description color=#ff0000
```

**Supported fields:**

| Field         | Value format                                                                 |
| ------------- | ---------------------------------------------------------------------------- |
| `title`       | Text                                                                         |
| `description` | Text                                                                         |
| `color`       | `#hex`, `0xhex`, plain hex, or decimal integer                               |
| `url`         | URL                                                                          |
| `timestamp`   | ISO 8601 string                                                              |
| `footer`      | Text (key=value) or `{"text":"...","icon_url":"..."}` (JSON)                 |
| `image`       | URL (key=value) or `{"url":"..."}` (JSON)                                    |
| `thumbnail`   | URL (key=value) or `{"url":"..."}` (JSON)                                    |
| `author`      | Text (key=value) or `{"name":"...","url":"...","icon_url":"..."}` (JSON)     |
| `fields`      | JSON array: `[{"name":"A","value":"B","inline":true}]`                       |

At least one of `title` or `description` is required.

## Environment Variables

| Variable         | Default      | Description                                                                                                                            |
| ---------------- | ------------ | -------------------------------------------------------------------------------------------------------------------------------------- |
| `FLUXER_TOKEN`   | _(required)_ | Bot token from Fluxer                                                                                                                  |
| `PREFIX_TYPE`    | `default`    | Can be `spaced` or `default`. Default has the format `<prefix>setmessage` for example, and Spaced has the format `<prefix> setmessage` |
| `COMMAND_PREFIX` | `!`          | Prefix for bot commands                                                                                                                |
| `DB_PATH`        | `db.json`    | Path to the TinyDB database file                                                                                                       |
