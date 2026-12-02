"""Desktop core's local servers: token, CORS and the /thumb proxy's reach."""

import os
import socket
import sys
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SIDECAR = os.path.join(ROOT, 'desktop', 'sidecar')
for path in (ROOT, SIDECAR):
    if path not in sys.path:
        sys.path.insert(0, path)

import fetchjav_api  # noqa: E402
from app_origin import allowed_origin  # noqa: E402
from video_preview import PreviewProxyServer  # noqa: E402

TOKEN = 'a' * 32
APP = 'http://tauri.localhost'
EVIL = 'https://evil.example'


@pytest.mark.parametrize('origin,allowed', [
    ('http://tauri.localhost', True),
    ('https://tauri.localhost', True),
    ('tauri://localhost', True),
    ('http://localhost:1420', True),
    ('http://127.0.0.1:4173', True),
    ('https://evil.example', False),
    ('http://tauri.localhost.evil.example', False),
    ('https://localhost:1420', False),
    ('http://tauri.localhost/page', False),
    ('null', False),
    ('', False),
    (None, False),
])
def test_allowed_origins(origin, allowed):
    assert bool(allowed_origin(origin)) is allowed


@pytest.fixture
def api():
    server = ThreadingHTTPServer(('127.0.0.1', 0), fetchjav_api.make_handler(TOKEN))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{server.server_address[1]}'
    server.shutdown()
    server.server_close()


def test_wrong_or_missing_token_is_refused(api):
    assert requests.get(f'{api}/health', timeout=5).status_code == 401
    assert requests.get(f'{api}/health', headers={'X-FetchJAV-Token': 'b' * 32},
                        timeout=5).status_code == 401
    assert requests.get(f'{api}/health', headers={'X-FetchJAV-Token': TOKEN},
                        timeout=5).status_code == 200
    assert requests.get(f'{api}/health', params={'token': TOKEN},
                        timeout=5).status_code == 200


def test_only_the_app_may_read_replies(api):
    ok = requests.get(f'{api}/health', headers={'X-FetchJAV-Token': TOKEN, 'Origin': APP},
                      timeout=5)
    assert ok.headers['Access-Control-Allow-Origin'] == APP
    other = requests.get(f'{api}/health', headers={'X-FetchJAV-Token': TOKEN, 'Origin': EVIL},
                         timeout=5)
    assert 'Access-Control-Allow-Origin' not in other.headers
    preflight = requests.options(f'{api}/settings', headers={
        'Origin': EVIL, 'Access-Control-Request-Method': 'POST'}, timeout=5)
    assert 'Access-Control-Allow-Origin' not in preflight.headers
    preflight = requests.options(f'{api}/settings', headers={
        'Origin': APP, 'Access-Control-Request-Method': 'POST'}, timeout=5)
    assert preflight.headers['Access-Control-Allow-Origin'] == APP
    assert 'X-FetchJAV-Token' in preflight.headers['Access-Control-Allow-Headers']


def _thumb(api, url):
    return requests.get(f'{api}/thumb', params={'url': url},
                        headers={'X-FetchJAV-Token': TOKEN}, timeout=10)


@pytest.mark.parametrize('url', [
    'https://127.0.0.1/cover.jpg',
    'https://localhost/cover.jpg',
    'https://[::1]/cover.jpg',
    'https://10.0.0.5/cover.jpg',
    'https://192.168.1.1/cover.jpg',
    'https://169.254.169.254/latest/meta-data',
    'http://img.example.com/cover.jpg',
])
def test_thumb_refuses_internal_and_plain_http_urls(api, url):
    with patch.object(fetchjav_api._thumb_session, 'get') as get:
        assert _thumb(api, url).status_code == 400
    get.assert_not_called()


def _public_dns(host, *_a, **_k):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.215.14', 443))]


def test_thumb_checks_every_redirect_hop(api):
    hop = SimpleNamespace(is_redirect=True, headers={'Location': 'https://10.0.0.5/x.jpg'},
                          close=lambda: None)
    with patch.object(fetchjav_api, '_resolve', side_effect=lambda h, *a, **k: (
            _public_dns(h) if h == 'cdn.example.com' else
            [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (h, 443))])), \
            patch.object(fetchjav_api._thumb_session, 'get', return_value=hop) as get:
        assert _thumb(api, 'https://cdn.example.com/a.jpg').status_code == 400
    assert get.call_count == 1
    assert get.call_args.kwargs['allow_redirects'] is False


def test_thumb_still_serves_public_covers(api):
    body = b'\xff\xd8\xff' + b'0' * 64
    reply = SimpleNamespace(
        is_redirect=False, status_code=200, headers={'Content-Type': 'image/jpeg'},
        raw=SimpleNamespace(read=lambda n, decode_content=True: body), close=lambda: None)
    with patch.object(fetchjav_api, '_resolve', side_effect=_public_dns), \
            patch.object(fetchjav_api._thumb_session, 'get', return_value=reply):
        r = _thumb(api, 'https://cdn.example.com/a.jpg')
    assert r.status_code == 200 and r.content == body


def test_preview_proxy_cors_follows_the_same_rule():
    proxy = PreviewProxyServer(allow_origin=allowed_origin)
    proxy.start()
    try:
        base = f'http://127.0.0.1:{proxy._server.server_address[1]}'
        app = requests.options(f'{base}/x', headers={'Origin': APP}, timeout=5)
        assert app.status_code == 204
        assert app.headers['Access-Control-Allow-Origin'] == APP
        evil = requests.options(f'{base}/x', headers={'Origin': EVIL}, timeout=5)
        assert evil.status_code == 405
        assert 'Access-Control-Allow-Origin' not in evil.headers
    finally:
        proxy.stop()
