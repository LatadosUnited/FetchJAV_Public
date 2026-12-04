"""The user's own tags on videos (video_tags.py) and the core's /tags routes."""

import os
import sys
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SIDECAR = os.path.join(ROOT, 'desktop', 'sidecar')
for path in (ROOT, SIDECAR):
    if path not in sys.path:
        sys.path.insert(0, path)

import config  # noqa: E402
import video_tags as vt  # noqa: E402

A = {'url': 'https://jable.tv/videos/ssis-001/', 'title': 'SSIS-001', 'thumbnail': 'https://t/a.jpg',
     'duration': '2:00:00', 'site': 'JableTV'}
B = {'url': 'https://xhamster.com/videos/b-xh1', 'title': 'B', 'site': 'XHamster'}
FILE = {'url': 'file:///C:/Videos/my%20clip.mp4', 'title': 'my clip'}


@pytest.fixture(autouse=True)
def private_prefs(tmp_path):
    # conftest points APPDATA at a temp folder; never the user's own prefs.
    assert config._ui_prefs_path().startswith(str(tmp_path.parent))


@pytest.mark.parametrize('raw,clean', [
    ('  loira ', 'loira'), ('step   mom', 'step mom'), ('', ''), (None, ''),
    ('x' * 60, 'x' * 40),
])
def test_normalize(raw, clean):
    assert vt.normalize_tag(raw) == clean


def test_tag_videos_and_list_them():
    assert vt.set_tags(A, ['loira', ' Step-Mom ', 'LOIRA', '']) == ['loira', 'Step-Mom']
    assert vt.set_tags(B, ['Loira']) == ['loira']  # the spelling already in use
    assert vt.set_tags(FILE, ['favoritos']) == ['favoritos']
    assert vt.all_tags() == [{'name': 'favoritos', 'count': 1}, {'name': 'loira', 'count': 2},
                             {'name': 'Step-Mom', 'count': 1}]
    cards = vt.videos_with('LOIRA')
    assert [c['url'] for c in cards] == [B['url'], A['url']]  # most recently tagged first
    assert cards[1] == dict(A, tags=['loira', 'Step-Mom'])
    assert cards[0]['thumbnail'] == ''
    assert vt.tags_for(A['url']) == ['loira', 'Step-Mom']
    assert vt.tags_for('https://other/') == [] and vt.videos_with('') == []


def test_untagging_keeps_the_card_and_the_last_tag_forgets_the_video():
    vt.set_tags(A, ['loira', 'ruiva'])
    assert vt.set_tags({'url': A['url']}, ['loira']) == ['loira']
    assert vt.videos_with('loira')[0]['title'] == 'SSIS-001'  # card kept without a title
    assert vt.set_tags(A, []) == []
    assert vt.all_tags() == [] and config._load_prefs()[vt.PREF_KEY] == []


def test_rename_merges_and_delete_drops_empty_videos():
    vt.set_tags(A, ['blonde', 'loira'])
    vt.set_tags(B, ['blonde'])
    assert vt.rename_tag('Blonde', 'loira') == [{'name': 'loira', 'count': 2}]
    assert vt.tags_for(A['url']) == ['loira']
    assert vt.rename_tag('loira', 'Loira Natural') == [{'name': 'Loira Natural', 'count': 2}]
    vt.set_tags(A, ['Loira Natural', 'ruiva'])
    assert vt.delete_tag('loira natural') == [{'name': 'ruiva', 'count': 1}]
    assert vt.tags_for(B['url']) == []
    with pytest.raises(ValueError):
        vt.rename_tag('ruiva', '   ')


def test_other_prefs_and_bad_entries_are_left_alone():
    config._set_pref('saved_videos', [{'url': 'x'}])
    config._set_pref(vt.PREF_KEY, [{'url': ''}, 'junk', {'url': 'u', 'tags': 'notalist'}])
    assert vt.all_tags() == []
    vt.set_tags(A, ['loira'])
    assert config.get_saved_videos() == [{'url': 'x'}]
    assert vt.all_tags() == [{'name': 'loira', 'count': 1}]


def test_a_video_holds_at_most_30_tags():
    assert len(vt.set_tags(A, [f't{i}' for i in range(50)])) == vt.MAX_TAGS_PER_VIDEO


# ── desktop core ─────────────────────────────────────────────────────
TOKEN = 'a' * 32


@pytest.fixture
def api():
    import fetchjav_api
    server = ThreadingHTTPServer(('127.0.0.1', 0), fetchjav_api.make_handler(TOKEN))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}'
    session = requests.Session()
    session.headers['X-FetchJAV-Token'] = TOKEN
    yield lambda method, path, **kw: session.request(method, base + path, timeout=5, **kw)
    server.shutdown()
    server.server_close()


def test_routes(api):
    r = api('POST', '/tags/set', json=dict(A, tags=['loira', 'step-mom']))
    assert r.status_code == 200
    assert r.json() == {'tags': ['loira', 'step-mom'],
                        'all': [{'name': 'loira', 'count': 1}, {'name': 'step-mom', 'count': 1}]}
    assert api('GET', '/tags').json()['tags'][0] == {'name': 'loira', 'count': 1}
    assert api('GET', '/tags/of', params={'url': A['url']}).json() == {'tags': ['loira', 'step-mom']}
    videos = api('GET', '/tags/videos', params={'tag': 'Loira'}).json()['videos']
    assert [v['url'] for v in videos] == [A['url']] and videos[0]['site'] == 'JableTV'
    assert api('POST', '/tags/rename', json={'old': 'loira', 'new': 'blonde'}).json() == \
        {'tags': [{'name': 'blonde', 'count': 1}, {'name': 'step-mom', 'count': 1}]}
    assert api('POST', '/tags/delete', json={'name': 'blonde'}).json() == \
        {'tags': [{'name': 'step-mom', 'count': 1}]}


@pytest.mark.parametrize('method,path,kw', [
    ('POST', '/tags/set', {'json': {'url': A['url'], 'tags': 'loira'}}),
    ('POST', '/tags/set', {'json': {'url': A['url'], 'tags': [1]}}),
    ('POST', '/tags/set', {'json': {'tags': ['loira']}}),
    ('POST', '/tags/rename', {'json': {'old': 'a'}}),
    ('POST', '/tags/rename', {'json': {'old': 'a', 'new': 5}}),
    ('POST', '/tags/delete', {'json': {}}),
    ('GET', '/tags/videos', {}),
    ('GET', '/tags/of', {}),
])
def test_bad_requests(api, method, path, kw):
    assert api(method, path, **kw).status_code == 400
