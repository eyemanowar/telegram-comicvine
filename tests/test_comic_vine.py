from unittest.mock import MagicMock

import pytest
from comic_vine import ComicVine

WEEK = ('2026-12-21', '2026-12-27')


@pytest.fixture
def comic_vine():
    comic_vine = ComicVine()
    comic_vine.api_handler = MagicMock()
    return comic_vine


def test_fetches_every_page(comic_vine):
    pages = {0: ['issue'] * 100, 100: ['issue'] * 30}
    comic_vine.api_handler.get_request.side_effect = lambda url, params: {
        'results': pages[params['offset']], 'number_of_total_results': 130}

    assert len(comic_vine.fetch_issues(WEEK)) == 130
    assert comic_vine.api_handler.get_request.call_count == 2


@pytest.mark.parametrize('image, url', [({'original_url': 'cover.jpg'}, 'cover.jpg'), (None, None)])
def test_releases_have_the_common_form(comic_vine, image, url):
    comic_vine.api_handler.get_request.return_value = {'number_of_total_results': 1, 'results': [{
        'issue_number': '1', 'description': '<p>Text</p>', 'image': image,
        'volume': {'name': 'Batman', 'site_detail_url': 'link'}}]}
    assert comic_vine.fetch_releases(WEEK) == [
        {'title': 'Batman', 'number': '1', 'image': url, 'link': 'link', 'description': '<p>Text</p>'}]
