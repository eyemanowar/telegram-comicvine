from api_handler import ApiHandler
from database_helper import DbHandler, sort_key, title_key
# import json
import html
import re
from dotenv import load_dotenv
import os
import logging

logger = logging.getLogger(__name__)

load_dotenv('keys.env')
COMICVINE_API_KEY = os.getenv('COMICVINE_API_KEY')
db_path = os.getenv('DATABASE_PATH', 'reading_list.json')

class ComicVine:

    def __init__(self):
        self.api_key = COMICVINE_API_KEY
        self.params = {
            'api_key': self.api_key,
            'format': 'json',
            # 'filter': f'store_date:2025-06-10|2025-06-11',
            'field_list': 'name,store_date,issue_number,volume,image,description',
            'sort': 'volume:asc'
        }
        self.url = 'https://comicvine.gamespot.com/api/issues/'
        self.api_handler = ApiHandler()
        self.db_handler = DbHandler()
        self.db_handler.init_db()

    @staticmethod
    def prep_content(comic):
        image_obj = comic.get('image')
        image = image_obj.get('original_url') if image_obj else None
        title = comic['volume']['name']
        issue_number = comic['issue_number']
        link = comic['volume']['site_detail_url']
        comic_content = [
            {"tag": "p", "children": []},
            {"tag": "hr"},
            {"tag": "b", "children": [f"{title} #{issue_number}"]},
        ]
        if image:
            comic_content.append({"tag": "figure", "children": [
                {"tag": "img", "attrs": {"src": image}},
                {"tag": "figcaption", "children": [
                    {"tag": "a", "attrs": {"href": link}, "children": [f'{title}']}
                ]}
            ]})
        if comic['description']:
            cleaned_description = comic['description'].replace('</em>', ' ')
            cleaned_description = html.unescape(cleaned_description)
            description = re.sub(r'<.*?>', '', cleaned_description, flags=re.IGNORECASE).strip()
            if description:
                comic_content.append({"tag": "p", "children": [description]})
        return comic_content

    def fetch_issues(self, date):
        """Fetch every issue in the date range. ComicVine returns at most 100 per request."""
        issues = []
        while True:
            params = {**self.params, 'filter': f'store_date:{date[0]}|{date[1]}', 'offset': len(issues)}
            data = self.api_handler.get_request(url=self.url, params=params)
            issues += data['results']
            if not data['results'] or len(issues) >= data['number_of_total_results']:
                return issues

    def get_new_issues(self, date, user_id, issues=None):
        """Return the user's digest as (section name, comics) pairs, comics in alphabetical order.

        Each comic is a (title, Telegraph nodes) pair. Sections without comics are left out.
        Pass issues to reuse releases that were already fetched.
        """
        filter_mode = self.db_handler.get_filter_mode(user_id)
        following_comics = {title_key(title) for title in self.db_handler.get_reading_list(user_id)}
        if issues is None:
            issues = self.fetch_issues(date)
        issues = sorted(issues, key=lambda comic: sort_key(comic['volume']['name']))

        if filter_mode == 'all':
            sections = [('All Series', issues)]
        else:
            followed, first = [], []
            for comic in issues:
                if filter_mode != 'first' and title_key(comic['volume']['name']) in following_comics:
                    followed.append(comic)
                elif filter_mode != 'list' and comic['issue_number'] == '1':
                    first.append(comic)
            sections = [('First Issues', first), ('Reading List', followed)]

        return [
            (name, [(comic['volume']['name'], self.prep_content(comic)) for comic in comics])
            for name, comics in sections if comics
        ]
