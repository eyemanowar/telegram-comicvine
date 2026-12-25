import html
import logging
import re

from comic_vine import ComicVine
from database_helper import DbHandler, sort_key, title_key
from metron import Metron

logger = logging.getLogger(__name__)

SOURCES = {'Metron': 'https://metron.cloud', 'Comic Vine': 'https://comicvine.gamespot.com'}


def clean_description(description):
    text = html.unescape((description or '').replace('</em>', ' '))
    return re.sub(r'<.*?>', '', text).strip()


def release_nodes(release):
    """Telegraph nodes for one release."""
    title = release['title']
    nodes = [
        {"tag": "p", "children": []},
        {"tag": "hr"},
        {"tag": "b", "children": [f"{title} #{release['number']}"]},
    ]
    if release['image']:
        caption = {"tag": "a", "attrs": {"href": release['link']}, "children": [title]} if release['link'] else title
        nodes.append({"tag": "figure", "children": [
            {"tag": "img", "attrs": {"src": release['image']}},
            {"tag": "figcaption", "children": [caption]},
        ]})
    description = clean_description(release['description'])
    if description:
        nodes.append({"tag": "p", "children": [description]})
    return nodes


def credit_nodes(source):
    return [{"tag": "hr"}, {"tag": "p", "children": [
        "Release data: ", {"tag": "a", "attrs": {"href": SOURCES[source]}, "children": [source]}]}]


class Releases:
    """Weekly releases from Metron, with Comic Vine as a backup, and each user's selection of them."""

    def __init__(self):
        self.metron = Metron()
        self.comic_vine = ComicVine()
        self.db = DbHandler()
        self.db.init_db()

    def fetch(self, week, use_backup=False):
        """Return (releases, source name). Raises RuntimeError if they can't be fetched.

        The backup only makes sense for the current week, because Comic Vine
        doesn't list releases ahead of time.
        """
        try:
            releases = self.metron.fetch_releases(week)
        except RuntimeError as e:
            if not use_backup:
                raise
            logger.error("Metron failed, using Comic Vine", exc_info=e)
            try:
                releases = self.comic_vine.fetch_releases(week)
            except AssertionError as error:
                raise RuntimeError(f"Comic Vine failed too: {error}")
            if not releases:
                raise RuntimeError("Comic Vine has no releases for this week yet")
            return releases, 'Comic Vine'

        details = self.db.get_release_details()
        for release in releases:
            if release['id'] in details:
                release['description'] = details[release['id']]['description']
                release['link'] = details[release['id']]['link']
        return releases, 'Metron'

    def select(self, releases, user_id):
        """Return the user's digest as (section name, comics) pairs, comics in alphabetical order.

        Each comic is a (title, Telegraph nodes) pair. Sections without comics are left out.
        """
        filter_mode = self.db.get_filter_mode(user_id)
        following = {title_key(title) for title in self.db.get_reading_list(user_id)}
        releases = sorted(releases, key=lambda release: sort_key(release['title']))

        if filter_mode == 'all':
            sections = [('All Series', releases)]
        else:
            followed, first = [], []
            for release in releases:
                if filter_mode != 'first' and title_key(release['title']) in following:
                    followed.append(release)
                elif filter_mode != 'list' and release['number'] == '1':
                    first.append(release)
            sections = [('First Issues', first), ('Reading List', followed)]

        return [(name, [(release['title'], release_nodes(release)) for release in chosen])
                for name, chosen in sections if chosen]

    def without_details(self, week):
        """Metron releases whose details aren't saved yet, or have changed since."""
        saved = self.db.get_release_details()
        return [release for release in self.metron.fetch_releases(week)
                if release['id'] not in saved or saved[release['id']]['modified'] != release['modified']]

    def load_details(self, release):
        description, link = self.metron.fetch_details(release['id'])
        self.db.save_release_details(release['id'], release['modified'], description, link)
