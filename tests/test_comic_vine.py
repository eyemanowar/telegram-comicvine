from unittest.mock import MagicMock

import pytest
from comic_vine import ComicVine

comic_desc = {
    'description': '<p>Hello comic test with description</p>',
    'issue_number': 72,
    'volume': {
        'name': 'Test comic with desc',
        'site_detail_url': 'https://comicvine.test/desc'
},
    'image': {
       'original_url' : 'https://encrypted-tbn2.gstatic.com/licensed-image?q=tbn:ANd9GcTMCYaYEiKdNJwgX5Rkoo3TDrKbHOyuLKssj3Cq5yW7Oj3k0EKnaTsQxRhkIJSFqVikp9MsEZHGb4ifgfJ3qjdCVhA'
    }
}

comic_no_desc = {
    'description': '',
    'issue_number': 73,
    'volume': {
    'name': 'Test comic no desc',
    'site_detail_url': 'https://comicvine.test/no-desc'
},    'image': {
       'original_url' : 'http://t1.gstatic.com/licensed-image?q=tbn:ANd9GcQBmHHHq9Hb_hgCm78dX70sKcoUmJTqYzVsALNOWXvSPKlVf7NPjj5-Fd53nSSJKcVXCO9wQO3ymycfCMf_bt2hV5U'
    }
}

@pytest.mark.parametrize('description', ['', None, '<p> </p>'])
def test_no_empty_paragraph_without_description(description):
    result = ComicVine.prep_content({**comic_no_desc, 'description': description})
    assert result[-1]['tag'] == 'figure'

def test_format_comic_desc():
    result = ComicVine.prep_content(comic_desc)
    assert result[-1]['children'] == ['Hello comic test with description']


def make_issue(name, number='5'):
    return {'description': '', 'issue_number': number, 'image': None,
            'volume': {'name': name, 'site_detail_url': 'https://comicvine.test/x'}}


@pytest.fixture
def comicvine(tmp_path, monkeypatch):
    monkeypatch.setattr('database_helper.SQLITE_PATH', str(tmp_path / 'test.db'))
    comicvine = ComicVine()
    comicvine.api_handler = MagicMock()
    comicvine.db_handler.add_user(1, 'tester')
    return comicvine


def test_missing_image_adds_no_figure():
    assert 'figure' not in [node['tag'] for node in ComicVine.prep_content(make_issue('Batman'))]


@pytest.mark.parametrize('saved', ['batman: dark patterns', 'batman - dark patterns', 'Batman Dark Patterns'])
def test_followed_series_matches_whatever_the_symbols(comicvine, saved):
    comicvine.db_handler.add_many(1, saved)
    comicvine.db_handler.set_filter_mode(1, 'list')
    comicvine.api_handler.get_request.return_value = {
        'results': [make_issue('Batman: Dark Patterns'), make_issue('Batman')], 'number_of_total_results': 2}

    [(section, comics)] = comicvine.get_new_issues(('2026-12-21', '2026-12-27'), 1)

    assert section == 'Reading List'
    assert [title for title, _ in comics] == ['Batman: Dark Patterns']


@pytest.mark.parametrize('mode, expected', [
    ('list', [('Reading List', ['aquaman', 'Batman'])]),
    ('first', [('First Issues', ['aquaman', 'Zorro'])]),
    ('list_and_first', [('First Issues', ['Zorro']), ('Reading List', ['aquaman', 'Batman'])]),
    ('all', [('All Series', ['aquaman', 'Batman', 'Conan', 'Zorro'])]),
])
def test_sections_and_alphabetical_order(comicvine, mode, expected):
    comicvine.db_handler.add_many(1, ['batman', 'aquaman'])
    comicvine.db_handler.set_filter_mode(1, mode)
    issues = [make_issue('Zorro', '1'), make_issue('Batman'), make_issue('Conan'), make_issue('aquaman', '1')]
    comicvine.api_handler.get_request.return_value = {'results': issues, 'number_of_total_results': 4}

    sections = comicvine.get_new_issues(('2026-12-21', '2026-12-27'), 1)

    assert [(name, [title for title, _ in comics]) for name, comics in sections] == expected


def test_fetches_every_page(comicvine):
    pages = {0: [make_issue('A')] * 100, 100: [make_issue('B')] * 30}
    comicvine.api_handler.get_request.side_effect = lambda url, params: {
        'results': pages[params['offset']], 'number_of_total_results': 130}

    assert len(comicvine.fetch_issues(('2026-12-21', '2026-12-27'))) == 130
    assert comicvine.api_handler.get_request.call_count == 2


def test_all_series_includes_descriptions(comicvine):
    comicvine.db_handler.set_filter_mode(1, 'all')
    comicvine.api_handler.get_request.return_value = {'results': [comic_desc], 'number_of_total_results': 1}

    [(_, [(_, nodes)])] = comicvine.get_new_issues(('2026-12-21', '2026-12-27'), 1)

    assert nodes[-1] == {'tag': 'p', 'children': ['Hello comic test with description']}
