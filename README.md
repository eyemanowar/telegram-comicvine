# Telegram ComicVine Bot

> **Note on AI usage:** Phases 1–4 of this project were written by hand as a learning exercise,
> with Claude Code used as a tutor. Later work is LLM-assisted.

A multi-user Telegram bot that fetches weekly comic book releases from the ComicVine API, filters them by each user's preferences, and publishes a formatted digest to Telegraph.

## Features

- **Multi-user**: each Telegram user has their own reading list, stored in SQLite
- **Reading list management**: add, list, and remove series via an interactive menu
- **Bulk import**: upload your library as free text (one per line), a `.json` file, or a `.csv` file
- **Filter modes**: choose what `Releases` shows you — reading list only, first issues only, list + first, or everything
- **Weekly releases**: fetch this week's releases and get a Telegraph link
- **Weekly digest**: subscribers get their pull list every Wednesday at 10:00 (Warsaw time)
- **Telegraph publishing**: cover images (with linked titles) and cleaned descriptions; digests over Telegraph's 64 KB page limit are split into even parts

## Tech Stack

- **Python 3.12**
- **python-telegram-bot** — Telegram Bot API wrapper (async)
- **requests** — HTTP calls to ComicVine and Telegraph
- **SQLite** (`sqlite3`, stdlib) — per-user reading lists and preferences
- **python-dotenv** — configuration/secrets loading
- **Flask** — optional backend API (not required to run the bot)
- **pytest** — test suite

## Project Structure

```
telegram-comicvine/
├── bot.py              # Telegram bot — handlers, menus, entry point
├── comic_vine.py       # ComicVine API integration & release filtering
├── api_handler.py      # Generic HTTP request handler
├── telegraph.py        # Telegraph publishing
├── database_helper.py  # SQLite schema + reading-list / settings data access
├── time_helper.py      # Week date-range helpers
├── main.py             # Standalone pipeline runner (non-bot)
├── flask_app.py        # Optional Flask API
├── conftest.py         # pytest path setup
└── tests/              # unit tests (time_helper, comic_vine, api_handler, database_helper)
```

## Data Model (SQLite)

- `users` — one row per Telegram user: `id` (chat_id), `username`, `created_at`, `filter_mode`, `subscribed`, `last_digest_week`
- `reading_list` — one row per (user, series); `UNIQUE(user_id, series_name)`, foreign key to `users`

Series names are stored lowercase. Case, spaces, dashes, commas and colons are ignored when matching against ComicVine.

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Create a `keys.env` file (copy the template and fill in your values):
```bash
cp keys.env.example keys.env
```
Required variables:
```
BOT_KEY=            # Telegram bot token from @BotFather
COMICVINE_API_KEY=  # https://comicvine.gamespot.com/api/
TELEGRAPH_API_KEY=  # https://api.telegra.ph/createAccount
SQLITE_PATH=        # e.g. comics.db
```

3. Run the bot:
```bash
python bot.py
```

The SQLite tables are created automatically on first run.

## Bot Usage

The menu is two-tier:

**Main menu**
- **📅 Releases** — fetch this week's releases (filtered by your mode) and get a Telegraph link, or several if the digest is too big for one page
- **🔔 Subscribe / 🔕 Unsubscribe** — turn the weekly digest on or off
- **⚙️ Settings** — manage your list and filters

**Settings**
- **📋 List** — show your reading list
- **➕ Add** — add series (type one per line, or upload a `.json` / `.csv` file)
- **➖ Remove** — remove series (type or upload)
- **⚙️ Filter mode** — choose what `Releases` shows

**Filter modes**
- **📖 Reading List** — only series you follow
- **🆕 First Issues** — only new #1 debuts
- **⭐ List + First** — your series + new debuts (default)
- **🌐 All Series** — everything out this week

### Upload formats

- **JSON** — an object whose keys are series names: `{"batman": {}, "spider-man": {}}`
- **CSV** — one series per row in the first column (a `title` header row is skipped)
- **Text** — one series name per line

## Running tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Telegraph Content Format

Releases are serialized as Telegraph node JSON:
```json
[
  {"tag": "b", "children": ["Series Name #1"]},
  {"tag": "figure", "children": [
    {"tag": "img", "attrs": {"src": "cover_url"}},
    {"tag": "figcaption", "children": [
      {"tag": "a", "attrs": {"href": "series_url"}, "children": ["Series Name"]}
    ]}
  ]},
  {"tag": "p", "children": ["Description text"]}
]
```

## Roadmap

- [x] Per-user reading lists (SQLite)
- [x] Bulk import (text / JSON / CSV)
- [x] On-demand weekly releases
- [x] Filter modes + Settings menu
- [x] Recurring weekly digest (scheduled notifications)
- [ ] Input validation & error handling pass
- [ ] Bot handler tests
- [ ] Deployment (PythonAnywhere scheduled task, CI)

## License

Personal project — educational purposes

## Author

Oleksii Kolumbet
