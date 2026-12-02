"""Types, errors and subtitle-mode rules shared by the subtitle pipeline.

Split out of subtitle_engine.py, which imports these names back.
"""

from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Callable, Optional


WHISPER_MODEL_URL_PREFIX = (
    'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/')


@dataclass(frozen=True)
class RecognitionProfile:
    key: str
    model_name: str
    model_size: int
    model_sha256: str
    engine: str = 'whisper'

    @property
    def model_url(self) -> str:
        return WHISPER_MODEL_URL_PREFIX + self.model_name


VALID_SUBTITLE_MODES = {'none', 'ja', 'en', 'zh', 'pt', 'all'}


SUBTITLE_TRACK_LANGUAGES = ('ja', 'en', 'zh-TW', 'pt-BR')


# Target names sent to external LLM providers.  Portuguese has no local
# model, so it is available only through an API provider.
API_TARGET_LANGUAGES = {
    'en': 'English',
    'zh-TW': 'Taiwan Traditional Chinese',
    'pt-BR': 'Brazilian Portuguese',
}


ProgressCallback = Callable[[str, Optional[int]], None]


CancelCheck = Callable[[], bool]


TranslationProgressCallback = Callable[[int, int], None]


RecognitionOutcomeCallback = Callable[[RecognitionProfile, bool], None]


class SubtitleError(RuntimeError):
    """A user-facing subtitle generation failure."""


class SubtitleCancelled(SubtitleError):
    """Raised when the owning download job is cancelled."""


class SubtitleProcessTimeout(SubtitleError):
    """Raised when a supervised native subtitle process stops responding."""


class SubtitleStorageError(SubtitleError):
    """Raised before temporary ASR files can exhaust the destination disk."""


class ReazonSpeechStructuralError(SubtitleError):
    """A bounded ReazonSpeech failure eligible for the Whisper fallback."""


@dataclass(frozen=True)
class SubtitleResult:
    files: tuple[str, ...]
    generated: tuple[str, ...]
    no_speech: bool = False
    satisfied_by_source: tuple[str, ...] = ()


@dataclass(frozen=True)
class SrtCue:
    index: str
    timing: str
    text: str


@dataclass(frozen=True)
class SpeechIsland:
    start: float
    end: float


@dataclass(frozen=True)
class RecognizedSegment:
    start: float
    end: float
    text: str


def normalize_subtitle_mode(value) -> str:
    mode = str(value or '').strip().lower()
    aliases = {
        'off': 'none', 'disabled': 'none',
        'jp': 'ja', 'japanese': 'ja',
        'english': 'en',
        'zh-tw': 'zh', 'traditional-chinese': 'zh', 'chinese': 'zh',
        'pt-br': 'pt', 'portuguese': 'pt',
        'multi': 'all', 'multilingual': 'all',
    }
    mode = aliases.get(mode, mode)
    return mode if mode in VALID_SUBTITLE_MODES else 'none'


def subtitle_languages(mode) -> tuple[str, ...]:
    mode = normalize_subtitle_mode(mode)
    if mode == 'all':
        return ('ja', 'en', 'zh-TW')
    if mode == 'zh':
        return ('zh-TW',)
    if mode == 'pt':
        return ('pt-BR',)
    if mode in ('ja', 'en'):
        return (mode,)
    return ()


def subtitle_paths(video_path: str) -> dict[str, str]:
    stem = os.path.splitext(os.path.abspath(video_path))[0]
    return {
        'ja': stem + '.ja.srt',
        'en': stem + '.en.srt',
        'zh-TW': stem + '.zh-TW.srt',
        'pt-BR': stem + '.pt-BR.srt',
    }


def _notify(callback: Optional[ProgressCallback], stage: str,
            percent: Optional[int] = None) -> None:
    if callback:
        callback(stage, percent)


def _check_cancel(cancel_check: Optional[CancelCheck]) -> None:
    if cancel_check and cancel_check():
        raise SubtitleCancelled('Subtitle generation cancelled')
