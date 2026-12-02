#!/usr/bin/env python
# coding: utf-8
"""Upload one audio chunk to the Colab notebook's speech recognition API.

Kept apart from subtitle_engine.py, which never sends data over the network
itself: this module is the only place where audio leaves the computer, and
only when the user selects "Colab GPU" recognition.  The API key is never
included in errors.
"""

from __future__ import annotations

import json
import time
from typing import Callable, Optional

import requests

ATTEMPTS = 3
TIMEOUT = (10.0, 95.0)  # the tunnel itself gives up after 100 seconds
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
RETRYABLE = frozenset({429, 502, 503, 504})


class RemoteAsrError(RuntimeError):
    """A safe, user-facing failure."""


class RemoteAsrCancelled(RemoteAsrError):
    """The subtitle job was cancelled while waiting."""


def post_audio_chunk(
        session, url: str, key: str, audio: bytes, *,
        request_kwargs: Optional[dict] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        retry_wait: float = 5.0) -> dict:
    """POST one FLAC chunk and return the decoded JSON reply."""
    headers = {'Content-Type': 'audio/flac'}
    if key:
        headers['Authorization'] = 'Bearer ' + key
    status = 0
    for attempt in range(ATTEMPTS):
        _check(cancel_check)
        try:
            response = session.post(
                url, data=audio, headers=headers, timeout=TIMEOUT,
                allow_redirects=False, **(request_kwargs or {}))
        except requests.RequestException:
            response = None
        status = int(getattr(response, 'status_code', 0) or 0)
        if status == 200:
            body = response.content
            if len(body) > MAX_RESPONSE_BYTES:
                raise RemoteAsrError('Colab returned an oversized response')
            try:
                return json.loads(body.decode('utf-8'))
            except (UnicodeError, ValueError):
                raise RemoteAsrError(
                    'Colab returned an invalid response') from None
        if status == 401:
            raise RemoteAsrError('Colab rejected the API key')
        if status == 404:
            raise RemoteAsrError(
                'Speech recognition is off in the Colab notebook')
        if status == 422:
            raise RemoteAsrError(
                'Colab could not recognize the audio: '
                + _error_message(response))
        if status and status not in RETRYABLE:
            raise RemoteAsrError(
                f'Colab speech recognition failed (HTTP {status})')
        if attempt + 1 < ATTEMPTS:
            deadline = time.monotonic() + retry_wait * (attempt + 1)
            while time.monotonic() < deadline:
                _check(cancel_check)
                time.sleep(0.2)
    if status:
        raise RemoteAsrError(
            f'Colab speech recognition kept failing (HTTP {status})')
    raise RemoteAsrError('Colab speech recognition did not respond')


def _error_message(response) -> str:
    """The gateway's short reason, never the request or the key."""
    try:
        message = json.loads(response.content[:4096])['error']['message']
        return ' '.join(str(message).split())[:300] or 'unknown reason'
    except Exception:
        return 'unknown reason'


def _check(cancel_check):
    if cancel_check is not None and cancel_check():
        raise RemoteAsrCancelled('Speech recognition was cancelled')
