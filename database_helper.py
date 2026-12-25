import sqlite3
from dotenv import load_dotenv
import os
import re
import unicodedata
import logging

logger = logging.getLogger(__name__)
load_dotenv('keys.env')
SQLITE_PATH = os.getenv('SQLITE_PATH', 'comics.db')

users_table = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT, 
    filter_mode TEXT DEFAULT 'list_and_first',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    subscribed INTEGER NOT NULL DEFAULT 0,
    last_digest_week TEXT
);
"""

release_details_table = """
CREATE TABLE IF NOT EXISTS release_details (
    id INTEGER PRIMARY KEY,
    modified TEXT NOT NULL,
    description TEXT NOT NULL,
    link TEXT
);
"""

# Columns added after the first release. init_db adds them to databases that lack them.
new_user_columns = {
    'filter_mode': "TEXT DEFAULT 'list_and_first'",
    'subscribed': 'INTEGER NOT NULL DEFAULT 0',
    'last_digest_week': 'TEXT',
}

reading_list_table =   """
CREATE TABLE IF NOT EXISTS reading_list (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    series_name TEXT NOT NULL,
    added_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, series_name),
    FOREIGN KEY(user_id) REFERENCES users(id)
);
"""

def title_key(title):
    """Form of a title used only for comparing: no case, spaces, dashes, commas or colons."""
    return re.sub(r'[-\u2013\u2014,:\s]', '', title.lower())


def sort_key(title):
    """Form of a title used for alphabetical order: no case, accents or leading symbols."""
    plain = ''.join(c for c in unicodedata.normalize('NFKD', title) if not unicodedata.combining(c)).casefold()
    return re.sub(r'^[\W_]+', '', plain) or plain


class DbHandler:

    @staticmethod
    def open_connection():
        conn = sqlite3.connect(SQLITE_PATH)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        conn = self.open_connection()
        conn.execute(users_table)
        existing = {row['name'] for row in conn.execute("PRAGMA table_info(users)")}
        for column, definition in new_user_columns.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        conn.execute(reading_list_table)
        conn.execute(release_details_table)
        conn.commit()
        conn.close()

    def add_user(self, chat_id, user):
        conn = self.open_connection()
        conn.execute("INSERT OR IGNORE INTO users (id, username) VALUES (?, ?)", (chat_id,user))
        conn.commit()
        conn.close()

    def add_series(self, user_id, series_name):
        conn = self.open_connection()
        conn.execute("INSERT OR IGNORE INTO reading_list (user_id, series_name) VALUES (?, ?)", (user_id, series_name))
        conn.commit()
        conn.close()

    def get_reading_list(self,user_id):
        conn = self.open_connection()
        cursor = conn.execute("SELECT series_name from reading_list WHERE user_id = ?", (user_id,))
        rows = cursor.fetchall()
        conn.close()
        return [row['series_name'] for row in rows]

    def remove_series(self, user_id, series_name):
        conn = self.open_connection()
        conn.execute("DELETE from reading_list WHERE user_id = ? AND series_name = ?", (user_id, series_name))
        conn.commit()
        conn.close()

    def get_user(self, id):
        conn = self.open_connection()
        cursor = conn.execute("SELECT id from users WHERE id = ?", (id,))
        rows = cursor.fetchall()
        conn.close()
        return [row['id'] for row in rows]

    @staticmethod
    def split_titles(comic_list):
        if isinstance(comic_list, str):
            comic_list = comic_list.split('\n')
        return [comic.strip().lower() for comic in comic_list]

    def add_many(self, user_id, comic_list):
        """Add titles, skipping ones already followed. Returns how many were new."""
        followed = {title_key(title) for title in self.get_reading_list(user_id)}
        added = 0
        for title in self.split_titles(comic_list):
            key = title_key(title)
            if not key or key in followed:
                continue
            self.add_series(user_id, title)
            followed.add(key)
            added += 1
        return added

    def remove_many(self, user_id, comic_list):
        """Remove every saved spelling of the given titles. Returns how many titles were found."""
        saved = {}
        for title in self.get_reading_list(user_id):
            saved.setdefault(title_key(title), []).append(title)
        removed = 0
        for title in self.split_titles(comic_list):
            spellings = saved.pop(title_key(title), [])
            for spelling in spellings:
                self.remove_series(user_id, spelling)
            if spellings:
                removed += 1
        return removed

    def get_filter_mode(self,user_id):
        conn = self.open_connection()
        row = conn.execute("SELECT filter_mode from users WHERE id = ?", (user_id,))
        filter_mode = row.fetchone()
        conn.close()
        if not filter_mode:
            return "list_and_first"
        return filter_mode['filter_mode']

    def set_filter_mode(self,user_id, mode):
        conn = self.open_connection()
        row = conn.execute('UPDATE users SET filter_mode = ? WHERE id = ?', (mode, user_id))
        conn.commit()
        conn.close()

    def set_subscribed(self, user_id, subscribed):
        conn = self.open_connection()
        conn.execute("UPDATE users SET subscribed = ? WHERE id = ?", (int(subscribed), user_id))
        conn.commit()
        conn.close()

    def is_subscribed(self, user_id):
        conn = self.open_connection()
        row = conn.execute("SELECT subscribed FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.close()
        return bool(row and row['subscribed'])

    def get_pending_subscribers(self, week_start):
        """Subscribers who haven't been sent the digest for the week starting on this date."""
        conn = self.open_connection()
        rows = conn.execute(
            "SELECT id FROM users WHERE subscribed = 1 AND last_digest_week IS NOT ? ORDER BY id",
            (week_start,)).fetchall()
        conn.close()
        return [row['id'] for row in rows]

    def mark_digest_sent(self, user_id, week_start):
        conn = self.open_connection()
        conn.execute("UPDATE users SET last_digest_week = ? WHERE id = ?", (week_start, user_id))
        conn.commit()
        conn.close()

    def get_release_details(self):
        conn = self.open_connection()
        rows = conn.execute("SELECT id, modified, description, link FROM release_details").fetchall()
        conn.close()
        return {row['id']: row for row in rows}

    def save_release_details(self, release_id, modified, description, link):
        conn = self.open_connection()
        conn.execute("INSERT OR REPLACE INTO release_details (id, modified, description, link) VALUES (?, ?, ?, ?)",
                     (release_id, modified, description, link))
        conn.commit()
        conn.close()
