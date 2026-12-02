"""Preview-page rules shared by the customtkinter UI and the desktop sidecar.

No Tk: modern_ui/preview.py (which renders cards and runs these in its own
background threads) and desktop/sidecar/preview_api.py (which runs them per
HTTP request) both use these, so the info card, "More from this category",
"More from this series" and the related row pick videos the same way.
"""

import re
from concurrent.futures import ThreadPoolExecutor, as_completed

import config
from modern_ui.browse_logic import active_site_keys
from modern_ui.sites import SITES
from video_identity import extract_series_info, is_same_series, video_code

# Below this many candidates, the pool is topped up with site searches.
MIN_CANDIDATES = 16
# Stop searching by tags once the pool has this many.
ENOUGH_CANDIDATES = 20
CATEGORY_SHOWN = 3
CATEGORY_TAG_FETCHES = 8
CATEGORY_TAG_TIMEOUT = 15
NO_PART = 999999

# Info card fields and the metadata keys each one reads, in order.
INFO_KEYS = {
    'actor': ('actor', 'stars', 'star'),
    'actress': ('actress', 'actresses', 'model', 'models', 'cast'),
    'director': ('director', 'directors'),
    'studio': ('studio', 'maker', 'publisher', 'production'),
    'tags': ('tags', 'categories', 'keywords'),
}

_CODE_RE = re.compile(r'([a-zA-Z]{2,6}-\d{3,5})', re.IGNORECASE)
_SERIES_PREFIX_RE = re.compile(r'([a-zA-Z]{2,6})[\-_ ]*\d{3,5}', re.IGNORECASE)


def code_in_text(text):
    """First video code (e.g. 'SSIS-001') in a title or URL, upper-cased; ''."""
    m = _CODE_RE.search(str(text or ''))
    return m.group(1).upper() if m else ''


def series_prefix_in_text(text):
    """Label prefix of the first code-like token (e.g. 'DLDSS'); ''."""
    m = _SERIES_PREFIX_RE.search(str(text or ''))
    return m.group(1).upper() if m else ''


def metadata_values(data, *keys):
    """Unique, non-empty values across several metadata keys, in order."""
    out = []
    data = data if isinstance(data, dict) else {}
    for key in keys:
        raw = data.get(key)
        items = raw if isinstance(raw, (list, tuple, set)) else [raw]
        for item in items:
            text = str(item or '').strip()
            if text and text not in out:
                out.append(text)
    return out


def tag_list(v):
    """Tags of a video dict (any tag key; comma-separated strings split), or of a plain list."""
    if isinstance(v, (list, tuple, set)):
        raws = [v]
    elif isinstance(v, dict):
        raws = [v.get(k) for k in INFO_KEYS['tags']]
    else:
        return []
    out = []
    for raw in raws:
        items = raw if isinstance(raw, (list, tuple, set)) else str(raw or '').split(',')
        for item in items:
            text = str(item).strip()
            if text and text not in out:
                out.append(text)
    return out


def tag_set(v):
    """Lower-cased tags, for comparing videos."""
    return {t.lower() for t in tag_list(v)}


def video_url(v):
    return str(v.get('url') or v.get('page_url') or '').strip() if isinstance(v, dict) else ''


def _thumbnail(v):
    return str(v.get('thumbnail') or v.get('img') or v.get('cover_url') or '')


def target_sites(site_key, all_sites, inactive=()):
    """Sites to search for more videos: the browsed one, or every active one."""
    if all_sites or not site_key:
        return active_site_keys(inactive)
    return [site_key]


class CandidatePool:
    """Videos the recommendation rows pick from, deduplicated by URL.

    Keeps to the site being browsed unless `all_sites`; the open video is never
    a candidate. Each entry is a fresh dict with url, title, thumbnail,
    duration, site_name, tags and cover_url.
    """

    def __init__(self, current_url='', site_key='', all_sites=False):
        self.current_url = str(current_url or '').strip()
        self.site_key = str(site_key or '').strip()
        self.all_sites = bool(all_sites)
        self.items = []
        self._seen = {self.current_url} if self.current_url else set()

    def __len__(self):
        return len(self.items)

    def add(self, v, site=''):
        """Add one video; False if it is skipped."""
        u = video_url(v)
        if not u or u in self._seen:
            return False
        cand_site = (v.get('site_name') or v.get('site') or site
                     or config.site_name_from_url(u) or '')
        if (not self.all_sites and self.site_key and cand_site
                and cand_site.lower() != self.site_key.lower()):
            return False
        self._seen.add(u)
        self.items.append({
            'url': u,
            'title': str(v.get('title') or u),
            'thumbnail': _thumbnail(v),
            'duration': str(v.get('duration') or ''),
            'site_name': cand_site,
            'tags': tag_list(v),
            'cover_url': str(v.get('cover_url') or ''),
        })
        return True

    def add_all(self, videos, site=''):
        for v in videos or ():
            self.add(v, site)

    def add_search(self, sites, term, log=None):
        """Add each site's search results for `term`; failures go to `log(site, term, exc)`."""
        for key in sites:
            browser = SITES.get(key, {}).get('browser')
            if not hasattr(browser, 'search'):
                continue
            try:
                self.add_all(browser.search(term) or [], key)
            except Exception as exc:
                if log:
                    log(key, term, exc)


def without_same_code(cands, video):
    """Candidates that are not another site's copy of `video`."""
    own = video_code(video or {})
    return [c for c in cands if not (own and video_code(c) == own)]


def rank_by_shared_tags(cands, own_tags):
    """Most tags in common with `own_tags` first; ties keep their order."""
    own = {str(t).strip().lower() for t in own_tags or () if str(t).strip()}
    scored = sorted(enumerate(cands), key=lambda ic: (-len(tag_set(ic[1]) & own), ic[0]))
    return [c for _, c in scored]


def untagged_with_codes(cands, limit=CATEGORY_TAG_FETCHES):
    """[(candidate, code)] for up to `limit` untagged candidates that have a video code."""
    out = []
    for c in cands:
        if tag_list(c):
            continue
        code = video_code(c)
        if code:
            out.append((c, code))
            if len(out) >= limit:
                break
    return out


def fetch_tags_by_code(codes, timeout=CATEGORY_TAG_TIMEOUT, workers=4):
    """{code: [tags]} for the lookups that answer within `timeout` seconds.

    Slow lookups are not waited for: their answers are dropped.
    """
    from metadata_fetcher import fetch_tags_for_code

    def one(code):
        try:
            return list(fetch_tags_for_code(code) or [])
        except Exception:
            return []

    codes = list(dict.fromkeys(c for c in codes if c))
    results = {}
    if not codes:
        return results
    ex = ThreadPoolExecutor(max_workers=workers)
    futures = {ex.submit(one, code): code for code in codes}
    try:
        for f in as_completed(futures, timeout=timeout):
            results[futures[f]] = f.result()
    except Exception:
        pass  # timed out: keep what arrived
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return results


def hanime_catalog_videos():
    """HanimeTV's in-memory catalog as video dicts ([] if it cannot be loaded)."""
    from M3U8Sites.SiteHanimeTV import _load_catalog, _load_duration_cache
    durations = _load_duration_cache()
    out = []
    for item in _load_catalog():
        slug = str(item.get('slug') or '')
        cover = item.get('poster_url') or item.get('cover_url') or ''
        out.append({
            'title': item.get('name') or slug,
            'url': f'https://hanime.tv/videos/hentai/{slug}',
            'thumbnail': cover,
            'img': cover,
            'cover_url': cover,
            'duration': durations.get(slug) or '',
            'site_name': 'HanimeTV',
            'tags': item.get('tags') or item.get('genres') or [],
        })
    return out


def series_search_terms(base):
    """The series name, plus its first two words when it is longer."""
    terms = [base]
    words = str(base or '').split()
    if len(words) >= 3:
        terms.append(' '.join(words[:2]))
    return terms


def series_entry(v, site=''):
    """`v` with its series part, part label and site filled in."""
    _, part, label = extract_series_info(v)
    entry = dict(v)
    entry['url'] = video_url(v)
    entry['_series_part'] = part
    entry['_series_label'] = label
    entry['site_name'] = v.get('site_name') or v.get('site') or site or config.site_name_from_url(entry['url'])
    return entry


def series_sort_key(v):
    """Part 1, 2, 3… first, then videos without a part number, by title."""
    part = v.get('_series_part', 0)
    if not part:
        _, part, _ = extract_series_info(v)
    return (part if part > 0 else NO_PART, str(v.get('title', '')))


def discover_series(video, site_key, all_sites, seen_urls, inactive=(), log=None):
    """Other parts of `video`'s series found on the sites (network).

    HanimeTV is read from its catalog, the other sites are searched for the
    series name. URLs in `seen_urls` are skipped, and the ones found are added.
    """
    base, _part, _label = extract_series_info(video)
    if not base:
        return []
    found = []

    def take(v, site=''):
        u = video_url(v)
        if u and u not in seen_urls and is_same_series(v, video):
            seen_urls.add(u)
            found.append(series_entry(v, site))

    sites = target_sites(site_key, all_sites, inactive)
    if 'HanimeTV' in sites or 'hanime.tv' in video_url(video).lower():
        try:
            for v in hanime_catalog_videos():
                take(v, 'HanimeTV')
        except Exception as exc:
            if log:
                log('HanimeTV', 'catalog', exc)
    for key in sites:
        browser = SITES.get(key, {}).get('browser')
        if key == 'HanimeTV' or not hasattr(browser, 'search'):
            continue
        for term in series_search_terms(base):
            try:
                for v in browser.search(term) or []:
                    take(v, key)
            except Exception as exc:
                if log:
                    log(key, term, exc)
    return found
