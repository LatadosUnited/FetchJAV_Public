"""AI subtitles for the desktop app, on the Google Colab notebook only.

The classic app can recognize speech and translate on this computer; the
desktop app does both on colab/FetchJAV_Qwen_API.ipynb instead, so nothing
heavy runs locally:

* speech recognition: the "Colab GPU (sends audio)" quality
  (subtitle_engine._run_remote_recognition, 5-minute FLAC chunks to /v1/asr);
* translation: the "Google Colab" OpenAI-compatible profile
  (translation_settings, key protected with DPAPI).

Both are the classic app's own settings, so whatever is set here also applies
there. Subtitles are only generated when both point at the notebook; any
other setting leaves new downloads without subtitles rather than running a
local model. The work itself is modern_ui.downloads.DownloadManager's
subtitle queue, which calls subtitle_engine.generate_subtitles after each
download.
"""

import sys
from urllib.parse import urlsplit, urlunsplit

import requests

import config
import translation_settings as ts
from ssl_util import SharedSSLAdapter

COLAB_MODEL = 'fetchjav-colab'  # every notebook model is served as this name
MODES = ('none', 'ja', 'en', 'zh', 'pt', 'all')
HEALTH_TIMEOUT = (5.0, 20.0)


class SubtitlesError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def colab_root(url):
    """Tunnel root of whatever the user pasted: the root, .../v1 or the
    .../v1/chat/completions line the notebook prints."""
    raw = str(url or '').strip()
    parsed = urlsplit(raw)
    if not parsed.scheme or not parsed.netloc:
        return ''
    path = parsed.path.rstrip('/')
    marker = path.find('/v1')
    if marker >= 0:
        path = path[:marker]
    return urlunsplit((parsed.scheme, parsed.netloc, path, '', ''))


def _colab_profile():
    return ts.get_translation_settings(ts.OPENAI_COMPATIBLE)


def status():
    """What is set, and whether downloads get subtitles."""
    selected = ts.get_translation_settings()
    colab = _colab_profile()
    root = colab_root(colab.base_url)
    # The ".invalid" preset URL counts as not set.
    url_set = bool(root) and not urlsplit(root).hostname.endswith('.invalid')
    key_saved = bool(colab.api_key)
    recognition = config.get_recognition_quality() == 'colab'
    translation = selected.provider == ts.OPENAI_COMPATIBLE
    if not url_set:
        reason = 'url'
    elif not key_saved:
        reason = 'key'
    elif not (recognition and translation):
        reason = 'not_selected'  # e.g. switched back in the classic app
    else:
        reason = ''
    return {
        'mode': config.get_subtitle_pref(),
        'modes': list(MODES),
        'url': root if url_set else '',
        'key_saved': key_saved,
        'ready': not reason,
        'reason': reason,
    }


def mode_for_downloads():
    """DownloadManager's subtitle mode: off unless the notebook is set."""
    try:
        return config.get_subtitle_pref() if status()['ready'] else 'none'
    except Exception as exc:  # never fail a download over subtitle settings
        print(f'[subtitles] {exc}', file=sys.stderr, flush=True)
        return 'none'


def update(body):
    """{"mode": ...} and/or {"colab": {"url": ..., "key": ...}}."""
    if 'mode' in body:
        if body['mode'] not in MODES:
            raise SubtitlesError(400, 'unknown subtitle mode')
        config.set_subtitle_pref(body['mode'])
    if 'colab' in body:
        colab = body['colab'] if isinstance(body['colab'], dict) else {}
        root = colab_root(colab.get('url'))
        if not root:
            raise SubtitlesError(400, 'paste the URL the notebook printed')
        key = str(colab.get('key') or '').strip()
        try:
            ts.save_translation_profile(
                ts.OPENAI_COMPATIBLE, base_url=root + '/v1', model=COLAB_MODEL,
                api_key=key or None, select=True)
        except ts.TranslationSettingsError as exc:
            raise SubtitlesError(400, str(exc)) from None
        # Recognition on the notebook's GPU too: nothing runs on this PC.
        config.set_recognition_quality('colab')
    return status()


def test():
    """Ask the notebook's /health (needs the key) what it is running."""
    colab = _colab_profile()
    root = colab_root(colab.base_url)
    if not root or not colab.api_key:
        return {'ok': False, 'error': 'not_configured'}
    session = requests.Session()
    session.mount('https://', SharedSSLAdapter(pool_connections=1, pool_maxsize=1))
    try:
        r = session.get(root + '/health', timeout=HEALTH_TIMEOUT, allow_redirects=False,
                        headers={'Authorization': 'Bearer ' + colab.api_key},
                        **config.proxy_request_kwargs())
    except requests.RequestException:
        return {'ok': False, 'error': 'unreachable'}
    finally:
        session.close()
    if r.status_code == 401:
        return {'ok': False, 'error': 'key'}
    if r.status_code != 200:
        return {'ok': False, 'error': f'http_{r.status_code}'}
    try:
        data = r.json()
    except ValueError:
        return {'ok': False, 'error': 'invalid'}
    return {'ok': True, 'asr': bool(data.get('asr')), 'model': str(data.get('model') or '')}
