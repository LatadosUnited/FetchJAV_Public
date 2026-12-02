"""Authenticated subtitle-translation API in front of a private vLLM server.

Only the Python standard library is used, so this file runs unchanged on
Colab or any other Linux GPU machine.  vLLM must listen on loopback only:
expose this gateway, never vLLM, because vLLM's own API key does not protect
every route.

Routes (all require ``Authorization: Bearer <key>``):
    GET  /health
    POST /v1/chat/completions   (text only, non-streaming)
    POST /v1/asr                (one audio chunk, when recognition is on)

This gateway never logs subtitle text, audio or keys.

Environment:
    FETCHJAV_API_KEY       required, at least 24 characters
    QWEN_MODEL             name vLLM serves (default fetchjav-colab)
    QWEN_UPSTREAM          default http://127.0.0.1:8000
    QWEN_API_PORT          default 8001
    FETCHJAV_MERGE_SYSTEM  "1" for models without a system role
    FETCHJAV_ASR_UPSTREAM  loopback URL of asr_server.py; unset = no /v1/asr
"""

import hmac
import json
import os
import re
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# vLLM serves every model under this name, so FetchJAV never needs to know
# which one the notebook picked.  Each tunnel gets a new URL, and FetchJAV
# keys its saved translations by URL, so switching models cannot reuse them.
DEFAULT_MODEL = 'fetchjav-colab'
MIN_KEY_LENGTH = 24
MAX_BODY_BYTES = 256 * 1024
MAX_AUDIO_BYTES = 32 * 1024 * 1024
MAX_ASR_SEGMENTS = 5000
MAX_OUTPUT_TOKENS = 4096
MAX_CONCURRENT = 4
# Answer before FetchJAV's 90-second read timeout.
UPSTREAM_TIMEOUT = 80

# Same shape FetchJAV validates: [{"id": 0, "text": "..."}]
CUE_SCHEMA = {
    'type': 'array',
    'items': {
        'type': 'object',
        'properties': {
            'id': {'type': 'integer'},
            'text': {'type': 'string', 'minLength': 1},
        },
        'required': ['id', 'text'],
        'additionalProperties': False,
    },
}

_THINK_RE = re.compile(r'\A\s*<think>.*?</think>', re.DOTALL)
_FENCE_RE = re.compile(r'\A```(?:json)?\s*(.*?)\s*```\Z', re.DOTALL)


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def clean_content(content):
    """Remove a leading thinking block and a Markdown fence around the JSON."""
    text = _THINK_RE.sub('', content).strip()
    match = _FENCE_RE.match(text)
    return match.group(1) if match else text


def merge_system_messages(messages):
    """Fold system instructions into the first user turn.

    For models whose chat template has no system role (such as Hy-MT3).
    """
    system = [m['content'] for m in messages if m['role'] == 'system']
    rest = [dict(m) for m in messages if m['role'] != 'system']
    if not system:
        return rest
    if not rest:
        raise ApiError(400, 'Invalid messages')
    rest[0]['content'] = '\n\n'.join(system + [rest[0]['content']])
    return rest


def build_upstream_payload(body, model, merge_system=False):
    """Validate a client request and rebuild it from allowed fields only."""
    if not isinstance(body, dict):
        raise ApiError(400, 'The request must be a JSON object')
    if body.get('model') != model:
        raise ApiError(404, 'This server provides a different model')
    if body.get('stream'):
        raise ApiError(400, 'Streaming is not supported')
    messages = body.get('messages')
    if not isinstance(messages, list) or not 1 <= len(messages) <= 8:
        raise ApiError(400, 'Invalid messages')
    clean = []
    for message in messages:
        if (not isinstance(message, dict)
                or message.get('role') not in ('system', 'user')
                or not isinstance(message.get('content'), str)):
            raise ApiError(400, 'Invalid messages')
        clean.append({'role': message['role'], 'content': message['content']})
    if merge_system:
        clean = merge_system_messages(clean)
    limit = body.get('max_tokens', MAX_OUTPUT_TOKENS)
    if type(limit) is not int or limit < 1:
        raise ApiError(400, 'Invalid max_tokens')
    return {
        'model': model,
        'messages': clean,
        'max_tokens': min(limit, MAX_OUTPUT_TOKENS),
        'temperature': 0.2,
        'stream': False,
        # Qwen3 templates honour this; Qwen2.5 ignores it.
        'chat_template_kwargs': {'enable_thinking': False},
        'response_format': {
            'type': 'json_schema',
            'json_schema': {
                'name': 'subtitle_translations',
                'schema': CUE_SCHEMA,
            },
        },
    }


def build_client_response(upstream, model):
    """Return only the fields FetchJAV needs from vLLM's response."""
    try:
        choice = upstream['choices'][0]
        content = clean_content(choice['message']['content'])
        finish_reason = choice.get('finish_reason')
    except (AttributeError, IndexError, KeyError, TypeError):
        raise ApiError(502, 'The model returned an invalid response') from None
    return {
        'object': 'chat.completion',
        'model': model,
        'choices': [{
            'index': 0,
            'message': {'role': 'assistant', 'content': content},
            'finish_reason': finish_reason,
        }],
    }


def validate_asr_response(payload):
    """Return only well-formed segments from asr_server.py's reply."""
    try:
        segments = payload['segments']
        duration = float(payload['duration'])
        if not isinstance(segments, list) or len(segments) > MAX_ASR_SEGMENTS:
            raise ValueError
        clean = []
        for item in segments:
            start, end, text = item['start'], item['end'], item['text']
            if (type(start) not in (int, float) or type(end) not in (int, float)
                    or not isinstance(text, str) or not 0 <= start <= end):
                raise ValueError
            clean.append({'start': start, 'end': end, 'text': text})
    except (KeyError, TypeError, ValueError):
        raise ApiError(502, 'Speech recognition returned an invalid response'
                       ) from None
    return {'model': str(payload.get('model', '')), 'duration': duration,
            'segments': clean}


def create_server(api_key, *, model=DEFAULT_MODEL,
                  upstream='http://127.0.0.1:8000', port=8001,
                  upstream_timeout=UPSTREAM_TIMEOUT, merge_system=False,
                  asr_upstream=None):
    """Create a loopback-only server; the caller runs ``serve_forever()``."""
    if len(api_key) < MIN_KEY_LENGTH:
        raise ValueError(
            f'The API key must have at least {MIN_KEY_LENGTH} characters')
    expected = ('Bearer ' + api_key).encode('utf-8')
    slots = threading.BoundedSemaphore(MAX_CONCURRENT)
    asr_slot = threading.BoundedSemaphore(1)
    # Loopback traffic must never go through a system proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call_upstream(path, payload=None, timeout=upstream_timeout,
                      base=upstream, body=None,
                      content_type='application/json'):
        data = (body if body is not None
                else None if payload is None
                else json.dumps(payload).encode('utf-8'))
        request = urllib.request.Request(
            base + path, data=data, headers={'Content-Type': content_type})
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            try:
                detail = json.loads(exc.read(4096))['error']['message']
                detail = str(detail)[:300]
            except Exception:
                detail = ''
            finally:
                exc.close()
            if status == 422 and detail:
                # The speech worker could not use the audio. A 4xx (unlike
                # a 502, which Cloudflare replaces with its own page) keeps
                # the reason readable in the app.
                raise ApiError(422, detail) from None
            raise ApiError(
                502, f'The model returned HTTP {status}') from None
        except TimeoutError:
            raise ApiError(504, 'The model took too long') from None
        except OSError as exc:
            if isinstance(getattr(exc, 'reason', None), TimeoutError):
                raise ApiError(504, 'The model took too long') from None
            raise ApiError(503, 'The model is not ready') from None

    class Handler(BaseHTTPRequestHandler):
        server_version = 'FetchJAV-Qwen'
        sys_version = ''
        timeout = 15  # drop clients that send their request too slowly

        def log_message(self, *_args):
            pass

        def _send(self, status, payload):
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            if status == 503:
                self.send_header('Retry-After', '5')
            self.end_headers()
            self.wfile.write(data)

        def _run(self, action):
            try:
                status, payload = 200, action()
            except ApiError as exc:
                status = exc.status
                payload = {'error': {'message': exc.message}}
            try:
                self._send(status, payload)
            except OSError:
                pass  # the client already disconnected

        def _authorize(self):
            received = self.headers.get('Authorization', '').encode('utf-8')
            if not hmac.compare_digest(received, expected):
                raise ApiError(401, 'Invalid API key')

        def _read_body(self, limit=MAX_BODY_BYTES):
            try:
                length = int(self.headers.get('Content-Length', ''))
            except ValueError:
                raise ApiError(411, 'Content-Length is required') from None
            if not 0 <= length <= limit:
                raise ApiError(413, 'The request is too large')
            try:
                return self.rfile.read(length)
            except OSError:
                raise ApiError(408, 'The request was not received') from None

        def do_GET(self):
            self._run(self._health)

        def do_POST(self):
            if self.path == '/v1/asr':
                self._run(self._recognize)
            else:
                self._run(self._translate)

        def _health(self):
            self._authorize()
            if self.path != '/health':
                raise ApiError(404, 'Not found')
            call_upstream('/health', timeout=5)
            if asr_upstream:
                call_upstream('/health', timeout=5, base=asr_upstream)
            return {'status': 'ok', 'model': model, 'asr': bool(asr_upstream)}

        def _recognize(self):
            raw = self._read_body(MAX_AUDIO_BYTES)
            self._authorize()
            if not asr_upstream:
                raise ApiError(404, 'Speech recognition is not enabled')
            content_type = self.headers.get('Content-Type', '')
            if not content_type.startswith('audio/') or not raw:
                raise ApiError(400, 'Send one audio file')
            if not asr_slot.acquire(blocking=False):
                raise ApiError(503, 'The server is busy')
            try:
                answer = call_upstream(
                    '/transcribe', base=asr_upstream, body=raw,
                    content_type=content_type)
            finally:
                asr_slot.release()
            try:
                return validate_asr_response(json.loads(answer))
            except ValueError:
                raise ApiError(502, 'Speech recognition returned an invalid '
                               'response') from None

        def _translate(self):
            # Read the bounded body first so error replies arrive cleanly.
            raw = self._read_body()
            self._authorize()
            if self.path != '/v1/chat/completions':
                raise ApiError(404, 'Not found')
            try:
                body = json.loads(raw)
            except (ValueError, RecursionError):
                raise ApiError(400, 'Invalid JSON') from None
            payload = build_upstream_payload(body, model, merge_system)
            if not slots.acquire(blocking=False):
                raise ApiError(503, 'The server is busy')
            try:
                answer = call_upstream('/v1/chat/completions', payload)
            finally:
                slots.release()
            try:
                decoded = json.loads(answer)
            except ValueError:
                raise ApiError(
                    502, 'The model returned an invalid response') from None
            return build_client_response(decoded, model)

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main():
    server = create_server(
        os.environ.get('FETCHJAV_API_KEY', ''),
        model=os.environ.get('QWEN_MODEL', DEFAULT_MODEL),
        upstream=os.environ.get('QWEN_UPSTREAM', 'http://127.0.0.1:8000'),
        port=int(os.environ.get('QWEN_API_PORT', '8001')),
        merge_system=os.environ.get('FETCHJAV_MERGE_SYSTEM') == '1',
        asr_upstream=os.environ.get('FETCHJAV_ASR_UPSTREAM') or None,
    )
    print('API ready on 127.0.0.1:%d' % server.server_address[1], flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
