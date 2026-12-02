"""Speech recognition worker for the FetchJAV Colab notebook.

Listens on loopback only; qwen_api.py checks the API key and forwards audio
here.  Each request is one short audio file (FetchJAV sends 5-minute FLAC
chunks), so every reply arrives well before the tunnel's time limit.

POST /transcribe  body: audio file  ->  {"model", "duration", "segments"}
GET  /health

Environment:
    ASR_MODEL  faster-whisper model name (default large-v3-turbo)
    ASR_PORT   default 8002
"""

import json
import os
import sys
import tempfile
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_AUDIO_BYTES = 32 * 1024 * 1024


def segments_to_json(segments):
    """Keep non-empty segments with their timing in seconds."""
    result = []
    for segment in segments:
        text = (segment.text or '').strip()
        if text:
            result.append({'start': round(float(segment.start), 3),
                           'end': round(float(segment.end), 3),
                           'text': text})
    return result


def create_server(transcribe, *, model_name, port=8002):
    """``transcribe(path) -> (segments, duration)``; loopback only."""
    lock = threading.Lock()  # one file at a time on the GPU

    class Handler(BaseHTTPRequestHandler):
        server_version = 'FetchJAV-ASR'
        sys_version = ''
        timeout = 30

        def log_message(self, *_args):
            pass

        def _send(self, status, payload):
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != '/health':
                return self._send(404, {'error': {'message': 'Not found'}})
            self._send(200, {'status': 'ok', 'model': model_name})

        def do_POST(self):
            if self.path != '/transcribe':
                return self._send(404, {'error': {'message': 'Not found'}})
            try:
                length = int(self.headers.get('Content-Length', ''))
            except ValueError:
                return self._send(411, {'error': {'message': 'No length'}})
            if not 0 < length <= MAX_AUDIO_BYTES:
                return self._send(413, {'error': {'message': 'Too large'}})
            audio = self.rfile.read(length)
            # Closed before decoding, so any platform can reopen it.
            descriptor, path = tempfile.mkstemp(suffix='.audio')
            try:
                with os.fdopen(descriptor, 'wb') as handle:
                    handle.write(audio)
                with lock:
                    segments, duration = transcribe(path)
            except Exception as exc:
                # The cause (bad audio, GPU out of memory, missing CUDA
                # library) goes to asr.log and, briefly, to the app.
                traceback.print_exc(file=sys.stderr)
                sys.stderr.flush()
                reason = f'{type(exc).__name__}: {exc}'.splitlines()[0][:200]
                return self._send(422, {'error': {
                    'message': f'Audio not recognized ({reason})'}})
            finally:
                os.remove(path)
            self._send(200, {'model': model_name,
                             'duration': round(float(duration), 3),
                             'segments': segments})

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main():
    from faster_whisper import WhisperModel

    model_name = os.environ.get('ASR_MODEL', 'large-v3-turbo')
    model = WhisperModel(model_name, device='cuda', compute_type='float16')

    def transcribe(path):
        segments, info = model.transcribe(
            path, language='ja', task='transcribe', beam_size=5,
            vad_filter=True, condition_on_previous_text=False)
        return segments_to_json(segments), info.duration

    server = create_server(
        transcribe, model_name=model_name,
        port=int(os.environ.get('ASR_PORT', '8002')))
    print('ASR ready on 127.0.0.1:%d' % server.server_address[1], flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
