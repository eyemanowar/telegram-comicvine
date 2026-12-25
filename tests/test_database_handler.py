import sqlite3

import pytest
from database_helper import DbHandler, sort_key

@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr('database_helper.SQLITE_PATH', str(tmp_path / 'test.db'))
    db = DbHandler()
    db.init_db()
    return db

def test_add_and_get(db):
    db.add_user(1, "tester")
    db.add_series(1,"Batman")
    assert db.get_reading_list(1) == ['Batman'], f'Received list is {db.get_reading_list(1)}, when expected ["Batman"]'

def test_unique_user(db):
    db.add_user(1, "tester")
    db.add_user(1, 'tester')
    assert db.get_user(1) == [1], f'Received users list {db.get_user(1,)}, expected [1]'

def test_remove_series(db):
    db.add_user(1, "tester")
    db.add_series(1,"Batman")
    db.remove_series(1, 'Batman')
    assert db.get_reading_list(1) == [], f'Received list is {db.get_reading_list(1)}, when expected []'

def test_add_many_counts_only_new_titles(db):
    db.add_user(1, 'tester')
    assert db.add_many(1, 'Batman: Year One\n\nspider-man') == 2
    assert db.add_many(1, 'batman - year one\nSpider Man\nx-men') == 1
    assert db.get_reading_list(1) == ['batman: year one', 'spider-man', 'x-men']

def test_remove_many_removes_and_counts_only_followed_titles(db):
    db.add_user(1, 'tester')
    db.add_many(1, ['batman: year one', 'x-men'])
    assert db.remove_many(1, 'Batman - Year One\nnot in the list') == 1
    assert db.get_reading_list(1) == ['x-men']

def test_remove_many_removes_every_saved_spelling(db):
    db.add_user(1, 'tester')
    db.add_series(1, 'bone orchard- tenement')
    db.add_series(1, 'bone orchard - tenement')
    assert db.remove_many(1, 'bone orchard: tenement') == 1
    assert db.get_reading_list(1) == []

def test_sort_key_ignores_accents_and_leading_symbols():
    titles = ['Zorro', '【Oshi No Ko】', 'Élan', '#Batman', 'aquaman', '100 Bullets', '???']
    assert sorted(titles, key=sort_key) == ['100 Bullets', '???', 'aquaman', '#Batman', 'Élan', '【Oshi No Ko】', 'Zorro']

def test_init_db_upgrades_an_old_database_without_losing_data(tmp_path, monkeypatch):
    path = str(tmp_path / 'old.db')
    monkeypatch.setattr('database_helper.SQLITE_PATH', path)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, created_at TEXT, "
                 "filter_mode TEXT DEFAULT 'list_and_first')")
    conn.execute("INSERT INTO users (id, username, filter_mode) VALUES (1, 'tester', 'all')")
    conn.commit()
    conn.close()

    db = DbHandler()
    db.init_db()
    db.init_db()  # a second start must not fail

    assert db.get_filter_mode(1) == 'all'
    assert db.is_subscribed(1) is False

def test_pending_subscribers(db):
    for user_id in (1, 2, 3):
        db.add_user(user_id, 'tester')
    db.set_subscribed(1, True)
    db.set_subscribed(2, True)
    db.mark_digest_sent(1, '2026-12-28')
    assert db.get_pending_subscribers('2026-12-28') == [2]
    assert db.get_pending_subscribers('2027-01-04') == [1, 2]
