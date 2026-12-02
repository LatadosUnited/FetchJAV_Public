"""Preview playback, video details and saved videos for the desktop app.

Playback uses the customtkinter app's pieces: video_preview.resolve_preview_source
finds the stream and PreviewProxyServer serves it on 127.0.0.1 with the headers
the host wants. The proxy sends CORS headers here so hls.js in the WebView can
read it. Saved videos are the same list the old app's heart button edits.
"""

import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import config
from metadata_fetcher import fetch_tags_for_code, fetch_video_metadata
from M3U8Sites.SiteSupJav import SupJavBrowser
from modern_ui.sites import SITES
from video_identity import extract_series_info, is_same_series, video_code
from video_preview import PreviewProxyServer, resolve_preview_source

MAX_RELATED = 24
MIN_BEFORE_SERIES_SEARCH = 16
CATEGORY_SHOWN = 3
CATEGORY_TAG_FETCHES = 8
CATEGORY_TAG_TIMEOUT = 15
_CODE_RE = re.compile(r'([a-zA-Z]{2,6}-\d{3,5})', re.IGNORECASE)
_SERIES_RE = re.compile(r'([a-zA-Z]{2,6})[\-_ ]*\d{3,5}', re.IGNORECASE)


def _tag_list(v):
    """Tags of a video dict (or a plain list), as preview._video_tag_set reads them."""
    raws = [v] if isinstance(v, list) else [v.get(k) for k in ('tags', 'categories', 'keywords')]
    out = []
    for raw in raws:
        items = raw if isinstance(raw, (list, tuple, set)) else str(raw or '').split(',')
        for item in items:
            text = str(item).strip()
            if text and text not in out:
                out.append(text)
    return out


def _tags_for_code(code):
    try:
        return list(fetch_tags_for_code(code) or [])
    except Exception:
        return []


def _public(v):
    return {k: v.get(k, '') for k in ('url', 'title', 'thumbnail', 'duration', 'site')}


class PreviewError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class Previews:
    def __init__(self):
        self._proxy = PreviewProxyServer(allow_origin='*')
        self._lock = threading.Lock()

    def open(self, video):
        """Resolve a video page to a stream URL the WebView can play."""
        url = str(video.get('url') or '').strip()
        if not url:
            raise PreviewError(400, 'missing field: url')
        source = resolve_preview_source(url, video)
        result = {
            'url': source.page_url,
            'title': source.title,
            'thumbnail': source.thumbnail,
            'duration': source.duration,
            'site': source.site_name,
            'kind': source.media_kind,
            'media_url': source.media_url,
            'stream': '',
            'error': source.error,
            'saved': config.is_video_saved(url),
        }
        if source.is_playable:
            # Recent View Video History, as modern_ui/preview.py records it.
            try:
                config.add_view_history({
                    'url': url,
                    'title': source.title or video.get('title') or url,
                    'thumbnail': source.thumbnail or video.get('thumbnail') or '',
                    'duration': source.duration or video.get('duration') or '',
                    'site_name': source.site_name,
                })
            except Exception as exc:
                print(f'[view history] {exc}', file=sys.stderr, flush=True)
            with self._lock:
                token = self._proxy.register(source.headers)
                result['stream'] = self._proxy.proxied_url(token, source.media_url)
        return result

    @staticmethod
    def details(video, site_key=''):
        """Info card fields and related videos, as modern_ui/preview.py shows them."""
        url = str(video.get('url') or '').strip()
        if not url:
            raise PreviewError(400, 'missing field: url')
        try:
            meta = fetch_video_metadata(video) or {}
        except Exception as exc:
            print(f'[preview metadata] {exc}', file=sys.stderr, flush=True)
            meta = {}
        merged = {**meta, **{k: v for k, v in video.items() if v}}

        def values(*keys):
            out = []
            for key in keys:
                raw = merged.get(key)
                items = raw if isinstance(raw, (list, tuple, set)) else [raw]
                for item in items:
                    text = str(item or '').strip()
                    if text and text not in out:
                        out.append(text)
            return out

        # Same sources as modern_ui/preview.py: the code on SupJav, then the
        # code's series prefix (e.g. "DLDSS") on the site being browsed.
        # The UI adds the videos of the current grid after these.
        related = []
        seen = {url}
        text = f"{merged.get('title', '')} {url}"
        match = _CODE_RE.search(text)

        def add_from(search, term):
            try:
                for rv in search(term) or []:
                    rv_url = rv.get('url', '') if isinstance(rv, dict) else ''
                    if rv_url and rv_url not in seen:
                        seen.add(rv_url)
                        related.append({
                            'url': rv_url,
                            'title': rv.get('title', ''),
                            'thumbnail': rv.get('thumbnail', ''),
                            'duration': rv.get('duration', ''),
                            'site': config.site_name_from_url(rv_url),
                        })
            except Exception as exc:
                print(f'[preview related] {term}: {exc}', file=sys.stderr, flush=True)

        if match:
            add_from(SupJavBrowser.search, match.group(1).upper())
        series = _SERIES_RE.search(text)
        browser = SITES.get(site_key, {}).get('browser')
        if series and len(related) < MIN_BEFORE_SERIES_SEARCH and hasattr(browser, 'search'):
            add_from(browser.search, series.group(1).upper())
        related = related[:MAX_RELATED]

        return {
            'actor': values('actor', 'stars', 'star'),
            'actress': values('actress', 'actresses', 'model', 'models', 'cast'),
            'director': values('director', 'directors'),
            'studio': values('studio', 'maker', 'publisher', 'production'),
            'tags': values('tags', 'categories', 'keywords'),
            'release_date': str(merged.get('release_date') or ''),
            'code': str(merged.get('code') or (match.group(1).upper() if match else '')),
            'actress_photos': values('actress_photos', 'actress_photo'),
            'related': related,
        }

    # ── "More from this category" and "More from this series" ─────────
    # modern_ui/preview.py builds both from one candidate pool: the related
    # videos, the grid the preview came from, saved videos and view history,
    # kept to the site being browsed unless Search From All is on.

    @staticmethod
    def _candidates(body):
        video = body.get('video') if isinstance(body.get('video'), dict) else {}
        current = str(video.get('url') or '').strip()
        site_key = str(body.get('site') or '').strip()
        all_sites = bool(body.get('all_sites'))
        pool = body.get('pool') if isinstance(body.get('pool'), list) else []
        out, seen = [], {current}

        def add(v, site=''):
            if not isinstance(v, dict):
                return
            u = str(v.get('url') or v.get('page_url') or '').strip()
            if not u or u in seen:
                return
            cand_site = (v.get('site') or v.get('site_name') or site
                         or config.site_name_from_url(u) or '')
            if not all_sites and site_key and cand_site and cand_site.lower() != site_key.lower():
                return
            seen.add(u)
            out.append({
                'url': u,
                'title': str(v.get('title') or u),
                'thumbnail': str(v.get('thumbnail') or v.get('img') or v.get('cover_url') or ''),
                'duration': str(v.get('duration') or ''),
                'site': cand_site,
                'tags': _tag_list(v),
            })

        for v in pool:
            add(v)
        for v in config.get_saved_videos():
            add(v)
        for v in config.get_view_history():
            add(v)
        return video, site_key, all_sites, out, add

    def category(self, body):
        """Up to three videos sharing the most tags with the open one."""
        video, site_key, all_sites, cands, add = self._candidates(body)
        own_tags = {t.lower() for t in _tag_list(body.get('tags') or [])}
        # Too few candidates: search the site by the video's first tags.
        if len(cands) < MIN_BEFORE_SERIES_SEARCH:
            for term in [t for t in _tag_list(body.get('tags') or []) if len(t) >= 2][:2]:
                for key in self._target_sites(site_key, all_sites):
                    browser = SITES.get(key, {}).get('browser')
                    if hasattr(browser, 'search'):
                        try:
                            for v in browser.search(term) or []:
                                add(v, key)
                        except Exception as exc:
                            print(f'[preview category] {key} {term}: {exc}', file=sys.stderr, flush=True)
                if len(cands) >= 20:
                    break
        own_code = video_code(video)
        pool = [c for c in cands if not (own_code and video_code(c) == own_code)]

        # Fetch tags for a few untagged candidates (preview._enrich_category_tags).
        to_fetch = [(c, video_code(c)) for c in pool if not c['tags']]
        to_fetch = [(c, code) for c, code in to_fetch if code][:CATEGORY_TAG_FETCHES]
        if to_fetch and own_tags:
            ex = ThreadPoolExecutor(max_workers=4)
            futures = {ex.submit(_tags_for_code, code): c for c, code in to_fetch}
            try:
                for f in as_completed(futures, timeout=CATEGORY_TAG_TIMEOUT):
                    futures[f]['tags'] = f.result()
            except Exception:
                pass  # timed out: rank with what arrived
            finally:
                # Don't wait for slow lookups; their answers are dropped.
                ex.shutdown(wait=False, cancel_futures=True)

        def score(item):
            i, c = item
            return (-len({t.lower() for t in c['tags']} & own_tags), i)

        ranked = [c for _, c in sorted(enumerate(pool), key=score)]
        return {'videos': [_public(c) for c in ranked[:CATEGORY_SHOWN]]}

    def series(self, body):
        """Every part of the open video's series, in part order."""
        video, site_key, all_sites, cands, _add = self._candidates(body)
        base, part, label = extract_series_info(video)
        if not base:
            return {'base': '', 'videos': []}
        current = dict(video, part=part, part_label=label)
        found = [current]
        seen = {str(video.get('url') or '')}

        def take(v, site=''):
            u = str(v.get('url') or v.get('page_url') or '').strip() if isinstance(v, dict) else ''
            if not u or u in seen or not is_same_series(v, video):
                return
            seen.add(u)
            _, p, lbl = extract_series_info(v)
            found.append({
                'url': u,
                'title': str(v.get('title') or u),
                'thumbnail': str(v.get('thumbnail') or v.get('img') or v.get('cover_url') or ''),
                'duration': str(v.get('duration') or ''),
                'site': v.get('site') or v.get('site_name') or site or config.site_name_from_url(u),
                'part': p,
                'part_label': lbl,
            })

        for c in cands:
            take(c)
        # preview._discover_series_videos_bg: HanimeTV's catalog, then a site
        # search for the series name (and its first two words).
        targets = self._target_sites(site_key, all_sites)
        if 'HanimeTV' in targets or 'hanime.tv' in str(video.get('url') or '').lower():
            try:
                from M3U8Sites.SiteHanimeTV import _load_catalog, _load_duration_cache
                durations = _load_duration_cache()
                for item in _load_catalog():
                    slug = str(item.get('slug') or '')
                    take({
                        'title': item.get('name') or slug,
                        'url': f'https://hanime.tv/videos/hentai/{slug}',
                        'thumbnail': item.get('poster_url') or item.get('cover_url') or '',
                        'duration': durations.get(slug) or '',
                    }, 'HanimeTV')
            except Exception as exc:
                print(f'[preview series] HanimeTV catalog: {exc}', file=sys.stderr, flush=True)
        terms = [base]
        words = base.split()
        if len(words) >= 3:
            terms.append(' '.join(words[:2]))
        for key in targets:
            browser = SITES.get(key, {}).get('browser')
            if key == 'HanimeTV' or not hasattr(browser, 'search'):
                continue
            for term in terms:
                try:
                    for v in browser.search(term) or []:
                        take(v, key)
                except Exception as exc:
                    print(f'[preview series] {key} {term}: {exc}', file=sys.stderr, flush=True)

        found.sort(key=lambda v: (v['part'] if v['part'] > 0 else 999999, str(v.get('title', ''))))
        return {
            'base': base,
            'videos': [dict(_public(v), part_label=v.get('part_label') or '') for v in found],
        }

    @staticmethod
    def _target_sites(site_key, all_sites):
        if all_sites or not site_key:
            inactive = set(config.get_inactive_sites())
            return [k for k in SITES if k not in inactive] or list(SITES)
        return [site_key]

    @staticmethod
    def toggle_saved(video):
        url = str(video.get('url') or '').strip()
        if not url:
            raise PreviewError(400, 'missing field: url')
        info = {
            'url': url,
            'title': video.get('title') or url,
            'thumbnail': video.get('thumbnail') or '',
            'duration': video.get('duration') or '',
            'site_name': video.get('site') or config.site_name_from_url(url),
        }
        return config.toggle_saved_video(info)

    @staticmethod
    def saved_urls():
        return sorted(config.get_saved_urls_set())

    def shutdown(self):
        self._proxy.stop()
