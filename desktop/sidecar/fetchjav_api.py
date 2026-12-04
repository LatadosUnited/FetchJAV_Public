"""Local HTTP API that exposes the Python core to the Tauri desktop app.

Phase 1 of the Rust/Tauri migration: the new UI talks to the existing site
adapters through this server instead of importing them in-process.

The server binds to 127.0.0.1 only, on a free port, and prints one line
``FETCHJAV_API_READY port=<n>`` to stdout once it is listening. Every request
must carry the shared token (``X-FetchJAV-Token`` header or ``token`` query
parameter, the latter for <img> tags that cannot send headers). The process
exits when its stdin closes, so it never outlives the desktop app.
"""

import argparse
import hmac
import ipaddress
import json
import os
import socket
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urljoin, urlparse

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import requests  # noqa: E402

import applog  # noqa: E402
import config  # noqa: E402
import locales  # noqa: E402
import site_i18n  # noqa: E402
import video_tags  # noqa: E402
from locales import T  # noqa: E402
from M3U8Sites.M3U8Crawler import MirrorsBlockedError  # noqa: E402
from modern_ui import browse_logic  # noqa: E402
from modern_ui.sites import SITES  # noqa: E402
from ssl_util import SharedSSLAdapter  # noqa: E402
from video_identity import detect_video_card_badges  # noqa: E402

from app_origin import allowed_origin  # noqa: E402
from downloads_api import Downloads, DownloadsError  # noqa: E402
from preview_api import PreviewError, Previews  # noqa: E402
from settings_api import Settings, SettingsError  # noqa: E402
from update_api import Updates, UpdateError  # noqa: E402
import subtitles_api  # noqa: E402
from subtitles_api import SubtitlesError  # noqa: E402

# Same UI language the customtkinter app uses (site names, tags, categories).
locales.set_lang(config.get_ui_lang() or 'en')

API_VERSION = 1
MAX_THUMB_BYTES = 8 * 1024 * 1024
MAX_THUMB_REDIRECTS = 3
MAX_BODY_BYTES = 1024 * 1024

DOWNLOADS = None  # Downloads, created in main()
PREVIEWS = None  # Previews, created in main()
SETTINGS = None  # Settings, created in main()
UPDATES = Updates()

_thumb_session = requests.Session()
_thumb_session.mount('https://', SharedSSLAdapter(pool_connections=8, pool_maxsize=32))


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _browser(site):
    entry = SITES.get(site)
    if entry is None:
        raise ApiError(404, f'unknown site: {site}')
    return entry['browser']


def _page_url(site, base, page):
    _browser(site)
    try:
        return browse_logic.page_url(site, base, page)
    except ValueError as exc:
        raise ApiError(400, str(exc))


def _search_base(site, query):
    _browser(site)
    try:
        return browse_logic.search_url(site, query)
    except ValueError as exc:
        raise ApiError(400, str(exc))


def _sidebar_groups(site):
    """Tag groups for the left sidebar, as the customtkinter app shows them."""
    _browser(site)
    cats = browse_logic.fetch_categories(site) if browse_logic.sidebar_uses_categories(site) else ()
    groups = browse_logic.sidebar_tag_groups(site, cats)
    if site == 'JableTV':
        groups = [(site_i18n.loc(site_i18n.TAG_GROUPS, name, name), items) for name, items in groups]
    return [
        {'name': name, 'items': [{'name': n, 'url': u} for n, u, _slug in items]}
        for name, items in groups if items
    ]


def _badges(video, listing_url):
    try:
        return [{'text': b.get('text', ''), 'color': b.get('color', '')}
                for b in detect_video_card_badges(video, listing_url=listing_url)]
    except Exception:
        return []


def _fetch_videos(site, url):
    try:
        videos = _browser(site).fetch_page(url) or []
    except MirrorsBlockedError:
        raise ApiError(503, 'all mirrors are blocked')
    return [
        {
            'url': v.get('url', ''),
            'title': v.get('title', ''),
            'thumbnail': v.get('thumbnail', ''),
            'duration': v.get('duration', ''),
            'badges': _badges(v, url),
        }
        for v in videos if v.get('url')
    ]


_rank_search_results = browse_logic.rank_search_results


def _search_all(query, page):
    """Search From All: the same query on every active site, merged.

    As modern_ui/browse_nav._load_page_all_sites, each video carries the site
    it came from. Sites that fail or are blocked are listed in "failed".
    """
    keys = browse_logic.active_site_keys(config.get_inactive_sites())
    jobs = {}
    for key in keys:
        try:
            jobs[key] = _page_url(key, _search_base(key, query), page)
        except ApiError:
            continue  # site without search
    results, failed = {}, []
    with ThreadPoolExecutor(max_workers=max(1, len(jobs))) as pool:
        futures = {pool.submit(_fetch_videos, key, url): key for key, url in jobs.items()}
        for future, key in futures.items():
            try:
                results[key] = future.result()
            except Exception as exc:
                print(f'[search all] {key}: {exc}', file=sys.stderr, flush=True)
                failed.append(key)
    merged = []
    for key in jobs:  # keep the site order of the site bar
        for v in results.get(key, []):
            merged.append(dict(v, site=key))
    return _rank_search_results(merged, query), failed


def _thumb_request(url):
    """Headers and cookies for a cover, as the customtkinter app sends them.

    The UI does not say which listing a cover came from, so a cover on a
    SupJav host counts as a SupJav one.
    """
    host = (urlparse(url).hostname or '').lower().rstrip('.')
    site_key = 'SupJav' if host in browse_logic.SUPJAV_THUMB_HOSTS else ''
    return browse_logic.thumbnail_request_context(url, site_key)


def _resolve(host, port):
    """Addresses `host` resolves to (separate so tests can stand in for DNS)."""
    return socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)


def _check_public_https(url):
    """Reject a cover URL that is not https or points inside this machine or network.

    /thumb fetches the URL it is given; without this, anything holding the
    token could make it read 127.0.0.1 or the local network.
    """
    parts = urlparse(url)
    if parts.scheme != 'https' or not parts.hostname:
        raise ApiError(400, 'only https thumbnails are proxied')
    try:
        infos = _resolve(parts.hostname, parts.port or 443)
    except (OSError, UnicodeError):
        raise ApiError(502, 'thumbnail host not found')
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split('%', 1)[0])
        if not address.is_global:
            raise ApiError(400, 'thumbnail host is not public')


def _fetch_thumbnail(url):
    """GET a cover, following up to MAX_THUMB_REDIRECTS redirects, each checked."""
    for _hop in range(MAX_THUMB_REDIRECTS + 1):
        _check_public_https(url)
        hdrs, cookies = _thumb_request(url)
        r = _thumb_session.get(url, headers=hdrs, cookies=cookies, timeout=20,
                               stream=True, allow_redirects=False)
        location = r.headers.get('Location')
        if r.is_redirect and location:
            r.close()
            url = urljoin(url, location)
            continue
        return r
    raise ApiError(502, 'thumbnail redirected too many times')


def _require(params, name):
    value = (params.get(name) or [''])[0].strip()
    if not value:
        raise ApiError(400, f'missing parameter: {name}')
    return value


def _int_param(params, name, default):
    raw = (params.get(name) or [''])[0]
    try:
        return max(1, int(raw)) if raw else default
    except ValueError:
        raise ApiError(400, f'{name} must be an integer')


def make_handler(token):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'FetchJAVSidecar/1'

        def log_message(self, fmt, *args):
            line = (fmt % args).replace(token, '***')
            sys.stderr.write('[api] ' + line + '\n')

        def _cors(self):
            # Only the app's own WebView may read replies from script.
            self.send_header('Vary', 'Origin')
            origin = allowed_origin(self.headers.get('Origin'))
            if not origin:
                return
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Access-Control-Allow-Headers', 'X-FetchJAV-Token, Content-Type')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')

        def _send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self._cors()
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):  # noqa: N802 (http.server naming)
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):  # noqa: N802
            self._dispatch('GET')

        def do_POST(self):  # noqa: N802
            self._dispatch('POST')

        def _dispatch(self, method):
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            supplied = self.headers.get('X-FetchJAV-Token') or (params.get('token') or [''])[0]
            if not hmac.compare_digest(supplied.encode('utf-8'), token.encode('utf-8')):
                self._send_json(401, {'error': 'bad token'})
                return
            try:
                route = ROUTES.get((method, parsed.path))
                if route is None:
                    raise ApiError(404, f'no route: {method} {parsed.path}')
                arg = self._json_body() if method == 'POST' else params
                getattr(self, route)(arg)
            except (ApiError, DownloadsError, PreviewError, SettingsError, UpdateError,
                    SubtitlesError) as e:
                self._send_json(e.status, {'error': e.message})
            except Exception as e:  # keep the server alive on adapter bugs
                traceback.print_exc()
                self._send_json(500, {'error': str(e)})

        def _json_body(self):
            length = int(self.headers.get('Content-Length') or 0)
            if length > MAX_BODY_BYTES:
                raise ApiError(413, 'request body too large')
            raw = self.rfile.read(length) if length else b''
            try:
                body = json.loads(raw or b'{}')
            except ValueError:
                raise ApiError(400, 'body must be JSON')
            if not isinstance(body, dict):
                raise ApiError(400, 'body must be a JSON object')
            return body

        # ── routes ──────────────────────────────────────────────────
        def r_health(self, _params):
            self._send_json(200, {'ok': True, 'version': API_VERSION})

        def r_i18n(self, _params):
            """Every UI string in the current language (English where missing)."""
            lang = locales.get_lang()
            strings = dict(locales.STRINGS['en'])
            strings.update(locales.STRINGS.get(lang, {}))
            self._send_json(200, {
                'lang': lang,
                'font': locales.ui_font(),
                'theme': config.get_theme(),  # needed at start, like the font
                'languages': [{'code': c, 'name': n} for c, n in locales.LANGUAGES],
                'strings': strings,
            })

        def r_sites(self, _params):
            inactive = set(config.get_inactive_sites())
            sites = [
                {'key': key, 'search': key in ('JableTV', 'MissAV')
                 or hasattr(entry['browser'], 'search_url')}
                for key, entry in SITES.items() if key not in inactive
            ]
            self._send_json(200, {'sites': sites, 'lang': locales.get_lang()})

        def r_categories(self, params):
            site = _require(params, 'site')
            _browser(site)
            cats, failed = browse_logic.load_categories(site)
            if failed and not cats:
                raise ApiError(502, 'categories could not be loaded')
            self._send_json(200, {'categories': [
                {'name': c.get('name', ''), 'url': c.get('url', ''),
                 'count': c.get('count', 0)}
                for c in cats if c.get('url')
            ]})

        def r_sidebar(self, params):
            self._send_json(200, {'title': T('sidebar_title'),
                                  'groups': _sidebar_groups(_require(params, 'site'))})

        def r_page(self, params):
            site = _require(params, 'site')
            base = _require(params, 'base')
            page = _int_param(params, 'page', 1)
            videos = _fetch_videos(site, _page_url(site, base, page))
            query = (params.get('q') or [''])[0].strip()
            if query:  # later pages of a search keep the same ranking
                videos = _rank_search_results(videos, query)
            self._send_json(200, {'page': page, 'videos': videos})

        def r_search(self, params):
            site = _require(params, 'site')
            query = _require(params, 'q')
            page = _int_param(params, 'page', 1)
            base = _search_base(site, query)
            videos = _rank_search_results(_fetch_videos(site, _page_url(site, base, page)), query)
            self._send_json(200, {'page': page, 'base': base, 'videos': videos})

        def r_search_all(self, params):
            query = _require(params, 'q')
            page = _int_param(params, 'page', 1)
            videos, failed = _search_all(query, page)
            self._send_json(200, {'page': page, 'videos': videos, 'failed': failed})

        def r_thumb(self, params):
            """Proxy a thumbnail so the WebView gets it with the right headers."""
            r = _fetch_thumbnail(_require(params, 'url'))
            ctype = r.headers.get('Content-Type', '')
            if r.status_code != 200 or not ctype.startswith('image/'):
                raise ApiError(502, f'thumbnail fetch failed ({r.status_code})')
            data = r.raw.read(MAX_THUMB_BYTES + 1, decode_content=True)
            if len(data) > MAX_THUMB_BYTES:
                raise ApiError(502, 'thumbnail too large')
            self.send_response(200)
            self._cors()
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'max-age=86400')
            self.end_headers()
            self.wfile.write(data)

        # ── downloads (desktop/sidecar/downloads_api.py) ────────────
        def r_downloads(self, _params):
            snap = DOWNLOADS.snapshot()
            snap['default_dest'] = DOWNLOADS.resolve_dest('')
            self._send_json(200, snap)

        def r_dl_add(self, body):
            urls = [u for u in body.get('urls') or [] if isinstance(u, str)]
            names = body.get('names') if isinstance(body.get('names'), dict) else {}
            added = DOWNLOADS.add(urls, bool(body.get('start')), _dest(body), names)
            self._send_json(200, {'added': added})

        def r_dl_url(self, body):
            result = DOWNLOADS.submit_url(
                body.get('url', ''), _dest(body), bool(body.get('all')))
            self._send_json(200, result)

        def r_dl_retry(self, body):
            DOWNLOADS.retry(_body_str(body, 'url'))
            self._send_json(200, {'ok': True})

        def r_dl_remove(self, body):
            DOWNLOADS.remove(_body_str(body, 'url'))
            self._send_json(200, {'ok': True})

        def r_dl_cancel_all(self, _body):
            DOWNLOADS.cancel_all()
            self._send_json(200, {'ok': True})

        def r_dl_clear(self, _body):
            DOWNLOADS.clear()
            self._send_json(200, {'ok': True})

        def r_dl_speed(self, body):
            DOWNLOADS.set_speed(body.get('mbps', 0))
            self._send_json(200, {'ok': True})

        def r_dl_open_folder(self, body):
            DOWNLOADS.open_folder(_dest(body))
            self._send_json(200, {'ok': True})

        def r_dl_subtitles(self, body):
            self._send_json(200, DOWNLOADS.make_subtitles(
                url=str(body.get('url') or ''), path=str(body.get('path') or '')))

        # ── preview & saved videos (desktop/sidecar/preview_api.py) ──
        def r_preview_open(self, body):
            self._send_json(200, PREVIEWS.open(_video(body)))

        def r_preview_details(self, body):
            video = _video(body)
            self._send_json(200, PREVIEWS.details(video, video.get('site', '')))

        def r_preview_category(self, body):
            self._send_json(200, PREVIEWS.category(body))

        def r_preview_series(self, body):
            self._send_json(200, PREVIEWS.series(body))

        def r_saved(self, _params):
            self._send_json(200, {'urls': PREVIEWS.saved_urls()})

        def r_saved_toggle(self, body):
            self._send_json(200, {'saved': PREVIEWS.toggle_saved(_video(body))})

        # ── the user's own tags (video_tags.py) ───────────────────
        def r_tags(self, _params):
            self._send_json(200, {'tags': video_tags.all_tags()})

        def r_tags_videos(self, params):
            self._send_json(200, {'videos': video_tags.videos_with(_require(params, 'tag'))})

        def r_tags_of(self, params):
            self._send_json(200, {'tags': video_tags.tags_for(_require(params, 'url'))})

        def r_tags_set(self, body):
            tags = body.get('tags')
            if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
                raise ApiError(400, 'tags must be a list of strings')
            video = _video(body)
            if not video.get('url', '').strip():
                raise ApiError(400, 'missing field: url')
            self._send_json(200, {'tags': video_tags.set_tags(video, tags),
                                  'all': video_tags.all_tags()})

        def r_tags_rename(self, body):
            try:
                tags = video_tags.rename_tag(_body_str(body, 'old'), _body_str(body, 'new'))
            except ValueError as exc:
                raise ApiError(400, str(exc))
            self._send_json(200, {'tags': tags})

        def r_tags_delete(self, body):
            self._send_json(200, {'tags': video_tags.delete_tag(_body_str(body, 'name'))})

        # ── settings (desktop/sidecar/settings_api.py) ─────────────
        def r_settings(self, _params):
            self._send_json(200, SETTINGS.snapshot())

        def r_settings_set(self, body):
            self._send_json(200, SETTINGS.update(body))

        def r_history(self, _params):
            self._send_json(200, SETTINGS.history())

        def r_history_remove(self, body):
            SETTINGS.history_remove(body.get('kind'), _body_str(body, 'url'))
            self._send_json(200, SETTINGS.history())

        def r_history_clear(self, body):
            SETTINGS.history_clear(body.get('kind'))
            self._send_json(200, SETTINGS.history())

        def r_saved_list(self, _params):
            self._send_json(200, {'videos': SETTINGS.saved_list()})

        def r_saved_remove(self, body):
            SETTINGS.saved_remove(_body_str(body, 'url'))
            self._send_json(200, {'videos': SETTINGS.saved_list()})

        def r_saved_clear(self, _body):
            SETTINGS.saved_clear()
            self._send_json(200, {'videos': []})

        def r_subtitles(self, _params):
            self._send_json(200, subtitles_api.status())

        def r_subtitles_set(self, body):
            self._send_json(200, subtitles_api.update(body))

        def r_subtitles_test(self, _body):
            self._send_json(200, subtitles_api.test())

        def r_update_check(self, _params):
            self._send_json(200, UPDATES.check())

        def r_update_install(self, _body):
            self._send_json(200, UPDATES.install())

        def r_update_status(self, _params):
            self._send_json(200, UPDATES.status())

        def r_open_data_folder(self, _body):
            SETTINGS.open_data_folder()
            self._send_json(200, {'ok': True})

    return Handler


def _video(body):
    """A listing card as the UI sends it: url plus optional title etc."""
    return {k: body[k] for k in ('url', 'title', 'thumbnail', 'duration', 'site')
            if isinstance(body.get(k), str)}


def _body_str(body, name):
    value = body.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, f'missing field: {name}')
    return value.strip()


def _dest(body):
    dest = body.get('dest')
    return dest.strip() if isinstance(dest, str) and dest.strip() else ''


ROUTES = {
    ('GET', '/health'): 'r_health',
    ('GET', '/sites'): 'r_sites',
    ('GET', '/i18n'): 'r_i18n',
    ('GET', '/categories'): 'r_categories',
    ('GET', '/sidebar'): 'r_sidebar',
    ('GET', '/page'): 'r_page',
    ('GET', '/search'): 'r_search',
    ('GET', '/search-all'): 'r_search_all',
    ('GET', '/thumb'): 'r_thumb',
    ('GET', '/downloads'): 'r_downloads',
    ('POST', '/downloads/add'): 'r_dl_add',
    ('POST', '/downloads/url'): 'r_dl_url',
    ('POST', '/downloads/retry'): 'r_dl_retry',
    ('POST', '/downloads/remove'): 'r_dl_remove',
    ('POST', '/downloads/cancel-all'): 'r_dl_cancel_all',
    ('POST', '/downloads/clear'): 'r_dl_clear',
    ('POST', '/downloads/speed'): 'r_dl_speed',
    ('POST', '/downloads/open-folder'): 'r_dl_open_folder',
    ('POST', '/downloads/subtitles'): 'r_dl_subtitles',
    ('POST', '/preview/open'): 'r_preview_open',
    ('POST', '/preview/details'): 'r_preview_details',
    ('POST', '/preview/category'): 'r_preview_category',
    ('POST', '/preview/series'): 'r_preview_series',
    ('GET', '/saved'): 'r_saved',
    ('POST', '/saved/toggle'): 'r_saved_toggle',
    ('GET', '/tags'): 'r_tags',
    ('GET', '/tags/videos'): 'r_tags_videos',
    ('GET', '/tags/of'): 'r_tags_of',
    ('POST', '/tags/set'): 'r_tags_set',
    ('POST', '/tags/rename'): 'r_tags_rename',
    ('POST', '/tags/delete'): 'r_tags_delete',
    ('GET', '/saved/list'): 'r_saved_list',
    ('POST', '/saved/remove'): 'r_saved_remove',
    ('POST', '/saved/clear'): 'r_saved_clear',
    ('GET', '/settings'): 'r_settings',
    ('POST', '/settings'): 'r_settings_set',
    ('GET', '/history'): 'r_history',
    ('POST', '/history/remove'): 'r_history_remove',
    ('POST', '/history/clear'): 'r_history_clear',
    ('POST', '/open-data-folder'): 'r_open_data_folder',
    ('GET', '/update/check'): 'r_update_check',
    ('GET', '/subtitles'): 'r_subtitles',
    ('POST', '/subtitles'): 'r_subtitles_set',
    ('POST', '/subtitles/test'): 'r_subtitles_test',
    ('POST', '/update/install'): 'r_update_install',
    ('GET', '/update/status'): 'r_update_status',
}


def _shutdown():
    for part in (DOWNLOADS, PREVIEWS):
        if part is not None:
            try:
                part.shutdown()
            except Exception:
                traceback.print_exc()


def _exit_when_parent_dies():
    """The desktop app holds our stdin; EOF means it is closing."""
    try:
        while sys.stdin.read(4096):
            pass
    except Exception:
        pass
    _shutdown()
    os._exit(0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--port', type=int, default=0, help='0 = pick a free port')
    ap.add_argument('--token', default=os.environ.get('FETCHJAV_API_TOKEN', ''))
    ap.add_argument('--no-stdin-watch', action='store_true',
                    help='keep running when stdin closes (manual testing)')
    args = ap.parse_args(argv)
    if len(args.token) < 16:
        ap.error('a token of at least 16 characters is required '
                 '(--token or FETCHJAV_API_TOKEN)')

    # The site code prints Chinese text; a Windows console code page would
    # turn that into UnicodeEncodeError and fail the download.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    # stderr also reaches the desktop app's own console ([python] lines).
    applog.setup('desktop-core')

    global DOWNLOADS, PREVIEWS, SETTINGS
    DOWNLOADS = Downloads()
    PREVIEWS = Previews()
    SETTINGS = Settings(DOWNLOADS)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(args.token))
    server.daemon_threads = True
    if not args.no_stdin_watch:
        threading.Thread(target=_exit_when_parent_dies, daemon=True).start()
    print(f'FETCHJAV_API_READY port={server.server_address[1]}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        _shutdown()


if __name__ == '__main__':
    main()
