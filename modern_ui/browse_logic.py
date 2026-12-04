"""Browse rules shared by the customtkinter UI and the desktop sidecar.

Nothing here imports Tk: the desktop app's Python core
(desktop/sidecar/fetchjav_api.py) uses these functions directly, and
modern_ui/browse_nav.py, browse_grid.py and images.py call them too, so both
UIs build the same URLs, rank search results the same way and send the same
thumbnail headers. This is also the piece to port when the core moves to Rust.
"""

import re
from urllib.parse import quote, urlsplit

import requests

import config
import site_i18n
from locales import T
from M3U8Sites.SiteJableTV import JableTVBrowser
from modern_ui.sites import JABLE_EN_TAG_GROUPS, MISS_AV_HEADER_NAV, SITES

# Sites whose category list depends on the UI language, and the locale key
# that holds the site's language code.
_CATEGORY_LANG_KEYS = {'MissAV': 'missav_lang', 'SupJav': 'supjav_lang'}

SUPJAV_THUMB_HOSTS = frozenset({'supjav.com', 'www.supjav.com', 'img.supjav.com'})


def browser_for(site_key):
    """The site's browser class; KeyError for an unknown site."""
    return SITES[site_key]['browser']


def active_site_keys(inactive=()):
    """Sites in site-bar order without the hidden ones (all of them if every site is hidden)."""
    inactive = set(inactive or ())
    return [k for k in SITES if k not in inactive] or list(SITES)


def page_url(site_key, base, page):
    """URL of page `page` of the listing at `base`."""
    browser = browser_for(site_key)
    if hasattr(browser, 'page_url'):
        return browser.page_url(base, page)
    if site_key == 'JableTV':
        if '?' in base:
            return f'{base}&from={page}'
        return f'{base.rstrip("/")}/?from={page}'
    raise ValueError(f'{site_key} has no pagination rule')


def search_url(site_key, query):
    """First page of the site's search for `query`; '' for an empty query.

    ValueError if the site has no search.
    """
    query = str(query or '').strip()
    if not query:
        return ''
    browser = browser_for(site_key)
    q = quote(query, safe='')
    if site_key == 'JableTV':
        # jable.tv serves results only from the path form /search/<q>/
        # (the ?q= form returns an empty grid).
        return f'https://jable.tv/search/{q}/'
    if site_key == 'MissAV':
        lang = T('missav_lang')
        return f'https://missav.ai/{lang}/search/{q}' if lang else f'https://missav.ai/search/{q}'
    if site_key == 'SupJav':
        return browser.search_url(query, lang=T('supjav_lang'))
    if hasattr(browser, 'search_url'):
        return browser.search_url(query)
    raise ValueError(f'{site_key} does not support search')


def search_page_url(site_key, query, page):
    """Page `page` of the site's search for `query` (Search From All)."""
    return page_url(site_key, search_url(site_key, query), page)


def fetch_categories(site_key):
    """The site's category list, in the UI language where the site has one.

    Network errors propagate; callers decide what a failure shows.
    """
    browser = browser_for(site_key)
    lang_key = _CATEGORY_LANG_KEYS.get(site_key)
    if lang_key:
        return browser.fetch_categories(lang=T(lang_key)) or []
    return browser.fetch_categories() or []


def homepage_sections(site_key):
    """Fixed homepage sections offered as categories when the list cannot be fetched."""
    browser = browser_for(site_key)
    return [
        {'name': site_i18n.loc(site_i18n.CATEGORY_I18N, url, name),
         'url': url, 'count': 0, 'section': True}
        for name, url in getattr(browser, 'HOMEPAGE_SECTIONS', ())
    ]


def load_categories(site_key):
    """(categories, failed): the fetched list, else the homepage sections."""
    try:
        cats = fetch_categories(site_key)
        failed = False
    except Exception:
        cats, failed = [], True
    if not cats:
        cats = homepage_sections(site_key)
    return cats, failed


def sidebar_uses_categories(site_key):
    """Whether the sidebar lists the site's fetched categories."""
    return site_key not in ('JableTV', 'TnaFlix')


def sidebar_tag_groups(site_key, categories=()):
    """Sidebar groups as [(group_name, [(name, url, slug), ...]), ...].

    JableTV has a tag taxonomy; TnaFlix ships its own tag groups; the other
    sites get their categories (pass the fetched list) plus, for MissAV, its
    header navigation. `slug` is set for JableTV tags only. JableTV group
    names are untranslated keys: show them through site_i18n.TAG_GROUPS.
    """
    groups = []
    if site_key == 'JableTV':
        groups.append((T('sidebar_popular_tags'), [
            (name, JableTVBrowser.tag_url(slug), slug) for name, slug in JABLE_EN_TAG_GROUPS]))
        for group, tags in JableTVBrowser.SIDEBAR_TAGS.items():
            groups.append((group, [
                (site_i18n.loc(site_i18n.TAGS, slug, name), JableTVBrowser.tag_url(slug), slug)
                for name, slug in tags]))
        return groups
    if site_key == 'TnaFlix':
        browser = browser_for(site_key)
        for group, tags in getattr(browser, 'SIDEBAR_TAG_GROUPS', {}).items():
            groups.append((group, [(name, url, '') for name, url in tags]))
        return groups
    if site_key == 'MissAV':
        for label, items in MISS_AV_HEADER_NAV:
            groups.append((label, [(name, url, '') for name, url in items]))
    if site_key in ('Pornhub', 'XHamster'):
        groups.append((T('browse_category'), [
            (name, url, '') for name, url in browser_for(site_key).HOMEPAGE_SECTIONS]))
    if site_key == 'XHamster':
        # Its list mixes trending picks, categories and countries.
        for group, label in (('trending', 'Trending'), ('categories', T('sidebar_categories')),
                             ('countries', 'Countries')):
            items = [(c.get('name', ''), c.get('url', ''), '') for c in categories or ()
                     if c.get('url') and c.get('group', 'categories') == group]
            if items:
                groups.append((label, items))
        return groups
    groups.append((T('sidebar_categories'), [
        (c.get('name', ''), c.get('url', ''), '') for c in categories or () if c.get('url')]))
    return groups


def rank_search_results(videos, query):
    """Exact video code / title matches first, the rest in the site's order."""
    q = str(query or '').strip()
    if not videos or not q:
        return list(videos or [])
    from video_identity import canonical_code, url_slug, video_code
    target_code = canonical_code(q).strip().casefold()
    norm_query = re.sub(r'[^a-zA-Z0-9]', '', q.lower())

    def score(item):
        v_title = str(item.get('title', '') or '').strip()
        v_url = str(item.get('url', '') or '').strip()
        v_slug = url_slug(v_url).casefold()
        v_c = (video_code(item) or canonical_code(v_title) or canonical_code(v_url) or '').casefold()
        # 0. URL slug is the code (e.g. /videos/ssis-001/)
        if target_code and (v_slug == target_code or v_slug.startswith(f'{target_code}-')
                            or v_slug.startswith(f'{target_code}_')):
            return 0
        # 1. Title starts with the code ('SSIS-001 Beautiful Debut...')
        if target_code and v_title.lower().startswith(target_code):
            return 1
        # 2. Same code in the video's metadata
        if target_code and v_c == target_code:
            return 2
        norm_title = re.sub(r'[^a-zA-Z0-9]', '', v_title.lower())
        # 3. Same title, ignoring punctuation
        if norm_query and norm_title == norm_query:
            return 3
        # 4. Title starts with the query
        if norm_query and norm_title.startswith(norm_query):
            return 4
        # 5. Anything else keeps the site's (recency) order
        return 5

    return sorted(videos, key=score)


def thumbnail_request_context(url, site_key=''):
    """Headers and a domain-scoped SupJav clearance jar for fetching a cover.

    The saved SupJav browser context (cookie and User-Agent) is sent only for
    an https cover on a SupJav host that belongs to a SupJav listing.
    """
    request_headers = dict(config.headers)
    cookies = None
    try:
        parsed = urlsplit(str(url or ''))
        host = (parsed.hostname or '').lower().rstrip('.')
    except (TypeError, ValueError):
        return request_headers, cookies

    if 'hanime.tv' in host or 'hanime-cdn' in host:
        request_headers['Referer'] = 'https://hanime.tv/'
        return request_headers, cookies
    if 'hanime1' in host:
        request_headers['Referer'] = 'https://hanime1.me/'
        return request_headers, cookies
    if 'tnaflix' in host:
        request_headers['Referer'] = 'https://www.tnaflix.com/'
        return request_headers, cookies
    if host.endswith('phncdn.com'):
        request_headers['Referer'] = 'https://www.pornhub.com/'
        return request_headers, cookies
    if host.endswith('xhcdn.com'):
        request_headers['Referer'] = 'https://xhamster.com/'
        return request_headers, cookies

    trusted_supjav = (
        str(site_key or '').lower() == 'supjav'
        and parsed.scheme.lower() == 'https'
        and host in SUPJAV_THUMB_HOSTS
    )
    if not trusted_supjav:
        return request_headers, cookies

    request_headers['Referer'] = 'https://supjav.com/'
    override = config.get_cf_override('supjav.com') or {}
    if override.get('ua'):
        request_headers['User-Agent'] = override['ua']
    if override.get('cookie'):
        cookies = requests.cookies.RequestsCookieJar()
        cookies.set(
            'cf_clearance', override['cookie'], domain='.supjav.com',
            path='/', secure=True)
    return request_headers, cookies
