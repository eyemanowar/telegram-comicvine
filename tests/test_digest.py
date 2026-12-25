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
    bot.releases.fetch = MagicMock(return_value=(['releases'], 'Metron'))
    bot.releases.select = MagicMock(return_value=[('Reading List', [])])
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
    assert bot.releases.fetch.call_count == 1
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


@pytest.mark.parametrize('source', ['releases', 'telegraph'])
def test_retries_when_a_service_is_down_and_then_gives_up(bot, source):
    if source == 'releases':
        bot.releases.fetch.side_effect = RuntimeError('down')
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
    bot.releases.select.return_value = []
    bot.db.set_filter_mode(1, mode)
    message = run(bot).bot.send_message.call_args_list[0].args[1]
    assert message.startswith('No releases for Dec 28 – Jan 3 with your filter.')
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
        return reply.args[0], [button.text for row in reply.kwargs['reply_markup'].keyboard for button in row]

    text, buttons = tap(bot.subscribe)
    assert text.endswith(f'starting {first}.')
    assert buttons == ['📅 This week', '⏭ Next week', '🔕 Unsubscribe', '⚙️ Settings']
    assert (3 in bot.db.get_pending_subscribers(WEEK[0])) is gets_this_week

    _, buttons = tap(bot.unsubscribe)
    assert buttons == ['📅 This week', '⏭ Next week', '🔔 Subscribe', '⚙️ Settings']
    assert not bot.db.is_subscribed(3)


def test_scheduled_for_wednesday_ten_oclock_and_at_startup(bot):
    async def next_runs():
        app = build_application(bot, '123:test')
        app.job_queue.scheduler.start(paused=True)
        runs = [job.next_t for job in app.job_queue.jobs()]
        app.job_queue.scheduler.shutdown(wait=False)
        return sorted(runs)

    startup, details, weekly = sorted(asyncio.run(next_runs()), key=lambda run: (run.astimezone(WARSAW).hour == 10 and run.minute == 0 and run.second == 0, run))
    assert 5.9 < (details - datetime.now(WARSAW)).total_seconds() / 3600 < 6.1
    assert (startup - datetime.now(WARSAW)).total_seconds() < 10
    weekly = weekly.astimezone(WARSAW)
    assert (weekly.strftime('%A'), weekly.hour, weekly.minute) == ('Wednesday', 10, 0)


def test_backup_source_is_only_used_on_the_last_try(bot):
    bot.releases.fetch.side_effect = RuntimeError('down')
    for retries in range(DIGEST_RETRIES + 1):
        run(bot, retries=retries)
    assert [call.args[1] for call in bot.releases.fetch.call_args_list] == [False] * DIGEST_RETRIES + [True]


def test_two_runs_at_once_send_only_one_digest(bot):
    context = SimpleNamespace(bot=SimpleNamespace(send_message=AsyncMock()), job=SimpleNamespace(data=None),
                              job_queue=MagicMock())

    async def both():
        await asyncio.gather(bot.send_digests(context), bot.send_digests(context))
    asyncio.run(both())
    assert receivers(context) == [1, 2]


@pytest.fixture
def pauses(bot, monkeypatch):
    pauses = AsyncMock()
    monkeypatch.setattr('bot.asyncio.sleep', pauses)
    bot.date.get_the_next_week.return_value = ('2027-01-04', '2027-01-10')
    bot.releases.without_details = MagicMock(side_effect=[['a', 'b'], ['c', 'd', 'e']])
    bot.releases.load_details = MagicMock()
    return pauses


def test_details_are_loaded_for_both_weeks_with_pauses(bot, pauses):
    asyncio.run(bot.load_details(None))
    assert [call.args[0] for call in bot.releases.load_details.call_args_list] == ['a', 'b', 'c', 'd', 'e']
    assert pauses.await_count == 5


def test_one_failed_detail_is_skipped(bot, pauses):
    bot.releases.load_details.side_effect = [RuntimeError('429'), None, None, None, None]
    asyncio.run(bot.load_details(None))
    assert bot.releases.load_details.call_count == 5


def test_loading_details_stops_when_metron_is_down_but_the_digest_still_goes_out(bot, pauses):
    bot.releases.load_details.side_effect = RuntimeError('down')
    context = SimpleNamespace(bot=SimpleNamespace(send_message=AsyncMock()), job=SimpleNamespace(data=None),
                              job_queue=MagicMock())
    asyncio.run(bot.on_startup(context))
    assert bot.releases.load_details.call_count == 3
    assert receivers(context) == [1, 2]
