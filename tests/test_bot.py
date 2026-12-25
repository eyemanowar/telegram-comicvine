"""Drives the real handlers with fake Telegram messages. Nothing is sent to Telegram."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from telegram import Chat, Message, MessageEntity, Update, User
from telegram.ext import ExtBot

from bot import Bot, build_application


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


@pytest.mark.parametrize('button', ['⚙️ Settings', '📋 List', '⬅ Back', '⚙️ Filter mode', '🌐 All Series', '/start'])
def test_menu_button_leaves_add(chat, button):
    chat('➕ Add', button, 'not a series')
    assert chat.reading_list() == []


def test_switching_from_add_to_remove(chat):
    chat('➕ Add', 'batman', 'No', '➕ Add', '➖ Remove', 'batman')
    assert chat.reading_list() == []


def test_menu_button_leaves_add_more_question(chat):
    assert chat('➕ Add', 'batman', '⚙️ Settings') == 'Choose settings:'
    chat('not a series')
    assert chat.reading_list() == ['batman']
