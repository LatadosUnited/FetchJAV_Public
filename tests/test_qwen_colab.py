"""Colab gateway tests, using FetchJAV's real client and a fake vLLM server."""

import ast
import contextlib
import importlib.util
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import requests

import llm_translation as llm
import translation_settings_ui as ui

COLAB = Path(__file__).resolve().parents[1] / 'colab'
KEY = 'test-key-with-more-than-24-characters'
DIRECT = {'http': '', 'https': '', 'all': ''}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, COLAB / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load('qwen_api')


@contextlib.contextmanager
def _serve(server):
    thread = threading.Thread(
        target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


@contextlib.contextmanager
def _gateway(content='[]', *, status=200, delay=0, finish_reason='stop',
             **options):
    """Yield the gateway URL and the requests received by the fake vLLM."""
    received = []

    class FakeVllm(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _reply(self, payload):
            data = json.dumps(payload).encode()
            try:
                self.send_response(status)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass  # the gateway timed out first

        def do_GET(self):
            self._reply({})

        def do_POST(self):
            size = int(self.headers['Content-Length'])
            received.append((dict(self.headers), json.loads(self.rfile.read(size))))
            time.sleep(delay)
            self._reply({'choices': [{
                'message': {'content': content},
                'finish_reason': finish_reason,
            }]})

    with _serve(ThreadingHTTPServer(('127.0.0.1', 0), FakeVllm)) as upstream:
        server = api.create_server(KEY, upstream=upstream, port=0, **options)
        with _serve(server) as url:
            yield url, received


def _post(url, body=None, *, key=KEY, path='/v1/chat/completions', data=None):
    if body is None:
        body = {'model': api.DEFAULT_MODEL,
                'messages': [{'role': 'user', 'content': 'hi'}]}
    return requests.post(
        url + path, data=json.dumps(body) if data is None else data,
        headers={'Authorization': f'Bearer {key}'} if key else {},
        proxies=DIRECT, timeout=10)


def _translate(url, cues):
    return llm.translate_cues(
        cues,
        llm.LlmTranslationSettings(
            enabled=True, provider='openai-compatible',
            model=api.DEFAULT_MODEL, base_url=url + '/v1/chat/completions',
            max_retries=0),
        api_key=KEY, target_language='English')


@pytest.mark.parametrize('wrap', (
    '{}',
    '```json\n{}\n```',
    '<think>\nplanning [1]\n</think>\n\n{}',
    '<think>x</think>```json\n{}\n```',
))
def test_real_client_translates_through_the_gateway(wrap):
    answer = json.dumps(
        [{'id': 0, 'text': 'Good morning'}, {'id': 1, 'text': 'Rain'}])
    with _gateway(wrap.replace('{}', answer)) as (url, received):
        result = _translate(url, ['おはよう', '雨'])

    assert result.translations == ('Good morning', 'Rain')
    headers, payload = received[0]
    assert 'Authorization' not in headers  # the key stops at the gateway
    assert payload['max_tokens'] == api.MAX_OUTPUT_TOKENS
    assert payload['stream'] is False
    assert payload['chat_template_kwargs'] == {'enable_thinking': False}
    assert (payload['response_format']['json_schema']['schema']
            == llm._translation_json_schema())
    assert 'おはよう' in payload['messages'][1]['content']


def test_client_still_rejects_truncated_output():
    answer = json.dumps([{'id': 0, 'text': 'Partial'}])
    with _gateway(answer, finish_reason='length') as (url, _received):
        with pytest.raises(llm.LlmTranslationError):
            _translate(url, ['おはよう'])


@pytest.mark.parametrize('key', ('', 'wrong', KEY + 'x', 'chavé'.encode()))
def test_every_route_requires_the_key(key):
    if isinstance(key, bytes):
        headers = {'Authorization': b'Bearer ' + key}
    else:
        headers = {'Authorization': f'Bearer {key}'} if key else {}
    with _gateway() as (url, received):
        for method, path in (('GET', '/health'), ('GET', '/metrics'),
                             ('POST', '/v1/chat/completions'),
                             ('POST', '/invocations')):
            response = requests.request(
                method, url + path, headers=headers,
                data='{}' if method == 'POST' else None,
                proxies=DIRECT, timeout=10)
            assert response.status_code == 401
            assert KEY not in response.text
    assert received == []


def test_only_known_routes_are_available():
    with _gateway() as (url, received):
        headers = {'Authorization': f'Bearer {KEY}'}
        health = requests.get(
            url + '/health', headers=headers, proxies=DIRECT, timeout=10)
        metrics = requests.get(
            url + '/metrics', headers=headers, proxies=DIRECT, timeout=10)
        invocations = _post(url, path='/invocations')
    assert health.json() == {
        'status': 'ok', 'model': api.DEFAULT_MODEL, 'asr': False}
    assert metrics.status_code == 404
    assert invocations.status_code == 404
    assert received == []


@pytest.mark.parametrize('changes, status', (
    ({'model': 'other'}, 404),
    ({'stream': True}, 400),
    ({'messages': []}, 400),
    ({'messages': [{'role': 'tool', 'content': 'x'}]}, 400),
    ({'messages': [{'role': 'user', 'content': [
        {'type': 'image_url', 'image_url': {'url': 'http://127.0.0.1'}}]}]}, 400),
    ({'max_tokens': True}, 400),
    ({'max_tokens': 0}, 400),
))
def test_invalid_requests_never_reach_the_model(changes, status):
    body = {'model': api.DEFAULT_MODEL,
            'messages': [{'role': 'user', 'content': 'x'}], **changes}
    with _gateway() as (url, received):
        assert _post(url, body).status_code == status
    assert received == []


def test_malformed_and_oversized_bodies_are_rejected(monkeypatch):
    monkeypatch.setattr(api, 'MAX_BODY_BYTES', 64)
    with _gateway() as (url, received):
        assert _post(url, data='{broken').status_code == 400
        assert _post(url, data='[]').status_code == 400
        assert _post(url, data='x' * 65).status_code == 413
    assert received == []


def test_unknown_fields_are_not_forwarded():
    body = {'model': api.DEFAULT_MODEL, 'n': 50, 'temperature': 2,
            'messages': [{'role': 'user', 'content': 'x', 'name': 'y'}]}
    with _gateway() as (url, received):
        assert _post(url, body).status_code == 200
    payload = received[0][1]
    assert 'n' not in payload
    assert payload['temperature'] == 0.2
    assert payload['messages'] == [{'role': 'user', 'content': 'x'}]


def test_model_failures_have_retryable_status_codes():
    with _gateway(status=500) as (url, _received):
        assert _post(url).status_code == 502
    with _gateway(delay=0.6, upstream_timeout=0.15) as (url, _received):
        assert _post(url).status_code == 504
    # Port 9 (discard) is not expected to accept local connections.
    offline = api.create_server(KEY, upstream='http://127.0.0.1:9', port=0)
    with _serve(offline) as url:
        response = _post(url)
    assert response.status_code == 503
    assert response.headers['Retry-After'] == '5'


def test_busy_server_rejects_extra_work_and_frees_its_slots(monkeypatch):
    monkeypatch.setattr(api, 'MAX_CONCURRENT', 1)
    with _gateway(delay=0.5) as (url, received):
        statuses = []
        first = threading.Thread(
            target=lambda: statuses.append(_post(url).status_code))
        first.start()
        deadline = time.monotonic() + 5
        while not received and time.monotonic() < deadline:
            time.sleep(0.01)
        assert _post(url).status_code == 503
        first.join(5)
        assert statuses == [200]
        assert _post(url).status_code == 200


def test_server_is_loopback_only_and_needs_a_strong_key():
    with pytest.raises(ValueError):
        api.create_server('short', port=0)
    server = api.create_server(KEY, port=0)
    try:
        assert server.server_address[0] == '127.0.0.1'
    finally:
        server.server_close()


def test_gateway_answers_before_the_client_times_out():
    assert api.UPSTREAM_TIMEOUT < llm.LlmTranslationSettings().timeout_seconds


def test_preset_matches_the_server_and_cannot_resolve_unedited():
    url, model = ui._COMPATIBLE_PRESETS['Google Colab']
    assert model == api.DEFAULT_MODEL == _load('build_notebook').SERVED_MODEL
    assert url == 'https://your-colab-url.invalid/v1/chat/completions'


def test_models_without_a_system_role_get_one_user_message():
    with _gateway(merge_system=True) as (url, received):
        body = {'model': api.DEFAULT_MODEL, 'messages': [
            {'role': 'system', 'content': 'Rules'},
            {'role': 'user', 'content': 'Cues'}]}
        assert _post(url, body).status_code == 200
        assert _post(url, {'model': api.DEFAULT_MODEL, 'messages': [
            {'role': 'system', 'content': 'Rules'}]}).status_code == 400
    assert received[0][1]['messages'] == [
        {'role': 'user', 'content': 'Rules\n\nCues'}]


def test_notebook_models_and_self_test_match_the_app():
    import subtitle_engine
    builder = _load('build_notebook')
    assert set(builder.AUTO_ORDER) <= set(builder.MODELS)
    for model in builder.MODELS.values():
        assert model['variants']
        for variant in model['variants']:
            assert variant['id'].count('/') == 1
            assert variant['min_cap'] >= 7.5 and variant['min_gb'] >= 14
    request = builder.app_request()
    assert request['model'] == builder.SERVED_MODEL
    assert subtitle_engine.API_TARGET_LANGUAGES['pt-BR'] == builder.TEST_TARGET
    assert builder.TEST_TARGET in request['messages'][1]['content']
    # The gateway accepts exactly what the app sends.
    assert api.build_upstream_payload(request, builder.SERVED_MODEL)


def test_notebook_is_current_valid_and_has_no_saved_output():
    text = (COLAB / 'FetchJAV_Qwen_API.ipynb').read_text(encoding='utf-8')
    assert text == _load('build_notebook').build(), (
        'run: python colab/build_notebook.py')

    code = [cell for cell in json.loads(text)['cells']
            if cell['cell_type'] == 'code']
    for cell in code:
        source = ''.join(cell['source'])
        if source.startswith('%%writefile'):
            source = source.split('\n', 1)[1]
        ast.parse(source)
        assert cell['outputs'] == []

    everything = '\n'.join(''.join(cell['source']) for cell in code)
    assert '"--host", "127.0.0.1"' in everything
    assert '"--url", "http://127.0.0.1:8001"' in everything
