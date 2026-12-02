"""Speech-recognition plumbing with no side effects: voice-activity output,
speech islands and recognition windows, WAV checks, and the parsers that
turn whisper.cpp, ReazonSpeech and Colab replies into recognized segments.

Split out of subtitle_engine.py, which imports these names back.
"""

from __future__ import annotations
import json
import math
import os
import re
import unicodedata
import wave
from typing import Iterable, Optional
from subtitle_common import (
    ReazonSpeechStructuralError,
    RecognizedSegment,
    SpeechIsland,
    SubtitleError,
)


REAZONSPEECH_MAX_BATCH_BYTES = 8 * 1024 * 1024


REAZONSPEECH_MIN_TIMEOUT_SECONDS = 5 * 60


REAZONSPEECH_MAX_TOKENS_PER_WINDOW = 4096


REAZONSPEECH_MAX_TOKEN_CHARS = 128


REAZONSPEECH_CUE_MAX_CHARS = 28


REAZONSPEECH_CUE_MAX_SECONDS = 6.0


REAZONSPEECH_CUE_PAUSE_SECONDS = 0.8


REAZONSPEECH_CUE_PUNCTUATION = '。！？!?…'


VAD_MAX_SPEECH_SECONDS = 28.0


VAD_SPEECH_PAD_MS = 0


VAD_MERGE_GAP_SECONDS = 2.0


RECOGNITION_WINDOW_SPEECH_SPAN_SECONDS = 25.0


RECOGNITION_WINDOW_PADDING_SECONDS = 0.5


RECOGNITION_WINDOW_MAX_SECONDS = 28.0


MAX_VAD_ISLANDS = 20_000


MAX_WHISPER_SEGMENTS_PER_ISLAND = 512


MAX_WHISPER_RESPONSE_BYTES = 2 * 1024 * 1024


MAX_WHISPER_TEXT_CHARS = 16_384


WHISPER_SAMPLE_RATE = 16_000


VAD_MIN_TIMEOUT_SECONDS = 5 * 60


WHISPER_MIN_TIMEOUT_SECONDS = 15 * 60


_VAD_HEADER_RE = re.compile(
    r'^[ \t]*Detected[ \t]+(\d+)[ \t]+speech segments:[ \t]*$',
    re.MULTILINE)


_VAD_SEGMENT_RE = re.compile(
    r'^[ \t]*Speech segment[ \t]+(\d+):[ \t]*'
    r'start[ \t]*=[ \t]*([+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]*,'
    r'[ \t]*end[ \t]*=[ \t]*([+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]*$',
    re.MULTILINE)


def _parse_vad_speech_segments(output: str) -> list[SpeechIsland]:
    """Parse v1.9.1 helper output.

    The helper labels its timestamps like seconds but emits whisper's
    centisecond units. Keeping the conversion here prevents the 100x offset
    error that previously ruined cue timing.
    """
    text = str(output or '').replace('\r\n', '\n').replace('\r', '\n')
    headers = _VAD_HEADER_RE.findall(text)
    if len(headers) != 1:
        raise SubtitleError('Speech detection returned an invalid result')
    try:
        declared = int(headers[0])
    except (TypeError, ValueError) as exc:
        raise SubtitleError('Speech detection returned an invalid result') from exc
    if declared < 0 or declared > MAX_VAD_ISLANDS:
        raise SubtitleError('Speech detection returned too many segments')

    matches = list(_VAD_SEGMENT_RE.finditer(text))
    malformed_lines = [
        line for line in text.splitlines()
        if 'Speech segment' in line and not _VAD_SEGMENT_RE.fullmatch(line)
    ]
    if malformed_lines or len(matches) != declared:
        raise SubtitleError('Speech detection returned an invalid result')

    islands: list[SpeechIsland] = []
    previous_start = -1.0
    for expected_index, match in enumerate(matches):
        try:
            index = int(match.group(1))
            # v1.9.1 prints t0/t1 in centiseconds, despite the decimal form.
            start = float(match.group(2)) / 100.0
            end = float(match.group(3)) / 100.0
        except (TypeError, ValueError, OverflowError) as exc:
            raise SubtitleError(
                'Speech detection returned an invalid result') from exc
        if (
                index != expected_index
                or not math.isfinite(start)
                or not math.isfinite(end)
                or start < 0.0
                or end <= start
                or start < previous_start
                or end > 24 * 60 * 60):
            raise SubtitleError('Speech detection returned invalid timing')
        islands.append(SpeechIsland(start, end))
        previous_start = start
    return islands


def _merge_speech_islands(
        islands: Iterable[SpeechIsland],
        max_gap_seconds: float = VAD_MERGE_GAP_SECONDS,
        max_duration_seconds: float = VAD_MAX_SPEECH_SECONDS,
) -> list[SpeechIsland]:
    try:
        gap_limit = float(max_gap_seconds)
        duration_limit = float(max_duration_seconds)
    except (TypeError, ValueError, OverflowError) as exc:
        raise SubtitleError('Speech detection settings are invalid') from exc
    if (
            not math.isfinite(gap_limit) or gap_limit < 0.0
            or not math.isfinite(duration_limit) or duration_limit <= 0.0):
        raise SubtitleError('Speech detection settings are invalid')

    merged: list[SpeechIsland] = []
    previous_start = -1.0
    for value in islands:
        try:
            start = float(value.start)
            end = float(value.end)
        except (AttributeError, TypeError, ValueError, OverflowError) as exc:
            raise SubtitleError('Speech detection returned invalid timing') from exc
        if (
                not math.isfinite(start) or not math.isfinite(end)
                or start < 0.0 or end <= start or start < previous_start):
            raise SubtitleError('Speech detection returned invalid timing')
        previous_start = start
        current = SpeechIsland(start, end)
        if not merged:
            merged.append(current)
            continue
        prior = merged[-1]
        combined_end = max(prior.end, current.end)
        if (
                current.start - prior.end <= gap_limit
                and combined_end - prior.start <= duration_limit):
            merged[-1] = SpeechIsland(prior.start, combined_end)
        else:
            merged.append(current)
        if len(merged) > MAX_VAD_ISLANDS:
            raise SubtitleError('Speech detection returned too many segments')
    return merged


def _build_recognition_windows(
        islands: Iterable[SpeechIsland], audio_duration: float,
        max_speech_span_seconds: float = (
            RECOGNITION_WINDOW_SPEECH_SPAN_SECONDS),
        padding_seconds: float = RECOGNITION_WINDOW_PADDING_SECONDS,
        max_window_seconds: float = RECOGNITION_WINDOW_MAX_SECONDS,
        max_gap_seconds: float = VAD_MERGE_GAP_SECONDS,
) -> list[SpeechIsland]:
    """Group VAD hits into context-rich, non-overlapping ASR windows.

    VAD is a speech gate, not a chopping strategy. Sending every tiny hit to
    Whisper independently destroys sentence context and substantially worsens
    Japanese recognition. Windows therefore retain the original silence
    between nearby utterances while remaining below Whisper's 30-second
    receptive window.
    """
    try:
        duration = float(audio_duration)
        span_limit = float(max_speech_span_seconds)
        padding = float(padding_seconds)
        window_limit = float(max_window_seconds)
        gap_limit = float(max_gap_seconds)
    except (TypeError, ValueError, OverflowError) as exc:
        raise SubtitleError('Speech detection settings are invalid') from exc
    if (
            not math.isfinite(duration) or duration < 0.0
            or not math.isfinite(span_limit) or span_limit <= 0.0
            or not math.isfinite(padding) or padding < 0.0
            or not math.isfinite(window_limit) or window_limit <= 0.0
            or not math.isfinite(gap_limit) or gap_limit < 0.0
            or span_limit + 2.0 * padding > window_limit):
        raise SubtitleError('Speech detection settings are invalid')

    source = list(islands)
    if not source:
        return []
    groups: list[SpeechIsland] = []
    previous_start = -1.0
    for value in source:
        try:
            start = float(value.start)
            end = float(value.end)
        except (AttributeError, TypeError, ValueError, OverflowError) as exc:
            raise SubtitleError('Speech detection returned invalid timing') from exc
        if (
                not math.isfinite(start) or not math.isfinite(end)
                or start < 0.0 or end <= start or end > duration + 0.5
                or start < previous_start):
            raise SubtitleError('Speech detection returned invalid timing')
        start = min(start, duration)
        end = min(end, duration)
        if end - start > window_limit:
            # The VAD helper may extend a max-length segment by its configured
            # speech padding. Trim only that small symmetric margin.
            excess = end - start - window_limit
            if excess > 2.0 * VAD_SPEECH_PAD_MS / 1000.0 + 1e-6:
                raise SubtitleError(
                    'Speech detection returned invalid timing')
            start += excess / 2.0
            end -= excess / 2.0
        previous_start = start
        if (
                groups
                and start - groups[-1].end <= gap_limit
                and end - groups[-1].start <= span_limit):
            groups[-1] = SpeechIsland(
                groups[-1].start, max(groups[-1].end, end))
        else:
            groups.append(SpeechIsland(start, end))

    windows: list[SpeechIsland] = []
    for group in groups:
        context_budget = max(
            0.0, window_limit - (group.end - group.start))
        left_context = min(padding, context_budget / 2.0, group.start)
        right_context = min(
            padding, context_budget - left_context,
            duration - group.end)
        # Reuse boundary-clipped context budget on the other side.
        remaining = context_budget - left_context - right_context
        if remaining > 0.0:
            extra_right = min(
                remaining, padding - right_context,
                duration - group.end - right_context)
            right_context += extra_right
            remaining -= extra_right
        if remaining > 0.0:
            left_context += min(
                remaining, padding - left_context,
                group.start - left_context)
        windows.append(SpeechIsland(
            group.start - left_context,
            group.end + right_context,
        ))
    # Padding must not transcribe the same audio twice. Split any overlap as
    # close as possible to the midpoint between the underlying speech groups,
    # but never expand either already-bounded recognition window.
    for index in range(len(windows) - 1):
        if windows[index].end > windows[index + 1].start:
            target = (
                groups[index].end + groups[index + 1].start) / 2.0
            boundary = min(
                max(target, windows[index + 1].start),
                windows[index].end,
            )
            windows[index] = SpeechIsland(
                windows[index].start, boundary)
            windows[index + 1] = SpeechIsland(
                boundary, windows[index + 1].end)
    for window in windows:
        if (
                window.end <= window.start
                or window.end - window.start > window_limit + 1e-6):
            raise SubtitleError('Speech detection returned invalid timing')
    return windows


def _vad_timeout_seconds(audio_duration: Optional[float]) -> float:
    try:
        duration = max(0.0, float(audio_duration or 0.0))
    except (TypeError, ValueError, OverflowError):
        duration = 0.0
    return max(float(VAD_MIN_TIMEOUT_SECONDS), duration * 2.0 + 120.0)


def _whisper_timeout_seconds(audio_duration: Optional[float]) -> float:
    try:
        duration = max(0.0, float(audio_duration or 0.0))
    except (TypeError, ValueError, OverflowError):
        duration = 0.0
    return max(float(WHISPER_MIN_TIMEOUT_SECONDS), duration * 10.0 + 300.0)


def _asr_failure(
        category: str, log_path: Optional[str] = None) -> SubtitleError:
    evidence = ''
    if log_path:
        try:
            with open(log_path, 'rb') as handle:
                evidence = handle.read(256 * 1024).decode(
                    'utf-8', errors='ignore').casefold()
        except OSError:
            evidence = ''
    if any(marker in evidence for marker in (
            'out of memory', 'bad_alloc', 'cannot allocate memory',
            'failed to allocate', 'not enough memory')):
        category = 'oom'
    elif any(marker in evidence for marker in (
            'failed to initialize whisper context',
            'model init failed', 'invalid model', 'failed to load model')):
        category = 'model'

    messages = {
        'oom': (
            'Speech recognition ran out of memory; choose a lighter '
            'recognition quality'),
        'model': 'Speech recognition model could not be loaded',
        'audio': 'Speech recognition could not read the extracted audio',
        'runtime': 'Speech recognition runtime failed',
    }
    return SubtitleError(messages.get(category, messages['runtime']))


def _read_file_bounded(path: str, limit: int) -> bytes:
    try:
        with open(path, 'rb') as handle:
            payload = handle.read(limit + 1)
    except OSError as exc:
        raise _asr_failure('runtime') from exc
    if len(payload) > limit:
        raise SubtitleError('Speech recognition runtime returned too much data')
    return payload


def _validate_pcm16_wav(wav_path: str) -> tuple[int, float]:
    try:
        with wave.open(wav_path, 'rb') as source:
            channels = source.getnchannels()
            sample_width = source.getsampwidth()
            frame_rate = source.getframerate()
            frame_count = source.getnframes()
            compression = source.getcomptype()
    except (OSError, EOFError, wave.Error) as exc:
        raise _asr_failure('audio') from exc
    if (
            channels != 1
            or sample_width != 2
            or frame_rate != WHISPER_SAMPLE_RATE
            or compression != 'NONE'
            or frame_count < 0):
        raise _asr_failure('audio')
    duration = frame_count / float(frame_rate)
    if not math.isfinite(duration) or duration > 24 * 60 * 60:
        raise _asr_failure('audio')
    return frame_count, duration


_CLI_TIMESTAMP_RE = re.compile(
    r'^(\d{2,6}):([0-5]\d):([0-5]\d),(\d{3})$')


def _parse_cli_timestamp(value) -> int:
    if not isinstance(value, str):
        raise SubtitleError(
            'Speech recognition runtime returned an invalid response')
    match = _CLI_TIMESTAMP_RE.fullmatch(value)
    if not match:
        raise SubtitleError(
            'Speech recognition runtime returned invalid timing')
    hours, minutes, seconds, milliseconds = (
        int(part) for part in match.groups())
    return (
        hours * 3_600_000
        + minutes * 60_000
        + seconds * 1000
        + milliseconds
    )


def _strict_json_file(path: str) -> dict:
    payload = _read_file_bounded(path, MAX_WHISPER_RESPONSE_BYTES)

    def reject_constant(_value):
        raise ValueError('non-finite JSON number')

    try:
        root = json.loads(
            payload.decode('utf-8'), parse_constant=reject_constant)
    except (UnicodeError, ValueError, TypeError) as exc:
        raise SubtitleError(
            'Speech recognition runtime returned an invalid response') from exc
    if not isinstance(root, dict):
        raise SubtitleError(
            'Speech recognition runtime returned an invalid response')
    return root


def _normalize_recognized_text(value: str) -> str:
    if any(
            unicodedata.category(character) == 'Cc'
            and character not in '\r\n\t'
            for character in value):
        raise SubtitleError(
            'Speech recognition runtime returned an invalid response')
    # whisper-cli emits one logical cue per segment. Flattening whitespace
    # prevents model text from accidentally creating extra SRT blocks.
    return ' '.join(value.split())


def _parse_whisper_cli_payload(
        root: dict, island: SpeechIsland, island_duration: float,
) -> list[RecognizedSegment]:
    params = root.get('params')
    result = root.get('result')
    transcription = root.get('transcription')
    if (
            not isinstance(params, dict)
            or params.get('language') != 'ja'
            or params.get('translate') is not False
            or not isinstance(result, dict)
            or result.get('language') != 'ja'
            or not isinstance(transcription, list)
            or len(transcription) > MAX_WHISPER_SEGMENTS_PER_ISLAND
            or not math.isfinite(island_duration)
            or island_duration <= 0.0):
        raise SubtitleError(
            'Speech recognition runtime returned an invalid response')

    recognized: list[RecognizedSegment] = []
    previous_end_ms = -1
    maximum_ms = int(round(island_duration * 1000.0))
    for segment in transcription:
        if not isinstance(segment, dict):
            raise SubtitleError(
                'Speech recognition runtime returned an invalid response')
        timestamps = segment.get('timestamps')
        offsets = segment.get('offsets')
        text = segment.get('text')
        if (
                not isinstance(timestamps, dict)
                or not isinstance(offsets, dict)
                or not isinstance(text, str)
                or len(text) > MAX_WHISPER_TEXT_CHARS
                or '\x00' in text):
            raise SubtitleError(
                'Speech recognition runtime returned an invalid response')
        start_ms = offsets.get('from')
        end_ms = offsets.get('to')
        if (
                isinstance(start_ms, bool)
                or isinstance(end_ms, bool)
                or not isinstance(start_ms, int)
                or not isinstance(end_ms, int)
                or start_ms < 0
                or end_ms <= start_ms
                or start_ms < previous_end_ms
                or end_ms > maximum_ms + 1000
                or _parse_cli_timestamp(timestamps.get('from')) != start_ms
                or _parse_cli_timestamp(timestamps.get('to')) != end_ms):
            raise SubtitleError(
                'Speech recognition runtime returned invalid timing')
        previous_end_ms = end_ms
        cue_text = _normalize_recognized_text(text)
        if not cue_text:
            continue
        local_start = min(max(start_ms / 1000.0, 0.0), island_duration)
        local_end = min(max(end_ms / 1000.0, 0.0), island_duration)
        absolute_start = min(
            max(island.start + local_start, island.start), island.end)
        absolute_end = min(
            max(island.start + local_end, island.start), island.end)
        if absolute_end <= absolute_start:
            raise SubtitleError(
                'Speech recognition runtime returned invalid timing')
        recognized.append(
            RecognizedSegment(absolute_start, absolute_end, cue_text))
    return recognized


def _whisper_cli_batch_args(
        exe: str, model: str, relative_wavs: Iterable[str],
) -> list[str]:
    threads = max(1, min(8, (os.cpu_count() or 4) - 1))
    args = [
        exe,
        '-m', model,
        '-l', 'ja',
        '-oj',
        '-np',
        '-t', str(threads),
        '-bs', '5',
        '-bo', '5',
        '-tp', '0',
        '-tpi', '0.2',
    ]
    for relative_path in relative_wavs:
        if (
                not re.fullmatch(r'island-\d{5}\.wav', relative_path)
                or os.path.basename(relative_path) != relative_path):
            raise SubtitleError(
                'Speech recognition runtime received an unsafe input name')
        args.extend(('-f', relative_path))
    return args


def _reazonspeech_timeout_seconds(
        audio_duration: Optional[float]) -> float:
    try:
        duration = max(0.0, float(audio_duration or 0.0))
    except (TypeError, ValueError, OverflowError):
        duration = 0.0
    return max(
        float(REAZONSPEECH_MIN_TIMEOUT_SECONDS),
        duration * 4.0 + 120.0)


def _strict_reazonspeech_json_lines(
        path: str, expected_count: int) -> list[dict]:
    try:
        payload = _read_file_bounded(
            path, REAZONSPEECH_MAX_BATCH_BYTES)
        text = payload.decode('utf-8', errors='strict')
    except (SubtitleError, UnicodeError) as exc:
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned an invalid response') from exc
    lines = text.splitlines()
    if (
            len(lines) != expected_count
            or any(not line.strip() for line in lines)):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned the wrong result count')

    def reject_constant(_value):
        raise ValueError('non-finite JSON number')

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result

    results: list[dict] = []
    for line in lines:
        try:
            root = json.loads(
                line,
                parse_constant=reject_constant,
                object_pairs_hook=reject_duplicate_keys)
        except (ValueError, TypeError) as exc:
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned an invalid response') from exc
        if not isinstance(root, dict):
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned an invalid response')
        results.append(root)
    return results


def _valid_reazonspeech_string(value, maximum: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= maximum
        and '\x00' not in value
        and not any(
            unicodedata.category(character) in ('Cc', 'Cf', 'Cs')
            for character in value)
    )


def _parse_reazonspeech_payload(
        root: dict, window: SpeechIsland,
        window_duration: float) -> list[RecognizedSegment]:
    expected_keys = {
        'lang', 'emotion', 'event', 'text', 'timestamps', 'durations',
        'tokens', 'ys_log_probs', 'words',
    }
    if (
            not isinstance(root, dict)
            or set(root) != expected_keys
            or not math.isfinite(window_duration)
            or window_duration <= 0.0
            or not _valid_reazonspeech_string(root.get('lang'), 64)
            or root.get('lang') not in ('', 'ja')
            or not _valid_reazonspeech_string(root.get('emotion'), 256)
            or not _valid_reazonspeech_string(root.get('event'), 256)
            or not _valid_reazonspeech_string(
                root.get('text'), MAX_WHISPER_TEXT_CHARS)):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned an invalid response')

    text = root['text']
    if text != text.strip():
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned an invalid response')
    tokens = root.get('tokens')
    timestamps = root.get('timestamps')
    log_probs = root.get('ys_log_probs')
    durations = root.get('durations')
    words = root.get('words')
    if (
            not isinstance(tokens, list)
            or not isinstance(timestamps, list)
            or not isinstance(log_probs, list)
            or not isinstance(durations, list)
            or not isinstance(words, list)
            or len(tokens) > REAZONSPEECH_MAX_TOKENS_PER_WINDOW
            or len(timestamps) != len(tokens)
            or len(log_probs) != len(tokens)
            or len(durations) not in (0, len(tokens))
            or len(words) > REAZONSPEECH_MAX_TOKENS_PER_WINDOW):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned an invalid response')

    if any(
            not _valid_reazonspeech_string(word, REAZONSPEECH_MAX_TOKEN_CHARS)
            for word in words):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned an invalid response')
    if any(
            not _valid_reazonspeech_string(
                token, REAZONSPEECH_MAX_TOKEN_CHARS)
            or not token
            for token in tokens):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned an invalid response')
    if ''.join(tokens) != text:
        raise ReazonSpeechStructuralError(
            'ReazonSpeech token text did not match its transcript')
    if not text:
        if timestamps or log_probs or durations:
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned an invalid response')
        return []

    checked_timestamps: list[float] = []
    previous = -1.0
    for value in timestamps:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned invalid timing')
        current = float(value)
        if (
                not math.isfinite(current)
                or current < 0.0
                or current < previous
                or current > window_duration + 0.5):
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned invalid timing')
        checked_timestamps.append(current)
        previous = current
    if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            for value in log_probs):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned invalid token scores')
    if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) < 0.0
            or float(value) > window_duration + 0.5
            for value in durations):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech returned invalid token durations')

    recognized: list[RecognizedSegment] = []
    group_start = 0
    group_chars = 0
    punctuation = frozenset(REAZONSPEECH_CUE_PUNCTUATION)
    for index, token in enumerate(tokens):
        group_chars += len(token)
        final = index == len(tokens) - 1
        next_start = (
            window_duration if final
            else checked_timestamps[index + 1])
        group_time = next_start - checked_timestamps[group_start]
        pause = (
            not final
            and checked_timestamps[index + 1]
            - checked_timestamps[index]
            >= REAZONSPEECH_CUE_PAUSE_SECONDS)
        should_break = (
            final
            or token[-1] in punctuation
            or pause
            or group_chars >= REAZONSPEECH_CUE_MAX_CHARS
            or group_time >= REAZONSPEECH_CUE_MAX_SECONDS)
        if (
                should_break
                and not final
                and next_start
                <= checked_timestamps[group_start] + 0.001):
            should_break = False
        if not should_break:
            continue

        local_start = checked_timestamps[group_start]
        if final:
            local_end = min(
                window_duration,
                max(
                    checked_timestamps[index] + 0.5,
                    local_start + 0.04))
        else:
            local_end = min(window_duration, next_start)
        if (
                local_start < 0.0
                or local_end <= local_start
                or local_end > window_duration + 1e-6):
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned invalid timing')
        cue_text = ''.join(tokens[group_start:index + 1])
        absolute_start = min(
            window.end, window.start + local_start)
        absolute_end = min(
            window.end, window.start + local_end)
        if (
                absolute_start < window.start - 1e-6
                or absolute_end > window.end + 1e-6
                or absolute_end <= absolute_start):
            raise ReazonSpeechStructuralError(
                'ReazonSpeech returned invalid timing')
        recognized.append(
            RecognizedSegment(
                absolute_start, absolute_end, cue_text))
        group_start = index + 1
        group_chars = 0

    if (
            group_start != len(tokens)
            or ''.join(cue.text for cue in recognized) != text):
        raise ReazonSpeechStructuralError(
            'ReazonSpeech cue grouping changed the transcript')
    return recognized


def _remote_asr_segments(payload, chunk_start: float,
                         chunk_duration: float) -> list[RecognizedSegment]:
    try:
        segments = payload['segments']
        if not isinstance(segments, list):
            raise TypeError
        result = []
        for item in segments:
            start, end, text = (
                float(item['start']), float(item['end']), item['text'])
            if (not isinstance(text, str) or not math.isfinite(start)
                    or not math.isfinite(end) or start < 0 or end < start):
                raise ValueError
            text = _normalize_recognized_text(text)
            if not text:
                continue
            start = min(start, chunk_duration)
            end = min(end, chunk_duration)
            if end <= start:
                end = start + 0.2
            result.append(RecognizedSegment(
                chunk_start + start, chunk_start + end, text))
        return result
    except (KeyError, TypeError, ValueError):
        raise SubtitleError('Colab returned an invalid response') from None
