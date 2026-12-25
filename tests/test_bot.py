"""Drives the real handlers with fake Telegram messages. Nothing is sent to Telegram."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from telegram import Chat, Message, MessageEntity, Update, User
from telegram.ext import ExtBot

from bot import Bot, build_application
from time_helper import Date


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setattr('database_helper.SQLITE_PATH', str(tmp_path / 'test.db'))
    replies = AsyncMock()
    monkeypatch.setattr(Message, 'reply_text', replies)
    bot = Bot()
    bot.db.add_user(1, 'tester')
    app = build_application(bot, '123:test')
    app._initialized = True  # skip the network call that initialize() makes

    def send(*texts):
        """Send texts one by one and return the bot's last reply."""
        async def run():
            for text in texts:
                command = [MessageEntity('bot_command', 0, len(text))] if text.startswith('/') else []
                message = Message(1, datetime.now(timezone.utc), Chat(1, 'private'),
                                  from_user=User(1, 'Tester', False, username='tester'),
                                  text=text, entities=command)
                message.set_bot(app.bot)
                await app.process_update(Update(1, message=message))
        monkeypatch.setattr(ExtBot, 'username', 'testbot')
        asyncio.run(run())
        return replies.call_args.args[0]

    send.reading_list = lambda: bot.db.get_reading_list(1)
    return send


def test_add_then_remove(chat):
    assert chat('➕ Add', 'Batman\nX-Men') == 'Added 2 series.\nAdd more series?'
    assert chat('No', '➖ Remove', 'batman') == 'Removed 1 series.\nRemove more series?'
    assert chat.reading_list() == ['x-men']


@pytest.mark.parametrize('button', ['⚙️ Settings', '📋 List', '⬅ Back', '⚙️ Filter mode', '🌐 All Series', '🔔 Subscribe', '🔕 Unsubscribe', '📅 Releases', '/start'])
def test_menu_button_leaves_add(chat, monkeypatch, button):
    monkeypatch.setattr('bot.Releases.fetch', lambda self, *args: ([], 'Metron'))
    chat('➕ Add', button, 'not a series')
    assert chat.reading_list() == []


def test_switching_from_add_to_remove(chat):
    chat('➕ Add', 'batman', 'No', '➕ Add', '➖ Remove', 'batman')
    assert chat.reading_list() == []


def test_menu_button_leaves_add_more_question(chat):
    assert chat('➕ Add', 'batman', '⚙️ Settings') == 'Choose settings:'
    chat('not a series')
    assert chat.reading_list() == ['batman']


WEEK = ('2026-08-03', '2026-08-09')


@pytest.mark.parametrize('links, expected', [
    ([('Reading List', 'u1')], 'Your pull list for Aug 3 – Aug 9:\nu1'),
    ([('First Issues', 'u1'), ('Reading List. Part 1', None)],
     'Your pull list for Aug 3 – Aug 9:\n1. First Issues: u1\n'
     '2. Reading List. Part 1: could not be published, try again later'),
    ([('Reading List', None)], "Couldn't publish the digest. Try again later."),
])
def test_links_message(links, expected):
    assert Bot.format_links(WEEK, links) == expected


@pytest.mark.parametrize('sections, reply', [
    ([], 'try 🌐 All Series in ⚙️ Settings → ⚙️ Filter mode.'),
    ([('Reading List', [])], 'https://telegra.ph/x'),
])
@pytest.mark.parametrize('button, week_method, use_backup', [
    ('📅 This week', 'get_the_current_week', True),
    ('📅 Releases', 'get_the_current_week', True),
    ('⏭ Next week', 'get_the_next_week', False),
])
def test_week_buttons(chat, monkeypatch, button, week_method, use_backup, sections, reply):
    asked = []
    monkeypatch.setattr('bot.Releases.fetch', lambda self, *args: asked.append(args) or ([], 'Metron'))
    monkeypatch.setattr('bot.Releases.select', lambda self, releases, user_id: sections)
    monkeypatch.setattr('bot.Telegraph.publish', lambda self, *args: [('Reading List', 'https://telegra.ph/x')])
    assert chat(button).endswith(reply)
    assert asked == [(getattr(Date(), week_method)(), use_backup)]
