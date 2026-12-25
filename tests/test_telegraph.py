from unittest.mock import MagicMock

import pytest
import requests

import telegraph
from telegraph import Telegraph, build_pages, content_size

LIMIT = 10_000


def comics(count, size=500, letter='A'):
    return [(f'{letter}{i}', [{'tag': 'p', 'children': [f'{letter}{i} '.ljust(size, 'x')]}]) for i in range(count)]


def titles(content):
    return [node['children'][0].split()[0] for node in content if node['tag'] == 'p']


def test_everything_that_fits_goes_on_one_page():
    [(label, content)] = build_pages([('First Issues', comics(5)), ('Reading List', comics(5, letter='B'))], LIMIT)
    assert label == 'First Issues + Reading List'
    assert len(titles(content)) == 10


def test_sections_are_separated_before_being_split():
    pages = build_pages([('First Issues', comics(10)), ('Reading List', comics(30, letter='B'))], LIMIT)
    assert [label for label, _ in pages] == ['First Issues', 'Reading List. Part 1', 'Reading List. Part 2']


@pytest.mark.parametrize('sizes', [[500] * 97, [100, 4000] * 20, [4000] * 7, [9000, 100, 9000, 100]])
def test_split_keeps_every_comic_in_order_within_the_limit(sizes):
    section = [comics(i + 1, size)[-1] for i, size in enumerate(sizes)]
    pages = build_pages([('Reading List', section)], LIMIT)
    assert [title for _, content in pages for title in titles(content)] == [title for title, _ in section]
    assert all(content_size(content) <= LIMIT for _, content in pages)


def test_parts_have_similar_sizes():
    sizes = [content_size(content) for _, content in build_pages([('Reading List', comics(45))], LIMIT)]
    assert len(sizes) == 3
    assert max(sizes) - min(sizes) < 1200  # about two comics


def test_all_series_parts_show_their_letters():
    pages = build_pages([('All Series', comics(10) + comics(10, letter='M') + comics(10, letter='Z'))], LIMIT)
    assert [label for label, _ in pages] == ['All Series. Part 1 (A–M)', 'All Series. Part 2 (M–Z)']


def test_nothing_to_publish():
    assert build_pages([]) == []


def test_failed_page_is_retried_and_does_not_hide_the_others(monkeypatch):
    monkeypatch.setattr(telegraph.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(telegraph, 'build_pages', lambda sections: [('One', []), ('Two', []), ('Three', [])])
    ok = lambda url: {'result': {'url': url}}
    tg = Telegraph()
    tg.make_post = MagicMock(side_effect=[requests.Timeout(), ok('u1'), None, None, ok('u3')])
    assert tg.publish(['anything'], 'Title', ['footer']) == [('One', 'u1'), ('Two', None), ('Three', 'u3')]
    assert tg.make_post.call_args.args == (['footer'], 'Title')
