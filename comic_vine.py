from api_handler import ApiHandler
from dotenv import load_dotenv
import os

load_dotenv('keys.env')
COMICVINE_API_KEY = os.getenv('COMICVINE_API_KEY')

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

    def fetch_issues(self, date):
        """Fetch every issue in the date range. ComicVine returns at most 100 per request."""
        issues = []
        while True:
            params = {**self.params, 'filter': f'store_date:{date[0]}|{date[1]}', 'offset': len(issues)}
            data = self.api_handler.get_request(url=self.url, params=params)
            issues += data['results']
            if not data['results'] or len(issues) >= data['number_of_total_results']:
                return issues

    def fetch_releases(self, week):
        """Every release in the week, in the same form as Metron's."""
        return [{
            'title': issue['volume']['name'],
            'number': issue['issue_number'],
            'image': (issue.get('image') or {}).get('original_url'),
            'link': issue['volume'].get('site_detail_url'),
            'description': issue['description'],
        } for issue in self.fetch_issues(week)]
