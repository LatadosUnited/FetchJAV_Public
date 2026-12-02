"""Reading and writing SRT subtitle files.

Split out of subtitle_engine.py, which imports these names back.
"""

from __future__ import annotations
import math
import os
import re
import tempfile
from typing import Iterable
from subtitle_common import (
    SrtCue,
    SubtitleError,
)


MAX_SRT_FILE_BYTES = 32 * 1024 * 1024


def parse_srt(text: str) -> list[SrtCue]:
    normalized = str(text or '').lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    blocks = re.split(r'\n[ \t]*\n', normalized.strip()) if normalized.strip() else []
    cues: list[SrtCue] = []
    for block in blocks:
        lines = block.split('\n')
        if len(lines) < 3 or '-->' not in lines[1]:
            raise SubtitleError('Whisper produced an invalid SRT subtitle file')
        cue_text = '\n'.join(lines[2:]).strip()
        cues.append(SrtCue(lines[0].strip(), lines[1].strip(), cue_text))
    return cues


def render_srt(cues: Iterable[SrtCue]) -> str:
    parts = []
    for cue in cues:
        parts.append(f'{cue.index}\n{cue.timing}\n{cue.text.strip()}')
    return '\n\n'.join(parts) + ('\n' if parts else '')


def _read_srt_text(path: str) -> str:
    try:
        with open(path, 'rb') as handle:
            payload = handle.read(MAX_SRT_FILE_BYTES + 1)
    except OSError as exc:
        raise SubtitleError('Subtitle file could not be read') from exc
    if len(payload) > MAX_SRT_FILE_BYTES:
        raise SubtitleError('Subtitle file is too large')
    try:
        if payload.startswith((b'\xff\xfe', b'\xfe\xff')):
            return payload.decode('utf-16')
        return payload.decode('utf-8-sig')
    except UnicodeError as exc:
        raise SubtitleError('Subtitle file encoding is unsupported') from exc


def _format_srt_timestamp(seconds: float) -> str:
    if not math.isfinite(seconds) or seconds < 0.0:
        raise SubtitleError('Speech recognition runtime returned invalid timing')
    milliseconds = int(round(seconds * 1000.0))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, millis = divmod(remainder, 1000)
    return f'{hours:02d}:{minutes:02d}:{whole_seconds:02d},{millis:03d}'


def _atomic_write_text(destination: str, text: str) -> None:
    destination_dir = os.path.dirname(destination)
    os.makedirs(destination_dir, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(
        prefix=os.path.basename(destination) + '.',
        suffix='.tmp', dir=destination_dir)
    try:
        handle = os.fdopen(
            descriptor, 'w', encoding='utf-8', newline='\n')
        descriptor = -1
        with handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, destination)
        temp = ''
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if temp:
            try:
                os.remove(temp)
            except FileNotFoundError:
                pass
