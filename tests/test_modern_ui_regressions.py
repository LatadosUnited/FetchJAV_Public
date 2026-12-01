"""Regressions for names that only failed when a UI code path actually ran."""

import tkinter as tk
import types

import customtkinter as ctk
import pytest

import modern_ui.browse_grid as browse_grid
import modern_ui.settings_tab as settings_tab
from modern_ui.images import _make_initials_avatar


@pytest.fixture
def root():
    try:
        window = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(f'Tk is unavailable: {exc}')
    window.withdraw()
    yield window
    window.destroy()


def test_grid_builds_every_card_when_cover_differs_from_thumbnail(root):
    class Grid(browse_grid.BrowseGridMixin):
        def __init__(self):
            self._selected_urls = set()
            self._card_widgets = {}
            self._site_key = 'HanimeTV'
            self._is_closing = False
            self._grid_gen = 1
            self.thumbs = []

        def _load_thumb_async(self, thumb_url, *args, **kwargs):
            self.thumbs.append((thumb_url, kwargs.get('enable_blur')))

        def _load_cover_overlay_async(self, *args, **kwargs):
            pass

        def _update_card_download_btn(self, url):
            pass

        def after_idle(self, callback):
            callback()

    grid = Grid()
    grid._grid_scroll = ctk.CTkFrame(root)
    count = browse_grid.GRID_BUILD_BATCH + 1  # cross a batch boundary
    videos = [{
        'url': f'https://hanime.tv/videos/hentai/item-{i}',
        'title': f'Item {i}',
        'thumbnail': f'https://example.com/poster-{i}.jpg',
        'cover_url': f'https://example.com/cover-{i}.jpg',
        'duration': '10:00',
    } for i in range(count)]
    grid._grid_build_state = {
        'idx': 0, 'videos': videos, 'columns': 3, 'title_wrap': 200,
        'gen': 1, 'build_gen': 1, 'saved_urls': set(), 'sub_cache': None,
        'sub_dest': '', 'sub_listing_url': '', 'row_frame': None,
    }

    grid._grid_build_chunk()

    assert set(grid._card_widgets) == {v['url'] for v in videos}
    assert grid.thumbs == [(v['thumbnail'], True) for v in videos]


def test_ocr_error_is_shown_and_button_is_reenabled(monkeypatch, tmp_path):
    import video_ocr

    class Widget:
        def __init__(self):
            self.options = {}

        def configure(self, **kwargs):
            self.options.update(kwargs)

    class FailingExtractor:
        def __init__(self, **kwargs):
            raise RuntimeError('ocr backend missing')

    class InlineThread:
        def __init__(self, target, **kwargs):
            self.start = target

    video = tmp_path / 'clip.mp4'
    video.write_bytes(b'')
    callbacks = []
    app = types.SimpleNamespace(
        _video_ocr_extract_status=Widget(),
        _video_ocr_extract_btn=Widget(),
        after=lambda _ms, callback: callbacks.append(callback),
    )
    monkeypatch.setattr('tkinter.filedialog.askopenfilename',
                        lambda **kwargs: str(video))
    monkeypatch.setattr(video_ocr, 'VideoOCRExtractor', FailingExtractor)
    monkeypatch.setattr(settings_tab, 'threading',
                        types.SimpleNamespace(Thread=InlineThread))

    settings_tab.SettingsTabMixin._extract_video_ocr_dialog(app)
    assert app._video_ocr_extract_btn.options['state'] == 'disabled'
    # Run after the worker's except block has ended, as Tk does.
    for callback in callbacks:
        callback()

    assert 'ocr backend missing' in app._video_ocr_extract_status.options['text']
    assert app._video_ocr_extract_btn.options['state'] == 'normal'


def test_initials_avatar_centres_its_text(monkeypatch):
    from PIL import ImageDraw

    positions = []
    original = ImageDraw.ImageDraw.text

    def spy(self, xy, *args, **kwargs):
        positions.append(xy)
        return original(self, xy, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, 'text', spy)
    _make_initials_avatar('Ada Byron', 64)

    # Without a font the code falls back to a fixed 10x10 box at (27, 27).
    assert positions and positions[0] != (27, 27)
