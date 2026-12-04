"""XHamster adapter, without the network."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import M3U8Sites  # noqa: E402
import video_preview  # noqa: E402
from M3U8Sites import SiteXHamster as xh  # noqa: E402
from M3U8Sites import ytdlp_source  # noqa: E402
from modern_ui import browse_logic  # noqa: E402

FIXTURES = Path(__file__).parent / 'fixtures' / 'xhamster'
VIDEO = 'https://xhamster.com/videos/quicky-on-the-street-xhvKMYnG'


def _data(name):
    return xh.page_data((FIXTURES / name).read_text(encoding='utf-8'))


@pytest.mark.parametrize('url,vid', [
    (VIDEO, 'xhvKMYnG'),
    ('https://xhamster.com/videos/quicky-on-the-street-xhvKMYnG/', 'xhvKMYnG'),
    ('https://pt.xhamster.com/videos/some-title-12345', '12345'),
    ('https://xhamster2.com/videos/some-title-xhAbC', 'xhAbC'),
    ('https://xhamster.desi/videos/some-title-xhAbC?ref=x', 'xhAbC'),
    ('https://xhamster.com/categories/amateur', ''),
    ('https://xhamster.com.evil.example/videos/a-xh1', ''),
    ('https://notxhamster.com/videos/a-xh1', ''),
    ('', ''),
])
def test_video_id(url, vid):
    assert xh.video_id(url) == vid
    assert (xh.SiteXHamster.validate_url(url) or '') == vid


def test_listing_reads_the_longest_video_list():
    videos = xh.parse_videos(_data('listing.html'), 'https://xhamster.com/newest')
    assert len(videos) == 3  # not the one-video extra row, not the photos
    first = videos[0]
    assert first == {
        'url': VIDEO,
        'title': 'Quicky on the Street',
        'thumbnail': first['thumbnail'],
        'duration': '01:36',
        'site_name': 'XHamster',
        'uploader': 'UserBitch1',
        '_source_listing_url': 'https://xhamster.com/newest',
    }
    assert first['thumbnail'].startswith('https://ic-vt-nss.xhcdn.com/')


def test_pages_without_data_give_nothing():
    assert xh.page_data('<html></html>') == {}
    assert xh.page_data('<script>window.initials={broken</script>') == {}
    assert xh.parse_videos({}) == []


def test_categories_split_into_trending_categories_and_countries():
    cats = xh.parse_categories(_data('categories.html'))
    groups = {c['name']: c['group'] for c in cats}
    assert groups['Amateur'] == 'trending'
    assert groups['AI'] == 'categories'
    assert groups['Afghan'] == 'countries'
    assert 'Porn In English' not in groups  # language groups are left out
    names = [c['name'] for c in cats if c['group'] != 'trending']
    assert names == sorted(names, key=str.casefold)


def test_sidebar_groups():
    cats = xh.parse_categories(_data('categories.html'))
    groups = dict(browse_logic.sidebar_tag_groups('XHamster', cats))
    labels = list(groups)
    assert labels[0] == browse_logic.T('browse_category')
    assert labels[1:] == ['Trending', browse_logic.T('sidebar_categories'), 'Countries']
    assert ('Newest', 'https://xhamster.com/newest', '') in groups[labels[0]]


def test_category_list_falls_back_when_the_site_fails(monkeypatch):
    monkeypatch.setattr(xh.XHamsterBrowser, '_categories_cache', None)
    monkeypatch.setattr(xh, '_request', lambda *a, **k: (_ for _ in ()).throw(OSError('down')))
    cats = xh.XHamsterBrowser.fetch_categories()
    assert [c['name'] for c in cats] == [n for n, _ in xh.XHamsterBrowser.FALLBACK_CATEGORIES]


@pytest.mark.parametrize('base,page,expected', [
    ('https://xhamster.com/newest', 1, 'https://xhamster.com/newest'),
    ('https://xhamster.com/newest', 2, 'https://xhamster.com/newest/2'),
    ('https://xhamster.com/newest/2', 3, 'https://xhamster.com/newest/3'),
    ('https://xhamster.com/newest/4', 1, 'https://xhamster.com/newest'),
    ('https://xhamster.com/best/weekly', 2, 'https://xhamster.com/best/weekly/2'),
    ('https://xhamster.com/categories/brazilian', 5, 'https://xhamster.com/categories/brazilian/5'),
    ('https://xhamster.com/search/japanese', 3, 'https://xhamster.com/search/japanese?page=3'),
    ('https://xhamster.com/search/japanese?page=3', 1, 'https://xhamster.com/search/japanese'),
])
def test_page_urls(base, page, expected):
    assert browse_logic.page_url('XHamster', base, page) == expected


def test_search_url():
    assert browse_logic.search_url('XHamster', 'japanese wife') == \
        'https://xhamster.com/search/japanese%20wife'


def test_listing_refuses_other_hosts_and_video_pages():
    allowed = xh.XHamsterBrowser._listing_url_allowed
    assert allowed('https://xhamster.com/newest')
    assert not allowed('https://evil.example/newest')
    assert not allowed(VIDEO)
    assert not allowed('http://xhamster.com/newest')


def test_registered():
    assert browse_logic.browser_for('XHamster') is xh.XHamsterBrowser
    assert M3U8Sites.VaildateUrl(VIDEO) is xh.SiteXHamster
    assert browse_logic.config.site_name_from_url(VIDEO) == 'XHamster'
    assert browse_logic.config.site_name_from_url('https://pt.xhamster.com/x') == 'XHamster'
    headers, _ = browse_logic.thumbnail_request_context('https://ic-vt-nss.xhcdn.com/a.webp')
    assert headers['Referer'] == 'https://xhamster.com/'


def _fmt(fid, protocol, height, **extra):
    return {'format_id': fid, 'protocol': protocol, 'ext': 'mp4', 'height': height,
            'url': f'https://cdn.example/{fid}', **extra}


INFO = {
    'title': 'Quicky on the Street', 'duration': 96, 'webpage_url': VIDEO,
    'formats': [
        _fmt('h264-720p', 'https', 720, http_headers={'Cookie': 'mp4=1'}),
        _fmt('hls-1080', 'm3u8_native', 1080, http_headers={'Cookie': 'hls=1'}),
    ],
}


def test_downloads_take_the_taller_hls_and_keep_the_mp4_as_fallback():
    job = SimpleNamespace(_url=VIDEO)
    ytdlp_source.apply_to_job(job, INFO, taller_hls_downloads=True)
    assert job._m3u8url == 'https://cdn.example/hls-1080'
    assert job._extra_headers['Cookie'] == 'hls=1'
    assert job._direct_url == 'https://cdn.example/h264-720p'
    assert job.direct_stream_headers == {'Cookie': 'mp4=1', 'Referer': VIDEO}


def test_without_the_flag_downloads_stay_on_the_mp4():
    job = SimpleNamespace(_url=VIDEO)
    ytdlp_source.apply_to_job(job, INFO)
    assert job._m3u8url is None and job._direct_url == 'https://cdn.example/h264-720p'


def test_a_720p_setting_takes_the_mp4():
    job = SimpleNamespace(_url=VIDEO)
    info = dict(INFO, formats=INFO['formats'] + [_fmt('hls-720', 'm3u8_native', 720)])
    ytdlp_source.apply_to_job(job, info, preference='720', taller_hls_downloads=True)
    assert job._m3u8url is None and job._direct_url == 'https://cdn.example/h264-720p'


def test_site_job_downloads_in_1080p(monkeypatch):
    monkeypatch.setattr(ytdlp_source, 'extract', lambda url, options=None: INFO)
    monkeypatch.setattr(xh, 'get_resolution_pref', lambda: '')
    job = xh.SiteXHamster(VIDEO, savepath=os.environ['APPDATA'], silence=True)
    assert job.is_url_vaildate()
    assert job._m3u8url == 'https://cdn.example/hls-1080'
    assert job._transform_segment(b'\x47data') == b'\x47data'


def test_preview_plays_the_hls(monkeypatch):
    monkeypatch.setattr(ytdlp_source, 'extract', lambda url, options=None: INFO)
    monkeypatch.setattr(xh, 'get_resolution_pref', lambda: '')
    src = video_preview.resolve_preview_source(VIDEO, {})
    assert (src.media_kind, src.media_url, src.error) == ('hls', 'https://cdn.example/hls-1080', '')
