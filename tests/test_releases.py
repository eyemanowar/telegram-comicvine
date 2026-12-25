from unittest.mock import MagicMock

import pytest
from releases import Releases, release_nodes

WEEK = ('2026-12-28', '2027-01-03')


def release(title, number='5', **changes):
    return {'id': 1, 'modified': 'today', 'title': title, 'number': number,
            'image': 'cover.jpg', 'link': None, 'description': None, **changes}


@pytest.fixture
def releases(tmp_path, monkeypatch):
    monkeypatch.setattr('database_helper.SQLITE_PATH', str(tmp_path / 'test.db'))
    releases = Releases()
    releases.metron = MagicMock()
    releases.comic_vine = MagicMock()
    releases.db.add_user(1, 'tester')
    return releases


@pytest.mark.parametrize('description', ['', None, '<p> </p>'])
def test_no_empty_paragraph_without_description(description):
    assert release_nodes(release('Batman', description=description))[-1]['tag'] == 'figure'


def test_description_is_cleaned():
    nodes = release_nodes(release('Batman', description='<p class="x">Rock &amp; roll</p>'))
    assert nodes[-1] == {'tag': 'p', 'children': ['Rock & roll']}


def test_missing_image_adds_no_figure():
    assert 'figure' not in [node['tag'] for node in release_nodes(release('Batman', image=None))]


@pytest.mark.parametrize('link, caption', [
    (None, 'Batman'), ('url', {'tag': 'a', 'attrs': {'href': 'url'}, 'children': ['Batman']})])
def test_caption_is_a_link_once_it_is_known(link, caption):
    assert release_nodes(release('Batman', link=link))[-1]['children'][1]['children'] == [caption]


@pytest.mark.parametrize('saved', ['batman: dark patterns', 'batman - dark patterns', 'Batman Dark Patterns'])
def test_followed_series_matches_whatever_the_symbols(releases, saved):
    releases.db.add_many(1, saved)
    releases.db.set_filter_mode(1, 'list')
    [(section, comics)] = releases.select([release('Batman: Dark Patterns'), release('Batman')], 1)
    assert section == 'Reading List'
    assert [title for title, _ in comics] == ['Batman: Dark Patterns']


@pytest.mark.parametrize('mode, expected', [
    ('list', [('Reading List', ['aquaman', 'Batman'])]),
    ('first', [('First Issues', ['aquaman', 'Zorro'])]),
    ('list_and_first', [('First Issues', ['Zorro']), ('Reading List', ['aquaman', 'Batman'])]),
    ('all', [('All Series', ['aquaman', 'Batman', 'Conan', 'Zorro'])]),
])
def test_sections_and_alphabetical_order(releases, mode, expected):
    releases.db.add_many(1, ['batman', 'aquaman'])
    releases.db.set_filter_mode(1, mode)
    week = [release('Zorro', '1'), release('Batman'), release('Conan'), release('aquaman', '1')]
    sections = releases.select(week, 1)
    assert [(name, [title for title, _ in comics]) for name, comics in sections] == expected


def test_saved_details_are_added_and_only_new_or_changed_ones_are_loaded(releases):
    releases.metron.fetch_releases.side_effect = lambda week: [release('Batman', id=1), release('Conan', id=2)]
    releases.metron.fetch_details.return_value = ('Text', 'link')

    first, second = releases.without_details(WEEK)
    releases.load_details(first)

    assert [r['id'] for r in releases.without_details(WEEK)] == [2]
    fetched, source = releases.fetch(WEEK)
    assert source == 'Metron'
    assert [(r['description'], r['link']) for r in fetched] == [('Text', 'link'), (None, None)]

    releases.metron.fetch_releases.side_effect = lambda week: [release('Batman', id=1, modified='later')]
    assert [r['id'] for r in releases.without_details(WEEK)] == [1]


def test_backup_is_used_only_when_allowed(releases):
    releases.metron.fetch_releases.side_effect = RuntimeError('down')
    releases.comic_vine.fetch_releases.return_value = ['release']
    assert releases.fetch(WEEK, use_backup=True) == (['release'], 'Comic Vine')
    with pytest.raises(RuntimeError):
        releases.fetch(WEEK)


@pytest.mark.parametrize('backup', [{'side_effect': AssertionError('bad status')}, {'return_value': []}])
def test_failed_or_empty_backup_is_an_error(releases, backup):
    releases.metron.fetch_releases.side_effect = RuntimeError('down')
    releases.comic_vine.fetch_releases.configure_mock(**backup)
    with pytest.raises(RuntimeError):
        releases.fetch(WEEK, use_backup=True)
