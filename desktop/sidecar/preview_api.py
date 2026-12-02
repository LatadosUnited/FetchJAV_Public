"""Preview playback, video details and saved videos for the desktop app.

Playback uses the customtkinter app's pieces: video_preview.resolve_preview_source
finds the stream and PreviewProxyServer serves it on 127.0.0.1 with the headers
the host wants. The proxy sends CORS headers here so hls.js in the WebView can
read it. Saved videos are the same list the old app's heart button edits.
"""

import re
import sys
import threading

import config
from metadata_fetcher import fetch_video_metadata
from M3U8Sites.SiteSupJav import SupJavBrowser
from modern_ui.sites import SITES
from video_preview import PreviewProxyServer, resolve_preview_source

MAX_RELATED = 24
MIN_BEFORE_SERIES_SEARCH = 16
_CODE_RE = re.compile(r'([a-zA-Z]{2,6}-\d{3,5})', re.IGNORECASE)
_SERIES_RE = re.compile(r'([a-zA-Z]{2,6})[\-_ ]*\d{3,5}', re.IGNORECASE)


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
