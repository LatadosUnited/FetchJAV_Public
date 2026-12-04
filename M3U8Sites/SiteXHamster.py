#!/usr/bin/env python
# coding: utf-8
"""XHamster: browse/search adapter, with yt-dlp finding the video streams.

The site renders its pages in the browser from a JSON object embedded in the
HTML (`window.initials`); listings and categories are read from it rather
than from markup. The video page is handed to yt-dlp
(M3U8Sites/ytdlp_source.py), as for Pornhub.
"""

import json
import re
import threading
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import requests as _requests

try:
    from curl_cffi import requests as _cffi_requests
except ImportError:  # pragma: no cover - curl_cffi is a hard dependency
    _cffi_requests = None

import config
import applog
from M3U8Sites import ytdlp_source
from M3U8Sites.M3U8Crawler import get_resolution_pref
from M3U8Sites.SiteSupJav import SiteSupJav

_log = applog.get('sites.xhamster')

XHAMSTER_ROOT = 'https://xhamster.com'
XHAMSTER_HOME = XHAMSTER_ROOT + '/'
SITE_NAME = 'XHamster'
_VIDEO_PATH_RE = re.compile(r'^/videos/[^/]*?-?([A-Za-z0-9]+)/?$')
_HOST_RE = re.compile(r'^(?:[a-z0-9-]+\.)?xhamster\d*\.(?:com|desi|one)$')
_browser_local = threading.local()


def _is_xhamster_host(host):
    return bool(_HOST_RE.match((host or '').lower().rstrip('.')))


def video_id(url):
    """The video's id (the slug's last part) from a /videos/… URL, else ''."""
    try:
        parsed = urlsplit(str(url or '').strip())
    except ValueError:
        return ''
    if parsed.scheme.casefold() not in ('http', 'https') or not _is_xhamster_host(parsed.hostname):
        return ''
    match = _VIDEO_PATH_RE.match(parsed.path)
    if not match:
        return ''
    return parsed.path.rstrip('/').rsplit('-', 1)[-1].rsplit('/', 1)[-1]


def _make_session():
    if _cffi_requests is not None:
        session = _cffi_requests.Session(impersonate='chrome')
    else:
        session = _requests.Session()
        session.headers.update({'User-Agent': config.headers['User-Agent']})
    session.headers.update({'Accept-Language': 'en-US,en;q=0.9', 'Referer': XHAMSTER_HOME})
    return session


def _request(session, url, **kwargs):
    return session.get(
        url,
        timeout=kwargs.pop('timeout', 30),
        allow_redirects=True,
        **config.proxy_request_kwargs(),
        **kwargs,
    )


def page_data(html):
    """The page's `window.initials` object ({} when there is none)."""
    marker = 'window.initials='
    start = html.find(marker)
    if start < 0:
        return {}
    try:
        data, _end = json.JSONDecoder().raw_decode(html, start + len(marker))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _thumb_lists(node, found):
    """Every list of video thumbs (dicts with pageURL) anywhere in `node`."""
    if isinstance(node, dict):
        for value in node.values():
            _thumb_lists(value, found)
    elif isinstance(node, list):
        if node and isinstance(node[0], dict) and 'pageURL' in node[0]:
            found.append(node)
        for value in node:
            if isinstance(value, (dict, list)):
                _thumb_lists(value, found)
    return found


def _duration(seconds):
    return ytdlp_source.format_duration(seconds)


def parse_videos(data, listing_url=''):
    """The page's main video list as the app's video dicts.

    Pages also carry smaller lists (a channel's extra rows, photo strips);
    the longest list of videos is the page's own.
    """
    lists = _thumb_lists(data, [])
    if not lists:
        return []
    videos, seen = [], set()
    for thumb in max(lists, key=len):
        url = str(thumb.get('pageURL') or '')
        vid = video_id(url)
        if not vid or vid in seen or thumb.get('videoType', 'video') != 'video':
            continue
        seen.add(vid)
        landing = thumb.get('landing') or {}
        item = {
            'url': url,
            'title': str(thumb.get('title') or '').strip() or 'XHamster video',
            'thumbnail': str(thumb.get('thumbURL') or thumb.get('imageURL') or ''),
            'duration': _duration(thumb.get('duration')),
            'site_name': SITE_NAME,
        }
        if landing.get('name'):
            item['uploader'] = str(landing['name'])
        if listing_url:
            item['_source_listing_url'] = listing_url
        videos.append(item)
    return videos


def parse_categories(data):
    """[{'name', 'url', 'count', 'group'}]: trending first, then the A-Z list
    split into categories and countries (entries with a flag)."""
    page = data.get('layoutPage') or {}
    cats, seen = [], set()

    def add(entry, group):
        url = str(entry.get('url') or '')
        name = str(entry.get('name') or '').strip()
        if not name or not url or url in seen:
            return
        seen.add(url)
        cats.append({'name': name, 'url': url, 'count': 0, 'group': group})

    trending = ((page.get('popular') or {}).get('trending') or {}).get('items') or []
    for entry in trending:
        add(entry, 'trending')
    letters = ((page.get('body') or {}).get('list')) or {}
    rest = [e for group in letters.values() if isinstance(group, list) for e in group
            if isinstance(e, dict) and not e.get('isLanguageGroup')]
    for entry in sorted(rest, key=lambda e: str(e.get('name', '')).casefold()):
        add(entry, 'countries' if entry.get('flag') else 'categories')
    return cats


class SiteXHamster(SiteSupJav):
    """Download/playback adapter for xhamster.com video pages (via yt-dlp)."""
    website_pattern = r'https?://(?:[a-z0-9-]+\.)?xhamster\d*\.(?:com|desi|one)/videos/.+'
    website_dirname_pattern = r'/videos/[^?#]*?-([A-Za-z0-9]+)/?(?:[?#]|$)'
    direct_site_name = SITE_NAME
    direct_default_referer = XHAMSTER_HOME

    _direct_url = None
    _direct_referer = None

    @classmethod
    def validate_url(cls, url):
        return video_id(url) or None

    def _transform_segment(self, data):
        return data

    def is_url_vaildate(self):
        return bool(self._m3u8url or getattr(self, '_direct_url', None))

    def get_url_infos(self):
        self._direct_url = None
        self._direct_referer = None
        self._m3u8url = None
        self._last_error = None
        try:
            info = ytdlp_source.extract(self._url)
            # Its HLS is .ts and goes to 1080p while its MP4 stops at 720p.
            ytdlp_source.apply_to_job(self, info, preference=self._get_resolution_pref(),
                                      for_playback=self._prefer_site_default,
                                      taller_hls_downloads=True)
        except Exception as exc:
            self._last_error = exc
            _log.warning('could not read the video %s: %s', self._url, exc)

    def _m3u8_headers(self):
        return getattr(self, '_extra_headers', None) or {'Referer': XHAMSTER_HOME}

    def _get_resolution_pref(self):
        try:
            return get_resolution_pref()
        except Exception:
            return ''


class XHamsterBrowser:
    """Browse/search adapter for xhamster.com."""
    _url_root = XHAMSTER_ROOT

    HOMEPAGE_SECTIONS = (
        ('Newest', f'{XHAMSTER_ROOT}/newest'),
        ('Best This Week', f'{XHAMSTER_ROOT}/best/weekly'),
        ('Best This Month', f'{XHAMSTER_ROOT}/best/monthly'),
        ('Most Viewed This Week', f'{XHAMSTER_ROOT}/most-viewed/weekly'),
        ('Most Viewed This Month', f'{XHAMSTER_ROOT}/most-viewed/monthly'),
        ('4K', f'{XHAMSTER_ROOT}/4k'),
    )

    FALLBACK_CATEGORIES = (
        ('Amateur', f'{XHAMSTER_ROOT}/categories/amateur'),
        ('Anal', f'{XHAMSTER_ROOT}/categories/anal'),
        ('Asian', f'{XHAMSTER_ROOT}/categories/asian'),
        ('Big Ass', f'{XHAMSTER_ROOT}/categories/big-ass'),
        ('Blowjob', f'{XHAMSTER_ROOT}/categories/blowjob'),
        ('Brazilian', f'{XHAMSTER_ROOT}/categories/brazilian'),
        ('Hentai', f'{XHAMSTER_ROOT}/categories/hentai'),
        ('Homemade', f'{XHAMSTER_ROOT}/categories/homemade'),
        ('Japanese', f'{XHAMSTER_ROOT}/categories/japanese'),
        ('Lesbian', f'{XHAMSTER_ROOT}/categories/lesbian'),
        ('Mature', f'{XHAMSTER_ROOT}/categories/mature'),
        ('Teen (18+)', f'{XHAMSTER_ROOT}/categories/teen'),
    )

    _categories_cache = None
    _categories_lock = threading.Lock()

    @classmethod
    def _get_session(cls):
        session = getattr(_browser_local, 'session', None)
        if session is None:
            session = _make_session()
            _browser_local.session = session
        return session

    @classmethod
    def fetch_categories(cls, **kwargs):
        with cls._categories_lock:
            if cls._categories_cache:
                return list(cls._categories_cache)
        cats = []
        try:
            response = _request(cls._get_session(), f'{XHAMSTER_ROOT}/categories')
            if response.status_code == 200:
                cats = parse_categories(page_data(response.text))
        except Exception:
            _log.warning('could not fetch the category list', exc_info=True)
        if not cats:
            return [{'name': n, 'url': u, 'count': 0, 'group': 'categories'}
                    for n, u in cls.FALLBACK_CATEGORIES]
        with cls._categories_lock:
            cls._categories_cache = list(cats)
        return cats

    @classmethod
    def _listing_url_allowed(cls, url):
        try:
            parsed = urlsplit(str(url or ''))
        except ValueError:
            return False
        return (parsed.scheme.casefold() == 'https' and _is_xhamster_host(parsed.hostname)
                and not parsed.path.startswith('/videos/'))

    @classmethod
    def fetch_page(cls, url):
        if not cls._listing_url_allowed(url):
            return []
        try:
            response = _request(cls._get_session(), url)
        except Exception:
            _log.warning('could not fetch the listing %s', url, exc_info=True)
            return []
        if response.status_code != 200:
            _log.warning('listing %s answered HTTP %s', url, response.status_code)
            return []
        try:
            return parse_videos(page_data(response.text), str(url))
        except Exception:
            _log.warning('could not parse the listing %s', url, exc_info=True)
            return []

    @classmethod
    def page_url(cls, base, page):
        """Search pages take ?page=N; every other listing takes /N on its path."""
        parsed = urlsplit(str(base or ''))
        page = int(page)
        if parsed.path.startswith('/search/'):
            query = [(k, v) for k, v in parse_qsl(parsed.query) if k != 'page']
            if page > 1:
                query.append(('page', str(page)))
            return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ''))
        path = parsed.path.rstrip('/')
        head, _, last = path.rpartition('/')
        if last.isdigit() and head:
            path = head
        if page > 1:
            path = f'{path}/{page}'
        return urlunsplit((parsed.scheme, parsed.netloc, path or '/', parsed.query, ''))

    @classmethod
    def search_url(cls, query):
        return f'{XHAMSTER_ROOT}/search/{quote(str(query or "").strip(), safe="")}'

    @classmethod
    def search(cls, query):
        return cls.fetch_page(cls.search_url(query))
