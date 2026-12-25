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
| `!anonsetup #submit #output`           | Configure the submit and output channels for anonymous posting (admin)  |
| `!anondelay`                           | Toggle a random 1-3 min repost delay, off by default (admin)            |
| `!anonremove`                          | Disable anonymous posting (admin)                                       |
| `!anonhelp`                            | Show help for anonymous posting (all users)                             |
| `/anon <message>`                      | Post anonymously via the submit channel                                 |
| DM the bot                             | Post anonymously via DM (safest)                                        |

### Anonymous posting

Uses two channels: a **submit** channel and an **output** channel. An admin runs `!anonsetup #submit-channel #output-channel` to configure the pair.

**How it works:** type `/anon <message>` in the submit channel. The bot deletes your message immediately and reposts it in the output channel under a random pseudonym like `anon482913`.

The submit channel should have Read Message History disabled for `@everyone` so nobody can scroll back to see deleted messages. The admin sets this up in channel permissions.

Spoiler bars (`||like this||`) are optional. If you wrap your message in them, the bot strips them before reposting.

**DM the bot** for maximum anonymity. Your message goes straight to the output channel with no typing indicator and no message flash. Works on every client including mobile.

An admin can run `!anondelay` to toggle a random 1-3 minute delay between submission and repost. This is off by default. When on, it breaks any timing correlation between who typed and what appeared.

Each message gets a different random ID. The bot stores nothing about who sent what. The database only tracks which channels are configured.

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
