import os

import requests
from dotenv import load_dotenv

load_dotenv('keys.env')

REQUEST_TIMEOUT = 30  # seconds


class Metron:
    """Comic releases from metron.cloud, which lists them weeks ahead. Allows 20 requests a minute."""

    def __init__(self):
        self.url = 'https://metron.cloud/api/issue/'
        self.auth = (os.getenv('METRON_USERNAME') or '', os.getenv('METRON_PASSWORD') or '')
        self.headers = {'User-Agent': 'comic-release-bot/1.0'}

    def get(self, url, params=None):
        try:
            response = requests.get(url, params=params, auth=self.auth, headers=self.headers, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            raise RuntimeError(f"Metron request failed: {e}")

    def fetch_releases(self, week):
        """Every release in the week. The list has no descriptions or links; see fetch_details."""
        url, params = self.url, {'store_date_range_after': week[0], 'store_date_range_before': week[1]}
        issues = []
        while url:
            page = self.get(url, params)
            issues += page['results']
            url, params = page['next'], None  # the next link already contains the parameters
        return [{
            'id': issue['id'],
            'modified': issue['modified'],
            'title': issue['series']['name'],
            'number': issue['number'],
            'image': issue['image'],
            'link': None,
            'description': None,
        } for issue in issues]

    def fetch_details(self, issue_id):
        """The (description, link) of one release."""
        issue = self.get(f'{self.url}{issue_id}/')
        return issue.get('desc') or '', issue.get('resource_url')
