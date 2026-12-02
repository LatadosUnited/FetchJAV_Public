"""Speech recognition on the Colab GPU: app engine -> API gateway -> worker.

The worker's Whisper model is replaced by a fake; everything else is the
real code talking over loopback HTTP.
"""

import contextlib
import importlib.util
import json
import os
import threading
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

import config
import subtitle_engine as se
from M3U8Sites.M3U8Crawler import locate_ffmpeg

COLAB = Path(__file__).resolve().parents[1] / 'colab'
KEY = 'test-key-with-more-than-24-characters'
DIRECT = {'http': '', 'https': '', 'all': ''}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, COLAB / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load('qwen_api')
worker = _load('asr_server')


@contextlib.contextmanager
def _serve(server):
    thread = threading.Thread(
        target=server.serve_forever, kwargs={'poll_interval': 0.02},
        daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


@contextlib.contextmanager
def _colab(transcribe, *, asr=True):
    """Yield the gateway URL with a fake Whisper behind it."""
    with _serve(worker.create_server(
            transcribe, model_name='fake-whisper', port=0)) as asr_url:
        gateway = api.create_server(
            KEY, upstream='http://127.0.0.1:9', port=0,
            asr_upstream=asr_url if asr else None)
        with _serve(gateway) as url:
            yield url


def _wav(path, seconds):
    with wave.open(str(path), 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b'\0\0' * int(16000 * seconds))


def _use_colab_profile(monkeypatch, url, key=KEY):
    monkeypatch.setattr(se, '_selected_translation_profile', lambda: (
        SimpleNamespace(uses_api=True, provider='openai-compatible',
                        base_url=url + '/v1/chat/completions', api_key=key)))


def _post(url, data=b'audio', key=KEY, content_type='audio/flac'):
    headers = {'Content-Type': content_type}
    if key:
        headers['Authorization'] = 'Bearer ' + key
    return requests.post(url + '/v1/asr', data=data, headers=headers,
                         proxies=DIRECT, timeout=10)


def test_engine_sends_chunks_and_offsets_their_timing(monkeypatch, tmp_path):
    if not locate_ffmpeg():
        pytest.skip('ffmpeg is not available')
    received = []

    def transcribe(path):
        audio = open(path, 'rb').read()
        assert audio[:4] == b'fLaC'
        received.append(len(audio))
        number = len(received)
        return [{'start': 0.5, 'end': 1.5, 'text': f'セリフ{number}'}], 2.0

    monkeypatch.setattr(se, 'REMOTE_ASR_CHUNK_SECONDS', 2)
    wav = tmp_path / 'audio.wav'
    _wav(wav, 5)
    progress = []
    with _colab(transcribe) as url:
        _use_colab_profile(monkeypatch, url)
        result = se._run_remote_recognition(
            str(wav), str(tmp_path / 'japanese'), str(tmp_path / 'log'),
            None, progress_callback=lambda stage, pct: progress.append(pct))

    cues = se.parse_srt(open(result, encoding='utf-8').read())
    assert [cue.text for cue in cues] == ['セリフ1', 'セリフ2', 'セリフ3']
    assert [cue.timing for cue in cues] == [
        '00:00:00,500 --> 00:00:01,500',
        '00:00:02,500 --> 00:00:03,500',
        '00:00:04,500 --> 00:00:05,000',  # clipped to the last chunk
    ]
    assert len(received) == 3
    assert progress[-1] == 100
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        'audio.wav', 'japanese.srt', 'log']


def test_engine_reports_a_wrong_key_and_disabled_recognition(
        monkeypatch, tmp_path):
    if not locate_ffmpeg():
        pytest.skip('ffmpeg is not available')
    wav = tmp_path / 'audio.wav'
    _wav(wav, 1)
    args = (str(wav), str(tmp_path / 'ja'), str(tmp_path / 'log'), None)
    with _colab(lambda _path: ([], 1.0)) as url:
        _use_colab_profile(monkeypatch, url, key='wrong-key-wrong-key-wrong')
        with pytest.raises(se.SubtitleError, match='rejected'):
            se._run_remote_recognition(*args)
    with _colab(lambda _path: ([], 1.0), asr=False) as url:
        _use_colab_profile(monkeypatch, url)
        with pytest.raises(se.SubtitleError, match='off in the Colab'):
            se._run_remote_recognition(*args)


def test_no_speech_returns_none(monkeypatch, tmp_path):
    if not locate_ffmpeg():
        pytest.skip('ffmpeg is not available')
    wav = tmp_path / 'audio.wav'
    _wav(wav, 1)
    with _colab(lambda _path: ([], 1.0)) as url:
        _use_colab_profile(monkeypatch, url)
        assert se._run_remote_recognition(
            str(wav), str(tmp_path / 'ja'), str(tmp_path / 'log'),
            None) is None


def test_colab_recognition_needs_the_colab_translation_profile(monkeypatch):
    monkeypatch.setattr(se, '_selected_translation_profile',
                        lambda: SimpleNamespace(uses_api=False))
    with pytest.raises(se.SubtitleError, match='Google Colab'):
        se._remote_asr_target()
    _use_colab_profile(monkeypatch, 'http://example.com')
    with pytest.raises(se.SubtitleError, match='invalid'):
        se._remote_asr_target()  # plain HTTP is only allowed on loopback
    _use_colab_profile(monkeypatch, 'https://abc.trycloudflare.com')
    assert se._remote_asr_target() == (
        'https://abc.trycloudflare.com/v1/asr', KEY)


def test_gateway_protects_and_validates_the_audio_route(monkeypatch):
    calls = []

    def transcribe(path):
        calls.append(path)
        return [{'start': 0, 'end': 1, 'text': 'はい'}], 1.0

    with _colab(transcribe) as url:
        assert _post(url, key='').status_code == 401
        assert _post(url, key='wrong-key-wrong-key-wrong').status_code == 401
        assert _post(url, content_type='text/plain').status_code == 400
        assert _post(url, data=b'').status_code == 400
        ok = _post(url)
        health = requests.get(url + '/health', proxies=DIRECT, timeout=10,
                              headers={'Authorization': 'Bearer ' + KEY})
    assert ok.status_code == 200
    assert ok.json() == {'model': 'fake-whisper', 'duration': 1.0,
                         'segments': [{'start': 0, 'end': 1, 'text': 'はい'}]}
    assert len(calls) == 1
    assert health.status_code == 503  # the fake vLLM upstream is offline

    monkeypatch.setattr(api, 'MAX_AUDIO_BYTES', 8)
    with _colab(transcribe) as url:
        assert _post(url, data=b'x' * 9).status_code == 413
    with _colab(transcribe, asr=False) as url:
        assert _post(url).status_code == 404


def test_gateway_rejects_a_malformed_worker_reply():
    with pytest.raises(api.ApiError):
        api.validate_asr_response({'duration': 1, 'segments': [
            {'start': 2, 'end': 1, 'text': 'x'}]})
    with pytest.raises(api.ApiError):
        api.validate_asr_response({'segments': []})
    def fail(_path):
        raise RuntimeError('CUDA out of memory\nmore detail')

    with _colab(fail) as url:
        response = _post(url)
    # The worker's 422 stays a 422 (Cloudflare hides 502 bodies) and says why.
    assert response.status_code == 422
    assert response.json()['error']['message'] == (
        'Audio not recognized (RuntimeError: CUDA out of memory)')


def test_engine_reports_why_colab_could_not_recognize(monkeypatch, tmp_path):
    if not locate_ffmpeg():
        pytest.skip('ffmpeg is not available')

    def fail(_path):
        raise RuntimeError('CUDA out of memory')

    wav = tmp_path / 'audio.wav'
    _wav(wav, 1)
    with _colab(fail) as url:
        _use_colab_profile(monkeypatch, url)
        with pytest.raises(se.SubtitleError, match='CUDA out of memory'):
            se._run_remote_recognition(
                str(wav), str(tmp_path / 'japanese'), str(tmp_path / 'log'),
                None)


def test_colab_profile_needs_no_local_download(monkeypatch):
    monkeypatch.setattr(config, 'get_recognition_quality', lambda: 'colab')
    monkeypatch.setattr(
        se, '_prepare_runtime_locked',
        lambda *_args: pytest.fail('nothing may be downloaded'))
    assert se._prepare_runtime(None, None) == ('', '', '')
    profile = se.recognition_profile()
    assert profile.engine == 'remote'
    assert se._asr_signature(profile) != se._asr_signature(
        se.RECOGNITION_PROFILES['quality'])
    assert 'colab' in config.VALID_RECOGNITION_QUALITIES


def test_worker_keeps_only_segments_with_text():
    segments = [SimpleNamespace(start=0.1234, end=1.0, text=' はい '),
                SimpleNamespace(start=1.0, end=2.0, text='  ')]
    assert worker.segments_to_json(segments) == [
        {'start': 0.123, 'end': 1.0, 'text': 'はい'}]


def test_notebook_starts_recognition_only_when_asked():
    text = (COLAB / 'FetchJAV_Qwen_API.ipynb').read_text(encoding='utf-8')
    cells = [''.join(c['source']) for c in json.loads(text)['cells']]
    assert any(c.startswith('%%writefile /content/asr_server.py') for c in cells)
    start = next(c for c in cells if c.startswith('#@title 4.'))
    assert 'if RECONHECIMENTO:' in start
    assert '"0.75" if RECONHECIMENTO else "0.85"' in start
    assert '127.0.0.1' in (COLAB / 'asr_server.py').read_text(encoding='utf-8')
    assert os.path.basename(str(COLAB)) == 'colab'
