"""Preview playback, video details and saved videos for the desktop app.

Playback uses the customtkinter app's pieces: video_preview.resolve_preview_source
finds the stream and PreviewProxyServer serves it on 127.0.0.1 with the headers
the host wants. The proxy sends CORS headers here so hls.js in the WebView can
read it. Saved videos are the same list the old app's heart button edits.
"""

import sys
import threading

import config
from app_origin import allowed_origin
from metadata_fetcher import fetch_video_metadata
from modern_ui import preview_logic as pl
from modern_ui.sites import SITES
from video_identity import extract_series_info, is_same_series
from video_preview import PreviewProxyServer, resolve_preview_source

MAX_RELATED = 24


def _log(section):
    def log(site, term, exc):
        print(f'[preview {section}] {site} {term}: {exc}', file=sys.stderr, flush=True)
    return log


def _public(v):
    out = {k: v.get(k, '') for k in ('url', 'title', 'thumbnail', 'duration')}
    out['site'] = v.get('site') or v.get('site_name') or ''
    return out


class PreviewError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class Previews:
    def __init__(self):
        self._proxy = PreviewProxyServer(allow_origin=allowed_origin)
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

        # Same sources as modern_ui/preview.py: the code on SupJav, then the
        # code's series prefix (e.g. "DLDSS") on the site being browsed.
        # The UI adds the videos of the current grid after these.
        text = f"{merged.get('title', '')} {url}"
        code = pl.code_in_text(text)
        related = pl.CandidatePool(url, all_sites=True)
        if code:
            related.add_search(['SupJav'], code, _log('related'))
        prefix = pl.series_prefix_in_text(text)
        if prefix and len(related) < pl.MIN_CANDIDATES and site_key in SITES:
            related.add_search([site_key], prefix, _log('related'))

        info = {field: pl.metadata_values(merged, *keys) for field, keys in pl.INFO_KEYS.items()}
        return {
            **info,
            'release_date': str(merged.get('release_date') or ''),
            'code': str(merged.get('code') or code),
            'actress_photos': pl.metadata_values(merged, 'actress_photos', 'actress_photo'),
            'related': [_public(v) for v in related.items[:MAX_RELATED]],
        }

    # ── "More from this category" and "More from this series" ─────────
    # modern_ui/preview.py builds both from one candidate pool: the related
    # videos, the grid the preview came from, saved videos and view history,
    # kept to the site being browsed unless Search From All is on.

    @staticmethod
    def _candidates(body):
        video = body.get('video') if isinstance(body.get('video'), dict) else {}
        site_key = str(body.get('site') or '').strip()
        all_sites = bool(body.get('all_sites'))
        pool = pl.CandidatePool(video.get('url'), site_key, all_sites)
        pool.add_all(body.get('pool') if isinstance(body.get('pool'), list) else [])
        pool.add_all(config.get_saved_videos())
        pool.add_all(config.get_view_history())
        return video, site_key, all_sites, pool

    def category(self, body):
        """Up to three videos sharing the most tags with the open one."""
        video, site_key, all_sites, pool = self._candidates(body)
        own_tags = pl.tag_list(body.get('tags') or [])
        # Too few candidates: search the site by the video's first tags.
        if len(pool) < pl.MIN_CANDIDATES:
            sites = pl.target_sites(site_key, all_sites, config.get_inactive_sites())
            for term in [t for t in own_tags if len(t) >= 2][:2]:
                pool.add_search(sites, term, _log('category'))
                if len(pool) >= pl.ENOUGH_CANDIDATES:
                    break
        cands = pl.without_same_code(pool.items, video)
        to_fetch = pl.untagged_with_codes(cands)
        if to_fetch and own_tags:
            found = pl.fetch_tags_by_code([code for _c, code in to_fetch])
            for c, code in to_fetch:
                c['tags'] = found.get(code, [])
        ranked = pl.rank_by_shared_tags(cands, own_tags)
        return {'videos': [_public(c) for c in ranked[:pl.CATEGORY_SHOWN]]}

    def series(self, body):
        """Every part of the open video's series, in part order."""
        video, site_key, all_sites, pool = self._candidates(body)
        base, _part, _label = extract_series_info(video)
        if not base:
            return {'base': '', 'videos': []}
        current = pl.series_entry(video)
        found = [current]
        seen = {current['url']}
        for c in pool.items:
            if c['url'] not in seen and is_same_series(c, video):
                seen.add(c['url'])
                found.append(pl.series_entry(c))
        found += pl.discover_series(video, site_key, all_sites, seen,
                                    config.get_inactive_sites(), _log('series'))
        found.sort(key=pl.series_sort_key)
        return {
            'base': base,
            'videos': [dict(_public(v), part_label=v.get('_series_label') or '') for v in found],
        }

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
