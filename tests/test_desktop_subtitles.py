"""Desktop app subtitles on Colab, end to end over loopback HTTP.

The real Colab gateway (colab/qwen_api.py) and speech worker
(colab/asr_server.py) run here with a fake Whisper and a fake translation
model behind them; the desktop core's settings (subtitles_api.py) and the
real subtitle_engine do the rest on a short generated video.
"""

import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / 'desktop' / 'sidecar'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import config  # noqa: E402
import subtitle_engine as se  # noqa: E402
import subtitles_api  # noqa: E402
from M3U8Sites.M3U8Crawler import locate_ffmpeg  # noqa: E402

KEY = 'test-key-with-more-than-24-characters'


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'colab' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gateway_mod = _load('qwen_api')
worker_mod = _load('asr_server')


@contextlib.contextmanager
def _serve(server):
    thread = threading.Thread(target=server.serve_forever,
                              kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def _fake_model_server():
    """Stands in for vLLM: translates every cue to "PT: <text>"."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _reply(self, payload):
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._reply({'status': 'ok'})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            prompt = body['messages'][-1]['content']
            cues = json.loads(prompt[prompt.index('\n[') + 1:])
            answer = [{'id': c['id'], 'text': 'PT: ' + c['text']} for c in cues]
            self._reply({'choices': [{
                'message': {'role': 'assistant',
                            'content': json.dumps(answer, ensure_ascii=False)},
                'finish_reason': 'stop'}]})

    return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


@contextlib.contextmanager
def _colab():
    def transcribe(_path):
        return [{'start': 0.5, 'end': 2.0, 'text': 'こんにちは'},
                {'start': 3.0, 'end': 4.5, 'text': 'やめて'}], 6.0

    with _serve(_fake_model_server()) as model_url, \
            _serve(worker_mod.create_server(transcribe, model_name='fake-whisper',
                                            port=0)) as asr_url:
        gateway = gateway_mod.create_server(KEY, upstream=model_url, port=0,
                                            asr_upstream=asr_url)
        with _serve(gateway) as url:
            yield url


@pytest.fixture
def appdata():
    """An empty preference folder, never the user's."""
    with tempfile.TemporaryDirectory() as tmp, \
            patch.dict(os.environ, {'APPDATA': tmp}):
        yield Path(tmp)


def _video(path):
    ffmpeg = locate_ffmpeg()
    subprocess.run([
        ffmpeg, '-nostdin', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', 'color=c=black:s=64x36:d=6',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=6',
        '-shortest', '-c:v', 'libx264', '-c:a', 'aac', str(path),
    ], check=True)


def test_status_needs_url_key_and_colab_everywhere(appdata):
    s = subtitles_api.status()
    assert (s['ready'], s['reason']) == (False, 'url')
    assert subtitles_api.mode_for_downloads() == 'none'

    config.set_subtitle_pref('pt')
    s = subtitles_api.update({'colab': {
        'url': 'https://abc.trycloudflare.com/v1/chat/completions', 'key': ''}})
    assert s['url'] == 'https://abc.trycloudflare.com'
    assert (s['ready'], s['reason']) == (False, 'key')

    s = subtitles_api.update({'colab': {'url': 'https://abc.trycloudflare.com', 'key': KEY}})
    assert s['ready'] and s['key_saved']
    assert config.get_recognition_quality() == 'colab'
    assert subtitles_api.mode_for_downloads() == 'pt'

    # Switched back to local recognition (e.g. in the classic app): no
    # subtitles rather than a model running on this PC.
    config.set_recognition_quality('auto')
    assert subtitles_api.status()['reason'] == 'not_selected'
    assert subtitles_api.mode_for_downloads() == 'none'

    # Saving again without a key keeps the saved one.
    s = subtitles_api.update({'colab': {'url': 'https://abc.trycloudflare.com', 'key': ''}})
    assert s['ready']


def test_bad_input_is_rejected(appdata):
    with pytest.raises(subtitles_api.SubtitlesError):
        subtitles_api.update({'mode': 'klingon'})
    with pytest.raises(subtitles_api.SubtitlesError):
        subtitles_api.update({'colab': {'url': 'not a url'}})
    with pytest.raises(subtitles_api.SubtitlesError):  # HTTP only on this PC
        subtitles_api.update({'colab': {'url': 'http://example.com', 'key': KEY}})


@pytest.mark.skipif(not locate_ffmpeg(), reason='ffmpeg is not available')
def test_video_gets_japanese_and_portuguese_from_colab(appdata, tmp_path):
    with _colab() as url, patch.object(config, 'proxy_request_kwargs',
                                       return_value={'proxies': {'http': '', 'https': ''}}):
        subtitles_api.update({'mode': 'pt', 'colab': {'url': url, 'key': KEY}})
        assert subtitles_api.test() == {'ok': True, 'asr': True, 'model': 'fetchjav-colab'}

        video = tmp_path / 'ABC-123.mp4'
        _video(video)
        stages = []
        result = se.generate_subtitles(
            str(video), subtitles_api.mode_for_downloads(),
            progress_callback=lambda stage, pct: stages.append(stage))

    # "pt" keeps only the Portuguese track; Japanese is an intermediate step.
    assert not (tmp_path / 'ABC-123.ja.srt').exists()
    pt = se.parse_srt((tmp_path / 'ABC-123.pt-BR.srt').read_text(encoding='utf-8'))
    assert [c.text for c in pt] == ['PT: こんにちは', 'PT: やめて']
    assert pt[1].timing == '00:00:03,000 --> 00:00:04,500'
    assert 'transcribe_ja' in stages and 'translate_pt' in stages
    assert [os.path.basename(f) for f in result.files] == ['ABC-123.pt-BR.srt']


def test_wrong_key_is_reported(appdata):
    with _colab() as url, patch.object(config, 'proxy_request_kwargs',
                                       return_value={'proxies': {'http': '', 'https': ''}}):
        subtitles_api.update({'colab': {'url': url, 'key': 'wrong-key-wrong-key-wrong-key'}})
        assert subtitles_api.test() == {'ok': False, 'error': 'key'}


@pytest.mark.skipif(not locate_ffmpeg(), reason='ffmpeg is not available')
def test_all_mode_writes_three_tracks(appdata, tmp_path):
    with _colab() as url, patch.object(config, 'proxy_request_kwargs',
                                       return_value={'proxies': {'http': '', 'https': ''}}):
        subtitles_api.update({'mode': 'all', 'colab': {'url': url, 'key': KEY}})
        video = tmp_path / 'ABC-123.mp4'
        _video(video)
        result = se.generate_subtitles(str(video), subtitles_api.mode_for_downloads())
    names = sorted(os.path.basename(f) for f in result.files)
    assert names == ['ABC-123.en.srt', 'ABC-123.ja.srt', 'ABC-123.zh-TW.srt']
    zh = se.parse_srt((tmp_path / 'ABC-123.zh-TW.srt').read_text(encoding='utf-8'))
    assert len(zh) == 2 and all(c.text.strip() for c in zh)
