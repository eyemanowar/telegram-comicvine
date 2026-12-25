from unittest.mock import MagicMock, patch

import pytest
import requests
from metron import Metron

WEEK = ('2026-12-28', '2027-01-03')


def issue(number):
    return {'id': number, 'modified': 'today', 'number': str(number), 'image': 'cover.jpg', 'series': {'name': 'Batman'}}


@patch('metron.requests.get')
def test_fetches_every_page(get):
    get.return_value.json.side_effect = [
        {'results': [issue(1)], 'next': 'https://metron.cloud/page2'}, {'results': [issue(2)], 'next': None}]

    releases = Metron().fetch_releases(WEEK)

    assert [release['number'] for release in releases] == ['1', '2']
    assert releases[0] == {'id': 1, 'modified': 'today', 'title': 'Batman', 'number': '1',
                           'image': 'cover.jpg', 'link': None, 'description': None}
    assert get.call_args_list[0].kwargs['params'] == {
        'store_date_range_after': '2026-12-28', 'store_date_range_before': '2027-01-03'}


@patch('metron.requests.get')
def test_details(get):
    get.return_value.json.return_value = {'desc': None, 'resource_url': 'link'}
    assert Metron().fetch_details(5) == ('', 'link')
    assert get.call_args.args[0].endswith('/issue/5/')


@patch('metron.requests.get')
@pytest.mark.parametrize('error', [requests.Timeout('slow'), requests.HTTPError('429')])
def test_errors(get, error):
    response = MagicMock()
    response.raise_for_status.side_effect = error
    get.return_value = response
    with pytest.raises(RuntimeError):
        Metron().fetch_releases(WEEK)
