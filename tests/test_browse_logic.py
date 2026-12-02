"""modern_ui/browse_logic.py: the browse rules both UIs share. No network."""

import os
import sys
from unittest.mock import patch

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SIDECAR = os.path.join(ROOT, 'desktop', 'sidecar')
for path in (ROOT, SIDECAR):
    if path not in sys.path:
        sys.path.insert(0, path)

from modern_ui import browse_logic  # noqa: E402
from modern_ui.sites import SITES  # noqa: E402


def test_jable_pages_add_from_parameter():
    assert browse_logic.page_url('JableTV', 'https://jable.tv/latest-updates/', 3) == \
        'https://jable.tv/latest-updates/?from=3'
    assert browse_logic.page_url('JableTV', 'https://jable.tv/x/?sort=1', 2) == \
        'https://jable.tv/x/?sort=1&from=2'


def test_every_site_can_page_its_search():
    for site in SITES:
        url = browse_logic.search_page_url(site, 'ssis 001', 2)
        assert url.startswith('https://'), site


def test_search_from_all_uses_each_sites_own_search():
    # TnaFlix used to fall through to MissAV's search in the customtkinter app.
    assert 'tnaflix.com' in browse_logic.search_page_url('TnaFlix', 'abc', 1)
    assert 'missav' in browse_logic.search_page_url('MissAV', 'abc', 1)
    assert browse_logic.search_url('JableTV', 'a b') == 'https://jable.tv/search/a%20b/'


def test_empty_query_has_no_search_url():
    assert browse_logic.search_url('MissAV', '   ') == ''


def test_active_sites_keep_order_and_never_end_empty():
    assert browse_logic.active_site_keys({'MissAV'}) == [k for k in SITES if k != 'MissAV']
    assert browse_logic.active_site_keys(set(SITES)) == list(SITES)


def test_categories_fall_back_to_homepage_sections():
    browser = SITES['JableTV']['browser']
    with patch.object(browser, 'fetch_categories', side_effect=OSError('offline')):
        cats, failed = browse_logic.load_categories('JableTV')
    assert failed
    assert cats and all(c['section'] for c in cats)


def test_category_language_only_for_sites_that_have_one():
    calls = {}
    for site in ('MissAV', 'HanimeTV'):
        browser = SITES[site]['browser']

        def fake(*args, _site=site, **kwargs):
            calls[_site] = kwargs
            return []
        with patch.object(browser, 'fetch_categories', side_effect=fake):
            browse_logic.fetch_categories(site)
    assert 'lang' in calls['MissAV']
    assert calls['HanimeTV'] == {}


def test_sidebar_groups():
    jable = browse_logic.sidebar_tag_groups('JableTV')
    assert jable and all(slug for _g, items in jable for _n, _u, slug in items)
    missav = browse_logic.sidebar_tag_groups(
        'MissAV', [{'name': 'Cat', 'url': 'https://missav.ai/c'}, {'name': 'no url'}])
    assert missav[-1][1] == [('Cat', 'https://missav.ai/c', '')]
    assert not browse_logic.sidebar_uses_categories('JableTV')
    assert browse_logic.sidebar_uses_categories('SupJav')


@pytest.mark.parametrize('url,site_key,trusted', [
    ('https://img.supjav.com/t.jpg', 'SupJav', True),
    ('https://img.supjav.com/t.jpg', 'JableTV', False),
    ('http://img.supjav.com/t.jpg', 'SupJav', False),
    ('https://img.supjav.com.evil.example/t.jpg', 'SupJav', False),
])
def test_supjav_clearance_only_on_trusted_covers(url, site_key, trusted):
    with patch.object(browse_logic.config, 'get_cf_override',
                      return_value={'cookie': 'c', 'ua': 'UA'}):
        headers, cookies = browse_logic.thumbnail_request_context(url, site_key)
    assert (cookies is not None) == trusted
    assert (headers.get('User-Agent') == 'UA') == trusted


def test_sidecar_treats_supjav_hosts_as_supjav_covers():
    import fetchjav_api
    with patch.object(browse_logic.config, 'get_cf_override', return_value={'cookie': 'c'}):
        _h, cookies = fetchjav_api._thumb_request('https://img.supjav.com/t.jpg')
        _h, other = fetchjav_api._thumb_request('https://example.com/t.jpg')
    assert cookies is not None and other is None
