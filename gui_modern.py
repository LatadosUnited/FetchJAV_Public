#!/usr/bin/env python
# coding: utf-8
"""Modern GUI for JableTV, MissAV, and SupJav Downloader by ALOS — CustomTkinter Material Design."""

import os
import sys
import re
import time
import shutil
import queue
import importlib.util
import webbrowser
import threading
import concurrent.futures
import tkinter as tk
from typing import Optional

import customtkinter as ctk

from modern_ui.resources import resolve_resource_path as _resolve_resource_path

# Apply custom SVG chevron arrow (d="m19.5 8.25-7.5 7.5-7.5-7.5") & icon-only hover color for CTkOptionMenu
try:
    import customtkinter.windows.widgets.core_rendering.draw_engine as _draw_engine_mod
    def _custom_draw_dropdown_arrow(self, x_position, y_position, size):
        x_position, y_position, size = round(x_position), round(y_position), round(size)
        requires_recoloring = False
        if not self._canvas.find_withtag('dropdown_arrow'):
            self._canvas.create_line(0, 0, 0, 0, tags='dropdown_arrow', width=max(2, round(size / 5)), joinstyle=tk.ROUND, capstyle=tk.ROUND)
            self._canvas.tag_raise('dropdown_arrow')
            requires_recoloring = True
        w = size * 0.42
        h = size * 0.22
        self._canvas.coords('dropdown_arrow',
                            x_position - w, y_position - h,
                            x_position, y_position + h,
                            x_position + w, y_position - h)
        return requires_recoloring

    _draw_engine_mod.DrawEngine.draw_dropdown_arrow = _custom_draw_dropdown_arrow

    DROPDOWN_ARROW_COLOR = ('#AAAAAA', '#555555')

    _orig_om_draw = ctk.CTkOptionMenu._draw
    def _custom_om_draw(self, no_color_updates=False):
        _orig_om_draw(self, no_color_updates)
        if hasattr(self, '_canvas') and self._canvas:
            try:
                if self._state == tk.DISABLED:
                    col = self._apply_appearance_mode(self._text_color_disabled)
                else:
                    arr_c = getattr(self, '_dropdown_arrow_color', DROPDOWN_ARROW_COLOR)
                    col = self._apply_appearance_mode(arr_c)
                self._canvas.itemconfig("dropdown_arrow", fill=col)
            except Exception:
                pass

    ctk.CTkOptionMenu._draw = _custom_om_draw

    def _custom_om_on_enter(self, event=0):
        self._close_on_next_click = self._dropdown_menu.is_open()
        if self._hover is True and self._state == tk.NORMAL and len(self._values) > 0:
            self._canvas.itemconfig("inner_parts_right",
                                    outline=self._apply_appearance_mode(self._button_hover_color),
                                    fill=self._apply_appearance_mode(self._button_hover_color))
            self._canvas.itemconfig("dropdown_arrow", fill=self._apply_appearance_mode(ACCENT))

    def _custom_om_on_leave(self, event=0):
        self._canvas.itemconfig("inner_parts_right",
                                outline=self._apply_appearance_mode(self._button_color),
                                fill=self._apply_appearance_mode(self._button_color))
        arr_c = getattr(self, '_dropdown_arrow_color', DROPDOWN_ARROW_COLOR)
        self._canvas.itemconfig("dropdown_arrow", fill=self._apply_appearance_mode(arr_c))

    ctk.CTkOptionMenu._on_enter = _custom_om_on_enter
    ctk.CTkOptionMenu._on_leave = _custom_om_on_leave
except Exception:
    pass

from PIL import Image, ImageTk

import config
import M3U8Sites
import site_i18n
import updater
from ssl_util import get_shared_ssl_context
from M3U8Sites.SiteJableTV import JableTVBrowser
from M3U8Sites.SiteMissAV import MissAVBrowser
from M3U8Sites.SiteSupJav import SupJavBrowser
from M3U8Sites.SiteHanime1 import (
    HANIME1_FILTER_TAG_GROUPS,
    Hanime1Browser,
)
from M3U8Sites.SiteHanimeTV import HanimeTVBrowser
from M3U8Sites.SiteTnaFlix import TnaFlixBrowser
from M3U8Sites.M3U8Crawler import MirrorsBlockedError
from locales import T, set_lang, get_lang, ui_font, LANGUAGES
from subtitle_engine import normalize_recognition_quality
from translation_settings_ui import (
    open_translation_settings_dialog,
    translation_provider_summary,
)
from video_identity import (
    SUBTITLE_BADGE_COLORS,
    SUBTITLE_BADGE_LANG_FILES,
    SUBTITLE_BADGE_ORDER,
    badge_langs_from_label,
    detect_dub_langs,
    detect_subtitle_langs,
    detect_video_card_badges,
    trusted_chinese_subtitle_evidence,
    video_versions,
    normalize_series_key,
)
from subtitle import SubtitleTrack, SubtitleSourceType
from subtitle.cache import SubtitleCache
from ui_theme import (
    ACCENT, ACCENT_HOVER, ACCENT_DIM,
    SUCCESS, SUCCESS_DIM, WARNING, ERROR_C, ERROR_DIM,
    BG_DARK, BG_CARD, BG_CARD_HOVER, BG_INPUT, BG_HEADER, BG_SECTION,
    BG_SIDEBAR, TEXT_PRI, TEXT_SEC, TEXT_DIM, TEXT_LINK,
    BORDER, BORDER_HOVER, BORDER_CARD, WINDOW_BORDER, WINDOW_SHADOW,
    WHITE, CARD_RADIUS, CONTROL_RADIUS,
    browse_columns_for_width,
    render_heroicon, get_heroicon_image,
)
import banner

APP_VERSION = '0.1.11'

# issue #24: startup breadcrumbs — no-op if crashlog unavailable
try:
    from crashlog import breadcrumb as _crumb
except Exception:
    def _crumb(msg):
        pass

GRID_BUILD_BATCH = 8


# Pieces split out of this file live in modern_ui/; re-exported here so
# existing `from gui_modern import X` callers keep working.
from modern_ui.colors import _hex_to_rgb, _rgb_to_hex, _brighten, _dim_color
from modern_ui.sites import (
    SITES, _ALL_SITE_KEYS, JABLE_EN_TAG_GROUPS, MISS_AV_HEADER_NAV,
    fetch_page_data,
)
from modern_ui.downloads import (
    DEFAULT_CONCURRENT, MAX_CONCURRENT, MAX_PERSIST_ROWS, HARD_LOAD_LIMIT, CSV_PATH,
    ERR_BLOCKED, INFLIGHT_STATES, _STATE_PRIORITY, _SUBTITLE_STATE_BY_STAGE,
    _visible_window, _select_persist,
    DownloadItem, _DownloadTask, DownloadManager,
)
from modern_ui.images import (
    _THUMB_SIZE,
    _create_height_fitted_hd_ctk_image, _make_circular_avatar,
    _make_initials_avatar, _get_thumb_session, _thumbnail_request_context,
    _fit_image, _fetch_thumbnail, _fit_card_button_font,
    _fetch_actress_portrait,
)
from modern_ui.widgets import SiteSelectorBar, SourceSelectDropdown, ToolTip
from modern_ui.settings_tab import SettingsTabMixin, SETTINGS_INLINE_HELP_WRAP
from modern_ui.downloads_tab import DownloadsTabMixin, MAX_VISIBLE_ROWS, ROW_BUILD_BUDGET
from modern_ui.player import PlayerMixin, _setup_vlc_environment
from modern_ui.preview import PreviewMixin


# ── Subtitle and Dub outline badges on browse cards ──────────────────
_SUBTITLE_BADGE_LANG_FILES = SUBTITLE_BADGE_LANG_FILES
_SUBTITLE_BADGE_ORDER = SUBTITLE_BADGE_ORDER
_SUBTITLE_BADGE_COLORS = SUBTITLE_BADGE_COLORS
_badge_langs_from_label = badge_langs_from_label
_available_subtitle_langs = detect_subtitle_langs
_detect_video_card_badges = detect_video_card_badges


# ── Main App ─────────────────────────────────────────────────────────
class ModernApp(SettingsTabMixin, DownloadsTabMixin, PlayerMixin, PreviewMixin, ctk.CTk):
    def __init__(self, url: str = '', dest: str = 'download', lang: str = 'en'):
        super().__init__()

        get_shared_ssl_context()

        self._lang_code_by_name = {name: code for code, name in LANGUAGES}
        self._lang_name_by_code = {code: name for code, name in LANGUAGES}
        self._theme_mode = config.get_theme()
        ctk.set_appearance_mode(self._theme_mode)
        ctk.set_default_color_theme('blue')

        stored = config.get_ui_lang()
        set_lang(stored or 'en')
        self._needs_lang_prompt = (stored is None)

        self.title('FetchJAV')
        self.geometry('1280x820')
        self._base_window_width = 1280
        self.minsize(980, 680)
        self.configure(fg_color=BG_DARK)

        # Frameless window: the in-app header provides the window controls.
        try:
            self.overrideredirect(True)
        except Exception:
            pass
        self._ensure_window_taskbar()
        self._ensure_window_shadow()

        # Set software window icon & AppUserModelID for Windows taskbar
        if sys.platform == 'win32':
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FetchJAV.App')
            except Exception:
                pass

        _ico_candidates = [
            _resolve_resource_path(os.path.join('img', 'logo21', 'logo21_multi.ico')),
            _resolve_resource_path(os.path.join('img', 'logo21', 'logo21_256x256.ico')),
            _resolve_resource_path('logo.ico'),
            _resolve_resource_path(os.path.join('img', 'favicon.ico')),
        ]
        _ico_path = next((p for p in _ico_candidates if os.path.isfile(p)), _resolve_resource_path(os.path.join('img', 'favicon.ico')))
        self._ico_path = _ico_path

        _png_candidates = [
            _resolve_resource_path('logo.png'),
            _resolve_resource_path(os.path.join('img', 'logo.png')),
            _resolve_resource_path(os.path.join('img', 'favicon-256x256.png')),
            _resolve_resource_path(os.path.join('img', 'apple-touch-icon.png')),
        ]
        _png_path = next((p for p in _png_candidates if os.path.isfile(p)), '')

        if _ico_path and os.path.exists(_ico_path):
            try:
                self.iconbitmap(_ico_path)
            except Exception:
                pass
        if _png_path and os.path.exists(_png_path):
            try:
                _app_icon = ImageTk.PhotoImage(Image.open(_png_path))
                self.iconphoto(True, _app_icon)
                self._app_icon = _app_icon
            except Exception:
                pass

        self._dest = dest
        self._url_input = url
        self._is_closing = False
        self._rebuilding = False

        # Browse state
        self._inactive_sites = set(config.get_inactive_sites())
        _active_sites_init = [k for k in SITES.keys() if k not in self._inactive_sites]
        if (config.get_ui_lang() == 'ko' or get_lang() == 'ko') and 'MissAV' in SITES and 'MissAV' not in self._inactive_sites:
            self._site_key = 'MissAV'
        else:
            self._site_key = _active_sites_init[0] if _active_sites_init else 'JableTV'
        self._categories: list[dict] = []
        self._current_base_url = ''
        self._page = 1
        self._has_next = True
        self._videos: list[dict] = []
        self._selected_urls: set = set()
        self._selected_source_subtitle_evidence: dict[str, tuple[str, ...]] = {}
        self._sidebar_expanded: dict[str, bool] = {}
        self._hanime_filter_state = {
            'query': '', 'genre': '', 'sort': '', 'date': '',
            'duration': '', 'tags': (),
        }
        self._hanime_filter_popup = None
        self._grid_gen: int = 0  # bumps on each page refresh so stale thumbs are dropped
        self._grid_columns = browse_columns_for_width(1280)
        self._resize_after_id = None
        self._resize_nav_after_id = None   # debounce handle for _flush_resize_nav
        self._last_compact_header: Optional[bool] = None   # cached nav-compact state
        self._last_compact_sidebar: Optional[bool] = None  # cached sidebar-compact state
        self._page_req: int = 0
        self._build_gen: int = 0
        self._active_tab_idx: int = 0
        self._last_loaded_page: int = 1
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._search_all_mode = False       # compass toggle: search every site at once
        self._search_all_active = False     # current grid is a multi-site search result
        self._search_all_query = ''
        self._compass_lbl = None
        self._compass_icon = None
        self._compass_icon_active = None
        self._last_estimated_cw: int = 260
        self._card_widgets: dict = {}  # url -> {card, sel_btn, preview_btn}
        self._preview_gen: int = 0
        self._preview_video: Optional[dict] = None
        self._preview_source = None
        self._preview_player = None
        self._preview_thumb_refs: list = []
        self._browse_mode: str = 'grid'
        self._dl_rows: dict = {}   # url -> {row, state_lbl, name_lbl, pb, pct, spd, remove}
        self._dl_empty_lbl = None
        self._dl_footer_lbl = None
        self._dl_drain_id = None
        self._dl_gen = 0
        self._thumb_executor = concurrent.futures.ThreadPoolExecutor(max_workers=16)
        self._dur_executor = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        self._speed_mbps = 0.0
        self._download_autosave_ticks = 0
        self._last_download_save_sig = None
        self._update_info = None
        self._update_checking = False
        self._update_installing = False
        self._update_prompt_shown = False
        self._update_status_text = ''
        self._update_status_color = TEXT_DIM
        self._update_badge = None
        self._update_status_lbl = None
        self._update_note_lbl = None
        self._update_check_btn = None
        self._update_now_btn = None

        # Remote announcement banner
        self._banner_data = None
        self._banner_frame = None
        self._promo_banner_frame = None
        self._browse_content = None

        # Background (close-to-tray) support
        self._tray_icon = None
        self._tray_available = False
        self._tray_cmds = None
        self._tray_cmd_drain_id = None
        self._background_poll_id = None
        self._window_hidden = False
        self._close_dlg = None

        # Download manager
        self._dlmgr = DownloadManager(
            max_concurrent=config.get_download_concurrency())
        if not os.path.exists(CSV_PATH):
            old_csv = os.path.join(os.getcwd(), 'JableTV.csv')
            if (os.path.exists(old_csv) and
                    os.path.abspath(old_csv) != os.path.abspath(CSV_PATH)):
                try:
                    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
                    shutil.copy2(old_csv, CSV_PATH)
                except Exception:
                    pass
        self._dlmgr.load_csv(CSV_PATH)
        # Auto-resume tasks that were running when the app was last closed.
        try:
            self._dlmgr.auto_resume_pending()
        except Exception as exc:
            try:
                print(f'[auto resume failed] {exc}', flush=True)
            except Exception:
                pass
        try:
            self._save_csv_async()
        except Exception:
            pass


        # Initialise all icon attrs to None so _build_ui can reference them
        # immediately; Image.open() I/O is deferred to after_idle.
        self._browse_icon = None
        self._open_icon = None
        self._tag_icon = None
        self._plus_icon = None
        self._dl_icon = None

        def _load_toolbar_icons(_self=self):
            img_dir = _resolve_resource_path('img')
            try:
                def _img(lp, dp, sz):
                    if os.path.exists(lp) and os.path.exists(dp):
                        return ctk.CTkImage(light_image=Image.open(lp),
                                            dark_image=Image.open(dp), size=sz)
                    return None
                def _img1(p, sz):
                    return ctk.CTkImage(light_image=Image.open(p),
                                        dark_image=Image.open(p), size=sz) if os.path.exists(p) else None
                _self._browse_icon = _img(
                    os.path.join(img_dir, 'icon_browse_light.png'),
                    os.path.join(img_dir, 'icon_browse_dark.png'), (18, 18))
                _self._open_icon = _img(
                    os.path.join(img_dir, 'icon_open_light.png'),
                    os.path.join(img_dir, 'icon_open_dark.png'), (18, 18))
                _self._tag_icon = _img(
                    os.path.join(img_dir, 'icon_tag_accent_light.png'),
                    os.path.join(img_dir, 'icon_tag_accent_dark.png'), (18, 18))
                _self._plus_icon = _img1(os.path.join(img_dir, 'icon_plus_white.png'), (14, 14))
                _self._dl_icon   = _img1(os.path.join(img_dir, 'icon_dl_white.png'),   (14, 14))
            except Exception:
                pass
        self._load_toolbar_icons = _load_toolbar_icons

        self._build_ui()
        self.bind('<Configure>', self._on_root_resize, add='+')
        self.bind_all('<Key>', self._on_global_player_key, add='+')
        self.protocol('WM_DELETE_WINDOW', self._on_close)
        # Start periodic refresh for downloads
        self._refresh_downloads()
        # Start clipboard monitor (main-thread safe)
        self._clp_text = ''
        self._clipboard_poll()

        # Tk rejects worker-thread `after` calls before mainloop starts.  Defer
        # every worker that can complete quickly until the event loop is active.
        self.after_idle(config.load_cf_overrides)
        self.after_idle(self._load_card_icons)
        self.after_idle(self._load_toolbar_icons)   # deferred I/O: open icons after UI shown
        self.after_idle(self._start_initial_background_tasks)
        if self._needs_lang_prompt:
            self.after(250, self._first_run_language_prompt)

    def _ensure_window_taskbar(self):
        """Ensure frameless overrideredirect window shows in Windows taskbar."""
        if sys.platform != 'win32':
            return
        try:
            import ctypes
            wid = self.winfo_id()
            hwnd = ctypes.windll.user32.GetParent(wid) or wid
            GWL_EXSTYLE = -20
            WS_EX_APPWINDOW = 0x00040000
            WS_EX_TOOLWINDOW = 0x00000080
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style = (style | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception:
            pass

    def _ensure_window_shadow(self):
        """Enable native Windows DWM soft drop shadow and border rendering (Windows only)."""
        if sys.platform != 'win32':
            return
        try:
            import ctypes
            from ctypes import c_int, byref, Structure

            class MARGINS(Structure):
                _fields_ = [
                    ('cxLeftWidth', c_int), ('cxRightWidth', c_int),
                    ('cyTopHeight', c_int), ('cyBottomHeight', c_int)
                ]

            wid = self.winfo_id()
            hwnd = ctypes.windll.user32.GetParent(wid) or wid

            # 1. Enable CS_DROPSHADOW on window class
            try:
                GCL_STYLE = -26
                CS_DROPSHADOW = 0x00020000
                cls_style = ctypes.windll.user32.GetClassLongW(hwnd, GCL_STYLE)
                if not (cls_style & CS_DROPSHADOW):
                    ctypes.windll.user32.SetClassLongW(hwnd, GCL_STYLE, cls_style | CS_DROPSHADOW)
            except Exception:
                pass

            # 2. Extend frame into client area to enable DWM shadow composition
            try:
                margins = MARGINS(1, 1, 1, 1)
                ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, byref(margins))
            except Exception:
                pass

            # 3. Force DWM Non-Client Rendering Policy to Enabled (DWMNCRP_ENABLED = 2)
            try:
                DWMWA_NCRENDERING_POLICY = 2
                val = c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, DWMWA_NCRENDERING_POLICY, byref(val), ctypes.sizeof(val))
            except Exception:
                pass

            # 4. Windows 11 Rounded Corners (DWMWCP_ROUND = 2)
            try:
                DWMWA_WINDOW_CORNER_PREFERENCE = 33
                val_corner = c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, byref(val_corner), ctypes.sizeof(val_corner))
            except Exception:
                pass

            # 5. Windows 11 Subtle Border Color
            try:
                DWMWA_BORDER_COLOR = 34
                is_dark = (getattr(self, '_theme_mode', 'dark') != 'light')
                border_int = 0x004B3D3E if is_dark else 0x00C4CCD0
                val_border = c_int(border_int)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, DWMWA_BORDER_COLOR, byref(val_border), ctypes.sizeof(val_border))
            except Exception:
                pass
        except Exception:
            pass

    def _win_minimize(self):
        if self._is_closing:
            return
        if sys.platform == 'win32':
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
                # SW_MINIMIZE (wm iconify fails on override-redirect windows)
                ctypes.windll.user32.ShowWindow(hwnd, 6)
                return
            except Exception:
                pass
        try:
            self.iconify()
        except Exception:
            pass

    def _win_toggle_maximize(self):
        if self._is_closing:
            return
        try:
            if self.state() == 'zoomed':
                self.state('normal')
            else:
                self.state('zoomed')
        except Exception:
            pass
        self._update_win_max_icon()

    def _win_close(self):
        self._on_close()

    def _update_win_max_icon(self):
        is_zoomed = (self.state() == 'zoomed')
        btn = getattr(self, '_win_btn_max', None)
        if btn is not None:
            try:
                btn.configure(text='❐' if is_zoomed else '□')
            except Exception:
                pass
        shadow = getattr(self, '_window_shadow_frame', None)
        border = getattr(self, '_window_border_frame', None)
        shell = getattr(self, '_window_shell', None)
        if shell is not None:
            try:
                if is_zoomed:
                    if shadow:
                        shadow.configure(corner_radius=0, fg_color='transparent')
                    if border:
                        border.configure(corner_radius=0, fg_color='transparent')
                        border.pack_configure(padx=0, pady=0)
                    shell.configure(corner_radius=0)
                    shell.pack_configure(padx=0, pady=0)
                else:
                    if shadow:
                        shadow.configure(corner_radius=10, fg_color=WINDOW_SHADOW)
                    if border:
                        border.configure(corner_radius=9, fg_color=WINDOW_BORDER)
                        border.pack_configure(padx=1, pady=1)
                    shell.configure(corner_radius=8)
                    shell.pack_configure(padx=1, pady=1)
            except Exception:
                pass

    def _start_initial_background_tasks(self):
        if self._is_closing:
            return
        self._start_update_check(manual=False)
        self.after(400, self._load_categories)
        self.after(800, self._start_banner_fetch)

    def _load_card_icons(self):
        if self._is_closing:
            return
        try:
            img_dir_dest = _resolve_resource_path('img')
            # Authentic Heroicon v2 Bookmark and Download icons (16x16)
            self._bookmark_icon = get_heroicon_image('bookmark', size=16)
            self._bookmark_hover_icon = get_heroicon_image('bookmark', size=16, color=ACCENT)
            self._bookmark_active_icon = get_heroicon_image('bookmark_solid', size=16)
            self._bookmark_active_hover_icon = get_heroicon_image('bookmark_solid', size=16, color=ACCENT_HOVER)
            self._card_dl_icon = get_heroicon_image('download', size=16)
            self._card_dl_hover_icon = get_heroicon_image('download', size=16, color=ACCENT)
            self._card_check_icon = get_heroicon_image('check', size=16, color=('#16a34a', '#22c55e'))
            self._card_check_hover_icon = get_heroicon_image('check', size=16, color=('#15803d', '#4ade80'))
            if not self._card_check_icon:
                chk_light_p = os.path.join(img_dir_dest, 'icon_check_green_light.png')
                chk_dark_p = os.path.join(img_dir_dest, 'icon_check_green_dark.png')
                if os.path.exists(chk_light_p) and os.path.exists(chk_dark_p):
                    self._card_check_icon = ctk.CTkImage(
                        light_image=Image.open(chk_light_p),
                        dark_image=Image.open(chk_dark_p),
                        size=(16, 16)
                    )

            # Map heart icon attributes to bookmark icons for system-wide consistency
            self._heart_icon = self._bookmark_icon
            self._heart_active_icon = self._bookmark_active_icon

            sub_loc_light = os.path.join(img_dir_dest, 'icon_sub_local_light.png')
            sub_loc_dark = os.path.join(img_dir_dest, 'icon_sub_local_dark.png')
            if os.path.exists(sub_loc_light) and os.path.exists(sub_loc_dark):
                self._sub_local_icon = ctk.CTkImage(
                    light_image=Image.open(sub_loc_light),
                    dark_image=Image.open(sub_loc_dark),
                    size=(16, 16)
                )
            sub_srch_light = os.path.join(img_dir_dest, 'icon_sub_search_light.png')
            sub_srch_dark = os.path.join(img_dir_dest, 'icon_sub_search_dark.png')
            if os.path.exists(sub_srch_light) and os.path.exists(sub_srch_dark):
                self._sub_search_icon = ctk.CTkImage(
                    light_image=Image.open(sub_srch_light),
                    dark_image=Image.open(sub_srch_dark),
                    size=(16, 16)
                )
        except Exception:
            pass

    # ── Remote announcement banner ──────────────────────────────────
    _BANNER_STYLES = {
        'info':   {'bg': ('#E3EDFB', '#12203A'), 'fg': ('#1D4F9E', '#7EB2F0'),
                   'hover': ('#D3E3F8', '#1A2C4E'), 'icon': '\u2139'},
        'update': {'bg': SUCCESS_DIM,            'fg': SUCCESS,
                   'hover': ('#D6E6DC', '#20352A'), 'icon': '\u2B07'},
        'ad':     {'bg': ('#FBEEDC', '#33220E'), 'fg': ('#9A5B12', '#EFB35C'),
                   'hover': ('#F5E2C4', '#453015'), 'icon': '\u2726'},
    }

    def _start_banner_fetch(self):
        if self._is_closing or getattr(self, '_banner_worker_started', False):
            return
        self._banner_worker_started = True

        def _worker():
            while not self._is_closing:
                try:
                    data = banner.fetch_manifest(
                        current_version=APP_VERSION)
                except Exception:
                    data = None

                def _apply(d=data):
                    if self._is_closing:
                        return
                    self._banner_data = d
                    self._render_banner()

                try:
                    self._ui(_apply)
                except Exception:
                    return
                waited = 0
                while waited < 1800 and not self._is_closing:
                    time.sleep(2)
                    waited += 2

        threading.Thread(target=_worker, daemon=True,
                         name='BannerFetch').start()

    def _destroy_banner_frames(self):
        for attr in ('_banner_frame', '_promo_banner_frame'):
            old = getattr(self, attr, None)
            if old is not None:
                try:
                    old.destroy()
                except Exception:
                    pass
                setattr(self, attr, None)

    def _render_banner(self):
        self._destroy_banner_frames()

        data = self._banner_data
        if self._is_closing or not data or not self._browse_content:
            return
        bid = str(data.get('id') or '')
        if bid in banner.dismissed_ids():
            return

        img_path = data.get('_image_path')
        if img_path and os.path.exists(img_path) \
                and getattr(self, '_grid_scroll', None) is not None:
            self._render_image_banner(data, bid, img_path)
            return

        style = self._BANNER_STYLES.get(
            data.get('type', 'info'), self._BANNER_STYLES['info'])
        url = data.get('url') or ''

        frame = ctk.CTkFrame(self._tab_frames['browse'], fg_color=style['bg'],
                             corner_radius=0)
        self._banner_frame = frame
        inner = ctk.CTkFrame(frame, fg_color='transparent')
        inner.pack(fill='x', padx=12, pady=5)

        icon_lbl = ctk.CTkLabel(inner, text=style['icon'], width=22,
                                text_color=style['fg'],
                                font=(ui_font(), 12, 'bold'))
        icon_lbl.pack(side='left')

        title_lbl = ctk.CTkLabel(inner, text=data.get('title', ''),
                                 text_color=style['fg'],
                                 font=(ui_font(), 11, 'bold'))
        title_lbl.pack(side='left', padx=(4, 8))

        msg_txt = data.get('message', '')
        msg_lbl = None
        if msg_txt:
            msg_lbl = ctk.CTkLabel(inner, text=msg_txt, text_color=TEXT_SEC,
                                   font=(ui_font(), 11))
            msg_lbl.pack(side='left', fill='x', expand=True)

        def _open_link(e=None):
            if url:
                webbrowser.open(url)

        if url:
            for w in filter(None, (icon_lbl, title_lbl, msg_lbl)):
                w.bind('<Button-1>', _open_link)
                try:
                    w.configure(cursor='hand2')
                except Exception:
                    pass

        def _close():
            banner.remember_dismissed(bid)
            try:
                frame.destroy()
            except Exception:
                pass
            if self._banner_frame is frame:
                self._banner_frame = None

        close_btn = ctk.CTkButton(inner, text='\u2715', width=26, height=22,
                                  corner_radius=4, fg_color='transparent',
                                  border_width=0, hover_color=style['hover'],
                                  text_color=style['fg'],
                                  font=(ui_font(), 13, 'bold'),
                                  command=_close)
        close_btn.pack(side='right', padx=(6, 0))

        frame.pack(fill='x', before=self._browse_content)

    def _render_image_banner(self, data, bid, img_path):
        frame = ctk.CTkFrame(self._browse_grid_area, fg_color=BG_CARD,
                             corner_radius=0)
        self._promo_banner_frame = frame

        img_h = 120
        try:
            with Image.open(img_path) as pil_img:
                ratio = pil_img.width / float(pil_img.height)
            img_w = max(200, int(img_h * ratio))
            photo = Image.open(img_path)
            self._promo_banner_img = ctk.CTkImage(
                light_image=photo, dark_image=photo, size=(img_w, img_h))
        except Exception:
            try:
                frame.destroy()
            except Exception:
                pass
            self._promo_banner_frame = None
            return

        url = data.get('url') or ''
        lbl = ctk.CTkLabel(frame, image=self._promo_banner_img, text='',
                           cursor='hand2' if url else None)
        lbl.pack(fill='x')

        if url:
            lbl.bind('<Button-1>', lambda e: webbrowser.open(url))

        def _close():
            banner.remember_dismissed(bid)
            try:
                frame.destroy()
            except Exception:
                pass
            if self._promo_banner_frame is frame:
                self._promo_banner_frame = None

        close_btn = ctk.CTkButton(
            frame, text='\u2715', width=24, height=24, corner_radius=12,
            fg_color=('#00000080', '#000000A0'), hover_color='#000000',
            text_color='#FFFFFF', font=(ui_font(), 12, 'bold'),
            command=_close)
        close_btn.place(relx=1.0, x=-10, y=10, anchor='ne')

        frame.pack(fill='x', before=self._grid_scroll)

    def _ask_language_first_run(self):
        popup = None
        try:
            idx = 0 if ctk.get_appearance_mode() == 'Light' else 1
            def C(tok):                      # resolve a (light,dark) token to a single hex string
                return tok[idx] if isinstance(tok, (tuple, list)) else tok
            bg, card, fg, border, accent, cardh = (
                C(BG_DARK), C(BG_CARD), C(TEXT_PRI), C(BORDER_HOVER), C(ACCENT), C(BG_CARD_HOVER))

            popup = tk.Toplevel(self)
            popup.title(T('lang_picker_title'))
            popup.configure(bg=bg)
            popup.resizable(False, False)
            popup.transient(self)
            if getattr(self, '_ico_path') and os.path.exists(self._ico_path):
                try:
                    popup.iconbitmap(self._ico_path)
                except Exception:
                    pass

            picker_font = 'Microsoft JhengHei'   # renders all 4 native scripts
            tk.Label(popup, text=T('lang_picker_title'), bg=bg, fg=fg,
                     font=(picker_font, 15, 'bold')).pack(padx=32, pady=(24, 14))

            def _choose(code='en'):
                config.set_ui_lang(code)
                if code == 'ko':
                    self._site_key = 'MissAV'
                if code != get_lang():
                    self._apply_language(code)
                elif code == 'ko':
                    if hasattr(self, '_site_menu') and self._site_menu:
                        self._site_menu.set_selected('MissAV', trigger_command=True)
                    elif hasattr(self, '_on_site_change'):
                        self._on_site_change('MissAV')
                try:
                    popup.destroy()
                except tk.TclError:
                    pass

            for code, name in LANGUAGES:
                tk.Button(popup, text=name, width=22,
                          bg=card, fg=fg, activebackground=accent, activeforeground='#ffffff',
                          relief='flat', bd=1, highlightbackground=border, highlightthickness=1,
                          padx=12, pady=9, font=(picker_font, 12), cursor='hand2',
                          command=lambda c=code: _choose(c)).pack(padx=32, pady=5)

            popup.protocol('WM_DELETE_WINDOW', lambda: _choose(get_lang() or 'en'))
            popup.update_idletasks()
            w = max(popup.winfo_reqwidth(), 320)
            h = max(popup.winfo_reqheight(), 280)
            x = max((self.winfo_screenwidth() - w) // 2, 0)
            y = max((self.winfo_screenheight() - h) // 3, 0)
            popup.geometry(f'{w}x{h}+{x}+{y}')
            # Force the picker visible (plain tk.Toplevel shows reliably in frozen builds)
            popup.deiconify()
            popup.lift()
            try:
                popup.attributes('-topmost', True)
                popup.after(300, lambda: popup.winfo_exists() and popup.attributes('-topmost', False))
            except tk.TclError:
                pass
            popup.update_idletasks()
            popup.focus_force()
        except Exception:
            if popup is not None:
                try:
                    popup.destroy()
                except tk.TclError:
                    pass
            try:
                config.set_ui_lang('en')
            except Exception:
                pass

    def _first_run_language_prompt(self):
        if self._is_closing:
            return
        try:
            self.deiconify()
            self.update_idletasks()
        except tk.TclError:
            pass
        self._ask_language_first_run()

    def _ui(self, fn, gen: int | None = None):
        if self._is_closing:
            return
        if gen is not None and gen != self._build_gen:
            return

        def _run():
            if self._is_closing:
                return
            if gen is not None and gen != self._build_gen:
                return
            try:
                fn()
            except tk.TclError:
                pass

        try:
            self.after(0, _run)
        except (tk.TclError, RuntimeError, Exception):
            pass

    def _short_update_note(self, info):
        notes = (info or {}).get('notes') or ''
        for line in notes.splitlines():
            line = line.strip()
            if line:
                return line[:180]
        return ''

    def _show_update_prompt(self, info):
        if self._is_closing or self._update_prompt_shown:
            return
        self._update_prompt_shown = True
        prompt = None
        try:
            prompt = ctk.CTkToplevel(self)
            prompt.title(T('update_prompt_title'))
            prompt.configure(fg_color=BG_CARD)
            prompt.resizable(False, False)
            prompt.transient(self)
            if getattr(self, '_ico_path') and os.path.exists(self._ico_path):
                try:
                    prompt.iconbitmap(self._ico_path)
                except Exception:
                    pass

            pos_width, pos_height = 420, 220
            self.update_idletasks()
            x = self.winfo_rootx() + max((self.winfo_width() - pos_width) // 2, 0)
            y = self.winfo_rooty() + 80
            x = max(min(x, self.winfo_screenwidth() - pos_width), 0)
            y = max(min(y, self.winfo_screenheight() - pos_height), 0)

            body = ctk.CTkFrame(prompt, fg_color=BG_CARD, corner_radius=0)
            body.pack(fill='both', expand=True, padx=22, pady=20)

            ctk.CTkLabel(
                body, text=T('update_prompt_title'),
                font=(ui_font(), 16, 'bold'), text_color=TEXT_PRI
            ).pack(anchor='w')

            tag = (info or {}).get('tag') or (info or {}).get('version')
            ctk.CTkLabel(
                body, text=T('update_available', version=tag),
                font=(ui_font(), 12), text_color=TEXT_SEC,
                wraplength=360, justify='left'
            ).pack(anchor='w', pady=(12, 0))

            note = self._short_update_note(info)
            if note:
                ctk.CTkLabel(
                    body, text=note, font=(ui_font(), 10),
                    text_color=TEXT_DIM, wraplength=360, justify='left'
                ).pack(anchor='w', pady=(8, 0))

            row = ctk.CTkFrame(body, fg_color='transparent')
            row.pack(fill='x', pady=(18, 0))

            def _close():
                try:
                    prompt.destroy()
                except tk.TclError:
                    pass

            def _install():
                _close()
                self._start_update_install()

            later_btn = ctk.CTkButton(
                row, text=T('update_prompt_later'), width=118, height=34,
                corner_radius=8, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, command=_close)

            update_btn = ctk.CTkButton(
                row, text=T('update_now_btn'), width=118, height=34,
                corner_radius=8, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                text_color=('#FFFFFF', '#FFFFFF'), command=_install
            )
            update_btn.pack(side='right')
            later_btn.pack(side='right', padx=(0, 8))

            prompt.protocol('WM_DELETE_WINDOW', _close)
            prompt.bind('<Escape>', lambda _event: _close())
            prompt.update_idletasks()
            prompt.geometry(f'+{x}+{y}')
            prompt.deiconify()
            prompt.lift()
            prompt.focus_force()
            later_btn.focus_force()
        except Exception:
            if prompt is not None:
                try:
                    prompt.destroy()
                except tk.TclError:
                    pass

    def _set_update_status(self, text, color=None):
        self._update_status_text = text
        self._update_status_color = color or TEXT_DIM
        self._refresh_update_ui()

    def _refresh_update_ui(self):
        available = bool(self._update_info)
        status = self._update_status_text or T('update_idle')
        if self._update_status_lbl is not None:
            try:
                self._update_status_lbl.configure(
                    text=status, text_color=self._update_status_color)
            except tk.TclError:
                pass
        if self._update_note_lbl is not None:
            try:
                if available:
                    note = self._short_update_note(self._update_info)
                    tag = self._update_info.get('tag') or self._update_info.get('version')
                    text = T('update_available', version=tag)
                    if note:
                        text = f'{text}  {note}'
                    self._update_note_lbl.configure(text=text)
                else:
                    self._update_note_lbl.configure(text='')
            except tk.TclError:
                pass
        if self._update_check_btn is not None:
            try:
                self._update_check_btn.configure(
                    state='disabled' if self._update_checking else 'normal')
            except tk.TclError:
                pass
        if self._update_now_btn is not None:
            try:
                if available:
                    if not self._update_now_btn.winfo_manager():
                        self._update_now_btn.pack(side='left', padx=(8, 0))
                    self._update_now_btn.configure(
                        state='disabled' if self._update_installing else 'normal')
                else:
                    self._update_now_btn.configure(state='disabled')
                    self._update_now_btn.pack_forget()
            except tk.TclError:
                pass
        if self._update_badge is not None:
            try:
                if available:
                    if not self._update_badge.winfo_manager():
                        self._update_badge.pack(side='left', padx=(8, 0))
                else:
                    self._update_badge.pack_forget()
            except tk.TclError:
                pass

    def _start_update_check(self, manual=False):
        if self._is_closing or self._update_checking:
            return
        self._update_checking = True
        if manual:
            self._set_update_status(T('update_checking'), TEXT_SEC)
        else:
            self._refresh_update_ui()

        def _worker():
            info = None
            newer = False
            try:
                info = updater.check_latest()
                newer = bool(info and updater.is_newer(
                    info.get('version', ''), APP_VERSION))
            except Exception:
                info = None
                newer = False

            def _apply():
                self._update_checking = False
                if newer:
                    self._update_info = info
                    tag = info.get('tag') or info.get('version')
                    self._set_update_status(
                        T('update_available', version=tag), SUCCESS)
                    if not manual and not self._update_prompt_shown:
                        self._show_update_prompt(info)
                elif manual:
                    self._update_info = None
                    self._set_update_status(T('update_uptodate'), TEXT_SEC)
                elif info is not None:
                    self._update_info = None
                    self._refresh_update_ui()
                else:
                    if manual:
                        self._set_update_status(T('update_failed'), ERROR_C)
                    else:
                        self._refresh_update_ui()

            self._ui(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_update_install(self):
        info = self._update_info
        if self._is_closing or self._update_installing or not info:
            return
        if not updater.is_frozen():
            try:
                webbrowser.open(info.get('html_url') or updater.API_LATEST)
            except Exception:
                pass
            self._set_update_status(T('update_from_source'), WARNING)
            return

        name = updater.current_exe_name()
        url = (info.get('assets') or {}).get(name)
        if not url:
            self._set_update_status(T('update_failed'), ERROR_C)
            return

        self._update_installing = True
        self._set_update_status(T('update_downloading', pct=0), TEXT_SEC)

        def _worker():
            exe_dir = os.path.dirname(sys.executable)
            new_path = os.path.join(exe_dir, name + '.new')

            def _progress(downloaded, total):
                pct = int(downloaded * 100 / total) if total else 0
                self._ui(lambda p=pct: self._set_update_status(
                    T('update_downloading', pct=p), TEXT_SEC))

            ok = updater.download_asset(url, new_path, progress_cb=_progress)
            if ok and updater.apply_update_and_restart(new_path):
                self._ui(lambda: self._set_update_status(
                    T('update_restarting'), SUCCESS))
                self._ui(self._on_close)
                return

            def _failed():
                self._update_installing = False
                self._set_update_status(T('update_failed'), ERROR_C)

            self._ui(_failed)

        threading.Thread(target=_worker, daemon=True).start()

    def _show_update_settings(self, event=None):
        self._select_tab('settings')

    def _theme_display_name(self, mode: str) -> str:
        mode_s = (mode or '').strip().lower()
        if mode_s == 'system':
            return 'System Theme'
        elif mode_s == 'light':
            return 'Light Theme'
        return 'Dark Theme'

    def _on_theme_select(self, choice: str):
        choice_s = (choice or '').strip().lower()
        if 'system' in choice_s:
            mode = 'system'
        elif 'light' in choice_s:
            mode = 'light'
        else:
            mode = 'dark'
        self._theme_mode = mode
        ctk.set_appearance_mode(mode)
        config.set_theme(mode)
        if hasattr(self, '_theme_var') and self._theme_var:
            self._theme_var.set(self._theme_display_name(mode))

    def _theme_glyph(self):
        return {'system': '◐', 'light': '☀', 'dark': '☾'}.get(self._theme_mode, '☾')

    def _get_theme_icon(self):
        return getattr(self, '_theme_icon', None)

    def _cycle_theme(self):
        modes = ('system', 'light', 'dark')
        try:
            idx = modes.index(self._theme_mode)
        except ValueError:
            idx = 0
        self._theme_mode = modes[(idx + 1) % len(modes)]
        ctk.set_appearance_mode(self._theme_mode)
        config.set_theme(self._theme_mode)
        if hasattr(self, '_theme_var') and self._theme_var:
            self._theme_var.set(self._theme_display_name(self._theme_mode))
        icon_obj = self._get_theme_icon()
        if hasattr(self, '_theme_btn') and self._theme_btn:
            if icon_obj:
                self._theme_btn.configure(text="", image=icon_obj)
            else:
                self._theme_btn.configure(text=self._theme_glyph())

    def _on_refresh_page(self):
        active_tab_idx = getattr(self, '_active_tab_idx', 0)
        tab_keys = getattr(self, '_tab_keys', ['browse'])
        current_tab = tab_keys[active_tab_idx] if active_tab_idx < len(tab_keys) else 'browse'

        if current_tab == 'browse':
            if getattr(self, '_browse_mode', 'grid') == 'preview':
                preview_vid = getattr(self, '_preview_video', None)
                if preview_vid:
                    self._open_preview(preview_vid, is_back_nav=True)
            else:
                self._load_page()
        elif current_tab == 'queue':
            self._render_queue_page()
        elif current_tab == 'settings':
            active_cat = getattr(self, '_active_settings_cat', 'update')
            self._switch_settings_cat(active_cat)

        status_lbl = getattr(self, '_status_lbl', None)
        if status_lbl:
            status_lbl.configure(text=T('page_refreshed_toast') if 'page_refreshed_toast' in T.__code__.co_varnames else '🔄 Page refreshed')

    def _update_responsive_nav(self, width: int = None):
        if getattr(self, '_is_closing', False):
            return
        if width is None:
            try:
                width = self.winfo_width() / max(self._get_window_scaling(), 1.0)
            except Exception:
                width = self.winfo_width()

        if width <= 1:
            width = 1280

        # 10% width reduction threshold from base initial window width (1280px * 0.9 = 1152px)
        base_w = getattr(self, '_base_window_width', 1280)
        compact_threshold = base_w * 0.90
        is_compact_header = width <= compact_threshold
        is_compact_sidebar = width < 880

        # Fast-path: skip all widget configure calls if compact state unchanged
        if (is_compact_header == getattr(self, '_last_compact_header', None) and
                is_compact_sidebar == getattr(self, '_last_compact_sidebar', None)):
            return
        self._last_compact_header = is_compact_header
        self._last_compact_sidebar = is_compact_sidebar

        # Runtime position check: if right_info left edge is near the centered tab_nav right edge with text
        try:
            tab_nav = getattr(self, '_tab_nav_frame', None)
            right_info = getattr(self, '_right_info_frame', None)
            if tab_nav and right_info and tab_nav.winfo_exists() and right_info.winfo_exists():
                rx = right_info.winfo_x()
                if rx > 300:
                    if rx <= (width / 2) + 190:
                        is_compact_header = True
        except Exception:
            pass

        tab_labels = {'browse': T('tab_browse'), 'download': T('tab_download'), 'settings': T('tab_settings')}

        for key in getattr(self, '_tab_keys', []):
            info = getattr(self, '_tab_buttons', {}).get(key)
            if not info or 'btn' not in info:
                continue
            btn = info['btn']
            try:
                if is_compact_header:
                    btn.configure(text="", width=40, compound='center')
                    btn.pack_configure(padx=2)
                else:
                    btn.configure(text=f" {tab_labels[key]}", width=120, compound='left')
                    btn.pack_configure(padx=0)
            except Exception:
                pass

        if hasattr(self, '_settings_nav_btns') and self._settings_nav_btns:
            left_nav = getattr(self, '_settings_left_nav', None)
            if left_nav:
                try:
                    left_nav.configure(width=56 if is_compact_sidebar else 210)
                except Exception:
                    pass

            _default_cat_icons = {
                'update': '🔄', 'general': '⚙', 'sources': '🌐',
                'saved': '★', 'history': '🕒', 'download': '📥',
                'subtitle': '💬', 'proxy': '🛡', 'cf': '☁',
                'queue': '📋', 'about': 'ℹ',
            }

            for cat_item in getattr(self, '_settings_categories', []):
                if len(cat_item) == 3:
                    cat_key, cat_icon, cat_label = cat_item
                else:
                    cat_key, cat_label = cat_item[:2]
                    cat_icon = ''
                display_icon = cat_icon or _default_cat_icons.get(cat_key, '⚙')
                btn = self._settings_nav_btns.get(cat_key)
                if btn:
                    try:
                        if is_compact_sidebar:
                            btn.configure(text=display_icon, anchor='center')
                        else:
                            btn_text = f"{cat_icon}  {cat_label}".strip() if cat_icon else f"  {cat_label}"
                            btn.configure(text=btn_text, anchor='w')
                    except Exception:
                        pass

        # Dynamic browse toolbar row rearrangement for narrow window sizes
        toolbar_shell = getattr(self, '_top_toolbar_shell', None)
        row1 = getattr(self, '_top_toolbar_row1', None)
        row2 = getattr(self, '_top_toolbar_row2', None)
        actions = getattr(self, '_toolbar_actions', None)
        current_mode = getattr(self, '_toolbar_layout_mode', 'wide')

        if toolbar_shell and row1 and row2 and actions:
            is_narrow = width < 960
            target_mode = 'narrow' if is_narrow else 'wide'
            if target_mode != current_mode:
                self._toolbar_layout_mode = target_mode
                try:
                    if target_mode == 'narrow':
                        actions.pack_forget()
                        row2.pack(fill='x', padx=12, pady=(0, 6))
                        actions.pack(in_=row2, side='right')
                    else:
                        actions.pack_forget()
                        row2.pack_forget()
                        actions.pack(in_=row1, side='right')
                except Exception:
                    pass

    def _flush_resize_nav(self, width: int = None):
        return self._update_responsive_nav(width)

    def _on_root_resize(self, event):
        if event.widget is not self or self._is_closing:
            return
        try:
            logical_width = event.width / max(self._get_window_scaling(), 1.0)
        except Exception:
            logical_width = event.width

        if self._resize_nav_after_id is not None:
            try:
                self.after_cancel(self._resize_nav_after_id)
            except tk.TclError:
                pass
        try:
            self._resize_nav_after_id = self.after(
                80, lambda w=logical_width: self._flush_resize_nav(w))
        except tk.TclError:
            self._resize_nav_after_id = None

        main_card = getattr(self, '_settings_main_card', None)
        if main_card:
            try:
                logical_height = event.height / max(self._get_window_scaling(), 1.0)
                target_h = max(608, int(logical_height - 140))
                # Debounce: only resize when value actually changes
                if getattr(self, '_last_settings_card_h', None) != target_h:
                    self._last_settings_card_h = target_h
                    try:
                        self.after(
                            50,
                            lambda h=target_h, mc=main_card: (
                                mc.configure(height=h)
                                if mc.winfo_exists() else None
                            )
                        )
                    except Exception:
                        pass
            except Exception:
                pass

        if getattr(self, '_browse_mode', '') == 'preview':
            self._update_preview_layout(logical_width)

        columns = browse_columns_for_width(logical_width)
        if columns == self._grid_columns:
            return
        self._grid_columns = columns
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        try:
            self._resize_after_id = self.after(180, self._apply_responsive_grid)
        except tk.TclError:
            self._resize_after_id = None

    def _apply_responsive_grid(self):
        self._resize_after_id = None
        if (self._is_closing or not self._videos or
                getattr(self, '_grid_scroll', None) is None):
            return
        self._refresh_grid()

    def _current_tab_index(self):
        return self._active_tab_idx

    def _set_tab_index(self, idx: int):
        idx = max(0, min(int(idx), len(self._tab_keys) - 1))
        self._select_tab(self._tab_keys[idx])

    def _select_tab(self, key):
        if key not in getattr(self, '_tab_frames', {}):
            return
        for f in self._tab_frames.values():
            f.pack_forget()
        self._tab_frames[key].pack(fill='both', expand=True)
        for k, w in self._tab_buttons.items():
            active = (k == key)
            try:
                icon_obj = getattr(self, '_nav_icons', {}).get(k, {}).get('active' if active else 'inactive')
                if 'btn' in w:
                    w['btn'].configure(
                        text_color=(ACCENT if active else TEXT_SEC),
                        image=icon_obj if icon_obj else getattr(w['btn'], 'cget', lambda x: None)('image')
                    )
                elif 'lbl' in w:
                    w['lbl'].configure(
                        text_color=(TEXT_PRI if active else TEXT_SEC),
                        font=(ui_font(), 14, 'bold') if active else (ui_font(), 14))
                if 'underline' in w:
                    w['underline'].configure(fg_color=(ACCENT if active else 'transparent'))
            except Exception:
                pass
        self._active_tab_idx = self._tab_keys.index(key)

        # Disable & hide page navigation bar when on Settings or Download page
        is_browse = (key == 'browse')
        page_nav = getattr(self, '_page_nav_box', None)
        if page_nav:
            if is_browse:
                page_nav.pack(side='right', padx=12)
            else:
                page_nav.pack_forget()

        # Ensure status bar is always visible at the bottom on all tabs (unless in preview mode)
        status_bar = getattr(self, '_status_bar', None)
        status_sep = getattr(self, '_status_bar_sep', None)
        is_preview = (key == 'browse' and getattr(self, '_browse_mode', 'grid') == 'preview')
        if status_bar and not is_preview:
            try:
                status_bar.pack(side='bottom', fill='x')
                if status_sep:
                    status_sep.pack(side='bottom', fill='x')
            except Exception:
                pass

        for btn_attr in ('_b_first', '_b_prev', '_b_next', '_b_go', '_jump_entry'):
            widget = getattr(self, btn_attr, None)
            if widget:
                try:
                    widget.configure(state='normal' if is_browse else 'disabled')
                except Exception:
                    pass

    def _speed_values(self):
        return [T('unlimited'), '1 MB/s', '2 MB/s', '5 MB/s',
                '10 MB/s', '15 MB/s']

    def _speed_label(self):
        return T('unlimited') if self._speed_mbps == 0 else f'{int(self._speed_mbps)} MB/s'

    def _resolution_values(self):
        return [T('resolution_highest'), '1080p', '720p', '480p', '360p',
                T('resolution_lowest')]

    def _resolution_pref_from_label(self, label):
        label = str(label or '').strip()
        if label == T('resolution_lowest'):
            return 'lowest'
        if label in {'1080p', '720p', '480p', '360p'}:
            return label[:-1]
        return 'highest'

    def _resolution_label(self):
        from M3U8Sites.M3U8Crawler import get_resolution_pref
        pref = get_resolution_pref()
        if pref == 'lowest':
            return T('resolution_lowest')
        if pref in {'1080', '720', '480', '360'}:
            return f'{pref}p'
        return T('resolution_highest')

    def _filename_mode_values(self):
        return [T('filename_mode_full'), T('filename_mode_code')]

    def _filename_mode_from_label(self, label):
        if str(label or '') == T('filename_mode_code'):
            return 'code-only'
        return 'full-title'

    def _filename_mode_label(self, mode=None):
        if mode is None:
            mode = config.get_filename_mode()
        mode = config.normalize_filename_mode(mode)
        if mode == 'code-only':
            return T('filename_mode_code')
        return T('filename_mode_full')

    def _subtitle_values(self):
        return [
            T('subtitle_none'), T('subtitle_ja'), T('subtitle_en'),
            T('subtitle_zh'), T('subtitle_all'),
        ]

    def _subtitle_pref_from_label(self, label):
        return {
            T('subtitle_none'): 'none',
            T('subtitle_ja'): 'ja',
            T('subtitle_en'): 'en',
            T('subtitle_zh'): 'zh',
            T('subtitle_all'): 'all',
        }.get(str(label or ''), 'none')

    def _subtitle_label(self):
        return {
            'none': T('subtitle_none'),
            'ja': T('subtitle_ja'),
            'en': T('subtitle_en'),
            'zh': T('subtitle_zh'),
            'all': T('subtitle_all'),
        }.get(config.get_subtitle_pref(), T('subtitle_none'))

    def _recognition_quality_values(self):
        return [
            T('recognition_quality_auto'),
            T('recognition_quality_quality'),
            T('recognition_quality_balanced'),
            T('recognition_quality_fast'),
        ]

    def _recognition_quality_from_label(self, label):
        return normalize_recognition_quality({
            T('recognition_quality_auto'): 'auto',
            T('recognition_quality_quality'): 'quality',
            T('recognition_quality_balanced'): 'balanced',
            T('recognition_quality_fast'): 'fast',
        }.get(str(label or ''), 'auto'))

    def _recognition_quality_label(self, quality=None):
        quality = (
            config.get_recognition_quality()
            if quality is None else quality)
        return {
            'auto': T('recognition_quality_auto'),
            'quality': T('recognition_quality_quality'),
            'balanced': T('recognition_quality_balanced'),
            'fast': T('recognition_quality_fast'),
        }[normalize_recognition_quality(quality)]

    def _open_translation_settings(self):
        open_translation_settings_dialog(
            self, on_saved=self._refresh_translation_provider_status)

    def _refresh_translation_provider_status(self):
        label = getattr(self, '_translation_provider_status_lbl', None)
        if label is None:
            return
        try:
            label.configure(text=translation_provider_summary())
        except tk.TclError:
            pass

    def _video_ocr_lang_values(self):
        return [
            T('video_ocr_lang_zh'),
            T('video_ocr_lang_en'),
            T('video_ocr_lang_ja'),
            T('video_ocr_lang_ko'),
            T('video_ocr_lang_auto'),
        ]

    def _video_ocr_lang_from_label(self, label):
        return {
            T('video_ocr_lang_zh'): 'zh',
            T('video_ocr_lang_en'): 'en',
            T('video_ocr_lang_ja'): 'ja',
            T('video_ocr_lang_ko'): 'ko',
            T('video_ocr_lang_auto'): 'auto',
        }.get(str(label or ''), 'zh')

    def _video_ocr_lang_label(self, lang=None):
        lang = config.get_video_ocr_lang() if lang is None else lang
        return {
            'zh': T('video_ocr_lang_zh'),
            'en': T('video_ocr_lang_en'),
            'ja': T('video_ocr_lang_ja'),
            'ko': T('video_ocr_lang_ko'),
            'auto': T('video_ocr_lang_auto'),
        }.get(str(lang or '').lower(), T('video_ocr_lang_zh'))

    def _video_ocr_backend_values(self):
        return [
            T('video_ocr_backend_auto'),
            T('video_ocr_backend_rapidocr'),
            T('video_ocr_backend_win_native'),
            T('video_ocr_backend_easyocr'),
            T('video_ocr_backend_pytesseract'),
        ]

    def _video_ocr_backend_from_label(self, label):
        return {
            T('video_ocr_backend_auto'): 'auto',
            T('video_ocr_backend_rapidocr'): 'rapidocr',
            T('video_ocr_backend_win_native'): 'win_native',
            T('video_ocr_backend_easyocr'): 'easyocr',
            T('video_ocr_backend_pytesseract'): 'pytesseract',
        }.get(str(label or ''), 'auto')

    def _video_ocr_backend_label(self, backend=None):
        backend = config.get_video_ocr_backend() if backend is None else backend
        return {
            'auto': T('video_ocr_backend_auto'),
            'rapidocr': T('video_ocr_backend_rapidocr'),
            'win_native': T('video_ocr_backend_win_native'),
            'easyocr': T('video_ocr_backend_easyocr'),
            'pytesseract': T('video_ocr_backend_pytesseract'),
        }.get(str(backend or '').lower(), T('video_ocr_backend_auto'))

    def _video_ocr_automode_values(self):
        return [
            T('video_ocr_mode_on_detected'),
            T('video_ocr_mode_always'),
            T('video_ocr_mode_manual'),
        ]

    def _video_ocr_automode_from_label(self, label):
        return {
            T('video_ocr_mode_on_detected'): 'on_hardcoded_detected',
            T('video_ocr_mode_always'): 'always',
            T('video_ocr_mode_manual'): 'manual_only',
        }.get(str(label or ''), 'on_hardcoded_detected')

    def _video_ocr_automode_label(self, mode=None):
        mode = config.get_video_ocr_auto_mode() if mode is None else mode
        return {
            'on_hardcoded_detected': T('video_ocr_mode_on_detected'),
            'always': T('video_ocr_mode_always'),
            'manual_only': T('video_ocr_mode_manual'),
        }.get(str(mode or '').lower(), T('video_ocr_mode_on_detected'))


    def _on_lang_change(self, display_name):
        code = self._lang_code_by_name.get(display_name)
        if not code:
            return
        if code == 'ko':
            self._site_key = 'MissAV'
        if code == get_lang():
            if code == 'ko':
                if hasattr(self, '_site_menu') and self._site_menu:
                    self._site_menu.set_selected('MissAV', trigger_command=True)
                elif hasattr(self, '_on_site_change'):
                    self._on_site_change('MissAV')
            return
        self._apply_language(code)

    def _var_get(self, name, default=''):
        var = getattr(self, name, None)
        if var is None:
            return default
        try:
            return var.get()
        except (AttributeError, tk.TclError):
            return default

    def _apply_language(self, code):
        self._rebuilding = True
        from M3U8Sites.M3U8Crawler import get_resolution_pref, set_resolution_pref

        try:
            snapshot = {
                'tab_idx': self._current_tab_index(),
                'settings_cat': getattr(self, '_active_settings_cat', 'general'),
                'dest': self._var_get('_dest_var', self._dest),
                'dl_url': self._var_get('_dl_url_var', self._url_input),
                'cf_host': self._var_get('_cf_host_var'),
                'cf_cookie': self._var_get('_cf_cookie_var'),
                'cf_ua': self._var_get('_cf_ua_var'),
                'page_jump': self._var_get('_page_jump_var'),
                'concurrency': self._dlmgr.max_concurrent,
                'max_workers_per_video': self._commit_workers_preference(),
                'speed_mbps': self._speed_mbps,
                'resolution_pref': get_resolution_pref(),
                'site_key': 'MissAV' if code == 'ko' else self._site_key,
            }

            set_lang(code)
            config.set_ui_lang(code)
            self._build_gen += 1
            self._page_req += 1
            self._grid_gen += 1

            for child in self.winfo_children():
                try:
                    child.destroy()
                except tk.TclError:
                    pass

            self._card_widgets = {}
            self._dl_rows = {}
            self._dl_footer_lbl = None
            self._dl_drain_id = None
            self._dl_gen += 1
            self._categories = []
            self._selected_urls.clear()
            self._dl_empty_lbl = None
            self._videos = []
            self._browse_blocked = False
            self._browse_empty_message = ''
            self._cf_status_lbl = None
            self._site_menu = None
            self._cat_menu = None
            self._grid_scroll = None
            self._dl_scroll = None
            self._sidebar = None
            self._status_lbl = None

            self._dest = snapshot['dest']
            self._url_input = snapshot['dl_url']
            self._site_key = snapshot['site_key']
            self._speed_mbps = snapshot['speed_mbps']
            set_resolution_pref(snapshot['resolution_pref'])

            self._build_ui()

            if hasattr(self, '_site_var') and self._site_var:
                self._site_var.set(snapshot['site_key'])
            if hasattr(self, '_site_menu') and self._site_menu:
                self._site_menu.set_selected(snapshot['site_key'], trigger_command=False)
            if hasattr(self, '_dest_var') and self._dest_var:
                self._dest_var.set(snapshot['dest'])
            if hasattr(self, '_dl_url_var') and self._dl_url_var:
                self._dl_url_var.set(snapshot['dl_url'])
            if hasattr(self, '_page_jump_var') and self._page_jump_var:
                self._page_jump_var.set(snapshot['page_jump'])
            if hasattr(self, '_conc_var') and self._conc_var:
                self._conc_var.set(str(snapshot['concurrency']))
            if hasattr(self, '_workers_var') and self._workers_var:
                self._workers_var.set(str(snapshot['max_workers_per_video']))
            if hasattr(self, '_speed_var') and self._speed_var:
                self._speed_var.set(self._speed_label())
            if hasattr(self, '_res_var') and self._res_var:
                self._res_var.set(self._resolution_label())
            if hasattr(self, '_cf_host_var') and self._cf_host_var and snapshot.get('cf_host'):
                self._cf_host_var.set(snapshot['cf_host'])
            if hasattr(self, '_cf_cookie_var') and self._cf_cookie_var:
                self._cf_cookie_var.set(snapshot.get('cf_cookie', ''))
            if hasattr(self, '_cf_ua_var') and self._cf_ua_var:
                self._cf_ua_var.set(snapshot.get('cf_ua', ''))
            self._refresh_cf_status()
            self._set_tab_index(snapshot['tab_idx'])
            if snapshot['tab_idx'] < len(self._tab_keys) and self._tab_keys[snapshot['tab_idx']] == 'settings':
                self._switch_settings_cat(snapshot.get('settings_cat', 'general'))
            self._update_selection_count()
            self._rebuild_sidebar()
            self._load_categories()
        finally:
            self._rebuilding = False
        self._refresh_downloads(schedule=False)

    def _build_ui(self):
        # ── Outer window shell with subtle light-grey boundary outline ───────────
        is_zoomed = (self.state() == 'zoomed')
        self._window_shell = ctk.CTkFrame(
            self, fg_color=BG_DARK,
            corner_radius=0 if is_zoomed else 8,
            border_width=0 if is_zoomed else 1,
            border_color=('#c4c4cc', '#585868')
        )
        self._window_shell.pack(fill='both', expand=True)

        # ── Header bar ──────────────────────────────────────────────
        header = ctk.CTkFrame(self._window_shell, height=50, fg_color=BG_HEADER, corner_radius=0)
        header.pack(fill='x')
        header.pack_propagate(False)

        # Brand Logo (Software Logo Icon + Fetch + JAV Brand Color Gradient)
        brand = ctk.CTkFrame(header, fg_color='transparent')
        brand.pack(side='left', padx=16, fill='y')

        self._brand_logo_lbl = None
        logo_png_p = _resolve_resource_path(os.path.join('img', 'logo_only.png'))
        if not os.path.exists(logo_png_p):
            logo_png_p = _resolve_resource_path('logo.png')
        if not os.path.exists(logo_png_p):
            logo_png_p = _resolve_resource_path(os.path.join('img', 'logo.png'))
        if not os.path.exists(logo_png_p):
            logo_png_p = _resolve_resource_path(os.path.join('img', 'favicon-256x256.png'))

        if os.path.exists(logo_png_p):
            try:
                logo_pil = Image.open(logo_png_p).rotate(90, expand=True)
                self._brand_logo_img = ctk.CTkImage(
                    light_image=logo_pil,
                    dark_image=logo_pil,
                    size=(22, 22)
                )
                self._brand_logo_lbl = ctk.CTkLabel(brand, image=self._brand_logo_img, text='')
                self._brand_logo_lbl.pack(side='left', padx=(0, 6))
            except Exception:
                pass

        self._brand_lbl_fetch = ctk.CTkLabel(brand, text='Fetch',
                                             font=(ui_font(), 17, 'bold'),
                                             text_color=TEXT_PRI)
        self._brand_lbl_fetch.pack(side='left')

        # Gradient JAV Brand Logo Label
        img_dir_j = _resolve_resource_path('img')
        jav_light_p = os.path.join(img_dir_j, 'jav_gradient_light.png')
        jav_dark_p = os.path.join(img_dir_j, 'jav_gradient_dark.png')

        if os.path.exists(jav_light_p) and os.path.exists(jav_dark_p):
            jav_light_img = Image.open(jav_light_p)
            jav_dark_img = Image.open(jav_dark_p)
            self._jav_ctk_img = ctk.CTkImage(
                light_image=jav_light_img,
                dark_image=jav_dark_img,
                size=(32, 17)
            )
            self._brand_lbl_jav = ctk.CTkLabel(brand, image=self._jav_ctk_img, text='')
        else:
            self._brand_lbl_jav = ctk.CTkLabel(brand, text='JAV',
                                               font=(ui_font(), 17, 'bold'),
                                               text_color=ACCENT)
        self._brand_lbl_jav.pack(side='left', padx=(1, 0))

        self._brand_lbl = ctk.CTkLabel(brand, text='',
                                       font=(ui_font(), 14, 'bold'),
                                       text_color=ACCENT)
        self._brand_lbl.pack(side='left', padx=(4, 0))

        # Clicking any part of the logo navigates to the Browse (home) tab.
        # If already on browse but in preview mode, switch back to grid view.
        def _go_home(e=None):
            self._select_tab('browse')
            if getattr(self, '_browse_mode', 'grid') != 'grid':
                self._set_browse_mode('grid')
        for _logo_widget in filter(None, (brand, self._brand_logo_lbl, self._brand_lbl_fetch, self._brand_lbl_jav, self._brand_lbl)):
            _logo_widget.bind('<Button-1>', _go_home)
            _logo_widget.configure(cursor='hand2')

        # Center Navigation Tabs (Explore, Download, Settings)
        self._tab_keys = ['browse', 'download', 'settings']
        tab_labels = {'browse': T('tab_browse'), 'download': T('tab_download'), 'settings': T('tab_settings')}

        # Load list select icon
        self._list_select_icon = None
        img_dir_ls = _resolve_resource_path('img')
        ls_p = os.path.join(img_dir_ls, 'icon_list_select.png')
        try:
            if os.path.exists(ls_p):
                ls_img = Image.open(ls_p)
                self._list_select_icon = ctk.CTkImage(light_image=ls_img, dark_image=ls_img, size=(22, 22))
        except Exception:
            pass

        # Load search icon
        self._search_icon = None
        img_dir_s = _resolve_resource_path('img')
        search_light_p = os.path.join(img_dir_s, 'icon_sub_search_light.png')
        search_dark_p = os.path.join(img_dir_s, 'icon_sub_search_dark.png')
        search_p = os.path.join(img_dir_s, 'icon_search.png')
        try:
            if os.path.exists(search_light_p) and os.path.exists(search_dark_p):
                self._search_icon = ctk.CTkImage(
                    light_image=Image.open(search_light_p),
                    dark_image=Image.open(search_dark_p),
                    size=(18, 18)
                )
            elif os.path.exists(search_p):
                search_img = Image.open(search_p)
                self._search_icon = ctk.CTkImage(light_image=search_img, dark_image=search_img, size=(18, 18))
        except Exception:
            pass

        # Load compass icon (Search From All toggle; light/dark + off/on + idle/hover variants)
        self._compass_icon = None
        self._compass_icon_hover = None
        self._compass_icon_active = None
        self._compass_icon_active_hover = None
        img_dir_c = _resolve_resource_path('img')
        comp_light_p = os.path.join(img_dir_c, 'icon_compass_light.png')
        comp_dark_p = os.path.join(img_dir_c, 'icon_compass_dark.png')
        comp_hover_light_p = os.path.join(img_dir_c, 'icon_compass_hover_light.png')
        comp_hover_dark_p = os.path.join(img_dir_c, 'icon_compass_hover_dark.png')
        comp_on_light_p = os.path.join(img_dir_c, 'icon_compass_on_light.png')
        comp_on_dark_p = os.path.join(img_dir_c, 'icon_compass_on_dark.png')
        comp_on_hov_light_p = os.path.join(img_dir_c, 'icon_compass_on_hover_light.png')
        comp_on_hov_dark_p = os.path.join(img_dir_c, 'icon_compass_on_hover_dark.png')
        try:
            if os.path.exists(comp_light_p) and os.path.exists(comp_dark_p):
                self._compass_icon = ctk.CTkImage(
                    light_image=Image.open(comp_light_p),
                    dark_image=Image.open(comp_dark_p),
                    size=(20, 20))
            if os.path.exists(comp_hover_light_p) and os.path.exists(comp_hover_dark_p):
                self._compass_icon_hover = ctk.CTkImage(
                    light_image=Image.open(comp_hover_light_p),
                    dark_image=Image.open(comp_hover_dark_p),
                    size=(20, 20))
            elif self._compass_icon:
                self._compass_icon_hover = self._compass_icon

            if os.path.exists(comp_on_light_p) and os.path.exists(comp_on_dark_p):
                self._compass_icon_active = ctk.CTkImage(
                    light_image=Image.open(comp_on_light_p),
                    dark_image=Image.open(comp_on_dark_p),
                    size=(20, 20))
            if os.path.exists(comp_on_hov_light_p) and os.path.exists(comp_on_hov_dark_p):
                self._compass_icon_active_hover = ctk.CTkImage(
                    light_image=Image.open(comp_on_hov_light_p),
                    dark_image=Image.open(comp_on_hov_dark_p),
                    size=(20, 20))
            elif self._compass_icon_active:
                self._compass_icon_active_hover = self._compass_icon_active
        except Exception:
            pass

        # Load theme bulb icon (OFF for Dark Mode, ON for Light Mode)
        self._theme_icon = None
        img_dir_t = _resolve_resource_path('img')
        bulb_on_p = os.path.join(img_dir_t, 'icon_bulb_on.png')
        bulb_off_p = os.path.join(img_dir_t, 'icon_bulb_off.png')
        try:
            if os.path.exists(bulb_on_p) and os.path.exists(bulb_off_p):
                b_on_img = Image.open(bulb_on_p)
                b_off_img = Image.open(bulb_off_p)
                self._theme_icon = ctk.CTkImage(light_image=b_on_img, dark_image=b_off_img, size=(16, 16))
        except Exception:
            pass

        # Load refresh icon (light & dark variants: dull default and bright hover)
        self._refresh_icon = None
        self._refresh_icon_hover = None
        ref_light_p = os.path.join(img_dir_t, 'icon_refresh_light.png')
        ref_dark_p = os.path.join(img_dir_t, 'icon_refresh_dark.png')
        ref_hover_light_p = os.path.join(img_dir_t, 'icon_refresh_hover_light.png')
        ref_hover_dark_p = os.path.join(img_dir_t, 'icon_refresh_hover_dark.png')
        try:
            if os.path.exists(ref_light_p) and os.path.exists(ref_dark_p):
                r_light = Image.open(ref_light_p)
                r_dark = Image.open(ref_dark_p)
                self._refresh_icon = ctk.CTkImage(light_image=r_light, dark_image=r_dark, size=(16, 16))
            if os.path.exists(ref_hover_light_p) and os.path.exists(ref_hover_dark_p):
                rh_light = Image.open(ref_hover_light_p)
                rh_dark = Image.open(ref_hover_dark_p)
                self._refresh_icon_hover = ctk.CTkImage(light_image=rh_light, dark_image=rh_dark, size=(16, 16))
            elif self._refresh_icon:
                self._refresh_icon_hover = self._refresh_icon
        except Exception:
            pass

        # Load tab icons (Sleek, refined size for Explore, Download, Settings)
        self._nav_icons = {}
        img_dir = _resolve_resource_path('img')
        for key in self._tab_keys:
            fname = 'explore' if key == 'browse' else key
            act_p = os.path.join(img_dir, f'icon_{fname}_active.png')
            inact_p = os.path.join(img_dir, f'icon_{fname}_inactive.png')
            try:
                if os.path.exists(act_p) and os.path.exists(inact_p):
                    act_img = Image.open(act_p)
                    inact_img = Image.open(inact_p)
                    self._nav_icons[key] = {
                        'active': ctk.CTkImage(light_image=act_img, dark_image=act_img, size=(18, 18)),
                        'inactive': ctk.CTkImage(light_image=inact_img, dark_image=inact_img, size=(18, 18))
                    }
            except Exception:
                pass

        tab_nav = ctk.CTkFrame(header, fg_color='transparent')
        tab_nav.place(relx=0.5, rely=0.5, anchor='center')
        self._tab_nav_frame = tab_nav

        self._tab_buttons = {}
        for idx, key in enumerate(self._tab_keys):
            icon_obj = self._nav_icons.get(key, {}).get('inactive') if getattr(self, '_nav_icons', None) else None

            btn = ctk.CTkButton(
                tab_nav, text=f" {tab_labels[key]}",
                image=icon_obj, compound='left',
                fg_color='transparent', hover=False,
                text_color=TEXT_SEC, font=(ui_font(), 13, 'bold'),
                cursor='hand2', height=36, corner_radius=0,
                command=lambda k=key: (self._select_tab(k), self._set_browse_mode('grid')) if k == 'browse' else self._select_tab(k)
            )
            btn.pack(side='left', padx=0, fill='y')

            def _make_hover(b, k):
                def _on_enter(e):
                    if self._tab_keys[self._active_tab_idx] != k:
                        try:
                            b.configure(text_color=TEXT_PRI)
                        except Exception:
                            pass
                def _on_leave(e):
                    if self._tab_keys[self._active_tab_idx] != k:
                        try:
                            b.configure(text_color=TEXT_SEC)
                        except Exception:
                            pass
                b.bind('<Enter>', _on_enter)
                b.bind('<Leave>', _on_leave)

            _make_hover(btn, key)
            self._tab_buttons[key] = {'btn': btn}

        # Right info container flush on the right side of header line
        right_info = ctk.CTkFrame(header, fg_color='transparent')
        right_info.pack(side='right', padx=16, fill='y')
        self._right_info_frame = right_info

        # ── Frameless window controls (minimize / maximize / close) ─────────
        # Packed first with side='right' so they land at the far right edge
        # (close first => rightmost, matching the standard Windows order).
        self._win_btn_close = ctk.CTkButton(
            right_info, text='✕', width=36, height=36,
            corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=0,
            hover_color=ERROR_DIM, text_color=TEXT_SEC,
            font=(ui_font(), 13, 'bold'), cursor='hand2',
            command=self._win_close)
        self._win_btn_close.pack(side='right', padx=(8, 0), pady=7)
        self._win_btn_close.bind('<Enter>', lambda e: self._win_btn_close.configure(text_color=ERROR_C), add='+')
        self._win_btn_close.bind('<Leave>', lambda e: self._win_btn_close.configure(text_color=TEXT_SEC), add='+')

        self._win_btn_max = ctk.CTkButton(
            right_info, text='□', width=36, height=36,
            corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=0,
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            font=(ui_font(), 13, 'bold'), cursor='hand2',
            command=self._win_toggle_maximize)
        self._win_btn_max.pack(side='right', padx=(8, 0), pady=7)
        self._win_btn_max.bind('<Enter>', lambda e: self._win_btn_max.configure(text_color=WHITE), add='+')
        self._win_btn_max.bind('<Leave>', lambda e: self._win_btn_max.configure(text_color=TEXT_SEC), add='+')

        self._win_btn_min = ctk.CTkButton(
            right_info, text='─', width=36, height=36,
            corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=0,
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            font=(ui_font(), 13, 'bold'), cursor='hand2',
            command=self._win_minimize)
        self._win_btn_min.pack(side='right', padx=(8, 0), pady=7)
        self._win_btn_min.bind('<Enter>', lambda e: self._win_btn_min.configure(text_color=WHITE), add='+')
        self._win_btn_min.bind('<Leave>', lambda e: self._win_btn_min.configure(text_color=TEXT_SEC), add='+')

        # Drag-to-move + double-click-to-maximize on the empty header areas.
        def _start_win_drag(event):
            if self.state() == 'zoomed':
                return
            try:
                self._win_drag_x = event.x_root - self.winfo_x()
                self._win_drag_y = event.y_root - self.winfo_y()
            except Exception:
                pass

        def _do_win_drag(event):
            if self.state() == 'zoomed':
                return
            try:
                self.geometry(
                    f'+{event.x_root - self._win_drag_x}'
                    f'+{event.y_root - self._win_drag_y}')
            except Exception:
                pass

        for _drag_host in (header, right_info):
            _drag_host.bind('<Button-1>', _start_win_drag, add='+')
            _drag_host.bind('<B1-Motion>', _do_win_drag, add='+')
            _drag_host.bind('<Double-Button-1>',
                            lambda e: self._win_toggle_maximize(), add='+')

        ref_icon_obj = getattr(self, '_refresh_icon', None)
        ref_hover_icon_obj = getattr(self, '_refresh_icon_hover', None)
        self._refresh_btn = ctk.CTkButton(
            right_info, text="" if ref_icon_obj else "↻",
            image=ref_icon_obj,
            width=36, height=36,
            corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=0,
            hover_color=BG_CARD_HOVER,
            text_color=TEXT_SEC, font=(ui_font(), 13, 'bold'),
            cursor='hand2',
            command=self._on_refresh_page)
        self._refresh_btn.pack(side='right', padx=(8, 0), pady=7)

        def _on_ref_enter(e=None):
            try:
                if ref_hover_icon_obj:
                    self._refresh_btn.configure(image=ref_hover_icon_obj)
                self._refresh_btn.configure(text_color=TEXT_PRI)
            except Exception:
                pass

        def _on_ref_leave(e=None):
            try:
                if ref_icon_obj:
                    self._refresh_btn.configure(image=ref_icon_obj)
                self._refresh_btn.configure(text_color=TEXT_SEC)
            except Exception:
                pass

        self._refresh_btn.bind('<Enter>', _on_ref_enter, add='+')
        self._refresh_btn.bind('<Leave>', _on_ref_leave, add='+')

        version_box = ctk.CTkFrame(
            right_info, fg_color='transparent')
        version_box.pack(side='right', padx=(0, 8), pady=7)
        self._update_badge = ctk.CTkLabel(
            version_box, text=T('update_new_badge'),
            font=(ui_font(), 10, 'bold'), text_color=ACCENT)
        try:
            self._update_badge.configure(cursor='hand2')
        except Exception:
            pass
        self._update_badge.bind('<Button-1>', self._show_update_settings)

        # Header separator
        ctk.CTkFrame(self._window_shell, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')



        # ── Inline Compact Status & Navigation Bar (Docked to bottom) ──────────────────
        self._status_bar = ctk.CTkFrame(self._window_shell, height=32, fg_color=BG_HEADER, corner_radius=0)
        self._status_bar.pack(side='bottom', fill='x')
        self._status_bar.pack_propagate(False)
        self._status_bar_sep = ctk.CTkFrame(self._window_shell, height=1, fg_color=BORDER, corner_radius=0)
        self._status_bar_sep.pack(side='bottom', fill='x')

        self._status_lbl = ctk.CTkLabel(self._status_bar, text=T('status_ready'),
                                         font=('Consolas', 10),
                                         text_color=TEXT_SEC)
        self._status_lbl.pack(side='left', padx=16)

        # Inline page navigation container (packed on right side of status bar)
        self._page_nav_box = ctk.CTkFrame(self._status_bar, fg_color='transparent')
        self._page_nav_box.pack(side='right', padx=12)

        self._b_first = ctk.CTkButton(self._page_nav_box, text=T('first_page'), width=44, height=24,
                                fg_color='transparent', border_width=0, hover=False,
                                text_color=TEXT_SEC, font=(ui_font(), 10),
                                command=lambda: self._goto_page(1))
        self._b_first.pack(side='left', padx=1)
        b_first = self._b_first

        self._b_prev = ctk.CTkButton(self._page_nav_box, text=T('prev_page'), width=50, height=24,
                               fg_color='transparent', border_width=0, hover=False,
                               text_color=TEXT_SEC, font=(ui_font(), 10),
                               command=lambda: self._goto_page(self._page - 1))
        self._b_prev.pack(side='left', padx=1)
        b_prev = self._b_prev

        self._page_lbl = ctk.CTkLabel(self._page_nav_box, text=T('page_n', n=1), text_color=TEXT_PRI,
                                       font=(ui_font(), 10, 'bold'),
                                       width=54)
        self._page_lbl.pack(side='left', padx=4)

        self._b_next = ctk.CTkButton(self._page_nav_box, text=T('next_page'), width=50, height=24,
                               fg_color='transparent', border_width=0, hover=False,
                               text_color=ACCENT, font=(ui_font(), 10, 'bold'),
                               command=lambda: self._goto_page(self._page + 1))
        self._b_next.pack(side='left', padx=1)
        b_next = self._b_next

        # Hover text highlights for clean text-only navigation buttons
        for btn, default_col in [(b_first, TEXT_SEC), (b_prev, TEXT_SEC), (b_next, ACCENT)]:
            def _bind_btn_hover(b, dc):
                b.bind('<Enter>', lambda e: b.configure(text_color=WHITE))
                b.bind('<Leave>', lambda e: b.configure(text_color=dc))
            _bind_btn_hover(btn, default_col)

        # Underlined page jump input line
        ctk.CTkFrame(self._page_nav_box, width=1, fg_color=BORDER).pack(
            side='left', fill='y', pady=5, padx=6)

        jump_box = ctk.CTkFrame(
            self._page_nav_box, fg_color='transparent',
            border_width=1, border_color=BORDER,
            corner_radius=4, height=24)
        jump_box.pack(side='left', padx=3)

        self._page_jump_var = ctk.StringVar(value='')
        page_entry = ctk.CTkEntry(jump_box, textvariable=self._page_jump_var,
                                   width=32, height=18, corner_radius=0,
                                   fg_color='transparent', border_width=0,
                                   text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                                   placeholder_text='#', justify='center')
        page_entry.pack(side='top', pady=(2, 0), padx=2)
        page_entry.bind('<Return>', lambda e: self._jump_to_page())

        underline = ctk.CTkFrame(jump_box, height=2, width=32, corner_radius=0, fg_color=ACCENT)
        underline.pack(fill='x', side='bottom', pady=(0, 1))

        b_go = ctk.CTkButton(self._page_nav_box, text=T('go_btn'), width=30, height=24,
                             fg_color='transparent', border_width=0, hover=False,
                             text_color=TEXT_SEC, font=(ui_font(), 10, 'bold'),
                             command=self._jump_to_page)
        b_go.pack(side='left', padx=1)
        b_go.bind('<Enter>', lambda e: b_go.configure(text_color=WHITE))
        b_go.bind('<Leave>', lambda e: b_go.configure(text_color=TEXT_SEC))

        # Content container holding the 3 tab frames (expands between header and status bar)
        self._tab_container = ctk.CTkFrame(self._window_shell, fg_color=BG_DARK, corner_radius=0)
        self._tab_container.pack(fill='both', expand=True)
        self._tab_frames = {}
        for key in self._tab_keys:
            self._tab_frames[key] = ctk.CTkFrame(
                self._tab_container, fg_color=BG_DARK, corner_radius=0)

        self._build_browse_tab()
        self._build_download_tab()
        self._build_settings_tab()

        self._select_tab(self._tab_keys[self._active_tab_idx])

    # ── Browse Tab ───────────────────────────────────────────────────
    def _build_browse_tab(self):
        tab = self._tab_frames['browse']

        # ── Workspace toolbar (adaptive 1-row / 2-row layout) ───────────────
        self._top_toolbar_shell = ctk.CTkFrame(tab, fg_color=BG_SECTION, corner_radius=0)
        self._top_toolbar_shell.pack(fill='x')

        self._top_toolbar_row1 = ctk.CTkFrame(self._top_toolbar_shell, fg_color='transparent')
        self._top_toolbar_row1.pack(fill='x', padx=12, pady=(6, 6))

        self._top_toolbar_row2 = ctk.CTkFrame(self._top_toolbar_shell, fg_color='transparent')

        active_sites = [k for k in SITES.keys() if k not in getattr(self, '_inactive_sites', set())]
        if not active_sites:
            active_sites = list(SITES.keys())
        if self._site_key not in active_sites:
            self._site_key = active_sites[0]
        self._site_var = ctk.StringVar(value=self._site_key)
        self._site_menu = SiteSelectorBar(
            self._top_toolbar_row1, sites=active_sites, selected=self._site_key,
            command=self._on_site_change)
        self._site_menu.pack(side='left')

        self._cat_var = ctk.StringVar(value=T('loading_browse'))
        self._cat_menu = ctk.CTkOptionMenu(
            self._top_toolbar_row1, values=[T('loading_browse')], variable=self._cat_var,
            command=self._on_cat_change, width=165, height=36,
            fg_color=BG_CARD, button_color=BG_CARD,
            button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
            dropdown_text_color=WHITE, corner_radius=CONTROL_RADIUS,
            dynamic_resizing=False,
            font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11))
        self._cat_menu.pack(side='left', padx=(8, 0))

        self._hanime_filter_box = ctk.CTkFrame(
            self._top_toolbar_row1, fg_color='transparent')
        self._hanime_filter_btn = ctk.CTkButton(
            self._hanime_filter_box, text=T('hanime_filter_button'),
            command=self._open_hanime_filters,
            width=112, height=36, corner_radius=CONTROL_RADIUS,
            fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'))
        self._hanime_filter_btn.pack()

        search_box = ctk.CTkFrame(
            self._top_toolbar_row1, fg_color=BG_INPUT, border_color=BORDER,
            border_width=1, corner_radius=CONTROL_RADIUS, height=36)
        search_box.pack(side='left', fill='x', expand=True, padx=(8, 8))
        search_box.pack_propagate(False)

        icon_search_obj = getattr(self, '_search_icon', None)
        if icon_search_obj:
            icon_lbl = ctk.CTkLabel(search_box, text="", image=icon_search_obj, width=28)
            icon_lbl.pack(side='right', padx=(2, 8))
            icon_lbl.bind('<Button-1>', lambda e: self._on_search())
            try:
                icon_lbl.configure(cursor='hand2')
            except Exception:
                pass
        else:
            icon_lbl = ctk.CTkLabel(search_box, text="🔍", text_color=TEXT_SEC)
            icon_lbl.pack(side='right', padx=(2, 8))

        # Compass toggle — Search From All (dull by default, brightened on hover)
        compass_obj = getattr(self, '_compass_icon', None)
        self._compass_lbl = None
        self._compass_hovered = False
        if compass_obj is not None:
            compass_lbl = ctk.CTkLabel(search_box, text="", image=compass_obj,
                                       width=28, height=28)
            compass_lbl.pack(side='right', padx=(0, 2))
            compass_lbl.bind('<Button-1>', lambda e: self._toggle_search_all())
            try:
                compass_lbl.configure(cursor='hand2')
            except Exception:
                pass
            self._compass_lbl = compass_lbl

            def _on_comp_enter(e):
                self._compass_hovered = True
                self._update_search_all_indicator()

            def _on_comp_leave(e):
                self._compass_hovered = False
                self._update_search_all_indicator()

            compass_lbl.bind('<Enter>', _on_comp_enter)
            compass_lbl.bind('<Leave>', _on_comp_leave)

            ToolTip(compass_lbl, lambda: (
                T('search_all_tip_on') if self._search_all_mode else T('search_all_tip_off')))
        self._update_search_all_indicator()

        self._search_entry = ctk.CTkEntry(
            search_box,
            placeholder_text=T('search_placeholder'),
            placeholder_text_color=('#B0AAA5', '#585350'),
            height=34, fg_color='transparent', border_width=0,
            text_color=TEXT_PRI, font=(ui_font(), 11))
        self._search_entry.pack(side='left', fill='both', expand=True, padx=(10, 4))
        self._search_entry.bind('<Return>', lambda e: self._on_search())
        self._sync_hanime_filter_button_visibility()

        # Container for right-side action buttons
        self._toolbar_actions = ctk.CTkFrame(self._top_toolbar_row1, fg_color='transparent')
        self._toolbar_actions.pack(side='right')

        def _on_select_option_change(choice):
            if choice in {T('unselect_all_btn'), 'Unselect All', '取消全選', '取消全选', '全選択解除'}:
                self._clear_selection_in_place()
            elif choice == T('select_all_btn') or 'Select' in choice or '全' in choice:
                self._select_all_on_page()

        self._select_menu_var = ctk.StringVar(value=T('select_all_btn'))
        self._select_menu = ctk.CTkOptionMenu(
            self._toolbar_actions,
            values=[T('select_all_btn'), T('unselect_all_btn')],
            variable=self._select_menu_var,
            command=_on_select_option_change,
            width=115, height=36, corner_radius=CONTROL_RADIUS,
            fg_color=BG_CARD, button_color=BG_CARD,
            button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
            dropdown_text_color=WHITE, dynamic_resizing=False,
            font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11))
        self._select_menu.pack(side='left', padx=(0, 6))

        self._add_q_btn = ctk.CTkButton(
            self._toolbar_actions, text=T('add_to_queue'), command=self._add_selected_to_queue,
            width=104, height=36, corner_radius=CONTROL_RADIUS,
            fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 11))

        self._dl_selected_btn = ctk.CTkButton(
            self._toolbar_actions, text=T('download_selected'), command=self._download_selected,
            width=138, height=36, corner_radius=CONTROL_RADIUS,
            fg_color=('#FDE8EC', '#2B161B'),
            border_width=1, border_color=ACCENT,
            hover_color=('#FAD2DB', '#3F1F26'),
            text_color=ACCENT, font=(ui_font(), 11, 'bold'))

        self._toolbar_layout_mode = 'wide'
        self._update_selection_count()

        # ── Content area: sidebar + grid ────────────────────────────
        content = ctk.CTkFrame(tab, fg_color=BG_DARK, corner_radius=0)
        content.pack(fill='both', expand=True)
        self._browse_content = content

        # Sidebar
        self._sidebar = ctk.CTkScrollableFrame(
            content, width=190, fg_color=BG_SIDEBAR,
            corner_radius=0, scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._sidebar.pack(side='left', fill='y')

        # Main workspace: browse grid and preview detail screen swap in-place.
        self._browse_workspace = ctk.CTkFrame(
            content, fg_color=BG_DARK, corner_radius=0)
        self._browse_workspace.pack(side='left', fill='both', expand=True)

        self._browse_grid_area = ctk.CTkFrame(
            self._browse_workspace, fg_color=BG_DARK, corner_radius=0)
        self._browse_grid_area.pack(fill='both', expand=True)

        # Entity page heading banner (actress / director / studio / tag).
        # Integrated into status bar without background/border, using software refresh icon.
        self._page_heading = ctk.CTkFrame(
            self._status_bar, fg_color='transparent', corner_radius=0,
            border_width=0, height=28)

        self._page_heading_close = ctk.CTkButton(
            self._page_heading, text=T('entity_close'), width=48, height=22,
            fg_color='transparent', border_width=0, hover=False,
            text_color=TEXT_SEC, font=(ui_font(), 10, 'bold'), cursor='hand2',
            command=self._close_entity_page)
        self._page_heading_close.pack(side='left', padx=(0, 2), pady=2)

        def _on_ph_close_enter(e=None):
            try:
                self._page_heading_close.configure(text_color=TEXT_PRI)
            except Exception:
                pass

        def _on_ph_close_leave(e=None):
            try:
                self._page_heading_close.configure(text_color=TEXT_SEC)
            except Exception:
                pass

        self._page_heading_close.bind('<Enter>', _on_ph_close_enter)
        self._page_heading_close.bind('<Leave>', _on_ph_close_leave)
        ToolTip(self._page_heading_close, lambda: T('entity_close'))

        self._page_heading_star = ctk.CTkButton(
            self._page_heading, text='☆', width=20, height=20,
            fg_color='transparent', border_width=0, hover=False,
            text_color=TEXT_SEC, font=(ui_font(), 12, 'bold'), cursor='hand2',
            command=self._toggle_current_entity_star)
        self._page_heading_star.pack(side='left', padx=(0, 2), pady=2)
        ToolTip(self._page_heading_star, lambda: 'Unstar' if config.is_tag_favorite(
            getattr(self, '_current_page_entity', {}).get('name', '')
        ) else 'Star')

        ref_icon_obj = getattr(self, '_refresh_icon', None)
        ref_hover_icon_obj = getattr(self, '_refresh_icon_hover', None)
        self._page_heading_refresh = ctk.CTkButton(
            self._page_heading, text="" if ref_icon_obj else "↻",
            image=ref_icon_obj, width=20, height=20,
            fg_color='transparent', border_width=0, hover=False,
            text_color=TEXT_SEC, font=(ui_font(), 11, 'bold'), cursor='hand2',
            command=self._refresh_current_page)
        self._page_heading_refresh.pack(side='left', padx=(0, 6), pady=2)

        def _on_ph_ref_enter(e=None):
            try:
                if ref_hover_icon_obj:
                    self._page_heading_refresh.configure(image=ref_hover_icon_obj)
                self._page_heading_refresh.configure(text_color=TEXT_PRI)
            except Exception:
                pass

        def _on_ph_ref_leave(e=None):
            try:
                if ref_icon_obj:
                    self._page_heading_refresh.configure(image=ref_icon_obj)
                self._page_heading_refresh.configure(text_color=TEXT_SEC)
            except Exception:
                pass

        self._page_heading_refresh.bind('<Enter>', _on_ph_ref_enter)
        self._page_heading_refresh.bind('<Leave>', _on_ph_ref_leave)
        ToolTip(self._page_heading_refresh, lambda: 'Refresh')

        self._page_heading_lbl = ctk.CTkLabel(
            self._page_heading, text='', text_color=ACCENT,
            font=(ui_font(), 10, 'bold'), anchor='w')
        self._page_heading_lbl.pack(side='left', padx=(0, 4), pady=2)

        self._page_heading_sep = ctk.CTkLabel(
            self._page_heading, text='·', text_color=BORDER_HOVER,
            font=(ui_font(), 11, 'bold'))
        self._page_heading_sep.pack(side='left', padx=(2, 6), pady=2)

        self._grid_scroll = ctk.CTkScrollableFrame(
            self._browse_grid_area, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._grid_scroll.pack(fill='both', expand=True)

        self._preview_area = ctk.CTkFrame(
            self._browse_workspace, fg_color=BG_DARK, corner_radius=0)

        self._rebuild_sidebar()

    def _sync_page_nav_visibility(self):
        page_nav = getattr(self, '_page_nav_box', None)
        if not page_nav:
            return
        try:
            active_key = self._tab_keys[self._active_tab_idx]
        except Exception:
            active_key = ''
        show = active_key == 'browse' and getattr(self, '_browse_mode', 'grid') == 'grid'
        try:
            if show:
                page_nav.pack(side='right', padx=12)
            else:
                page_nav.pack_forget()
        except tk.TclError:
            pass

    def _set_browse_mode(self, mode: str):
        mode = 'preview' if mode == 'preview' else 'grid'
        self._browse_mode = mode
        grid_area = getattr(self, '_browse_grid_area', None)
        preview_area = getattr(self, '_preview_area', None)
        sidebar = getattr(self, '_sidebar', None)
        workspace = getattr(self, '_browse_workspace', None)
        status_bar = getattr(self, '_status_bar', None)
        status_sep = getattr(self, '_status_bar_sep', None)
        if not grid_area or not preview_area:
            return
        try:
            if mode == 'preview':
                if sidebar:
                    sidebar.pack_forget()
                if status_sep:
                    status_sep.pack_forget()
                if status_bar:
                    status_bar.pack_forget()
                grid_area.pack_forget()
                preview_area.pack(fill='both', expand=True)
            else:
                self._preview_stack = []
                self._stop_preview_player()
                preview_area.pack_forget()
                if sidebar and workspace:
                    sidebar.pack(side='left', fill='y', before=workspace)
                if status_bar:
                    status_bar.pack(side='bottom', fill='x')
                if status_sep:
                    status_sep.pack(side='bottom', fill='x')
                grid_area.pack(fill='both', expand=True)
        except tk.TclError:
            return
        self._sync_page_nav_visibility()

    def _build_update_card(self, content):
        upd = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                           border_width=1, border_color=BORDER_CARD)
        upd.pack(fill='x', pady=(0, 16), padx=(0, 18))

        upd_hdr = ctk.CTkFrame(upd, fg_color='transparent')
        upd_hdr.pack(fill='x', padx=20, pady=(16, 12))
        ctk.CTkLabel(upd_hdr, text=T('update_card_title'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')

        ctk.CTkFrame(upd, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        row_info = ctk.CTkFrame(upd, fg_color='transparent')
        row_info.pack(fill='x', padx=20, pady=(12, 10))

        row_actions = ctk.CTkFrame(row_info, fg_color='transparent')
        row_actions.pack(side='right', anchor='e')

        left_info = ctk.CTkFrame(row_info, fg_color='transparent')
        left_info.pack(side='left', fill='x', expand=True, padx=(0, 16))
        ctk.CTkLabel(left_info, text=T('update_current', version=APP_VERSION),
                     font=(ui_font(), 12, 'bold'),
                     text_color=TEXT_PRI).pack(anchor='w')

        self._update_status_lbl = ctk.CTkLabel(
            left_info, text='', text_color=TEXT_DIM, font=(ui_font(), 11))
        self._update_status_lbl.pack(anchor='w', pady=(3, 0))

        self._update_note_lbl = ctk.CTkLabel(
            left_info, text='', text_color=TEXT_DIM, font=(ui_font(), 10),
            wraplength=620, justify='left')
        self._update_note_lbl.pack(anchor='w', pady=(1, 0))

        self._update_check_btn = ctk.CTkButton(
            row_actions, text=T('update_check_btn'), width=138, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI,
            command=lambda: self._start_update_check(manual=True))
        self._update_check_btn.pack(side='left')
        self._update_now_btn = ctk.CTkButton(
            row_actions, text=T('update_now_btn'), width=118, height=38,
            corner_radius=CONTROL_RADIUS, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=WHITE,
            command=self._start_update_install)
        self._refresh_update_ui()

        # ── Community Announcement & Directory Compilation Note ──────────
        ctk.CTkFrame(upd, height=1, fg_color=BORDER).pack(fill='x', padx=20, pady=(4, 10))

        msg_frame = ctk.CTkFrame(upd, fg_color=BG_SIDEBAR, corner_radius=6, border_width=1, border_color=BORDER_CARD)
        msg_frame.pack(fill='x', padx=20, pady=(0, 14))

        announcement_text = (
            "Dear friends & fellow cinephiles,\n\n"
            "Building FetchJAV has been a true labor of love. What started as a small personal project has blossomed into the world's most extensive, unified video compilation directory — bringing together over 2,200,000+ (2.2 Million+) videos across your favorite sources, with fresh discoveries added every single day.\n\n"
            "We built this for you. FetchJAV is completely free, open, and will always stay 100% free with no paywalls, subscriptions, or compromises. We pour our hearts into refining every pixel, player optimization, and translation feature to give you the smoothest, most enjoyable experience possible.\n\n"
            "Your voice truly shapes this application. Whether you have an idea for a new feature, discovered an issue, or simply want to say hello, we are always here listening. Come chat with us, share your thoughts, and be a part of our warm community on Telegram (https://t.me/FetchJAV) or GitHub.\n\n"
            "We have so many exciting new projects and innovations in the pipeline — thank you from the bottom of our hearts for being on this journey with us.\n\n"
            "With all our love and gratitude,\n"
            "— The FetchJAV Team ❤️"
        )

        ctk.CTkLabel(
            msg_frame,
            text=announcement_text,
            text_color=TEXT_PRI,
            font=(ui_font(), 11),
            justify='left',
            wraplength=600
        ).pack(anchor='w', padx=14, pady=(10, 6))

        import webbrowser
        def _open_telegram():
            try:
                webbrowser.open('https://t.me/FetchJAV')
            except Exception:
                pass

        def _open_github():
            try:
                webbrowser.open('https://github.com/FetchJAV/FetchJAV_Public')
            except Exception:
                pass

        tg_icon_img = None
        try:
            tg_icon_path = os.path.join(_resolve_resource_path('img'), 'telegram_outline.png')
            if os.path.exists(tg_icon_path):
                pil_tg = Image.open(tg_icon_path)
                tg_icon_img = ctk.CTkImage(light_image=pil_tg, dark_image=pil_tg, size=(18, 18))
        except Exception:
            pass

        btn_row = ctk.CTkFrame(msg_frame, fg_color='transparent')
        btn_row.pack(anchor='w', padx=14, pady=(0, 10))

        tg_btn = ctk.CTkButton(
            btn_row,
            text='  Join Telegram Community',
            image=tg_icon_img,
            compound='left',
            fg_color='transparent',
            border_width=1,
            border_color='#2AABEE',
            hover_color=('#e8f4fc', '#172738'),
            text_color='#2AABEE',
            height=30,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 10, 'bold'),
            command=_open_telegram
        )
        tg_btn.pack(side='left', padx=(0, 8))

        gh_btn = ctk.CTkButton(
            btn_row,
            text='  GitHub Repository',
            compound='left',
            fg_color='transparent',
            border_width=1,
            border_color='#8b949e',
            hover_color=('#f0f0f0', '#1c2128'),
            text_color='#8b949e',
            height=30,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 10, 'bold'),
            command=_open_github
        )
        gh_btn.pack(side='left')

    def _load_categories(self):
        if self._is_closing:
            return
        _crumb("load_categories: site=%s" % self._site_key)
        self._page_req += 1
        my_req = self._page_req
        my_gen = self._build_gen
        site_key = self._site_key
        browser = SITES[site_key]['browser']
        missav_lang = T('missav_lang')
        supjav_lang = T('supjav_lang')

        def _fetch():
            failed = False
            try:
                if site_key == 'MissAV':
                    cats = browser.fetch_categories(lang=missav_lang)
                elif site_key == 'SupJav':
                    cats = browser.fetch_categories(lang=supjav_lang)
                else:
                    cats = browser.fetch_categories()
            except Exception:
                failed = True
                cats = []
            if not cats and hasattr(browser, 'HOMEPAGE_SECTIONS'):
                cats = [{'name': site_i18n.loc(site_i18n.CATEGORY_I18N, url, name),
                         'url': url, 'count': 0, 'section': True}
                        for name, url in browser.HOMEPAGE_SECTIONS]

            def _apply():
                if self._is_closing or my_req != self._page_req or my_gen != self._build_gen:
                    return
                self._categories = cats
                if cats and not failed:
                    self._current_base_url = cats[0]['url']
                    self._page = 1
                    self._last_loaded_page = 1
                    self._has_next = True
                    self._browse_blocked = False
                    self._browse_empty_message = ''
                    self._update_cat_menu([c['name'] for c in cats])
                    self._load_page()
                    return
                if cats:
                    self._current_base_url = cats[0]['url']
                    self._update_cat_menu([c['name'] for c in cats])
                else:
                    self._current_base_url = ''
                    self._cat_menu.configure(values=[])
                    self._cat_var.set('')
                self._videos = []
                self._has_next = False
                self._browse_blocked = False
                self._browse_empty_message = T('category_load_failed')
                self._status_lbl.configure(text=T('category_load_failed'))
                self._refresh_grid()

            self._ui(_apply, gen=my_gen)

        threading.Thread(target=_fetch, daemon=True).start()

    def _update_cat_menu(self, names: list[str]):
        self._cat_menu.configure(values=names)
        if names:
            self._cat_var.set(names[0])

    def _load_page(self):
        if getattr(self, '_search_all_active', False) and getattr(self, '_search_all_query', ''):
            self._load_page_all_sites()
            return
        if not self._current_base_url:
            return
        self._page_req += 1
        my_req = self._page_req
        my_gen = self._build_gen
        # Entity pages (all of an actress/director/studio/tag's work) may fall
        # back to a different site's search, so use that site's browser and
        # pagination while an entity page is active.
        site_key = getattr(self, '_entity_site_key', '') or self._site_key
        browser = SITES[site_key]['browser']
        base = self._current_base_url
        page_snapshot = self._page
        if hasattr(browser, 'page_url'):
            url = browser.page_url(base, page_snapshot)
        elif site_key == 'JableTV':
            if '?' in base:
                url = f'{base}&from={page_snapshot}'
            else:
                url = f'{base.rstrip("/")}/?from={page_snapshot}'
        elif site_key == 'SupJav':
            url = SupJavBrowser.page_url(base, page_snapshot)
        elif site_key == 'HanimeTV':
            url = HanimeTVBrowser.page_url(base, page_snapshot)
        elif site_key == 'Hanime1':
            url = Hanime1Browser.page_url(base, page_snapshot)
        else:
            url = MissAVBrowser.page_url(base, page_snapshot)

        def _fetch():
            blocked = False
            try:
                data = fetch_page_data(browser, url)
                videos = data.get('videos', [])
            except MirrorsBlockedError:
                blocked = True
                videos = []
            self._ui(
                lambda: self._apply_page(my_req, videos, page_snapshot, blocked, my_gen),
                gen=my_gen)

        threading.Thread(target=_fetch, daemon=True).start()

    def _search_all_page_url(self, site_key: str, query: str, page: int) -> str:
        """Build a paginated search URL for one site in Search From All mode."""
        from urllib.parse import quote
        if site_key == 'JableTV':
            base = f'https://jable.tv/search/{query}/'
            if page <= 1:
                return base
            return f'{base.rstrip("/")}/?from={page}'
        if site_key == 'SupJav':
            base = SupJavBrowser.search_url(query, lang=T('supjav_lang'))
            return SupJavBrowser.page_url(base, page)
        if site_key == 'HanimeTV':
            base = HanimeTVBrowser.search_url(query)
            return HanimeTVBrowser.page_url(base, page)
        if site_key == 'Hanime1':
            base = Hanime1Browser.search_url(query)
            return Hanime1Browser.page_url(base, page)
        lang = T('missav_lang')
        eq = quote(query, safe='')
        base = f'https://missav.ai/{lang}/search/{eq}' if lang else f'https://missav.ai/search/{eq}'
        return MissAVBrowser.page_url(base, page)

    def _load_page_all_sites(self):
        """Search From All: fetch the same query from every site in parallel and
        merge the results into one page, tagging each video with its source site."""
        query = self._search_all_query
        page_snapshot = self._page
        my_req = self._page_req
        my_gen = self._build_gen
        lock = threading.Lock()
        merged: list[dict] = []
        blocked = False

        def _fetch(site_key: str, url: str):
            nonlocal blocked
            try:
                data = fetch_page_data(SITES[site_key]['browser'], url)
                videos = data.get('videos', [])
            except MirrorsBlockedError:
                videos = []
                blocked = True
            for v in videos:
                v['site'] = site_key
            with lock:
                merged.extend(videos)

        threads = []
        target_search_all_sites = [k for k in _ALL_SITE_KEYS if k not in getattr(self, '_inactive_sites', set())] or list(_ALL_SITE_KEYS)
        for site_key in target_search_all_sites:
            try:
                url = self._search_all_page_url(site_key, query, page_snapshot)
            except Exception:
                continue
            if not url:
                continue
            t = threading.Thread(target=_fetch, args=(site_key, url), daemon=True)
            t.start()
            threads.append(t)

        def _wait():
            for t in threads:
                t.join()
            self._ui(
                lambda: self._apply_page(my_req, merged, page_snapshot, blocked, my_gen),
                gen=my_gen)

        threading.Thread(target=_wait, daemon=True).start()

    def _resolve_video_duration_fast(self, url: str) -> str:
        if not url:
            return ''
        try:
            if 'hanime.tv' in url:
                from M3U8Sites.SiteHanimeTV import HanimeTVBrowser
                return HanimeTVBrowser.get_video_duration(url)
            elif 'tnaflix.com' in url:
                from M3U8Sites.SiteTnaFlix import SiteTnaFlix
                job = SiteTnaFlix(url)
                job.get_url_infos()
                return str(getattr(job, '_duration', '') or '')
        except Exception:
            pass
        return ''

    def _rank_search_results(self, videos: list[dict], query: str) -> list[dict]:
        """Rank search results so exact video code / title matches appear first,
        while maintaining recency/original order for tag and keyword matches."""
        q = str(query or '').strip()
        if not videos or not q:
            return list(videos or [])
        from video_identity import canonical_code, video_code, url_slug
        target_code = canonical_code(q).strip().casefold()
        norm_query = re.sub(r'[^a-zA-Z0-9]', '', q.lower())

        def _score(item):
            v_title = str(item.get('title', '') or '').strip()
            v_url = str(item.get('url', '') or '').strip()
            v_slug = url_slug(v_url).casefold()
            v_c = (video_code(item) or canonical_code(v_title) or canonical_code(v_url) or '').casefold()

            # 0. URL slug exact match (e.g. /videos/ssis-001/)
            if target_code and (v_slug == target_code or v_slug.startswith(f'{target_code}-') or v_slug.startswith(f'{target_code}_')):
                return 0
            # 1. Title starts with exact code (e.g. 'SSIS-001 Beautiful Debut...')
            if target_code and v_title.lower().startswith(target_code):
                return 1
            # 2. Exact code match in video metadata
            if target_code and v_c == target_code:
                return 2
            # 3. Exact normalized title match
            norm_title = re.sub(r'[^a-zA-Z0-9]', '', v_title.lower())
            if norm_query and norm_title == norm_query:
                return 3
            # 4. Title starts with query
            if norm_query and norm_title.startswith(norm_query):
                return 4
            # 5. General match (preserve original recency order)
            return 5

        return sorted(videos, key=_score)

    def _apply_page(self, req: int, videos: list[dict], page_snapshot: int,
                    blocked: bool = False, gen: int | None = None):
        if self._is_closing or req != self._page_req:
            return
        if gen is not None and gen != self._build_gen:
            return
        if not videos and page_snapshot > 1 and not blocked:
            self._page = self._last_loaded_page
            self._has_next = False
            self._page_lbl.configure(text=T('page_n', n=self._page))
            return
        if (not videos and page_snapshot == 1 and not blocked
                and getattr(self, '_entity_search_pending', False)):
            # The current entity URL came back empty — retry with the next
            # candidate (a search by an alternate name spelling or on a
            # different site) so the user still sees every matching title.
            remaining = getattr(self, '_entity_candidates', [])[1:]
            self._entity_candidates = remaining
            if remaining:
                self._current_base_url = remaining[0][0]
                self._entity_site_key = remaining[0][1]
                self._refresh_entity_heading()
                self._load_page()
                return
            self._entity_search_pending = False

        # If active search, prioritize exact code / title matches at the top
        active_q = getattr(self, '_search_all_query', '') or (self._search_entry.get() if hasattr(self, '_search_entry') and self._search_entry else (self._search_var.get() if hasattr(self, '_search_var') else '')).strip()
        if active_q and ('search' in str(getattr(self, '_current_base_url', '')).lower() or getattr(self, '_search_all_active', False)):
            videos = self._rank_search_results(videos, active_q)

        self._videos = videos
        self._browse_blocked = blocked
        self._browse_empty_message = ''
        self._has_next = bool(videos)
        if videos:
            self._last_loaded_page = page_snapshot
            self._page = page_snapshot
        _crumb("apply_page: %d videos -> refresh_grid" % len(videos))
        self._refresh_grid()
        _crumb("apply_page: grid refreshed")
        self._page_lbl.configure(text=T('page_n', n=self._page))
        self._update_selection_count()

    def _video_version_badge(self, url: str, title: str):
        url_l = (url or '').lower()
        title_l = (title or '').lower()
        path = url_l.split('?', 1)[0].rstrip('/')
        if ('uncensored-leak' in url_l or '無碼' in title_l or
                '无码' in title_l or 'uncensored' in title_l):
            return T('badge_uncensored'), '#C2410C'
        if ('chinese-subtitle' in url_l or path.endswith('-c') or
                '-c/' in url_l or '中文字幕' in title_l or '中字' in title_l):
            return T('badge_chinese_sub'), '#0E7490'
        return None

    def _refresh_grid(self):
        try:
            for w in self._grid_scroll.winfo_children():
                w.destroy()
        except (AttributeError, tk.TclError):
            return
        self._card_widgets = {}
        self._grid_gen += 1
        gen = self._grid_gen
        build_gen = self._build_gen

        if not self._videos:
            if self._browse_blocked:
                msg = T('mirrors_blocked')
                ctk.CTkLabel(self._grid_scroll, text=msg,
                             text_color=TEXT_DIM,
                             font=(ui_font(), 14)).pack(pady=40)
            elif not self._browse_empty_message:
                _home_logo_p = _resolve_resource_path(os.path.join('img', 'logo_only.png'))
                if not os.path.exists(_home_logo_p):
                    _home_logo_p = _resolve_resource_path('logo.png')
                if os.path.exists(_home_logo_p):
                    try:
                        _home_pil = Image.open(_home_logo_p)
                        _home_logo_img = ctk.CTkImage(
                            light_image=_home_pil, dark_image=_home_pil,
                            size=(80, 80))
                        ctk.CTkLabel(self._grid_scroll, image=_home_logo_img,
                                     text='').pack(pady=(60, 8))
                    except Exception:
                        pass
                ctk.CTkLabel(self._grid_scroll, text='FetchJAV',
                             text_color=ACCENT,
                             font=(ui_font(), 22, 'bold')).pack(pady=(0, 4))
                ctk.CTkLabel(self._grid_scroll,
                             text=T('no_results') if self._page > 1 else '',
                             text_color=TEXT_DIM,
                             font=(ui_font(), 13)).pack(pady=(0, 20))
            else:
                msg = self._browse_empty_message
                ctk.CTkLabel(self._grid_scroll, text=msg,
                             text_color=TEXT_DIM,
                             font=(ui_font(), 14)).pack(pady=40)
            return

        # Responsive card density: 1 narrow / 2 compact / 3 default / 4 wide.
        columns = max(1, self._grid_columns)
        try:
            logical_width = self.winfo_width() / max(self._get_window_scaling(), 1.0)
        except Exception:
            logical_width = self.winfo_width()
        estimated_card_width = max(
            200, int((max(logical_width, 750) - 240) / columns) - 24)
        self._last_estimated_cw = estimated_card_width
        title_wrap = max(160, min(330, estimated_card_width - 34))

        # Reuse one subtitle-cache handle and current dest folder for the
        # per-card language badge lookups in this render pass.
        try:
            _sub_cache = SubtitleCache()
        except Exception:
            _sub_cache = None
        _sub_dest_var = getattr(self, '_dest_var', None)
        _sub_dest = _sub_dest_var.get() if _sub_dest_var is not None else getattr(self, '_dest', '')
        _sub_listing_url = getattr(self, '_current_base_url', '')

        saved_urls = config.get_saved_urls_set()
        self._grid_build_state = {
            'idx': 0,
            'videos': self._videos,
            'columns': columns,
            'title_wrap': title_wrap,
            'gen': gen,
            'build_gen': build_gen,
            'saved_urls': saved_urls,
            'sub_cache': _sub_cache,
            'sub_dest': _sub_dest,
            'sub_listing_url': _sub_listing_url,
            'row_frame': None,
        }
        self._grid_build_chunk()

    def _grid_build_chunk(self):
        state = getattr(self, '_grid_build_state', None)
        if state is None:
            return
        if self._is_closing or state['gen'] != getattr(self, '_grid_gen', 0):
            self._grid_build_state = None
            return
        videos = state['videos']
        columns = state['columns']
        start_idx = state['idx']
        end_idx = start_idx + GRID_BUILD_BATCH
        if end_idx > len(videos):
            end_idx = len(videos)
        for i in range(start_idx, end_idx):
            col_idx = i % columns
            if col_idx == 0:
                row_frame = ctk.CTkFrame(self._grid_scroll, fg_color='transparent')
                row_frame.pack(fill='x', padx=8, pady=4)
                for c in range(columns):
                    row_frame.grid_columnconfigure(c, weight=1, uniform='browse_cols')
                state['row_frame'] = row_frame
            else:
                row_frame = state['row_frame']
            self._build_grid_card(videos[i], col_idx, row_frame, state)
        state['idx'] = end_idx
        if end_idx < len(videos):
            self.after_idle(self._grid_build_chunk)
        else:
            self._grid_build_state = None

    def _build_grid_card(self, v, col_idx, row_frame, state):
        gen = state['gen']
        build_gen = state['build_gen']
        title_wrap = state['title_wrap']
        saved_urls = state['saved_urls']
        _sub_cache = state['sub_cache']
        _sub_dest = state['sub_dest']
        _sub_listing_url = state['sub_listing_url']

        url = v.get('url', '')
        title = v.get('title', '')
        dur = v.get('duration', '')
        thumb_url = v.get('thumbnail') or v.get('img') or v.get('poster_url') or v.get('cover_url') or ''
        is_sel = url in self._selected_urls

        card = ctk.CTkFrame(row_frame, fg_color=BG_CARD,
                            corner_radius=CARD_RADIUS,
                            border_width=2 if is_sel else 1,
                            border_color=ACCENT if is_sel else BORDER_CARD)
        card.grid(row=0, column=col_idx, padx=6, pady=6, sticky='nsew')

        # ── Full-bleed thumbnail ──
        thumb_holder = ctk.CTkFrame(card, fg_color=BG_SIDEBAR,
                                     corner_radius=CARD_RADIUS,
                                     border_width=1,
                                     border_color=BORDER_HOVER)
        thumb_holder.pack(fill='x', padx=6, pady=(6, 0))
        # 5% taller thumbnail placeholder before image loads
        thumb_lbl = ctk.CTkLabel(thumb_holder, text=T('loading_browse'),
                                  text_color=TEXT_DIM,
                                  fg_color='transparent',
                                  font=(ui_font(), 10),
                                  height=168)
        thumb_lbl.pack(fill='x')

        # Duration badge — bottom-right of thumbnail
        dur_lbl = ctk.CTkLabel(thumb_holder, text=f' {dur} ' if dur else '',
                                text_color='#FFFFFF',
                                fg_color='#000000',
                                corner_radius=4,
                                font=('Consolas', 8, 'bold'))
        if dur:
            dur_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-6, y=-6)
        elif url and ('hanime.tv' in url.lower() or 'tnaflix.com' in url.lower()):
            def _fetch_card_dur_bg(card_url=url, card_dur_lbl=dur_lbl, card_dict=v, my_gen=gen):
                try:
                    resolved_dur = self._resolve_video_duration_fast(card_url)
                    if resolved_dur and my_gen == getattr(self, '_grid_gen', 0):
                        card_dict['duration'] = resolved_dur
                        def _apply():
                            try:
                                if card_dur_lbl.winfo_exists():
                                    card_dur_lbl.configure(text=f' {resolved_dur} ')
                                    card_dur_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-6, y=-6)
                                    card_dur_lbl.lift()
                            except Exception:
                                pass
                        self.after(0, _apply)
                except Exception:
                    pass
            if hasattr(self, '_dur_executor') and self._dur_executor:
                self._dur_executor.submit(_fetch_card_dur_bg)
            else:
                threading.Thread(target=_fetch_card_dur_bg, daemon=True).start()

        cover_url = v.get('cover_url') or ''
        has_cover_overlay = bool(cover_url and cover_url != thumb_url)

        # Subtitle and Dub outline badges — bottom-left of thumbnail
        try:
            card_badges = _detect_video_card_badges(
                v, dest=_sub_dest, cache=_sub_cache,
                listing_url=_sub_listing_url)
        except Exception:
            card_badges = []
        sub_badge_widgets = []
        if card_badges:
            _bx = 118 if has_cover_overlay else 7
            for b in card_badges:
                _text = b['text']
                _color = b['color']
                _w = max(26, len(_text) * 7 + 10)
                _badge_lbl = ctk.CTkLabel(
                    thumb_holder, text=_text,
                    width=_w, height=16, corner_radius=2,
                    border_width=1, border_color=_color,
                    fg_color=('#101018', '#101018'), text_color=_color,
                    font=('Consolas', 8, 'bold'))
                _badge_lbl.place(relx=0, rely=1.0, anchor='sw',
                                 x=_bx, y=-7)
                _badge_lbl.lift()
                sub_badge_widgets.append(_badge_lbl)
                _bx += _w + 4

        # Source-site label — dull chip top-left of the thumbnail, shown on
        # Search From All results so each site's results are distinguishable.
        site_lbl = None
        src_site = (v.get('site') or '').strip()
        if src_site:
            site_lbl = ctk.CTkLabel(
                thumb_holder, text=f' {src_site} ',
                height=17, corner_radius=4,
                fg_color=('#0C0C11', '#0C0C11'),
                text_color=('#9A938D', '#8B847E'),
                font=('Consolas', 8, 'bold'))
            site_lbl.place(relx=0, rely=0, anchor='nw', x=7, y=7)
            site_lbl.lift()

        # Portrait box-art cover overlay on the left
        cover_widgets = []
        if has_cover_overlay:
            cov_w, cov_h = 114, 166
            cov_frame = ctk.CTkFrame(
                thumb_holder, fg_color='#0a0a0f',
                corner_radius=4,
                border_width=1,
                border_color='#404055',
                width=cov_w, height=cov_h)
            cov_frame.place(relx=0.0, rely=0.5, anchor='w', x=7)
            cov_frame.pack_propagate(False)

            cov_lbl = ctk.CTkLabel(cov_frame, text='', fg_color='transparent')
            cov_lbl.pack(fill='both', expand=True)

            self._load_cover_overlay_async(
                cover_url, cov_lbl, cov_w, cov_h,
                gen, build_gen, src_site or self._site_key
            )
            cover_widgets = [cov_frame, cov_lbl]
            if site_lbl is not None:
                site_lbl.lift()

        # ── Title (clean 2-line max) ──
        title_text = title[:65] + '…' if len(title) > 65 else title
        title_lbl = ctk.CTkLabel(card, text=title_text, text_color=TEXT_PRI,
                     font=(ui_font(), 11),
                     wraplength=title_wrap, justify='left',
                     anchor='nw')
        title_lbl.pack(fill='x', padx=10, pady=(7, 5), anchor='w')
        ToolTip(title_lbl, title)

        # ── Action buttons: [Download] [Save] ──── [Select] [Watch] ──
        bottom = ctk.CTkFrame(card, fg_color='transparent')
        bottom.pack(fill='x', padx=8, pady=(0, 9))

        # Left tools: Download & Save icon buttons (borderless, no background, compact close arrangement)
        left_tools = ctk.CTkFrame(bottom, fg_color='transparent')
        left_tools.pack(side='left')

        card_dl_img = getattr(self, '_card_dl_icon', None) or getattr(self, '_dl_icon', None)
        card_dl_btn = ctk.CTkButton(
            left_tools, text='' if card_dl_img else '⬇', image=card_dl_img,
            width=20, height=20,
            corner_radius=0,
            fg_color='transparent',
            hover=False,
            border_width=0,
            cursor='hand2',
            text_color=TEXT_PRI,
            font=(ui_font(), 10),
            command=lambda video=v, u=url: self._on_card_download_click(video, u)
        )
        card_dl_btn.pack(side='left', padx=(0, 2))

        def _card_dl_tip(card_url=url):
            dlmgr = getattr(self, '_dlmgr', None)
            items = dlmgr.get_items() if dlmgr else []
            dl_item = next((i for i in items if i.url == card_url), None)
            is_active = bool(dlmgr and hasattr(dlmgr, '_active') and card_url in dlmgr._active)
            is_pending = bool(dlmgr and hasattr(dlmgr, '_pending') and any(t.url == card_url for t in dlmgr._pending))
            is_dl = dl_item is not None and (dl_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中'))
            p_val = None
            if dl_item is not None and dl_item.progress is not None:
                try:
                    p_val = int(str(dl_item.progress).replace('%', '').strip())
                except Exception:
                    p_val = None
            is_done = dl_item is not None and (dl_item.state == '已下載' or (p_val is not None and p_val >= 100))
            if is_done:
                return T('card_completed_tip')
            if is_active or is_pending or is_dl:
                return T('card_cancel_download_tip')
            return T('card_download_tip')

        ToolTip(card_dl_btn, _card_dl_tip)

        is_card_saved = url in saved_urls
        card_heart_img = getattr(self, '_heart_active_icon', None) if is_card_saved else getattr(self, '_heart_icon', None)
        card_heart_text = '' if card_heart_img else ('🔖' if is_card_saved else '🏷')

        card_heart_btn = ctk.CTkButton(
            left_tools, text=card_heart_text, image=card_heart_img,
            width=20, height=20,
            corner_radius=0,
            fg_color='transparent',
            hover=False,
            border_width=0,
            cursor='hand2',
            text_color=ACCENT if is_card_saved else TEXT_PRI,
            font=(ui_font(), 11),
            command=lambda video=v, u=url: self._on_card_heart_click(video, u)
        )
        card_heart_btn.pack(side='left', padx=(0, 6))
        ToolTip(card_heart_btn, T('card_save_tip'))

        # Hover icon tint effects with zero background box
        def _on_dl_enter(_e=None, btn=card_dl_btn, card_url=url):
            try:
                if not btn.winfo_exists():
                    return
                dlmgr = getattr(self, '_dlmgr', None)
                items = dlmgr.get_items() if dlmgr else []
                dl_item = next((i for i in items if i.url == card_url), None)
                is_active = bool(dlmgr and hasattr(dlmgr, '_active') and card_url in dlmgr._active)
                is_pending = bool(dlmgr and hasattr(dlmgr, '_pending') and any(t.url == card_url for t in dlmgr._pending))
                is_dl = dl_item is not None and (dl_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中'))
                p_val = None
                if dl_item is not None and dl_item.progress is not None:
                    try:
                        p_val = int(str(dl_item.progress).replace('%', '').strip())
                    except Exception:
                        p_val = None
                is_done = dl_item is not None and (dl_item.state == '已下載' or (p_val is not None and p_val >= 100))
                if is_done:
                    hov_chk = getattr(self, '_card_check_hover_icon', None) or getattr(self, '_card_check_icon', None)
                    if hov_chk:
                        btn.configure(image=hov_chk)
                    else:
                        btn.configure(text_color=ACCENT_HOVER)
                elif is_active or is_pending or is_dl:
                    btn.configure(text_color=ACCENT_HOVER)
                else:
                    hov_img = getattr(self, '_card_dl_hover_icon', None)
                    if hov_img:
                        btn.configure(image=hov_img)
            except Exception:
                pass

        def _on_dl_leave(_e=None, btn=card_dl_btn, card_url=url):
            try:
                if not btn.winfo_exists():
                    return
                dlmgr = getattr(self, '_dlmgr', None)
                items = dlmgr.get_items() if dlmgr else []
                dl_item = next((i for i in items if i.url == card_url), None)
                is_active = bool(dlmgr and hasattr(dlmgr, '_active') and card_url in dlmgr._active)
                is_pending = bool(dlmgr and hasattr(dlmgr, '_pending') and any(t.url == card_url for t in dlmgr._pending))
                is_dl = dl_item is not None and (dl_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中'))
                p_val = None
                if dl_item is not None and dl_item.progress is not None:
                    try:
                        p_val = int(str(dl_item.progress).replace('%', '').strip())
                    except Exception:
                        p_val = None
                is_done = dl_item is not None and (dl_item.state == '已下載' or (p_val is not None and p_val >= 100))
                if is_done:
                    norm_chk = getattr(self, '_card_check_icon', None)
                    if norm_chk:
                        btn.configure(image=norm_chk)
                    else:
                        btn.configure(text_color=SUCCESS)
                elif is_active or is_pending or is_dl:
                    btn.configure(text_color=ACCENT)
                else:
                    norm_img = getattr(self, '_card_dl_icon', None) or getattr(self, '_dl_icon', None)
                    if norm_img:
                        btn.configure(image=norm_img)
            except Exception:
                pass

        def _on_save_enter(_e=None, btn=card_heart_btn, card_url=url):
            try:
                if not btn.winfo_exists():
                    return
                if config.is_video_saved(card_url):
                    hov_img = getattr(self, '_bookmark_active_hover_icon', None) or getattr(self, '_heart_active_icon', None)
                else:
                    hov_img = getattr(self, '_bookmark_hover_icon', None) or getattr(self, '_heart_icon', None)
                if hov_img:
                    btn.configure(image=hov_img)
            except Exception:
                pass

        def _on_save_leave(_e=None, btn=card_heart_btn, card_url=url):
            try:
                if not btn.winfo_exists():
                    return
                if config.is_video_saved(card_url):
                    norm_img = getattr(self, '_bookmark_active_icon', None) or getattr(self, '_heart_active_icon', None)
                else:
                    norm_img = getattr(self, '_bookmark_icon', None) or getattr(self, '_heart_icon', None)
                if norm_img:
                    btn.configure(image=norm_img)
            except Exception:
                pass

        card_dl_btn.bind('<Enter>', _on_dl_enter)
        card_dl_btn.bind('<Leave>', _on_dl_leave)
        card_heart_btn.bind('<Enter>', _on_save_enter)
        card_heart_btn.bind('<Leave>', _on_save_leave)

        # Right actions: Select & Watch pill buttons (reduced compact width)
        right_actions = ctk.CTkFrame(bottom, fg_color='transparent')
        right_actions.pack(side='right')

        watch_text = '▶ ' + T('watch_btn')
        watch_btn = ctk.CTkButton(
            right_actions, text=watch_text, height=26, width=64,
            corner_radius=13,
            fg_color=ACCENT_DIM,
            border_width=1,
            border_color=ACCENT,
            hover_color=('#FAD2DB', '#3F1F26'),
            text_color=ACCENT,
            font=(ui_font(), 10, 'bold'),
            command=lambda video=v: self._open_preview(video)
        )
        watch_btn.pack(side='right')

        sel_text = ('✓ ' + T('selected')) if is_sel else T('select')
        sel_btn = ctk.CTkButton(
            right_actions, text=sel_text, height=26, width=64,
            corner_radius=13,
            fg_color=ACCENT if is_sel else 'transparent',
            border_width=0 if is_sel else 1,
            border_color=BORDER_HOVER,
            hover_color=ACCENT_HOVER if is_sel else BG_CARD_HOVER,
            text_color=('#FFFFFF', '#FFFFFF') if is_sel else TEXT_PRI,
            font=(ui_font(), 10, 'bold') if is_sel else (ui_font(), 10),
            command=lambda u=url: self._toggle_select(u)
        )
        sel_btn.pack(side='right', padx=(0, 6))

        # Keep all inline button labels readable at any card width.
        def _adapt_action_fonts(_event=None, card_url=url):
            try:
                if not watch_btn.winfo_exists() or not sel_btn.winfo_exists():
                    return
                is_now_sel = card_url in self._selected_urls
                cur_sel_text = ('✓ ' + T('selected')) if is_now_sel else T('select')
                cur_watch_text = '▶ ' + T('watch_btn')
                w_w = max(40, watch_btn.winfo_width()) if watch_btn.winfo_width() > 1 else 64
                s_w = max(40, sel_btn.winfo_width()) if sel_btn.winfo_width() > 1 else 64
                watch_btn.configure(
                    font=_fit_card_button_font(cur_watch_text, w_w, 10, bold=True))
                sel_btn.configure(
                    font=_fit_card_button_font(cur_sel_text, s_w, 10, bold=is_now_sel))
            except Exception:
                pass
        right_actions.bind('<Configure>', _adapt_action_fonts, add='+')

        self._card_widgets[url] = {
            'card': card,
            'sel_btn': sel_btn,
            'preview_btn': watch_btn,
            'watch_btn': watch_btn,
            'heart_btn': card_heart_btn,
            'dl_btn': card_dl_btn,
            'adapt_fonts': _adapt_action_fonts,
        }
        self._update_card_download_btn(url)

        # Clickable card
        def _bind_click(widget, video_url=url):
            widget.bind('<Button-1>', lambda e, u=video_url: self._toggle_select(u))
            widget.configure(cursor='hand2')
        _bind_click(card)
        _bind_click(thumb_holder)
        _bind_click(thumb_lbl)
        for _cw in cover_widgets:
            _bind_click(_cw)
        for _bw in sub_badge_widgets:
            _bind_click(_bw)
        if site_lbl is not None:
            _bind_click(site_lbl)

        # Double click card thumbnail to watch immediately
        def _bind_double_click(widget, video_item=v):
            widget.bind('<Double-1>', lambda e, vi=video_item: self._open_preview(vi))
        _bind_double_click(card)
        _bind_double_click(thumb_holder)
        _bind_double_click(thumb_lbl)

        # Card hover unblur effect when overlay cover is present
        if has_cover_overlay:
            thumb_lbl._enable_blur = True
            def _on_card_enter(_e=None, lbl=thumb_lbl):
                if getattr(lbl, '_hovered', False):
                    return
                lbl._hovered = True
                sharp = getattr(lbl, '_ctk_sharp_img', None)
                if sharp:
                    try:
                        lbl.configure(image=sharp)
                        lbl._ctk_img_ref = sharp
                    except Exception:
                        pass

            def _on_card_leave(_e=None, c=card, lbl=thumb_lbl):
                def _check_leave():
                    try:
                        if not c.winfo_exists():
                            return
                        x, y = c.winfo_pointerxy()
                        w = c.winfo_containing(x, y)
                        is_inside = False
                        while w:
                            if w == c:
                                is_inside = True
                                break
                            w = getattr(w, 'master', None)
                        if not is_inside:
                            lbl._hovered = False
                            blurred = getattr(lbl, '_ctk_blurred_img', None)
                            if blurred:
                                lbl.configure(image=blurred)
                                lbl._ctk_img_ref = blurred
                    except Exception:
                        pass
                c.after(40, _check_leave)

            for _w in (card, thumb_holder, thumb_lbl, title_lbl, bottom, *cover_widgets, *sub_badge_widgets, card_heart_btn, preview_btn, sel_btn):
                try:
                    _w.bind('<Enter>', _on_card_enter, add='+')
                    _w.bind('<Leave>', _on_card_leave, add='+')
                except Exception:
                    pass

        # Background thumbnail load
        if thumb_url:
            self._load_thumb_async(
                thumb_url, thumb_lbl, gen, build_gen, src_site or self._site_key,
                enable_blur=has_cover_overlay)
        else:
            thumb_lbl.configure(text=T('no_thumbnail'))

    def _load_thumb_async(self, thumb_url: str, label: ctk.CTkLabel,
                          gen: int, build_gen: int, site_key: str = '',
                          enable_blur: bool = False):
        """Fetch thumbnail in a background thread; marshal result back to the
        main thread via .after() so Tk widget updates stay thread-safe.
        The gen counter prevents stale thumbs from polluting a newer page."""
        def _worker():
            if self._is_closing or build_gen != self._build_gen:
                return
            if gen != self._grid_gen and gen != getattr(self, '_preview_gen', -1):
                return
            img = _fetch_thumbnail(thumb_url, site_key)
            if img is None:
                def _apply_missing():
                    if self._is_closing or build_gen != self._build_gen:
                        return
                    if gen != self._grid_gen and gen != getattr(self, '_preview_gen', -1):
                        return
                    try:
                        if label.winfo_exists():
                            label.configure(text=T('no_thumbnail'), image=None)
                    except Exception:
                        pass
                self._ui(_apply_missing, gen=build_gen)
                return
            # Only apply if this label is still part of the current page.
            def _apply():
                if self._is_closing or build_gen != self._build_gen:
                    return
                if gen != self._grid_gen and gen != getattr(self, '_preview_gen', -1):
                    return
                try:
                    if not label.winfo_exists():
                        return
                    holder = label.master
                    cw = holder.winfo_width() if (holder and holder.winfo_exists()) else 0
                    if cw <= 4:
                        cw = int(self.__dict__.get('_last_estimated_cw', 260))  # fallback before layout is realised
                    label._raw_img = img

                    target_ch = max(1, min(190, int(round(cw * 0.61))))
                    ctk_img = _create_height_fitted_hd_ctk_image(img, cw, target_ch)
                    label._ctk_sharp_img = ctk_img

                    should_blur = enable_blur or getattr(label, '_enable_blur', False)
                    if should_blur:
                        try:
                            from PIL import ImageFilter
                            blurred_raw = img.filter(ImageFilter.GaussianBlur(radius=7))
                            ctk_blur = _create_height_fitted_hd_ctk_image(blurred_raw, cw, target_ch)
                            label._ctk_blurred_img = ctk_blur
                        except Exception:
                            label._ctk_blurred_img = ctk_img
                    else:
                        label._ctk_blurred_img = None

                    active_img = label._ctk_sharp_img if getattr(label, '_hovered', False) else (label._ctk_blurred_img or ctk_img)
                    label.configure(image=active_img, text='', height=target_ch)
                    label._ctk_img_ref = active_img
                    label._last_w = cw

                    # Ensure any overlay children inside holder stay in front of the background thumbnail
                    if holder and hasattr(holder, 'winfo_children') and holder.winfo_exists():
                        try:
                            for child in holder.winfo_children():
                                if child != label:
                                    child.lift()
                        except Exception:
                            pass

                    # Re-scale on card width change keeping image height 100% matched to thumbnail viewer height
                    if not getattr(label, '_has_resize_bind', False) and holder and holder.winfo_exists():
                        label._has_resize_bind = True
                        def _on_resize(event):
                            if not label.winfo_exists():
                                return
                            w = event.width
                            if w > 4 and abs(getattr(label, '_last_w', 0) - w) >= 12:
                                label._last_w = w
                                raw = getattr(label, '_raw_img', None)
                                if raw:
                                    tch = max(1, min(190, int(round(w * 0.61))))
                                    ci = _create_height_fitted_hd_ctk_image(raw, w, tch)
                                    label._ctk_sharp_img = ci
                                    if getattr(label, '_enable_blur', False) or enable_blur:
                                        try:
                                            from PIL import ImageFilter
                                            b_raw = raw.filter(ImageFilter.GaussianBlur(radius=7))
                                            label._ctk_blurred_img = _create_height_fitted_hd_ctk_image(b_raw, w, tch)
                                        except Exception:
                                            label._ctk_blurred_img = ci
                                    cur = label._ctk_sharp_img if getattr(label, '_hovered', False) else (label._ctk_blurred_img or ci)
                                    try:
                                        label.configure(image=cur, height=tch)
                                        label._ctk_img_ref = cur
                                        for ch in holder.winfo_children():
                                            if ch != label:
                                                ch.lift()
                                    except Exception:
                                        pass
                        holder.bind('<Configure>', _on_resize, add='+')
                except Exception:
                    pass
            self._ui(_apply, gen=build_gen)
        try:
            self._thumb_executor.submit(_worker)
        except RuntimeError:
            pass

    def _load_cover_overlay_async(self, cover_url: str, label: ctk.CTkLabel,
                                  target_w: int, target_h: int,
                                  gen: int, build_gen: int, site_key: str = ''):
        """Fetch portrait box-art cover in a background thread and render it
        as a sharp High-DPI overlay badge on the left side of the thumbnail."""
        def _worker():
            if self._is_closing or build_gen != self._build_gen:
                return
            if gen != self._grid_gen and gen != getattr(self, '_preview_gen', -1):
                return
            img = _fetch_thumbnail(cover_url, site_key)
            if img is None:
                return
            def _apply():
                if self._is_closing or build_gen != self._build_gen:
                    return
                if gen != self._grid_gen and gen != getattr(self, '_preview_gen', -1):
                    return
                try:
                    if not label.winfo_exists():
                        return
                    tw2, th2 = max(1, target_w * 2), max(1, target_h * 2)
                    ratio = max(tw2 / max(1, img.width), th2 / max(1, img.height))
                    nw = int(img.width * ratio)
                    nh = int(img.height * ratio)
                    scaled = img.resize((max(1, nw), max(1, nh)), Image.LANCZOS)
                    left = max(0, (scaled.width - tw2) // 2)
                    top = max(0, (scaled.height - th2) // 2)
                    cropped = scaled.crop((left, top, min(scaled.width, left + tw2), min(scaled.height, top + th2)))
                    ctk_img = ctk.CTkImage(light_image=cropped, dark_image=cropped, size=(target_w, target_h))
                    label.configure(image=ctk_img, text='')
                    label._ctk_img_ref = ctk_img
                    try:
                        if label.master and label.master.winfo_exists():
                            label.master.lift()
                    except Exception:
                        pass
                except Exception:
                    pass
            self._ui(_apply, gen=build_gen)
        try:
            self._thumb_executor.submit(_worker)
        except RuntimeError:
            pass

    def _source_subtitle_evidence_for_video(self, video: dict):
        candidate = dict(video or {})
        candidate['_site'] = self._site_key
        candidate['_source_listing_url'] = self._current_base_url
        return trusted_chinese_subtitle_evidence(candidate)

    def _toggle_select(self, url: str):
        if url in self._selected_urls:
            self._selected_urls.discard(url)
            self._selected_source_subtitle_evidence.pop(url, None)
        else:
            self._selected_urls.add(url)
            video = next(
                (item for item in self._videos
                 if item.get('url', '') == url),
                {'url': url},
            )
            evidence = self._source_subtitle_evidence_for_video(video)
            if evidence:
                self._selected_source_subtitle_evidence[url] = evidence
        # Update the specific card in-place (no full grid rebuild)
        w = self._card_widgets.get(url)
        if w:
            is_sel = url in self._selected_urls
            try:
                w['card'].configure(
                    fg_color=BG_CARD,
                    border_width=2 if is_sel else 1,
                    border_color=ACCENT if is_sel else BORDER_CARD)
                w['sel_btn'].configure(
                    text=('✓ ' + T('selected')) if is_sel else T('select'),
                    fg_color=ACCENT if is_sel else 'transparent',
                    border_width=0 if is_sel else 1,
                    hover_color=ACCENT_HOVER if is_sel else BG_CARD_HOVER,
                    text_color=WHITE if is_sel else TEXT_PRI)
                adapt = w.get('adapt_fonts')
                if adapt:
                    adapt()
            except Exception:
                pass
        self._update_selection_count()

    def _animate_heart_btn(self, btn, is_saved: bool):
        if not btn:
            return
        try:
            if not btn.winfo_exists():
                return
        except Exception:
            return

        h_img = getattr(self, '_heart_active_icon', None) if is_saved else getattr(self, '_heart_icon', None)
        h_txt = '' if h_img else ('🔖' if is_saved else '🏷')

        try:
            btn.configure(
                fg_color='transparent',
                hover=False,
                border_width=0,
                text_color=ACCENT if is_saved else TEXT_PRI,
                text=h_txt,
                image=h_img
            )
        except Exception:
            pass

    def _on_card_heart_click(self, video: dict, url: str, btn_widget=None):
        target_url = url or (video or {}).get('url') or (video or {}).get('page_url') or ''
        if not target_url:
            return
        v_info = {
            'url': target_url,
            'title': (video or {}).get('title', '') or target_url,
            'thumbnail': (video or {}).get('thumbnail', '') or (video or {}).get('img', ''),
            'duration': (video or {}).get('duration', ''),
            'site_name': (video or {}).get('site_name', '') or config.site_name_from_url(target_url),
        }
        new_saved = config.toggle_saved_video(v_info)
        if hasattr(self, '_status_lbl') and self._status_lbl:
            self._status_lbl.configure(text=T('video_saved_toast') if new_saved else T('video_removed_toast'))

        if btn_widget and hasattr(btn_widget, 'winfo_exists') and btn_widget.winfo_exists():
            self._animate_heart_btn(btn_widget, new_saved)

        self._update_card_heart_btn(target_url, animate=True)

        if getattr(self, '_browse_mode', '') == 'preview':
            if getattr(self, '_preview_source', None) and self._preview_source.page_url == target_url:
                p_btn = getattr(self, '_preview_heart_btn', None)
                if p_btn and p_btn != btn_widget:
                    self._animate_heart_btn(p_btn, new_saved)

        if getattr(self, '_active_settings_cat', '') == 'saved':
            self._switch_settings_cat('saved')

    def _update_card_heart_btn(self, url: str, animate: bool = True):
        w = getattr(self, '_card_widgets', {}).get(url)
        if not w or 'heart_btn' not in w:
            return
        btn = w['heart_btn']
        is_s = config.is_video_saved(url)
        if animate:
            self._animate_heart_btn(btn, is_s)
        else:
            try:
                h_img = getattr(self, '_heart_active_icon', None) if is_s else getattr(self, '_heart_icon', None)
                h_txt = '' if h_img else ('🔖' if is_s else '🏷')
                btn.configure(
                    image=h_img,
                    text=h_txt,
                    fg_color='transparent',
                    hover=False,
                    border_width=0,
                    text_color=ACCENT if is_s else TEXT_PRI
                )
            except Exception:
                pass

    def _on_card_download_click(self, video: dict, url: str):
        target_url = url or (video or {}).get('url') or (video or {}).get('page_url') or ''
        if not target_url:
            return
        if not M3U8Sites.VaildateUrl(target_url):
            return

        dest_val = self._dest_var.get() if getattr(self, '_dest_var', None) else 'download'
        evidence = self._source_subtitle_evidence_for_video(video) if hasattr(self, '_source_subtitle_evidence_for_video') else ()
        title_text = (video or {}).get('title', '') or target_url

        dlmgr = getattr(self, '_dlmgr', None)
        if not dlmgr:
            return

        items = dlmgr.get_items()
        curr_item = next((i for i in items if i.url == target_url), None)
        p_val = None
        if curr_item is not None and curr_item.progress is not None:
            try:
                p_val = int(str(curr_item.progress).replace('%', '').strip())
            except Exception:
                p_val = None

        if curr_item is not None and (curr_item.state == '已下載' or (p_val is not None and p_val >= 100)):
            self._select_tab('download')
            return

        is_active = bool(hasattr(dlmgr, '_active') and target_url in dlmgr._active)
        is_pending = bool(hasattr(dlmgr, '_pending') and any(t.url == target_url for t in dlmgr._pending))
        is_dl_state = curr_item is not None and (curr_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中'))

        if is_active or is_pending or is_dl_state:
            dlmgr.remove_item(target_url)
            if hasattr(self, '_status_lbl') and self._status_lbl:
                self._status_lbl.configure(text=f"🛑 {title_text[:40]}")
            self._update_card_download_btn(target_url)
            if hasattr(self, '_update_preview_action_buttons'):
                try:
                    self._update_preview_action_buttons()
                except Exception:
                    pass
            return

        dlmgr.add_item(target_url, state='等待中', dest=dest_val, source_subtitle_evidence=evidence)
        dlmgr.enqueue(target_url, dest_val)
        if hasattr(self, '_status_lbl') and self._status_lbl:
            self._status_lbl.configure(text=f"🚀 {title_text[:40]}")
        self._update_card_download_btn(target_url)
        if hasattr(self, '_update_preview_action_buttons'):
            try:
                self._update_preview_action_buttons()
            except Exception:
                pass

    def _update_card_download_btn(self, url: str):
        w = getattr(self, '_card_widgets', {}).get(url)
        if not w or 'dl_btn' not in w:
            return
        btn = w['dl_btn']
        try:
            if not btn.winfo_exists():
                return
            dlmgr = getattr(self, '_dlmgr', None)
            items = dlmgr.get_items() if dlmgr else []
            dl_item = next((i for i in items if i.url == url), None)

            is_active = bool(dlmgr and hasattr(dlmgr, '_active') and url in dlmgr._active)
            is_pending = bool(dlmgr and hasattr(dlmgr, '_pending') and any(t.url == url for t in dlmgr._pending))
            is_dl = dl_item is not None and (dl_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中'))
            p_val = None
            if dl_item is not None and dl_item.progress is not None:
                try:
                    p_val = int(str(dl_item.progress).replace('%', '').strip())
                except Exception:
                    p_val = None

            is_done = dl_item is not None and (
                dl_item.state == '已下載' or 
                (p_val is not None and p_val >= 100 and not is_active and not is_pending)
            )

            dl_img = getattr(self, '_card_dl_icon', None) or getattr(self, '_dl_icon', None)
            chk_img = getattr(self, '_card_check_icon', None)

            if is_done or (p_val is not None and p_val >= 100):
                btn.configure(
                    image=chk_img,
                    text='' if chk_img else '✓',
                    fg_color='transparent',
                    hover=False,
                    border_width=0,
                    text_color=SUCCESS,
                    font=(ui_font(), 11, 'bold')
                )
            elif is_active or is_pending or is_dl:
                pct = ''
                if p_val is not None and 0 <= p_val < 100:
                    pct = f"{p_val}%"
                btn.configure(
                    image=None,
                    text=pct or '⏳',
                    fg_color='transparent',
                    hover=False,
                    border_width=0,
                    text_color=SUCCESS,
                    font=(ui_font(), 9, 'bold') if pct else (ui_font(), 11)
                )
            else:
                btn.configure(
                    image=dl_img,
                    text='' if dl_img else '⬇',
                    fg_color='transparent',
                    hover=False,
                    border_width=0,
                    text_color=TEXT_PRI,
                    font=(ui_font(), 11)
                )
        except Exception:
            pass

    def _update_visible_card_download_buttons(self):
        widgets = getattr(self, '_card_widgets', {})
        if not widgets:
            return
        for url in list(widgets.keys()):
            self._update_card_download_btn(url)

    def _update_selection_count(self):
        n = len(self._selected_urls)
        if getattr(self, '_brand_lbl', None):
            try:
                self._brand_lbl.configure(text=f'({n})' if n > 0 else '')
            except Exception:
                pass
        if getattr(self, '_sel_lbl', None):
            try:
                self._sel_lbl.configure(
                    text=f'{n} {T("selected")}',
                    text_color=ACCENT if n else TEXT_SEC)
            except Exception:
                pass

        # "Add to Queue" and "Download Selected" toolbar buttons only appear when cards are selected
        add_q_btn = getattr(self, '_add_q_btn', None)
        dl_btn = getattr(self, '_dl_selected_btn', None)
        select_menu = getattr(self, '_select_menu', None)
        if add_q_btn is not None and dl_btn is not None:
            try:
                if n > 0:
                    if not add_q_btn.winfo_manager():
                        if select_menu is not None and select_menu.winfo_manager():
                            add_q_btn.pack(side='left', padx=(0, 6), after=select_menu)
                        else:
                            add_q_btn.pack(side='left', padx=(0, 6))
                    if not dl_btn.winfo_manager():
                        dl_btn.pack(side='left', after=add_q_btn)
                else:
                    if add_q_btn.winfo_manager():
                        add_q_btn.pack_forget()
                    if dl_btn.winfo_manager():
                        dl_btn.pack_forget()
            except Exception:
                pass

        if getattr(self, '_select_menu_var', None):
            try:
                page_urls = [v.get('url', '') for v in getattr(self, '_videos', []) if v.get('url')]
                if page_urls and all(u in self._selected_urls for u in page_urls):
                    self._select_menu_var.set(T('unselect_all_btn'))
                elif n == 0:
                    self._select_menu_var.set(T('select_all_btn'))
            except Exception:
                pass

    def _set_card_selected(self, url: str, is_sel: bool):
        w = self._card_widgets.get(url)
        if not w:
            return
        try:
            w['card'].configure(
                fg_color=BG_CARD,
                border_width=2 if is_sel else 1,
                border_color=ACCENT if is_sel else BORDER_CARD)
            w['sel_btn'].configure(
                text=('✓ ' + T('selected')) if is_sel else T('select'),
                fg_color=ACCENT if is_sel else 'transparent',
                border_width=0 if is_sel else 1,
                hover_color=ACCENT_HOVER if is_sel else BG_CARD_HOVER,
                text_color=WHITE if is_sel else TEXT_PRI)
            adapt = w.get('adapt_fonts')
            if adapt:
                adapt()
        except Exception:
            pass

    def _clear_selection_in_place(self):
        selected = list(self._selected_urls)
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        for url in selected:
            self._set_card_selected(url, False)
        self._update_selection_count()

    def _goto_page(self, p: int):
        if p < 1:
            return
        if p > self._page and not self._has_next:
            return
        self._page = p
        self._load_page()

    def _jump_to_page(self):
        """Jump to page number entered in the page-jump field."""
        try:
            p = int(self._page_jump_var.get().strip())
            if p >= 1 and not (p > self._page and not self._has_next):
                self._goto_page(p)
        except (ValueError, TypeError):
            pass
        self._page_jump_var.set('')

    def _select_all_on_page(self):
        """Select all videos currently displayed on the page."""
        for v in self._videos:
            url = v.get('url', '')
            if url:
                self._selected_urls.add(url)
                evidence = self._source_subtitle_evidence_for_video(v)
                if evidence:
                    self._selected_source_subtitle_evidence[url] = evidence
                self._set_card_selected(url, True)
        self._update_selection_count()

    def _rebuild_site_selector(self):
        inactive = getattr(self, '_inactive_sites', set())
        active_sites = [k for k in SITES.keys() if k not in inactive]
        if not active_sites:
            active_sites = list(SITES.keys())
            self._inactive_sites.clear()
            config.set_inactive_sites(self._inactive_sites)

        old_menu = getattr(self, '_site_menu', None)
        if old_menu:
            try:
                old_menu.pack_forget()
                old_menu.destroy()
            except Exception:
                pass

        if self._site_key not in active_sites:
            self._site_key = active_sites[0]

        self._site_menu = SiteSelectorBar(
            self._top_toolbar_row1, sites=active_sites,
            selected=self._site_key,
            command=self._on_site_change)
        self._site_menu.pack(side='left', before=self._cat_menu)

    def _hanime_filters_active(self) -> bool:
        return any(
            self._hanime_filter_state.get(key)
            for key in ('query', 'genre', 'sort', 'date', 'duration', 'tags')
        )

    def _refresh_hanime_filter_button(self):
        button = getattr(self, '_hanime_filter_btn', None)
        if button is None:
            return
        active = self._hanime_filters_active()
        try:
            import tkinter as _tk
            button.configure(
                text=(T('hanime_filter_active') if active else
                      T('hanime_filter_button')),
                fg_color=ACCENT_DIM if active else 'transparent',
                border_color=ACCENT if active else BORDER_HOVER,
                text_color=ACCENT if active else TEXT_PRI,
            )
        except _tk.TclError:
            pass

    def _sync_hanime_filter_button_visibility(self):
        box = getattr(self, '_hanime_filter_box', None)
        search_entry = getattr(self, '_search_entry', None)
        if box is None or search_entry is None:
            return
        try:
            if self._site_key == 'Hanime1':
                if not box.winfo_manager():
                    box.pack(side='left', padx=(8, 0), before=search_entry)
                self._refresh_hanime_filter_button()
            else:
                box.pack_forget()
        except Exception:
            pass

    def _reset_hanime_filter_state(self):
        self._hanime_filter_state = {
            'query': '', 'genre': '', 'sort': '', 'date': '',
            'duration': '', 'tags': (),
        }
        self._refresh_hanime_filter_button()

    def _apply_hanime_filter_state(self):
        state = self._hanime_filter_state
        self._exit_search_all_view()
        self._hide_page_heading()
        self._current_base_url = Hanime1Browser.filter_url(
            query=state.get('query', ''),
            genre=state.get('genre', ''),
            sort=state.get('sort', ''),
            date=state.get('date', ''),
            duration=state.get('duration', ''),
            tags=state.get('tags', ()),
        )
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        entry = getattr(self, '_search_entry', None)
        if entry is not None:
            try:
                entry.delete(0, 'end')
                if state.get('query'):
                    entry.insert(0, state['query'])
            except Exception:
                pass
        self._cat_var.set(T('hanime_filter_result'))
        self._refresh_hanime_filter_button()
        self._load_page()

    def _open_hanime_filters(self):
        if self._site_key != 'Hanime1':
            return
        existing = self._hanime_filter_popup
        try:
            if existing is not None and existing.winfo_exists():
                existing.focus_force()
                return
        except Exception:
            pass

        catalog = Hanime1Browser.filter_catalog()
        popup = ctk.CTkToplevel(self)
        self._hanime_filter_popup = popup
        popup.title(T('hanime_filter_title'))
        popup.geometry('900x720')
        popup.minsize(760, 560)
        popup.transient(self)
        popup.configure(fg_color=BG_DARK)
        popup.grid_columnconfigure(0, weight=1)
        popup.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(popup, fg_color=BG_CARD, corner_radius=0)
        header.grid(row=0, column=0, sticky='ew')
        ctk.CTkLabel(
            header, text=T('hanime_filter_title'), text_color=TEXT_PRI,
            font=(ui_font(), 18, 'bold')).pack(
                anchor='w', padx=22, pady=(18, 4))
        ctk.CTkLabel(
            header, text=T('hanime_filter_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 10), justify='left', wraplength=840).pack(
                anchor='w', padx=22, pady=(0, 16))

        fields = ctk.CTkFrame(
            popup, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD)
        fields.grid(row=1, column=0, padx=18, pady=(16, 6), sticky='ew')
        for column in (1, 3):
            fields.grid_columnconfigure(column, weight=1)

        any_value = T('hanime_filter_any')
        state = self._hanime_filter_state
        query_var = ctk.StringVar(
            value=state.get('query') or self._search_entry.get().strip())
        genre_var = ctk.StringVar(value=state.get('genre') or any_value)
        sort_var = ctk.StringVar(value=state.get('sort') or any_value)
        date_var = ctk.StringVar(value=state.get('date') or any_value)
        duration_var = ctk.StringVar(value=state.get('duration') or any_value)

        def add_entry(row, column, label_key, variable):
            ctk.CTkLabel(
                fields, text=T(label_key), text_color=TEXT_SEC,
                font=(ui_font(), 10, 'bold'), anchor='w').grid(
                    row=row, column=column, padx=(14, 8), pady=7,
                    sticky='w')
            entry = ctk.CTkEntry(
                fields, textvariable=variable, height=34,
                corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
                border_color=BORDER, border_width=1,
                text_color=TEXT_PRI, font=(ui_font(), 10))
            entry.grid(
                row=row, column=column + 1, padx=(0, 14), pady=7,
                sticky='ew')
            return entry

        def add_menu(row, column, label_key, variable, values):
            ctk.CTkLabel(
                fields, text=T(label_key), text_color=TEXT_SEC,
                font=(ui_font(), 10, 'bold'), anchor='w').grid(
                    row=row, column=column, padx=(14, 8), pady=7,
                    sticky='w')
            menu = ctk.CTkOptionMenu(
                fields, variable=variable, values=[any_value, *values],
                height=34, corner_radius=CONTROL_RADIUS,
                fg_color=BG_INPUT, button_color=BORDER_HOVER,
                button_hover_color=ACCENT, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD,
                dropdown_hover_color=BG_CARD_HOVER,
                dropdown_text_color=TEXT_PRI,
                font=(ui_font(), 9), dropdown_font=(ui_font(), 9))
            menu.grid(
                row=row, column=column + 1, padx=(0, 14), pady=7,
                sticky='ew')
            return menu

        query_entry = add_entry(
            0, 0, 'hanime_filter_query', query_var)
        add_menu(0, 2, 'hanime_filter_genre', genre_var,
                 list(catalog['genres']))
        add_menu(1, 0, 'hanime_filter_sort', sort_var,
                 list(catalog['sorts']))
        add_menu(1, 2, 'hanime_filter_date', date_var,
                 list(catalog['dates']))
        add_menu(2, 0, 'hanime_filter_duration', duration_var,
                 list(catalog['durations']))

        tags_card = ctk.CTkFrame(
            popup, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD)
        tags_card.grid(row=2, column=0, padx=18, pady=6, sticky='nsew')
        tags_card.grid_columnconfigure(0, weight=1)
        tags_card.grid_rowconfigure(1, weight=1)

        tags_header = ctk.CTkFrame(tags_card, fg_color='transparent')
        tags_header.grid(row=0, column=0, padx=12, pady=(10, 6), sticky='ew')
        ctk.CTkLabel(
            tags_header, text=T('hanime_filter_tags'), text_color=TEXT_PRI,
            font=(ui_font(), 12, 'bold')).pack(side='left')
        selected_count = ctk.CTkLabel(
            tags_header, text='', text_color=ACCENT,
            font=(ui_font(), 9, 'bold'))
        selected_count.pack(side='left', padx=(10, 0))
        tag_search_var = ctk.StringVar()
        ctk.CTkEntry(
            tags_header, textvariable=tag_search_var,
            placeholder_text=T('hanime_filter_tag_search'), width=260,
            height=32, corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
            border_color=BORDER, border_width=1, text_color=TEXT_PRI,
            font=(ui_font(), 10)).pack(side='right')

        tag_scroll = ctk.CTkScrollableFrame(
            tags_card, fg_color='transparent', corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        tag_scroll.grid(row=1, column=0, padx=8, pady=(0, 8), sticky='nsew')

        selected_tags = set(state.get('tags') or ())
        tag_vars = {
            tag: ctk.BooleanVar(master=popup, value=tag in selected_tags)
            for tag in catalog['tags']
        }
        group_key = {
            'features': 'st_hanime_tags_features',
            'relationships': 'st_hanime_tags_relationships',
            'roles': 'st_hanime_tags_roles',
            'characters': 'st_hanime_tags_characters',
            'appearance': 'st_hanime_tags_appearance',
            'clothing': 'st_hanime_tags_clothing',
            'locations': 'st_hanime_tags_locations',
            'themes': 'st_hanime_tags_themes',
            'acts': 'st_hanime_tags_acts',
        }
        grouped_names = {
            tag for _group, tags in HANIME1_FILTER_TAG_GROUPS for tag in tags
        }
        tag_groups = list(HANIME1_FILTER_TAG_GROUPS)
        extra_tags = tuple(
            tag for tag in catalog['tags'] if tag not in grouped_names)
        if extra_tags:
            tag_groups.append(('other', extra_tags))
        render_after = [None]

        def update_selected_count():
            count = sum(var.get() for var in tag_vars.values())
            selected_count.configure(
                text=T('hanime_filter_selected_tags', count=count))

        def render_tags(*_args):
            render_after[0] = None
            needle = tag_search_var.get().strip().casefold()
            for child in tag_scroll.winfo_children():
                child.destroy()
            for group_id, tags in tag_groups:
                visible = [
                    tag for tag in tags
                    if tag in tag_vars and
                    (not needle or needle in tag.casefold())
                ]
                if not visible:
                    continue
                group = ctk.CTkFrame(
                    tag_scroll, fg_color=BG_SECTION, corner_radius=8,
                    border_width=1, border_color=BORDER_CARD)
                group.pack(fill='x', padx=3, pady=4)
                ctk.CTkLabel(
                    group,
                    text=(T(group_key[group_id]) if group_id in group_key
                          else T('hanime_filter_other_tags')),
                    text_color=TEXT_SEC,
                    font=(ui_font(), 10, 'bold')).pack(
                        anchor='w', padx=10, pady=(8, 4))
                grid = ctk.CTkFrame(group, fg_color='transparent')
                grid.pack(fill='x', padx=8, pady=(0, 8))
                for column in range(3):
                    grid.grid_columnconfigure(column, weight=1)
                for index, tag in enumerate(visible):
                    ctk.CTkCheckBox(
                        grid, text=tag, variable=tag_vars[tag],
                        height=26, checkbox_width=17, checkbox_height=17,
                        corner_radius=4, border_width=1,
                        fg_color=ACCENT, hover_color=ACCENT_HOVER,
                        border_color=BORDER_HOVER, checkmark_color=WHITE,
                        text_color=TEXT_SEC, font=(ui_font(), 9),
                        command=update_selected_count).grid(
                            row=index // 3, column=index % 3, sticky='w',
                            padx=6, pady=2)

        def schedule_render(*_args):
            if render_after[0] is not None:
                try:
                    popup.after_cancel(render_after[0])
                except Exception:
                    pass
            render_after[0] = popup.after(120, render_tags)

        tag_search_var.trace_add('write', schedule_render)
        render_tags()
        update_selected_count()

        footer = ctk.CTkFrame(popup, fg_color=BG_CARD, corner_radius=0)
        footer.grid(row=3, column=0, sticky='ew')

        def close_popup():
            try:
                popup.destroy()
            except Exception:
                pass
            self._hanime_filter_popup = None

        def clear_form():
            query_var.set('')
            genre_var.set(any_value)
            sort_var.set(any_value)
            date_var.set(any_value)
            duration_var.set(any_value)
            tag_search_var.set('')
            for variable in tag_vars.values():
                variable.set(False)
            update_selected_count()

        def selected_value(variable):
            value = variable.get().strip()
            return '' if value == any_value else value

        def apply_filter():
            self._hanime_filter_state = {
                'query': query_var.get().strip(),
                'genre': selected_value(genre_var),
                'sort': selected_value(sort_var),
                'date': selected_value(date_var),
                'duration': selected_value(duration_var),
                'tags': tuple(
                    tag for tag, variable in tag_vars.items()
                    if variable.get()),
            }
            close_popup()
            self._apply_hanime_filter_state()

        ctk.CTkButton(
            footer, text=T('hanime_filter_apply'), width=116, height=38,
            corner_radius=CONTROL_RADIUS, fg_color=ACCENT,
            hover_color=ACCENT_HOVER, text_color=WHITE,
            font=(ui_font(), 10, 'bold'), command=apply_filter).pack(
                side='right', padx=(8, 18), pady=12)
        ctk.CTkButton(
            footer, text=T('hanime_filter_reset'), width=92, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            font=(ui_font(), 10), command=clear_form).pack(
                side='right', pady=12)
        ctk.CTkButton(
            footer, text=T('st_calendar_cancel'), width=92, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            font=(ui_font(), 10), command=close_popup).pack(
                side='right', padx=(0, 8), pady=12)

        popup.protocol('WM_DELETE_WINDOW', close_popup)
        query_entry.focus_set()
        popup.update_idletasks()
        x = self.winfo_rootx() + max(
            0, (self.winfo_width() - popup.winfo_width()) // 2)
        y = self.winfo_rooty() + max(
            0, (self.winfo_height() - popup.winfo_height()) // 3)
        popup.geometry(f'+{x}+{y}')

    def _on_site_change(self, val):
        self._site_key = val
        if getattr(self, '_tab_keys', ['browse'])[getattr(self, '_active_tab_idx', 0)] != 'browse':
            self._select_tab('browse')
        if getattr(self, '_browse_mode', 'grid') != 'grid':
            self._set_browse_mode('grid')
        self._active_tag_slug = None
        self._active_tag_url = None
        self._entity_prev_base_url = ''
        self._entity_prev_cat = ''
        self._entity_prev_from_preview = False
        self._entity_prev_preview_video = None
        self._entity_search_pending = False
        self._entity_candidates = []
        self._entity_site_key = ''
        self._exit_search_all_view()
        self._hide_page_heading()
        if hasattr(self, '_reset_hanime_filter_state'):
            self._reset_hanime_filter_state()
            self._sync_hanime_filter_button_visibility()
        self._categories.clear()
        self._cached_sidebar_cats = None
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._rebuild_sidebar()
        self._load_categories()

    def _on_cat_change(self, val):
        idx = next((i for i, c in enumerate(self._categories)
                    if c['name'] == val), -1)
        if idx < 0:
            return
        if getattr(self, '_tab_keys', ['browse'])[getattr(self, '_active_tab_idx', 0)] != 'browse':
            self._select_tab('browse')
        if getattr(self, '_browse_mode', 'grid') != 'grid':
            self._set_browse_mode('grid')
        if self._site_key == 'Hanime1':
            self._reset_hanime_filter_state()
        self._active_tag_slug = None
        self._active_tag_url = None
        self._entity_prev_base_url = ''
        self._entity_prev_cat = ''
        self._entity_prev_from_preview = False
        self._entity_prev_preview_video = None
        self._entity_search_pending = False
        self._entity_candidates = []
        self._entity_site_key = ''
        self._exit_search_all_view()
        self._hide_page_heading()
        self._current_base_url = self._categories[idx]['url']
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._rebuild_sidebar()
        self._load_page()

    def _exit_search_all_view(self):
        """Leave the multi-site search result view (used when the user navigates
        to a category / tag / entity page so it never lingers)."""
        self._search_all_active = False
        self._search_all_query = ''
        self._hide_page_heading()

    def _toggle_search_all(self):
        self._search_all_mode = not self._search_all_mode
        if not self._search_all_mode:
            self._exit_search_all_view()
        self._update_search_all_indicator()

    def _update_search_all_indicator(self):
        """Sync the compass icon color to the search-all state and hover status."""
        lbl = getattr(self, '_compass_lbl', None)
        if lbl is not None:
            try:
                is_hovered = getattr(self, '_compass_hovered', False)
                if self._search_all_mode:
                    icon = (getattr(self, '_compass_icon_active_hover', None) or getattr(self, '_compass_icon_active', None)
                            if is_hovered else getattr(self, '_compass_icon_active', None))
                else:
                    icon = (getattr(self, '_compass_icon_hover', None)
                            if is_hovered else getattr(self, '_compass_icon', None))
                if icon is not None:
                    lbl.configure(image=icon)
            except Exception:
                pass

    def _on_search(self):
        q = (self._search_entry.get() if hasattr(self, '_search_entry') and self._search_entry else (self._search_var.get() if hasattr(self, '_search_var') else '')).strip()
        if not q:
            return
        if getattr(self, '_tab_keys', ['browse'])[getattr(self, '_active_tab_idx', 0)] != 'browse':
            self._select_tab('browse')
        if getattr(self, '_browse_mode', 'grid') != 'grid':
            self._set_browse_mode('grid')
        from urllib.parse import quote
        self._entity_prev_base_url = ''
        self._entity_prev_cat = ''
        self._entity_prev_from_preview = False
        self._entity_prev_preview_video = None
        self._entity_search_pending = False
        self._entity_candidates = []
        self._entity_site_key = ''
        self._hide_page_heading()
        if self._search_all_mode:
            # Search From All: query every site at once and merge results.
            self._search_all_active = True
            self._search_all_query = q
            self._current_base_url = ''
            self._show_search_all_heading(q)
        else:
            self._search_all_active = False
            self._search_all_query = ''
            if self._site_key == 'JableTV':
                # JableTV only serves search results from the raw path form
                # (/search/<name>/); the ?q= form returns an empty grid.
                self._current_base_url = f'https://jable.tv/search/{q}/'
            elif self._site_key == 'SupJav':
                self._current_base_url = SupJavBrowser.search_url(q, lang=T('supjav_lang'))
            elif self._site_key == 'HanimeTV':
                self._current_base_url = HanimeTVBrowser.search_url(q)
            elif self._site_key == 'Hanime1':
                self._hanime_filter_state['query'] = q
                self._apply_hanime_filter_state()
                return
            elif self._site_key == 'TnaFlix':
                self._current_base_url = TnaFlixBrowser.search_url(q)
            else:
                lang = T('missav_lang')
                eq = quote(q, safe='')
                if lang:
                    self._current_base_url = f'https://missav.ai/{lang}/search/{eq}'
                else:
                    self._current_base_url = f'https://missav.ai/search/{eq}'
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._load_page()

    # ── Entity pages (actress / director / studio / tag) ────────────────
    _ENTITY_LABELS = {
        'actress': 'Actress',
        'director': 'Director',
        'studio': 'Studio',
        'tag': 'Tag',
    }
    _ENTITY_NAME_KEYS = {
        'actress': ('actress', 'actresses', 'model', 'models', 'cast'),
        'director': ('director', 'directors'),
        'studio': ('studio', 'maker', 'publisher', 'production'),
        'tag': ('tags', 'categories', 'keywords'),
    }

    def _tag_slug_for_name(self, name):
        """Find the JableTV sidebar slug for a tag name, if it is a known tag."""
        name = (name or '').strip().lower()
        if not name:
            return ''
        try:
            from M3U8Sites.SiteJableTV import JableTVBrowser
            for _group, tags in JableTVBrowser.SIDEBAR_TAGS.items():
                for tag_name, slug in tags:
                    if tag_name.lower() == name or slug.lower() == name:
                        return slug
        except Exception:
            pass
        return ''

    def _site_search_url(self, query, site_key=None):
        """Build a search listing URL for a site (defaults to the current site)."""
        site_key = site_key or self._site_key
        query = (query or '').strip()
        if not query:
            return ''
        from urllib.parse import quote
        if site_key == 'JableTV':
            # jable.tv only serves search results for a raw (unencoded) path.
            return f'https://jable.tv/search/{query}/'
        if site_key == 'SupJav':
            return SupJavBrowser.search_url(query, lang=T('supjav_lang'))
        if site_key == 'HanimeTV':
            return HanimeTVBrowser.search_url(query)
        if site_key == 'Hanime1':
            return Hanime1Browser.search_url(query)
        if site_key == 'TnaFlix':
            return TnaFlixBrowser.search_url(query)
        lang = T('missav_lang')
        q = quote(query, safe='')
        return f'https://missav.ai/{lang}/search/{q}' if lang else f'https://missav.ai/search/{q}'

    def _entity_listing_url(self, kind, name):
        """Build a browse URL that lists everything for an actress / director /
        studio / tag. Dedicated listing pages are unreliable across sites, so we
        run a quick search over the database by name and show only those titles."""
        from urllib.parse import quote
        name = (name or '').strip()
        if not name:
            return ''
        q = quote(name, safe='')
        if self._site_key == 'JableTV':
            if kind == 'tag':
                slug = self._tag_slug_for_name(name)
                if slug:
                    return JableTVBrowser.tag_url(slug)
            return self._site_search_url(name)
        if self._site_key == 'MissAV':
            if kind == 'tag':
                return f'https://missav.ai/tags/{q}'
            return self._site_search_url(name)
        if self._site_key == 'TnaFlix':
            return TnaFlixBrowser.search_url(name)
        return self._site_search_url(name)

    def _update_heading_star_state(self, is_starred: bool):
        star_btn = getattr(self, '_page_heading_star', None)
        if not star_btn:
            return
        try:
            if is_starred:
                star_btn.configure(text='★', text_color='#f59e0b')
            else:
                star_btn.configure(text='☆', text_color=TEXT_SEC)
        except Exception:
            pass

    def _toggle_current_entity_star(self):
        ent = getattr(self, '_current_page_entity', None)
        if not ent:
            return
        name = ent.get('name', '')
        kind = ent.get('kind', 'tag')
        if not name:
            return
        is_fav = config.toggle_favorite_tag(name, kind)
        update_fn = getattr(self, '_update_heading_star_state', None)
        if update_fn:
            update_fn(is_fav)
        if hasattr(self, '_status_lbl') and self._status_lbl:
            tag_msg = f'★ Added "{name}" to Favorites' if is_fav else f'Removed "{name}" from Favorites'
            self._status_lbl.configure(text=tag_msg)

    def _show_page_heading(self, kind, name):
        self._current_page_entity = {'kind': kind, 'name': name}
        hdr = getattr(self, '_page_heading', None)
        if hdr is None:
            return
        prefix = self._ENTITY_LABELS.get(kind, '')
        text = f'{prefix}: {name}' if prefix else name
        self._entity_heading_base_text = text
        if hasattr(self, '_refresh_entity_heading'):
            self._refresh_entity_heading()
        try:
            if hasattr(self, '_page_heading_close'):
                self._page_heading_close.pack(side='left', padx=(0, 2), pady=2)
            if hasattr(self, '_page_heading_star'):
                is_fav = config.is_tag_favorite(name, kind)
                self._update_heading_star_state(is_fav)
                self._page_heading_star.pack(side='left', padx=(0, 2), pady=2)
            if hasattr(self, '_page_heading_refresh'):
                self._page_heading_refresh.pack(side='left', padx=(0, 6), pady=2)
            if hasattr(self, '_page_heading_lbl'):
                self._page_heading_lbl.pack(side='left', padx=(0, 4), pady=2)
            if hasattr(self, '_page_heading_sep'):
                self._page_heading_sep.pack(side='left', padx=(2, 6), pady=2)
        except Exception:
            pass
        try:
            status_lbl = getattr(self, '_status_lbl', None)
            if status_lbl and status_lbl.winfo_ismapped():
                hdr.pack(side='left', padx=(10, 4), before=status_lbl)
            else:
                hdr.pack(side='left', padx=(10, 4))
        except (tk.TclError, Exception):
            try:
                hdr.pack(side='left', padx=(10, 4))
            except Exception:
                pass

    def _refresh_current_page(self):
        """Reload the current entity, search results, or browse grid page to fetch latest uploaded videos."""
        self._load_page()
        if hasattr(self, '_status_lbl') and self._status_lbl:
            self._status_lbl.configure(text=T('loading_browse'))

    def _show_search_all_heading(self, query):
        """Banner above the merged Search From All results."""
        self._current_page_entity = None
        hdr = getattr(self, '_page_heading', None)
        if hdr is None:
            return
        self._entity_heading_base_text = f'{T("search_all_title")}: {query}'
        self._refresh_entity_heading()
        try:
            if hasattr(self, '_page_heading_close'):
                self._page_heading_close.pack_forget()
            if hasattr(self, '_page_heading_star'):
                self._page_heading_star.pack_forget()
            if hasattr(self, '_page_heading_refresh'):
                self._page_heading_refresh.pack(side='left', padx=(0, 6), pady=2)
            if hasattr(self, '_page_heading_lbl'):
                self._page_heading_lbl.pack(side='left', padx=(0, 4), pady=2)
            if hasattr(self, '_page_heading_sep'):
                self._page_heading_sep.pack(side='left', padx=(2, 6), pady=2)
        except Exception:
            pass
        try:
            status_lbl = getattr(self, '_status_lbl', None)
            if status_lbl and status_lbl.winfo_ismapped():
                hdr.pack(side='left', padx=(10, 4), before=status_lbl)
            else:
                hdr.pack(side='left', padx=(10, 4))
        except (tk.TclError, Exception):
            try:
                hdr.pack(side='left', padx=(10, 4))
            except Exception:
                pass

    def _refresh_entity_heading(self):
        """Re-render the heading label, appending the source site when the
        entity's videos come from a site other than the one being browsed."""
        text = getattr(self, '_entity_heading_base_text', '') or ''
        site = getattr(self, '_entity_site_key', '') or self._site_key
        if site and site != self._site_key:
            text = f'{text} · {site}'
        try:
            self._page_heading_lbl.configure(text=f'{text}')
        except Exception:
            pass

    def _hide_page_heading(self):
        self._active_entity = None
        hdr = getattr(self, '_page_heading', None)
        if hdr is None:
            return
        try:
            hdr.pack_forget()
        except (tk.TclError, Exception):
            pass

    def _open_entity_page(self, kind, name, url=''):
        """Open a 'second page' in the browse grid showing all videos related to
        an actress / director / studio / tag. The heading bar is titled with the
        entity name."""
        # Remember the video player page when the entity is opened from a preview,
        # so the back button returns the user to the exact player they came from.
        if getattr(self, '_browse_mode', 'grid') == 'preview':
            self._entity_prev_from_preview = True
            self._entity_prev_preview_video = dict(self._preview_video or {})
        else:
            self._entity_prev_from_preview = False
            self._entity_prev_preview_video = None
        if getattr(self, '_tab_keys', ['browse'])[getattr(self, '_active_tab_idx', 0)] != 'browse':
            self._select_tab('browse')
        if getattr(self, '_browse_mode', 'grid') != 'grid':
            self._set_browse_mode('grid')
        name = (name or '').strip()
        if not name and not url:
            return
        if not url:
            url = self._entity_listing_url(kind, name)
        if not url:
            return
        if not getattr(self, '_entity_prev_base_url', None):
            self._entity_prev_base_url = self._current_base_url
            try:
                self._entity_prev_cat = self._cat_var.get()
            except Exception:
                self._entity_prev_cat = ''
        if kind == 'tag':
            self._active_tag_slug = self._tag_slug_for_name(name) or None
            self._active_tag_url = url
        else:
            self._active_tag_slug = None
            self._active_tag_url = None
        self._active_entity = {'kind': kind, 'name': name, 'url': url}

        # If Search from All is active, search across all sites simultaneously
        if getattr(self, '_search_all_mode', False) and name:
            self._search_all_active = True
            self._search_all_query = name
            self._page = 1
            self._last_loaded_page = 1
            self._has_next = True
            self._browse_blocked = False
            self._browse_empty_message = ''
            self._selected_urls.clear()
            self._selected_source_subtitle_evidence.clear()
            self._update_selection_count()
            self._show_search_all_heading(name)
            self._rebuild_sidebar()
            self._load_page()
            return

        # Otherwise, restrict to the user's selected site
        order = [self._site_key]
        candidates = []

        def _add(url, site):
            if url and site and (url, site) not in candidates:
                candidates.append((url, site))

        if url:
            _add(url, self._site_key)
        if name:
            for site in order:
                _add(self._site_search_url(name, site), site)
            for alt in self._entity_alt_names(kind):
                alt = (alt or '').strip()
                if not alt or alt == name:
                    continue
                for site in order:
                    _add(self._site_search_url(alt, site), site)
        if not candidates:
            return
        self._exit_search_all_view()
        self._entity_candidates = candidates
        self._entity_search_pending = False
        self._current_base_url = candidates[0][0]
        self._entity_site_key = candidates[0][1]
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._show_page_heading(kind, name)
        self._rebuild_sidebar()
        self._load_page()

    def _entity_alt_names(self, kind):
        """Other name spellings for the same entity, collected from the preview
        metadata (used to retry a search that otherwise comes back empty)."""
        keys = self._ENTITY_NAME_KEYS.get(kind, ('actress', 'actresses', 'model', 'models', 'cast'))
        return self._preview_list(*keys)

    def _close_entity_page(self):
        """Close the entity page and return to where the user came from: the
        previous category listing, or the video player if the entity page was
        opened from a preview."""
        prev = getattr(self, '_entity_prev_base_url', '')
        prev_cat = getattr(self, '_entity_prev_cat', '')
        came_from_preview = getattr(self, '_entity_prev_from_preview', False)
        prev_video = getattr(self, '_entity_prev_preview_video', None)
        self._entity_prev_from_preview = False
        self._entity_prev_preview_video = None
        self._entity_search_pending = False
        self._exit_search_all_view()

        # Return to the video player page the user was on before opening the entity page.
        if came_from_preview and isinstance(prev_video, dict) and prev_video.get('url'):
            self._preview_stack = [dict(prev_video)]
            self._open_preview(prev_video, is_back_nav=True)
            return

        self._entity_prev_base_url = ''
        self._entity_prev_cat = ''
        self._entity_candidates = []
        self._entity_site_key = ''
        self._active_tag_slug = None
        self._active_tag_url = None
        self._hide_page_heading()
        if prev and prev != self._current_base_url:
            self._current_base_url = prev
            self._page = 1
            self._last_loaded_page = 1
            self._has_next = True
            self._browse_blocked = False
            self._browse_empty_message = ''
            self._selected_urls.clear()
            self._selected_source_subtitle_evidence.clear()
            self._update_selection_count()
            if prev_cat:
                try:
                    self._cat_var.set(prev_cat)
                except Exception:
                    pass
            self._load_page()

    def _on_tag_click(self, url: str, name: str, slug: str = ''):
        self._open_entity_page('tag', name, url)

    # ── Sidebar ──────────────────────────────────────────────────────
    def _rebuild_sidebar(self):
        for w in self._sidebar.winfo_children():
            w.destroy()

        # Sidebar Title Header
        title_box = ctk.CTkFrame(self._sidebar, fg_color='transparent')
        title_box.pack(fill='x', padx=12, pady=(12, 8))
        if getattr(self, '_tag_icon', None):
            ctk.CTkLabel(title_box, text="", image=self._tag_icon, width=20, height=20).pack(side='left', padx=(0, 6))
            ctk.CTkLabel(title_box, text=T('sidebar_title'),
                         text_color=ACCENT,
                         font=(ui_font(), 13, 'bold')).pack(side='left')
        else:
            ctk.CTkLabel(title_box, text=f"🏷  {T('sidebar_title')}",
                         text_color=ACCENT,
                         font=(ui_font(), 13, 'bold')).pack(anchor='w')

        # Subtle divider
        ctk.CTkFrame(self._sidebar, height=1,
                     fg_color=BORDER).pack(fill='x', padx=8, pady=(0, 8))

        # JableTV has a rich tag taxonomy; MissAV / SupJav have none, so offer
        # their categories as sidebar filters instead of an empty panel.
        # Each entry is (display_name, url, slug_or_''); an empty slug means the
        # button navigates to a category/page, otherwise it opens a tag page.
        # All groups start collapsed; they only expand when the header is toggled.
        if self._site_key == 'JableTV':
            tags_by_group = {
                T('sidebar_popular_tags'): [
                    (en_name, JableTVBrowser.tag_url(slug), slug)
                    for en_name, slug in JABLE_EN_TAG_GROUPS
                ]
            }
            for group_name, tag_list in JableTVBrowser.SIDEBAR_TAGS.items():
                tags_by_group[group_name] = [
                    (site_i18n.loc(site_i18n.TAGS, slug, name),
                     JableTVBrowser.tag_url(slug),
                     slug)
                    for name, slug in tag_list
                ]
        elif self._site_key == 'TnaFlix':
            tags_by_group = {}
            for group_name, tag_list in getattr(TnaFlixBrowser, 'SIDEBAR_TAG_GROUPS', {}).items():
                tags_by_group[group_name] = [(name, url, '') for name, url in tag_list]
        elif self._site_key == 'MissAV':
            tags_by_group = {}
            for nav_label, nav_items in MISS_AV_HEADER_NAV:
                tags_by_group[nav_label] = [(name, url, '') for name, url in nav_items]
            cached = getattr(self, '_cached_sidebar_cats', None)
            if cached is not None:
                tags_by_group[T('sidebar_categories')] = [(c['name'], c['url'], '') for c in cached]
            else:
                tags_by_group[T('sidebar_categories')] = []
                _site_key_for_bg = self._site_key
                _lang_for_bg = T('missav_lang')
                _my_gen = self._build_gen
                def _fetch_sidebar_cats_bg(_sk=_site_key_for_bg, _lang=_lang_for_bg):
                    try:
                        cats = SITES[_sk]['browser'].fetch_categories(lang=_lang)
                    except Exception:
                        cats = []
                    def _apply():
                        if self._is_closing or _my_gen != self._build_gen:
                            return
                        self._cached_sidebar_cats = cats
                        self._rebuild_sidebar()
                    self._ui(_apply, gen=_my_gen)
                threading.Thread(target=_fetch_sidebar_cats_bg, daemon=True).start()
        else:
            tags_by_group = {}
            cached = getattr(self, '_cached_sidebar_cats', None)
            if cached is not None:
                tags_by_group[T('sidebar_categories')] = [(c['name'], c['url'], '') for c in cached]
            else:
                tags_by_group[T('sidebar_categories')] = []
                _site_key_for_bg = self._site_key
                _lang_for_bg = T('supjav_lang')
                _my_gen = self._build_gen
                def _fetch_sidebar_cats_bg(_sk=_site_key_for_bg, _lang=_lang_for_bg):
                    try:
                        cats = SITES[_sk]['browser'].fetch_categories(lang=_lang)
                    except TypeError:
                        try:
                            cats = SITES[_sk]['browser'].fetch_categories()
                        except Exception:
                            cats = []
                    except Exception:
                        cats = []
                    def _apply():
                        if self._is_closing or _my_gen != self._build_gen:
                            return
                        self._cached_sidebar_cats = cats
                        self._rebuild_sidebar()
                    self._ui(_apply, gen=_my_gen)
                threading.Thread(target=_fetch_sidebar_cats_bg, daemon=True).start()

        self._rebuild_sidebar_tags(tags_by_group)

    def _rebuild_sidebar_tags(self, tags_by_group):
        lookup_tag_groups = self._site_key == 'JableTV'
        for group_name, tag_list in tags_by_group.items():
            if not tag_list:
                continue
            expanded = self._sidebar_expanded.get(group_name, False)
            display_group_name = (site_i18n.loc(site_i18n.TAG_GROUPS, group_name, group_name)
                                  if lookup_tag_groups else group_name)

            # Sleek Group Header Card Button
            arrow = '▾' if expanded else '▸'
            hdr = ctk.CTkButton(
                self._sidebar,
                text=f'{arrow}  {display_group_name}  ({len(tag_list)})',
                fg_color=BG_CARD if expanded else 'transparent',
                hover_color=BG_CARD_HOVER,
                text_color=ACCENT if expanded else TEXT_PRI,
                anchor='w',
                font=(ui_font(), 11, 'bold' if expanded else 'normal'),
                height=32, corner_radius=CONTROL_RADIUS,
                border_width=1 if expanded else 0,
                border_color=BORDER if expanded else BORDER,
                command=lambda g=group_name: self._toggle_group(g))
            hdr.pack(fill='x', padx=6, pady=2)

            if expanded:
                for display_name, item_url, slug in tag_list:
                    if slug:
                        is_active = (
                            getattr(self, '_active_tag_slug', None) == slug or
                            getattr(self, '_active_tag_url', None) == item_url
                        )
                    else:
                        is_active = (
                            (self._current_base_url or '').rstrip('/') ==
                            item_url.rstrip('/')
                        )
                    btn = ctk.CTkButton(
                        self._sidebar, text=f"•  {display_name}",
                        fg_color='transparent',
                        hover_color=ACCENT_DIM,
                        text_color=ACCENT if is_active else TEXT_SEC,
                        anchor='w',
                        font=(ui_font(), 10, 'bold' if is_active else 'normal'),
                        height=26, corner_radius=6,
                        command=lambda u=item_url, n=display_name, s=slug: (
                            self._on_tag_click(u, n, s) if s
                            else self._on_sidebar_cat_click(u, n)))
                    btn.pack(fill='x', padx=(16, 6), pady=1)

    def _on_sidebar_cat_click(self, url: str, name: str):
        """Navigate to a category straight from the sidebar (used by sites that
        have categories but no tag taxonomy, e.g. MissAV / SupJav)."""
        if name:
            idx = next((i for i, c in enumerate(self._categories)
                        if c['name'] == name), -1)
            if idx >= 0:
                self._on_cat_change(name)
                return
        if getattr(self, '_tab_keys', ['browse'])[getattr(self, '_active_tab_idx', 0)] != 'browse':
            self._select_tab('browse')
        if getattr(self, '_browse_mode', 'grid') != 'grid':
            self._set_browse_mode('grid')
        self._active_tag_slug = None
        self._active_tag_url = None
        self._entity_prev_base_url = ''
        self._entity_prev_cat = ''
        self._entity_search_pending = False
        self._entity_candidates = []
        self._entity_site_key = ''
        self._exit_search_all_view()
        self._hide_page_heading()
        self._current_base_url = url
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        try:
            if name and self._cat_menu.cget('values'):
                self._cat_var.set(name)
        except Exception:
            pass
        self._rebuild_sidebar()
        self._load_page()

    def _toggle_group(self, group: str):
        was_expanded = self._sidebar_expanded.get(group, False)
        if was_expanded:
            self._sidebar_expanded[group] = False
        else:
            self._sidebar_expanded.clear()
            self._sidebar_expanded[group] = True
        self._rebuild_sidebar()

    # ── Clipboard monitor (main-thread safe) ─────────────────────────
    def _clipboard_poll(self):
        if self._is_closing:
            return
        if self._rebuilding:
            try:
                self.after(800, self._clipboard_poll)
            except tk.TclError:
                pass
            return
        try:
            clp = self.clipboard_get()
            if clp != self._clp_text:
                self._clp_text = clp
                for m in re.finditer(r'https?://\S+', clp):
                    url = m.group(0).rstrip('.,;)\'"')
                    if len(url) > 2048:      # no real video URL is this long; bounds validation cost
                        continue
                    if M3U8Sites.VaildateUrl(url):
                        existing = {i.url for i in self._dlmgr.get_items()}
                        if url not in existing:
                            self._dlmgr.add_item(url)
                            print(f'[剪貼簿] {url}')
        except (tk.TclError, Exception):
            pass
        finally:
            if not self._is_closing:
                try:
                    self.after(800, self._clipboard_poll)
                except tk.TclError:
                    pass

    # ── Close ────────────────────────────────────────────────────────
    def _on_close(self):
        if self._is_closing:
            return
        if self._close_dlg is not None:
            try:
                self._close_dlg.lift()
                self._close_dlg.focus_force()
            except Exception:
                pass
            return
        if self._dlmgr.inflight_count > 0:
            self._show_close_dialog()
            return
        self._do_close_quit()

    def _show_close_dialog(self):
        if self._close_dlg is not None:
            return
        downloads = self._dlmgr.active_count + self._dlmgr.pending_count
        subtitles = (
            self._dlmgr.subtitle_active_count
            + self._dlmgr.subtitle_pending_count)
        try:
            tray_supported = (
                importlib.util.find_spec('pystray') is not None)
        except Exception:
            tray_supported = False

        dlg = ctk.CTkToplevel(self)
        try:
            dlg.overrideredirect(True)
            # Call the base-class resizable: CTkToplevel.resizable() re-runs
            # _windows_set_titlebar_color on Windows, which withdraws the
            # window again and can leave it stuck hidden.
            tk.Toplevel.resizable(dlg, False, False)
        except Exception:
            pass
        w, h = 540, 260
        try:
            self.update_idletasks()
            pw = self.winfo_width()
            ph = self.winfo_height()
            px = self.winfo_rootx()
            py = self.winfo_rooty()
            x = max(0, px + (pw - w) // 2)
            y = max(0, py + (ph - h) // 2)
            dlg.geometry(f'{w}x{h}+{x}+{y}')
        except Exception:
            dlg.geometry(f'{w}x{h}')
        dlg.transient(self)
        dlg.configure(fg_color=BG_DARK)

        def _stay():
            self._close_dialog_done()

        def _quit_resume():
            self._close_dialog_done()
            self._do_close_quit()

        def _background():
            self._close_dialog_done()
            self._go_background()

        dlg.bind('<Escape>', lambda e: _stay(), add='+')

        # Outer card container with clean boundary
        container = ctk.CTkFrame(
            dlg, fg_color=BG_DARK, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD
        )
        container.pack(fill='both', expand=True)

        # ── In-Popup Header Bar with Logo, Title & Close Button ────────
        header_bar = ctk.CTkFrame(
            container, fg_color=BG_CARD, height=46, corner_radius=0
        )
        header_bar.pack(fill='x')
        header_bar.pack_propagate(False)

        header_left = ctk.CTkFrame(header_bar, fg_color='transparent')
        header_left.pack(side='left', padx=14, pady=8)

        # Load Logo
        logo_img = getattr(self, '_brand_logo_img', None)
        if not logo_img:
            logo_png_p = _resolve_resource_path('logo.png')
            if not os.path.exists(logo_png_p):
                logo_png_p = _resolve_resource_path(os.path.join('img', 'logo.png'))
            if not os.path.exists(logo_png_p):
                logo_png_p = _resolve_resource_path(os.path.join('img', 'favicon-256x256.png'))
            if os.path.exists(logo_png_p):
                try:
                    logo_pil = Image.open(logo_png_p)
                    logo_img = ctk.CTkImage(light_image=logo_pil, dark_image=logo_pil, size=(24, 24))
                except Exception:
                    logo_img = None

        if logo_img:
            logo_lbl = ctk.CTkLabel(header_left, image=logo_img, text='')
            logo_lbl.pack(side='left', padx=(0, 8))
        else:
            logo_lbl = None

        title_lbl = ctk.CTkLabel(
            header_left, text=T('close_dlg_title'),
            text_color=TEXT_PRI, font=(ui_font(), 13, 'bold')
        )
        title_lbl.pack(side='left')

        close_btn = ctk.CTkButton(
            header_bar, text='✕', width=30, height=30,
            corner_radius=15, fg_color='transparent',
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            font=(ui_font(), 13, 'bold'),
            command=_stay
        )
        close_btn.pack(side='right', padx=10, pady=8)

        # Draggable header bar for frameless popup
        def _start_drag(event):
            dlg._drag_start_x = event.x_root - dlg.winfo_x()
            dlg._drag_start_y = event.y_root - dlg.winfo_y()

        def _do_drag(event):
            x = event.x_root - getattr(dlg, '_drag_start_x', 0)
            y = event.y_root - getattr(dlg, '_drag_start_y', 0)
            dlg.geometry(f"+{x}+{y}")

        drag_widgets = [header_bar, header_left, title_lbl]
        if logo_lbl:
            drag_widgets.append(logo_lbl)
        for w_item in drag_widgets:
            w_item.bind('<Button-1>', _start_drag, add='+')
            w_item.bind('<B1-Motion>', _do_drag, add='+')

        # Dialog body
        body = ctk.CTkFrame(container, fg_color='transparent')
        body.pack(fill='both', expand=True, padx=20, pady=(14, 16))

        ctk.CTkLabel(
            body, text=T(
                'close_dlg_body', downloads=downloads,
                subtitles=subtitles),
            font=(ui_font(), 12), text_color=TEXT_SEC, anchor='w',
            justify='left', wraplength=490
        ).pack(fill='x', pady=(0, 16))

        btns = ctk.CTkFrame(body, fg_color='transparent')
        btns.pack(fill='x')

        action_row = ctk.CTkFrame(btns, fg_color='transparent')
        action_row.pack(fill='x', pady=(0, 8))
        action_row.grid_columnconfigure(0, weight=1)
        action_row.grid_columnconfigure(1, weight=1)

        stay_btn = ctk.CTkButton(
            action_row, text=T('close_dlg_stay'), height=38,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=WHITE,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 12, 'bold'), command=_stay
        )
        stay_btn.grid(row=0, column=0, sticky='ew', padx=(0, 5))

        quit_resume_btn = ctk.CTkButton(
            action_row, text=T('close_dlg_cancel_resume'), height=38,
            fg_color='transparent', border_width=1, border_color=ERROR_C,
            hover_color=ERROR_DIM, text_color=ERROR_C,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 11, 'bold'), command=_quit_resume
        )
        quit_resume_btn.grid(row=0, column=1, sticky='ew', padx=(5, 0))

        bg_btn = ctk.CTkButton(
            btns, text=T('close_dlg_background'), height=36,
            fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 12), command=_background)
        bg_btn.pack(fill='x', pady=(0, 4))
        if not tray_supported:
            bg_btn.configure(state='disabled')
            ctk.CTkLabel(
                body, text=T('close_dlg_background_unavailable'),
                font=(ui_font(), 11), text_color=TEXT_DIM, anchor='w',
                justify='left', wraplength=490
            ).pack(fill='x', pady=(4, 0))

        self._close_dlg = dlg
        try:
            # CTkToplevel hides itself while it applies the Windows titlebar
            # colour, so re-show it explicitly before grabbing input.
            dlg.deiconify()
            dlg.update_idletasks()
            dlg.attributes('-topmost', True)
            dlg.lift()
            dlg.focus_force()
            dlg.grab_set()
        except Exception:
            pass
        try:
            dlg.after(1500, lambda: (
                dlg.winfo_exists() and dlg.attributes('-topmost', False)))
        except Exception:
            pass

    def _close_dialog_done(self):
        dlg = self._close_dlg
        self._close_dlg = None
        if dlg is not None:
            try:
                dlg.grab_release()
            except Exception:
                pass
            try:
                dlg.destroy()
            except Exception:
                pass

    def _do_close_quit(self):
        if self._is_closing:
            return
        self._is_closing = True
        self._close_dialog_done()
        if self._dl_drain_id:
            try:
                self.after_cancel(self._dl_drain_id)
            except Exception:
                pass
            self._dl_drain_id = None
        try:
            self._thumb_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            if hasattr(self, '_dur_executor') and self._dur_executor:
                self._dur_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            self._dlmgr.mark_inflight_for_resume()
        except Exception:
            pass
        try:
            self._dlmgr.save_csv(CSV_PATH)
        except Exception:
            pass
        try:
            self._dlmgr.cancel_all(cleanup=False)
        except Exception:
            pass
        self._stop_tray()
        try:
            self.destroy()
        except Exception:
            pass

    def _go_background(self):
        if self._is_closing:
            return
        self._ensure_tray()
        self._window_hidden = True
        try:
            fs_win = getattr(self, '_fs_win', None)
            if fs_win is not None and getattr(self, '_exit_fullscreen_player', None):
                self._exit_fullscreen_player()
        except Exception:
            pass
        try:
            self.withdraw()
        except Exception:
            pass
        self._arm_background_poll()

    def _restore_from_tray(self):
        if self._is_closing:
            return
        self._window_hidden = False
        self._cancel_background_poll()
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _arm_background_poll(self):
        self._cancel_background_poll()
        try:
            self._background_poll_id = self.after(
                2000, self._poll_background)
        except tk.TclError:
            self._background_poll_id = None

    def _cancel_background_poll(self):
        pid = self._background_poll_id
        if pid:
            try:
                self.after_cancel(pid)
            except Exception:
                pass
            self._background_poll_id = None

    def _poll_background(self):
        self._background_poll_id = None
        if self._is_closing:
            return
        try:
            if self._dlmgr.inflight_count == 0:
                self._notify_background_done()
                if not self._tray_available:
                    self._restore_from_tray()
                return
        except Exception:
            pass
        self._arm_background_poll()

    def _notify_background_done(self):
        try:
            if self._tray_icon is not None:
                self._tray_icon.notify(
                    T('tray_done_body'), T('tray_done_title'))
        except Exception:
            pass

    def _ensure_tray(self):
        if self._tray_icon is not None:
            return
        try:
            import pystray
        except Exception:
            self._tray_available = False
            return
        icon_path = os.path.join(
            os.path.dirname(__file__), 'img', 'favicon-256x256.png')
        if not os.path.exists(icon_path):
            icon_path = os.path.join(
                os.path.dirname(__file__), 'img', 'favicon.ico')
        if not os.path.exists(icon_path):
            self._tray_available = False
            return
        try:
            image = Image.open(icon_path)
            if self._tray_cmds is None:
                self._tray_cmds = queue.Queue()
            menu = pystray.Menu(
                pystray.MenuItem(
                    T('tray_restore'),
                    lambda icon, item: self._tray_cmds.put('restore'),
                    default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    T('tray_exit_resume'),
                    lambda icon, item: self._tray_cmds.put('quit')),
            )
            icon = pystray.Icon('FetchJAV', image, T('tray_tooltip'), menu)
            icon.run_detached()
            self._tray_icon = icon
            self._tray_available = True
            self._arm_tray_cmd_drain()
        except Exception:
            self._tray_available = False
            self._tray_icon = None

    def _arm_tray_cmd_drain(self):
        self._cancel_tray_cmd_drain()
        try:
            self._tray_cmd_drain_id = self.after(
                400, self._drain_tray_cmds)
        except tk.TclError:
            self._tray_cmd_drain_id = None

    def _cancel_tray_cmd_drain(self):
        pid = self._tray_cmd_drain_id
        if pid:
            try:
                self.after_cancel(pid)
            except Exception:
                pass
            self._tray_cmd_drain_id = None

    def _drain_tray_cmds(self):
        self._tray_cmd_drain_id = None
        if self._is_closing:
            return
        q = self._tray_cmds
        if q is not None:
            try:
                while True:
                    cmd = q.get_nowait()
                    if cmd == 'restore':
                        self._restore_from_tray()
                    elif cmd == 'quit':
                        self._do_close_quit()
                        return
            except queue.Empty:
                pass
        if self._tray_icon is not None and not self._is_closing:
            self._arm_tray_cmd_drain()

    def _stop_tray(self):
        self._cancel_tray_cmd_drain()
        self._cancel_background_poll()
        icon = self._tray_icon
        self._tray_icon = None
        self._tray_available = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass


def gui_modern_main(url: str = '', dest: str = 'download', lang: str = 'en'):
    _crumb("gui_modern_main: constructing ModernApp")
    app = ModernApp(url=url, dest=dest, lang=lang)
    _crumb("gui_modern_main: app constructed, entering mainloop")
    app.mainloop()
    _crumb("gui_modern_main: mainloop returned (normal exit)")
