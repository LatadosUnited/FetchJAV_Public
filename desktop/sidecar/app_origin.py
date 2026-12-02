"""Which web origins may read the desktop core's local servers (CORS).

The API (fetchjav_api.py) and the preview stream proxy (preview_api.py) run
on 127.0.0.1. Only the desktop app's own WebView needs to read their replies
from script; any other web page must not, even though the API also checks its
token. Requests without an Origin header (<img>, <video>, curl) are not
affected: CORS only governs what a page's script may read.
"""

from urllib.parse import urlsplit

# The WebView's origin: Windows (WebView2) serves the app from
# http://tauri.localhost, Linux and macOS from tauri://localhost.
_TAURI_HOSTS = {'tauri.localhost'}
# `npm run dev` (Vite, port 1420) and `vite preview` serve the UI from
# localhost while developing; see api.ts's ?api=&token= mode.
_DEV_HOSTS = {'localhost', '127.0.0.1'}


def allowed_origin(origin):
    """`origin` if it is the desktop app's own (or its dev server), else ''."""
    origin = str(origin or '').strip()
    try:
        parts = urlsplit(origin)
        host = (parts.hostname or '').lower()
        parts.port  # rejects malformed ports
    except ValueError:
        return ''
    if parts.path not in ('', '/') or parts.query or parts.fragment:
        return ''
    scheme = parts.scheme.lower()
    if scheme == 'tauri' and host == 'localhost':
        return origin
    if scheme in ('http', 'https') and host in _TAURI_HOSTS:
        return origin
    if scheme == 'http' and host in _DEV_HOSTS:
        return origin
    return ''
