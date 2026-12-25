"""Weekly digest, with a fake clock and no real messages."""
import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram.error import Forbidden, NetworkError

from bot import DIGEST_RETRIES, DIGEST_RETRY_DELAY, DIGEST_TIME, Bot, build_application

WARSAW = DIGEST_TIME.tzinfo
WEEK = ('2026-12-28', '2027-01-03')
TUESDAY = datetime(2026, 12, 29, 12, 0, tzinfo=WARSAW)
BEFORE = datetime(2026, 12, 30, 9, 59, tzinfo=WARSAW)
WEDNESDAY = datetime(2026, 12, 30, 10, 0, tzinfo=WARSAW)
FRIDAY = datetime(2027, 1, 1, 8, 0, tzinfo=WARSAW)


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setattr('database_helper.SQLITE_PATH', str(tmp_path / 'test.db'))
    bot = Bot()
    bot.now = lambda: WEDNESDAY
    bot.date = MagicMock()
    bot.date.get_the_current_week.return_value = WEEK
    bot.comicvine.fetch_issues = MagicMock(return_value=['issues'])
    bot.comicvine.get_new_issues = MagicMock(return_value=[('Reading List', [])])
    bot.tg.publish = MagicMock(return_value=[('Reading List', 'https://telegra.ph/x')])
    for user_id in (1, 2, 3):
        bot.db.add_user(user_id, 'tester')
        bot.db.set_subscribed(user_id, user_id != 3)
    return bot


def run(bot, send=None, retries=None):
    context = SimpleNamespace(bot=SimpleNamespace(send_message=send or AsyncMock()),
                              job=SimpleNamespace(data=retries), job_queue=MagicMock())
    asyncio.run(bot.send_digests(context))
    return context


def receivers(context):
    return [call.args[0] for call in context.bot.send_message.call_args_list]


def test_sent_once_to_subscribers_only_with_a_single_fetch(bot):
    context = run(bot)
    assert receivers(context) == [1, 2]
    assert context.bot.send_message.call_args.args[1] == 'Your pull list for Dec 28 – Jan 3:\nhttps://telegra.ph/x'
    assert bot.comicvine.fetch_issues.call_count == 1
    context.job_queue.run_once.assert_not_called()
    assert receivers(run(bot)) == []


@pytest.mark.parametrize('now, sent', [(TUESDAY, []), (BEFORE, []), (WEDNESDAY, [1, 2]), (FRIDAY, [1, 2])])
def test_only_sent_from_wednesday_morning(bot, now, sent):
    bot.now = lambda: now
    assert receivers(run(bot)) == sent


def test_sent_again_next_week(bot):
    run(bot)
    bot.date.get_the_current_week.return_value = ('2027-01-04', '2027-01-10')
    assert receivers(run(bot)) == [1, 2]


def test_blocked_user_is_unsubscribed(bot):
    context = run(bot, AsyncMock(side_effect=[Forbidden('blocked'), None]))
    assert receivers(context) == [1, 2]
    assert not bot.db.is_subscribed(1)
    assert bot.db.is_subscribed(2)
    context.job_queue.run_once.assert_not_called()


def test_one_failure_does_not_stop_others_and_only_that_user_is_retried(bot):
    context = run(bot, AsyncMock(side_effect=[NetworkError('down'), None]))
    assert receivers(context) == [1, 2]
    context.job_queue.run_once.assert_called_once_with(bot.send_digests, DIGEST_RETRY_DELAY, data=1)
    assert receivers(run(bot, retries=1)) == [1]


@pytest.mark.parametrize('source', ['comicvine', 'telegraph'])
def test_retries_when_a_service_is_down_and_then_gives_up(bot, source):
    if source == 'comicvine':
        bot.comicvine.fetch_issues.side_effect = RuntimeError('down')
    else:
        bot.tg.publish.return_value = [('Reading List', None)]
    context = run(bot, retries=DIGEST_RETRIES - 1)
    assert receivers(context) == []
    context.job_queue.run_once.assert_called_once()
    run(bot, retries=DIGEST_RETRIES).job_queue.run_once.assert_not_called()
    assert bot.db.get_pending_subscribers(WEEK[0]) == [1, 2]


@pytest.mark.parametrize('mode, suggestion', [
    ('list', '🆕 First Issues'), ('first', '🌐 All Series'), ('list_and_first', '🌐 All Series'), ('all', None)])
def test_empty_week_suggests_another_filter(bot, mode, suggestion):
    bot.comicvine.get_new_issues.return_value = []
    bot.db.set_filter_mode(1, mode)
    message = run(bot).bot.send_message.call_args_list[0].args[1]
    assert message.startswith('No releases this week for your filter.')
    assert (suggestion in message) if suggestion else ('try' not in message)


@pytest.mark.parametrize('now, first, gets_this_week', [
    (TUESDAY, 'this Wednesday', True), (FRIDAY, 'next Wednesday', False)])
def test_subscribe_and_unsubscribe(bot, now, first, gets_this_week):
    bot.now = lambda: now
    update = MagicMock()
    update.effective_user = SimpleNamespace(id=3, username='tester')
    update.message.reply_text = AsyncMock()

    def tap(action):
        asyncio.run(action(update, None))
        reply = update.message.reply_text.call_args
        return reply.args[0], [button.text for button in reply.kwargs['reply_markup'].keyboard[0]]

    text, buttons = tap(bot.subscribe)
    assert text.endswith(f'starting {first}.')
    assert buttons == ['📅 Releases', '🔕 Unsubscribe', '⚙️ Settings']
    assert (3 in bot.db.get_pending_subscribers(WEEK[0])) is gets_this_week

    _, buttons = tap(bot.unsubscribe)
    assert buttons == ['📅 Releases', '🔔 Subscribe', '⚙️ Settings']
    assert not bot.db.is_subscribed(3)


def test_scheduled_for_wednesday_ten_oclock_and_at_startup(bot):
    async def next_runs():
        app = build_application(bot, '123:test')
        app.job_queue.scheduler.start(paused=True)
        runs = [job.next_t for job in app.job_queue.jobs()]
        app.job_queue.scheduler.shutdown(wait=False)
        return sorted(runs)

    startup, weekly = asyncio.run(next_runs())
    assert (startup - datetime.now(WARSAW)).total_seconds() < 10
    weekly = weekly.astimezone(WARSAW)
    assert (weekly.strftime('%A'), weekly.hour, weekly.minute) == ('Wednesday', 10, 0)
