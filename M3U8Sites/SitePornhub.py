#!/usr/bin/env python
# coding: utf-8
"""Pornhub: browse/search adapter, with yt-dlp finding the video streams.

Listings (latest, search, categories) are read from the site's HTML here;
the video page itself is handed to yt-dlp (M3U8Sites/ytdlp_source.py), which
keeps up with the player's changes. Playback takes the HLS stream, downloads
the progressive MP4 through SiteSupJav's parallel range downloader.
"""

import re
import threading
from html import unescape
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

import requests as _requests
from bs4 import BeautifulSoup

try:
    from curl_cffi import requests as _cffi_requests
except ImportError:  # pragma: no cover - curl_cffi is a hard dependency
    _cffi_requests = None

import config
import applog
from M3U8Sites import ytdlp_source
from M3U8Sites.M3U8Crawler import get_resolution_pref
from M3U8Sites.SiteSupJav import SiteSupJav

_log = applog.get('sites.pornhub')

PORNHUB_ROOT = 'https://www.pornhub.com'
PORNHUB_HOME = PORNHUB_ROOT + '/'
SITE_NAME = 'Pornhub'
# Without these the site answers with its age gate instead of the listing.
AGE_COOKIES = {'age_verified': '1', 'accessAgeDisclaimerPH': '1', 'platform': 'pc'}
_VIEWKEY_RE = re.compile(r'^[A-Za-z0-9]+$')
_browser_local = threading.local()


def _is_pornhub_host(host):
    host = (host or '').lower().rstrip('.')
    return host == 'pornhub.com' or host.endswith('.pornhub.com')


def viewkey(url):
    """The video's viewkey from a /view_video.php?viewkey=… URL, else ''."""
    try:
        parsed = urlsplit(str(url or '').strip())
    except ValueError:
        return ''
    if parsed.scheme.casefold() not in ('http', 'https') or not _is_pornhub_host(parsed.hostname):
        return ''
    if parsed.path.rstrip('/') != '/view_video.php':
        return ''
    key = dict(parse_qsl(parsed.query)).get('viewkey', '')
    return key if _VIEWKEY_RE.match(key) else ''


def _make_session():
    if _cffi_requests is not None:
        session = _cffi_requests.Session(impersonate='chrome')
    else:
        session = _requests.Session()
        session.headers.update({'User-Agent': config.headers['User-Agent']})
    session.headers.update({
        'Accept-Language': 'en-US,en;q=0.9',
        'Referer': PORNHUB_HOME,
    })
    for name, value in AGE_COOKIES.items():
        session.cookies.set(name, value, domain='.pornhub.com')
    return session


def _request(session, url, **kwargs):
    return session.get(
        url,
        timeout=kwargs.pop('timeout', 30),
        allow_redirects=True,
        **config.proxy_request_kwargs(),
        **kwargs,
    )


def _clean(value):
    return ' '.join(unescape(str(value or '')).replace('\xa0', ' ').split())


# Lists holding the page's own results; the rest of the page also carries
# small "hottest" / "recommended" menus with the same card markup.
_MAIN_LISTS = ('ul#videoCategory', 'ul#videoSearchResult', 'ul#mostRecentVideosSection',
               'ul#categoryListSection', 'ul.videos.row-5-thumbs', 'ul#moreData')
_MENU_LISTS = {'hottestMenuSection', 'recommMenuSection'}


def _cards(soup):
    for selector in _MAIN_LISTS:
        found = soup.select(f'{selector} > li.pcVideoListItem')
        if found:
            return found
    return [li for li in soup.select('li.pcVideoListItem')
            if (li.find_parent('ul') or {}).get('id') not in _MENU_LISTS]


def parse_cards(soup, listing_url=''):
    """Video cards of a listing page as the app's video dicts."""
    videos, seen = [], set()
    for card in _cards(soup):
        link = card.select_one('a[href*="view_video.php"]')
        if not link:
            continue
        url = urljoin(PORNHUB_ROOT, link.get('href', ''))
        key = viewkey(url)
        if not key or key in seen:
            continue
        seen.add(key)
        url = f'{PORNHUB_ROOT}/view_video.php?viewkey={key}'
        img = link.find('img')
        thumbnail = ''
        if img:
            for attr in ('src', 'data-image', 'data-mediumthumb', 'data-thumb_url'):
                value = (img.get(attr) or '').strip()
                if value.startswith('http') and not value.endswith('.gif'):
                    thumbnail = value
                    break
        title_link = card.select_one('span.title a[title], a[title]')
        title = _clean((title_link or link).get('title')
                       or (img.get('alt') if img else '') or link.get_text(' '))
        duration_el = card.select_one('var.duration')
        uploader_el = card.select_one('.usernameWrap a')
        item = {
            'url': url,
            'title': title or 'Pornhub video',
            'thumbnail': thumbnail,
            'duration': _clean(duration_el.get_text() if duration_el else ''),
            'site_name': SITE_NAME,
        }
        if uploader_el:
            item['uploader'] = _clean(uploader_el.get_text())
        if listing_url:
            item['_source_listing_url'] = listing_url
        videos.append(item)
    return videos


def parse_categories(soup):
    """[{'name', 'url', 'count'}] from /categories."""
    cats, seen = [], set()
    for li in soup.select('li.catPic'):
        link = li.select_one('.categoryTitleWrapper a[href], a[href]')
        name_el = li.select_one('.categoryTitleWrapper strong')
        if not link:
            continue
        url = urljoin(PORNHUB_ROOT, link.get('href', ''))
        if url in seen:
            continue
        seen.add(url)
        count_el = li.select_one('.videoCount var')
        count = re.sub(r'\D', '', count_el.get_text()) if count_el else ''
        name = _clean(name_el.get_text() if name_el else link.get('alt', ''))
        if name:
            cats.append({'name': name, 'url': url, 'count': int(count) if count else 0})
    cats.sort(key=lambda c: c['name'].casefold())
    return cats


class SitePornhub(SiteSupJav):
    """Download/playback adapter for pornhub.com video pages (via yt-dlp)."""
    website_pattern = r'https?://(?:[a-z]{2,3}\.|www\.)?pornhub\.com/view_video\.php\?viewkey=[A-Za-z0-9]+'
    website_dirname_pattern = r'viewkey=([A-Za-z0-9]+)'
    direct_site_name = SITE_NAME
    direct_default_referer = PORNHUB_HOME

    _direct_url = None
    _direct_referer = None

    @classmethod
    def validate_url(cls, url):
        return viewkey(url) or None

    def _transform_segment(self, data):
        # SupJav's segments carry a fake image header; Pornhub's do not.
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
            ytdlp_source.apply_to_job(self, info, preference=self._get_resolution_pref(),
                                      for_playback=self._prefer_site_default)
        except Exception as exc:
            self._last_error = exc
            _log.warning('could not read the video %s: %s', self._url, exc)

    def _m3u8_headers(self):
        return getattr(self, '_extra_headers', None) or {'Referer': PORNHUB_HOME}

    def _get_resolution_pref(self):
        try:
            return get_resolution_pref()
        except Exception:
            return ''


class PornhubBrowser:
    """Browse/search adapter for pornhub.com."""
    _url_root = PORNHUB_ROOT

    HOMEPAGE_SECTIONS = (
        ('Recommended', f'{PORNHUB_ROOT}/video'),
        ('Most Recent', f'{PORNHUB_ROOT}/video?o=cm'),
        ('Most Viewed', f'{PORNHUB_ROOT}/video?o=mv'),
        ('Top Rated', f'{PORNHUB_ROOT}/video?o=tr'),
        ('Hottest', f'{PORNHUB_ROOT}/video?o=ht'),
        ('Longest', f'{PORNHUB_ROOT}/video?o=lg'),
    )

    # Shown while the live list loads, and if it cannot be fetched.
    FALLBACK_CATEGORIES = (
        ('Amateur', f'{PORNHUB_ROOT}/video?c=3'),
        ('Anal', f'{PORNHUB_ROOT}/video?c=35'),
        ('Asian', f'{PORNHUB_ROOT}/video?c=1'),
        ('Babe', f'{PORNHUB_ROOT}/categories/babe'),
        ('Big Tits', f'{PORNHUB_ROOT}/video?c=8'),
        ('Blowjob', f'{PORNHUB_ROOT}/video?c=13'),
        ('Brazilian', f'{PORNHUB_ROOT}/video?c=102'),
        ('Hentai', f'{PORNHUB_ROOT}/categories/hentai'),
        ('Japanese', f'{PORNHUB_ROOT}/video?c=111'),
        ('Latina', f'{PORNHUB_ROOT}/video?c=26'),
        ('MILF', f'{PORNHUB_ROOT}/video?c=29'),
        ('Teen (18+)', f'{PORNHUB_ROOT}/categories/teen'),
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
        try:
            response = _request(cls._get_session(), f'{PORNHUB_ROOT}/categories')
            cats = parse_categories(BeautifulSoup(response.text, 'html.parser')) \
                if response.status_code == 200 else []
        except Exception:
            _log.warning('could not fetch the category list', exc_info=True)
            cats = []
        if not cats:
            return [{'name': n, 'url': u, 'count': 0} for n, u in cls.FALLBACK_CATEGORIES]
        with cls._categories_lock:
            cls._categories_cache = list(cats)
        return cats

    @classmethod
    def _listing_url_allowed(cls, url):
        try:
            parsed = urlsplit(str(url or ''))
        except ValueError:
            return False
        return (parsed.scheme.casefold() == 'https' and _is_pornhub_host(parsed.hostname)
                and parsed.path.rstrip('/') not in ('', '/view_video.php'))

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
            return parse_cards(BeautifulSoup(response.text, 'html.parser'), str(url))
        except Exception:
            _log.warning('could not parse the listing %s', url, exc_info=True)
            return []

    @classmethod
    def page_url(cls, base, page):
        parsed = urlsplit(str(base or ''))
        query = [(k, v) for k, v in parse_qsl(parsed.query) if k != 'page']
        if int(page) > 1:
            query.append(('page', str(int(page))))
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ''))

    @classmethod
    def search_url(cls, query):
        return f'{PORNHUB_ROOT}/video/search?search={quote(str(query or "").strip())}'

    @classmethod
    def search(cls, query):
        return cls.fetch_page(cls.search_url(query))
