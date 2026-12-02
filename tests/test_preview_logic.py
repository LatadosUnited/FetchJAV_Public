"""modern_ui/preview_logic.py: preview rules both UIs share. No network."""

import os
import sys
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from modern_ui import preview_logic as pl  # noqa: E402
from modern_ui.sites import SITES  # noqa: E402


def test_codes_and_series_prefix_from_text():
    assert pl.code_in_text('Watch ssis-001 now') == 'SSIS-001'
    assert pl.code_in_text('no code here') == ''
    assert pl.series_prefix_in_text('dldss 123 something') == 'DLDSS'


def test_metadata_values_merge_keys_without_duplicates():
    data = {'actress': 'Aoi', 'cast': ['Aoi', ' Mei ', ''], 'models': None}
    assert pl.metadata_values(data, *pl.INFO_KEYS['actress']) == ['Aoi', 'Mei']


def test_tags_from_any_key_and_comma_strings():
    v = {'tags': 'Drama, Office', 'categories': ['office', 'Story'], 'keywords': None}
    assert pl.tag_list(v) == ['Drama', 'Office', 'office', 'Story']
    assert pl.tag_set(v) == {'drama', 'office', 'story'}
    assert pl.tag_list(['a', 'a', ' b ']) == ['a', 'b']


def test_pool_skips_open_video_duplicates_and_other_sites():
    pool = pl.CandidatePool('https://jable.tv/videos/cur/', 'JableTV', all_sites=False)
    pool.add_all([
        {'url': 'https://jable.tv/videos/cur/'},
        {'url': 'https://jable.tv/videos/a/', 'site': 'JableTV', 'img': 'i.jpg'},
        {'page_url': 'https://jable.tv/videos/a/', 'site_name': 'JableTV'},
        {'url': 'https://missav.ai/b', 'site_name': 'MissAV'},
    ])
    assert [c['url'] for c in pool.items] == ['https://jable.tv/videos/a/']
    assert pool.items[0]['thumbnail'] == 'i.jpg'
    everywhere = pl.CandidatePool('', 'JableTV', all_sites=True)
    everywhere.add({'url': 'https://missav.ai/b', 'site_name': 'MissAV'})
    assert len(everywhere) == 1


def test_pool_search_tags_results_with_the_site_and_logs_failures():
    errors = []
    with patch.object(SITES['MissAV']['browser'], 'search',
                      return_value=[{'url': 'https://missav.ai/x', 'title': 'X'}]), \
            patch.object(SITES['SupJav']['browser'], 'search', side_effect=OSError('down')):
        pool = pl.CandidatePool(all_sites=True)
        pool.add_search(['MissAV', 'SupJav'], 'term', lambda *a: errors.append(a[:2]))
    assert pool.items[0]['site_name'] == 'MissAV'
    assert errors == [('SupJav', 'term')]


def test_rank_by_shared_tags_is_stable():
    cands = [
        {'url': '1', 'tags': ['x']},
        {'url': '2', 'tags': ['a', 'b']},
        {'url': '3', 'tags': ['a']},
        {'url': '4', 'tags': []},
    ]
    assert [c['url'] for c in pl.rank_by_shared_tags(cands, ['A', 'b'])] == ['2', '3', '1', '4']


def test_same_code_copies_are_not_recommended():
    video = {'url': 'https://jable.tv/videos/ssis-001/', 'title': 'SSIS-001'}
    cands = [{'url': 'https://missav.ai/ssis-001', 'title': 'SSIS-001 copy'},
             {'url': 'https://missav.ai/abc-123', 'title': 'ABC-123'}]
    assert [c['url'] for c in pl.without_same_code(cands, video)] == ['https://missav.ai/abc-123']


def test_untagged_with_codes_limits_and_skips_tagged():
    cands = [{'url': f'https://missav.ai/abc-{100 + i}', 'title': f'ABC-{100 + i}'} for i in range(12)]
    cands[0]['tags'] = ['done']
    picked = pl.untagged_with_codes(cands)
    assert len(picked) == pl.CATEGORY_TAG_FETCHES
    assert picked[0][0] is cands[1]


def test_fetch_tags_by_code_keeps_answers_and_drops_failures():
    def fake(code):
        if code == 'BAD-001':
            raise OSError('down')
        return [code.lower()]
    with patch('metadata_fetcher.fetch_tags_for_code', side_effect=fake):
        found = pl.fetch_tags_by_code(['ABC-001', 'BAD-001', 'ABC-001', ''])
    assert found == {'ABC-001': ['abc-001'], 'BAD-001': []}


def test_series_terms_and_order():
    assert pl.series_search_terms('Big Long Series Name') == ['Big Long Series Name', 'Big Long']
    assert pl.series_search_terms('Short') == ['Short']
    vids = [{'title': 'B', '_series_part': 0}, {'title': 'A', '_series_part': 2},
            {'title': 'C', '_series_part': 1}]
    with patch.object(pl, 'extract_series_info', return_value=('', 0, '')):
        assert [v['title'] for v in sorted(vids, key=pl.series_sort_key)] == ['C', 'A', 'B']


def test_target_sites_follow_search_all_and_hidden_sites():
    assert pl.target_sites('MissAV', False) == ['MissAV']
    assert pl.target_sites('MissAV', True, {'MissAV'}) == [k for k in SITES if k != 'MissAV']
