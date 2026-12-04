"""Pornhub adapter and the yt-dlp stream finder, without the network."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import M3U8Sites  # noqa: E402
import video_preview  # noqa: E402
from M3U8Sites import SitePornhub as ph  # noqa: E402
from M3U8Sites import ytdlp_source  # noqa: E402
from M3U8Sites.SiteSupJav import SiteSupJav  # noqa: E402
from M3U8Sites.SiteYtDlp import SiteYtDlp  # noqa: E402
from modern_ui import browse_logic  # noqa: E402

FIXTURES = Path(__file__).parent / 'fixtures' / 'pornhub'
VIDEO = 'https://www.pornhub.com/view_video.php?viewkey=6b0d26818957f'


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_text(encoding='utf-8'), 'html.parser')


@pytest.mark.parametrize('url,key', [
    (VIDEO, '6b0d26818957f'),
    ('https://pt.pornhub.com/view_video.php?viewkey=ph618c1c30e448e&t=12', 'ph618c1c30e448e'),
    ('http://pornhub.com/view_video.php?viewkey=abc123', 'abc123'),
    ('https://www.pornhub.com/view_video.php', ''),
    ('https://www.pornhub.com/view_video.php?viewkey=../x', ''),
    ('https://www.pornhub.com/video?c=111', ''),
    ('https://pornhub.com.evil.example/view_video.php?viewkey=abc', ''),
    ('', ''),
])
def test_viewkey(url, key):
    assert ph.viewkey(url) == key
    assert (ph.SitePornhub.validate_url(url) or '') == key


def test_listing_cards_skip_the_menus_and_placeholders():
    videos = ph.parse_cards(_soup('search.html'), 'https://www.pornhub.com/video/search?search=x')
    assert [v['url'] for v in videos] == [
        VIDEO, 'https://www.pornhub.com/view_video.php?viewkey=ph618c1c30e448e']
    first = videos[0]
    assert first['title'] == 'Busty Wife Maya Mizuki Gives Blowjob in Japanese Porn'
    assert first['duration'] == '8:07'
    assert first['thumbnail'].startswith('https://pix-fl.phncdn.com/')
    assert first['site_name'] == 'Pornhub'
    assert first['uploader'] == 'Hey Milf'
    assert first['_source_listing_url'].endswith('search=x')


def test_categories_with_counts_sorted_by_name():
    cats = ph.parse_categories(_soup('categories.html'))
    assert cats == [
        {'name': 'Brazilian', 'url': 'https://www.pornhub.com/video?c=102', 'count': 26970},
        {'name': 'Cartoon', 'url': 'https://www.pornhub.com/video?c=86', 'count': 59279},
        {'name': 'Latina', 'url': 'https://www.pornhub.com/video?c=26', 'count': 128224},
    ]


def test_category_list_falls_back_when_the_site_fails(monkeypatch):
    monkeypatch.setattr(ph.PornhubBrowser, '_categories_cache', None)
    monkeypatch.setattr(ph, '_request', lambda *a, **k: (_ for _ in ()).throw(OSError('down')))
    cats = ph.PornhubBrowser.fetch_categories()
    assert [c['name'] for c in cats] == [n for n, _ in ph.PornhubBrowser.FALLBACK_CATEGORIES]


def test_urls_for_pages_and_search():
    base = 'https://www.pornhub.com/video?o=cm'
    assert browse_logic.page_url('Pornhub', base, 1) == base
    assert browse_logic.page_url('Pornhub', base, 3) == 'https://www.pornhub.com/video?o=cm&page=3'
    assert browse_logic.page_url(
        'Pornhub', 'https://www.pornhub.com/video?o=cm&page=3', 2).endswith('o=cm&page=2')
    assert browse_logic.search_url('Pornhub', 'japanese wife') == \
        'https://www.pornhub.com/video/search?search=japanese%20wife'


def test_listing_refuses_other_hosts_and_video_pages():
    allowed = ph.PornhubBrowser._listing_url_allowed
    assert allowed('https://www.pornhub.com/video?c=111')
    assert not allowed('https://evil.example/video')
    assert not allowed(VIDEO)
    assert not allowed('http://www.pornhub.com/video')


def test_registered_in_both_uis():
    assert browse_logic.browser_for('Pornhub') is ph.PornhubBrowser
    groups = dict(browse_logic.sidebar_tag_groups('Pornhub', [
        {'name': 'Brazilian', 'url': 'https://www.pornhub.com/video?c=102'}]))
    assert len(groups) == 2
    assert ('Most Recent', 'https://www.pornhub.com/video?o=cm', '') in list(groups.values())[0]
    headers, _ = browse_logic.thumbnail_request_context('https://ei.phncdn.com/videos/a.jpg')
    assert headers['Referer'] == 'https://www.pornhub.com/'
    assert M3U8Sites.VaildateUrl(VIDEO) is ph.SitePornhub
    assert browse_logic.config.site_name_from_url(VIDEO) == 'Pornhub'


def _fmt(fid, protocol, height, url=None, **extra):
    return {'format_id': fid, 'protocol': protocol, 'ext': 'mp4', 'height': height,
            'url': url or f'https://cdn.example/{fid}', **extra}


INFO = {
    'id': '6b0d26818957f',
    'title': 'A title',
    'thumbnail': 'https://ei.phncdn.com/cover.jpg',
    'duration': 3725,
    'tags': ['asian'],
    'categories': ['Japanese'],
    'uploader': 'Someone',
    'webpage_url': VIDEO,
    'formats': [
        _fmt('240p', 'https', 240),
        _fmt('hls-480', 'm3u8_native', 480),
        _fmt('720p', 'https', 720, http_headers={'User-Agent': 'UA', 'Cookie': 'a=1'}),
        _fmt('hls-1080', 'm3u8_native', 1080, http_headers={'User-Agent': 'UA'}),
        _fmt('1080p', 'https', 1080, http_headers={'User-Agent': 'UA', 'Cookie': 'a=1'}),
        _fmt('dash-video', 'https', 2160, acodec='none'),
    ],
}


@pytest.mark.parametrize('pref,mp4,hls', [
    ('', '1080p', 'hls-1080'),
    ('720', '720p', 'hls-480'),
    ('lowest', '240p', 'hls-480'),
    ('144', '240p', 'hls-480'),
])
def test_stream_choice_follows_the_resolution_setting(pref, mp4, hls):
    got_mp4, got_hls = ytdlp_source.streams(INFO, pref)
    assert (got_mp4['format_id'], got_hls['format_id']) == (mp4, hls)


def test_formats_without_audio_are_never_picked():
    only_video = [_fmt('dash', 'https', 1080, acodec='none')]
    assert ytdlp_source.pick(only_video) is None


def test_download_takes_the_mp4_and_playback_the_hls():
    job = SimpleNamespace(_url=VIDEO)
    ytdlp_source.apply_to_job(job, INFO, preference='')
    assert job._direct_url == 'https://cdn.example/1080p' and job._m3u8url is None
    assert job.direct_stream_headers == {'User-Agent': 'UA', 'Cookie': 'a=1', 'Referer': VIDEO}
    assert (job._targetName, job._duration, job._imageUrl) == (
        'A title', '1:02:05', 'https://ei.phncdn.com/cover.jpg')
    assert job._tags == ['asian'] and job._uploader == 'Someone'

    play = SimpleNamespace(_url=VIDEO)
    ytdlp_source.apply_to_job(play, INFO, preference='', for_playback=True)
    assert play._m3u8url == 'https://cdn.example/hls-1080' and play._direct_url is None
    assert play._extra_headers['Referer'] == VIDEO


def test_no_usable_stream_is_an_error():
    with pytest.raises(ValueError):
        ytdlp_source.apply_to_job(SimpleNamespace(_url=VIDEO), {'formats': []})


def test_cookies_are_attached_per_stream():
    jar = SimpleNamespace(get_cookie_header=lambda url: 'k=v' if 'cdn' in url else '')
    info = {'formats': [_fmt('a', 'https', 720), _fmt('b', 'https', 480, url='https://other/x')]}
    ytdlp_source._attach_cookies(SimpleNamespace(cookiejar=jar), info)
    assert info['formats'][0]['http_headers'] == {'Cookie': 'k=v'}
    assert 'http_headers' not in info['formats'][1]


@pytest.mark.parametrize('seconds,text', [(59, '00:59'), (3725, '1:02:05'), (None, ''), (0, '')])
def test_duration_text(seconds, text):
    assert ytdlp_source.format_duration(seconds) == text


def test_proxy_setting_reaches_yt_dlp(monkeypatch):
    monkeypatch.setattr(ytdlp_source.config, 'proxy_request_kwargs',
                        lambda: {'proxies': {'https': 'socks5://127.0.0.1:9050'}})
    assert ytdlp_source._options()['proxy'] == 'socks5://127.0.0.1:9050'
    monkeypatch.setattr(ytdlp_source.config, 'proxy_request_kwargs',
                        lambda: {'proxies': {'http': '', 'https': '', 'all': ''}})
    assert ytdlp_source._options()['proxy'] == ''


def _job(monkeypatch, info=INFO, error=None, playback=False):
    def fake_extract(url, options=None):
        if error:
            raise error
        return info
    monkeypatch.setattr(ytdlp_source, 'extract', fake_extract)
    monkeypatch.setattr(ph, 'get_resolution_pref', lambda: '')
    return ph.SitePornhub(VIDEO, savepath=os.environ['APPDATA'], silence=True,
                          prefer_site_default=playback)


def test_site_job_uses_yt_dlp(monkeypatch):
    job = _job(monkeypatch)
    assert job.is_url_vaildate()
    assert job.target_name() == 'A title'
    assert job._direct_url == 'https://cdn.example/1080p'
    assert job._direct_headers('https://ref/', {'Range': 'bytes=0-0'}) == {
        'User-Agent': 'UA', 'Cookie': 'a=1', 'Referer': 'https://ref/', 'Range': 'bytes=0-0'}


def test_site_job_reports_the_yt_dlp_error(monkeypatch):
    job = _job(monkeypatch, error=RuntimeError('Video unavailable'))
    assert not job.is_url_vaildate()
    assert 'Video unavailable' in str(job._last_error)


def test_preview_plays_the_hls_with_its_headers(monkeypatch):
    monkeypatch.setattr(ytdlp_source, 'extract', lambda url, options=None: INFO)
    monkeypatch.setattr(ph, 'get_resolution_pref', lambda: '')
    src = video_preview.resolve_preview_source(VIDEO, {})
    assert (src.media_kind, src.media_url, src.error) == ('hls', 'https://cdn.example/hls-1080', '')
    assert src.headers['User-Agent'] == 'UA' and src.headers['Referer'] == VIDEO


def test_preview_of_an_mp4_only_page_sends_the_stream_headers(monkeypatch):
    info = dict(INFO, formats=[_fmt('720p', 'https', 720, http_headers={'Cookie': 'a=1'})])
    monkeypatch.setattr(ytdlp_source, 'extract', lambda url, options=None: info)
    monkeypatch.setattr(ph, 'get_resolution_pref', lambda: '')
    src = video_preview.resolve_preview_source(VIDEO, {})
    assert src.media_kind == 'mp4'
    assert src.headers['Cookie'] == 'a=1' and src.headers['Referer'] == VIDEO


def test_supjav_direct_downloads_still_send_only_the_referer():
    job = SiteSupJav.__new__(SiteSupJav)
    assert job._direct_headers('https://supjav.com/') == {'Referer': 'https://supjav.com/'}


def test_other_sites_go_to_the_generic_adapter_only_when_yt_dlp_knows_them():
    assert M3U8Sites.VaildateUrl('https://www.xvideos.com/video.abc123/x') is SiteYtDlp
    assert M3U8Sites.VaildateUrl('https://example.com/whatever') is None
    assert M3U8Sites.VaildateUrl('not a url') is None
    # Sites with their own adapter keep it.
    assert M3U8Sites.VaildateUrl('https://www.tnaflix.com/a/b/video123') is not SiteYtDlp
