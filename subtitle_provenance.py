"""The provenance record kept next to generated subtitles (which model, audio
and settings produced each track), so unchanged tracks are not redone.

Split out of subtitle_engine.py, which imports these names back.
"""

from __future__ import annotations
import hashlib
import json
import os
import re
from subtitle_common import (
    SUBTITLE_TRACK_LANGUAGES,
    SubtitleError,
)
from srt_format import (
    _atomic_write_text,
)


SUBTITLE_PROVENANCE_SCHEMA = 1


SUBTITLE_PROVENANCE_KIND = 'jable_subtitle_provenance'


MAX_SUBTITLE_PROVENANCE_BYTES = 64 * 1024


def _stable_signature(payload: dict) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(',', ':'),
    ).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def _media_identity(path: str) -> str:
    """Return a path-free, copy-stable sampled identity for downloaded media."""
    try:
        digest = hashlib.sha256()
        with open(path, 'rb') as handle:
            metadata = os.fstat(handle.fileno())
            size = int(metadata.st_size)
            sample_size = 64 * 1024
            offsets = sorted({
                0,
                max(0, size // 2 - sample_size // 2),
                max(0, size - sample_size),
            })
            for offset in offsets:
                handle.seek(offset)
                chunk = handle.read(sample_size)
                digest.update(offset.to_bytes(8, 'big', signed=False))
                digest.update(len(chunk).to_bytes(4, 'big', signed=False))
                digest.update(chunk)
            after = os.fstat(handle.fileno())
    except OSError as exc:
        raise SubtitleError('Downloaded video file was not found') from exc
    if (
            int(after.st_size) != size
            or int(after.st_mtime_ns) != int(metadata.st_mtime_ns)):
        raise SubtitleError('Downloaded video file changed during subtitle setup')
    return _stable_signature({
        'schema': 'sample-v1',
        'size': size,
        'sample_sha256': digest.hexdigest(),
    })


def _asr_source_identity(
        asr_signature: str, media_identity: str) -> str:
    return f'asr:{asr_signature}:{media_identity}'


def _subtitle_provenance_path(video_path: str) -> str:
    return os.path.splitext(os.path.abspath(video_path))[0] + (
        '.jable-subtitles.json')


def _empty_subtitle_provenance() -> dict:
    return {
        'schema': SUBTITLE_PROVENANCE_SCHEMA,
        'kind': SUBTITLE_PROVENANCE_KIND,
        'tracks': {},
    }


def _load_subtitle_provenance(path: str) -> dict:
    """Load bounded app metadata; malformed metadata never owns a subtitle."""
    try:
        if (
                not os.path.isfile(path)
                or os.path.getsize(path) <= 0
                or os.path.getsize(path) > MAX_SUBTITLE_PROVENANCE_BYTES):
            return _empty_subtitle_provenance()
        with open(path, 'rb') as handle:
            raw = handle.read(MAX_SUBTITLE_PROVENANCE_BYTES + 1)
        if len(raw) > MAX_SUBTITLE_PROVENANCE_BYTES:
            return _empty_subtitle_provenance()
        payload = json.loads(raw.decode('utf-8'))
    except (OSError, UnicodeError, ValueError, TypeError):
        return _empty_subtitle_provenance()
    if (
            not isinstance(payload, dict)
            or payload.get('schema') != SUBTITLE_PROVENANCE_SCHEMA
            or payload.get('kind') != SUBTITLE_PROVENANCE_KIND
            or not isinstance(payload.get('tracks'), dict)):
        return _empty_subtitle_provenance()
    tracks = {
        language: dict(entry)
        for language, entry in payload['tracks'].items()
        if language in SUBTITLE_TRACK_LANGUAGES
        and isinstance(entry, dict)
    }
    return {
        'schema': SUBTITLE_PROVENANCE_SCHEMA,
        'kind': SUBTITLE_PROVENANCE_KIND,
        'tracks': tracks,
    }


def _save_subtitle_provenance(path: str, payload: dict) -> None:
    tracks = payload.get('tracks') if isinstance(payload, dict) else None
    if not isinstance(tracks, dict):
        raise SubtitleError('Subtitle provenance is invalid')
    safe_payload = {
        'schema': SUBTITLE_PROVENANCE_SCHEMA,
        'kind': SUBTITLE_PROVENANCE_KIND,
        'tracks': {
            language: entry
            for language, entry in tracks.items()
            if language in SUBTITLE_TRACK_LANGUAGES
            and isinstance(entry, dict)
        },
    }
    encoded = json.dumps(
        safe_payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(',', ':'),
    ) + '\n'
    if len(encoded.encode('utf-8')) > MAX_SUBTITLE_PROVENANCE_BYTES:
        raise SubtitleError('Subtitle provenance is too large')
    _atomic_write_text(path, encoded)


def _valid_sha256(value) -> bool:
    return bool(re.fullmatch(r'[0-9a-f]{64}', str(value or '').lower()))
