"""Portuguese (pt-BR) subtitles, translated from Japanese by an API provider."""

import os
from types import SimpleNamespace

import pytest

import config
import llm_translation
import locales
import subtitle_engine as subtitles


def _srt(text):
    return f'1\n00:00:00,000 --> 00:00:01,500\n{text}\n'


def test_portuguese_mode_and_file_name():
    assert subtitles.normalize_subtitle_mode('pt-BR') == 'pt'
    assert subtitles.normalize_subtitle_mode('portuguese') == 'pt'
    assert subtitles.subtitle_languages('pt') == ('pt-BR',)
    assert subtitles.subtitle_languages('all') == ('ja', 'en', 'zh-TW')
    assert subtitles.subtitle_paths(os.path.abspath('v.mp4'))['pt-BR'] == (
        os.path.abspath('v.pt-BR.srt'))
    assert 'pt' in config.VALID_SUBTITLE_PREFS


@pytest.mark.parametrize('language', ('zh', 'en', 'zh-Hans', 'ja', 'ko'))
def test_every_ui_language_names_the_option(language):
    locales.set_lang(language)
    for key in ('subtitle_pt', 'subtitle_stage_translate_pt'):
        assert not locales.T(key).startswith('subtitle_')
    assert 'pt-BR' in locales.T('subtitle_pt')


def _fake_pipeline(monkeypatch, *, uses_api, translations):
    monkeypatch.setattr(config, 'get_video_ocr_enabled', lambda: False)
    monkeypatch.setattr(config, 'get_recognition_quality', lambda: 'quality')
    monkeypatch.setattr(
        subtitles, '_selected_translation_profile',
        lambda: SimpleNamespace(uses_api=uses_api))
    monkeypatch.setattr(
        subtitles, '_translation_signature', lambda _profile: 'signature')
    monkeypatch.setattr(
        subtitles, '_prepare_runtime',
        lambda *_args: ('recognizer.exe', 'model.bin', 'vad.bin'))
    monkeypatch.setattr(
        subtitles, '_extract_audio',
        lambda _video, wav, _log, _cancel: open(wav, 'wb').close())

    def recognize(_profile, _exe, _model, _vad, _wav, output_base, _log,
                  _cancel, **_kwargs):
        output = output_base + '.srt'
        subtitles._atomic_write_text(output, _srt('やめて'))
        return output

    def translate(source, destination, target, stage, *_args, **kwargs):
        translations.append((target, stage, kwargs.get('source_language')))
        assert open(source, encoding='utf-8').read() == _srt('やめて')
        subtitles._atomic_write_text(destination, _srt('Pare'))
        return destination

    monkeypatch.setattr(subtitles, '_run_recognition', recognize)
    monkeypatch.setattr(subtitles, 'translate_srt', translate)


def test_api_translates_japanese_directly_to_portuguese(monkeypatch, tmp_path):
    video = tmp_path / 'movie.mp4'
    video.write_bytes(b'video')
    translations = []
    _fake_pipeline(monkeypatch, uses_api=True, translations=translations)
    progress = []

    result = subtitles.generate_subtitles(
        str(video), 'pt',
        progress_callback=lambda stage, _percent: progress.append(stage))

    portuguese = tmp_path / 'movie.pt-BR.srt'
    assert result.files == (str(portuguese),)
    assert result.generated == (str(portuguese),)
    assert translations == [('pt-BR', 'translate_pt', 'ja')]
    assert 'translate_pt' in progress
    assert not (tmp_path / 'movie.ja.srt').exists()

    # A second request reuses the file without recognising the audio again.
    monkeypatch.setattr(
        subtitles, '_prepare_runtime',
        lambda *_args: pytest.fail('speech recognition must not run'))
    assert subtitles.generate_subtitles(str(video), 'pt').generated == ()

    # A file the user edited is kept, never regenerated.
    portuguese.write_text(_srt('Pare, por favor'), encoding='utf-8')
    monkeypatch.setattr(
        subtitles, 'translate_srt',
        lambda *_args, **_kwargs: pytest.fail('edited file was replaced'))
    again = subtitles.generate_subtitles(str(video), 'pt')
    assert again.generated == ()
    assert 'por favor' in portuguese.read_text(encoding='utf-8')


def test_local_translator_fails_before_any_work(monkeypatch, tmp_path):
    video = tmp_path / 'movie.mp4'
    video.write_bytes(b'video')
    _fake_pipeline(monkeypatch, uses_api=False, translations=[])
    for name in ('_prepare_runtime', '_extract_audio', '_run_recognition',
                 'translate_srt'):
        monkeypatch.setattr(
            subtitles, name,
            lambda *_args, _name=name, **_kwargs: pytest.fail(_name))

    with pytest.raises(subtitles.SubtitleError, match='API'):
        subtitles.generate_subtitles(str(video), 'pt')
    assert sorted(path.name for path in tmp_path.iterdir()) == ['movie.mp4']


def test_api_request_names_brazilian_portuguese(monkeypatch):
    sent = []

    def fake_translate(cues, settings, **kwargs):
        sent.append(kwargs['target_language'])
        return SimpleNamespace(translations=tuple('Pare.' for _ in cues))

    monkeypatch.setattr(llm_translation, 'translate_cues', fake_translate)
    monkeypatch.setattr(
        subtitles, '_translation_memory_lookup', lambda *_args: {})
    monkeypatch.setattr(
        subtitles, '_translation_memory_store', lambda *_args: None)
    profile = SimpleNamespace(
        provider='openai-compatible', model='fetchjav-colab',
        base_url='https://example.invalid/v1/chat/completions',
        api_key='', uses_api=True)

    output = subtitles._translate_api_direct(
        ['やめて。'], 'ja', 'pt-BR', 'translate_pt', None, None, profile)

    assert sent == ['Brazilian Portuguese']
    assert output == ['Pare.']
