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
import updater
from ssl_util import get_shared_ssl_context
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
    video_versions,
    normalize_series_key,
)
from subtitle import SubtitleTrack, SubtitleSourceType
from ui_theme import (
    ACCENT, ACCENT_HOVER,
    SUCCESS, SUCCESS_DIM, WARNING, ERROR_C, ERROR_DIM,
    BG_DARK, BG_CARD, BG_CARD_HOVER, BG_HEADER,
    BG_SIDEBAR, TEXT_PRI, TEXT_SEC, TEXT_DIM, TEXT_LINK,
    BORDER, BORDER_HOVER, BORDER_CARD, WINDOW_BORDER, WINDOW_SHADOW,
    WHITE, CARD_RADIUS, CONTROL_RADIUS,
    browse_columns_for_width,
    render_heroicon, get_heroicon_image,
)
import banner

APP_VERSION = '0.1.11'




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
from modern_ui.browse_nav import BrowseNavMixin
from modern_ui.browse_grid import BrowseGridMixin, GRID_BUILD_BATCH
from modern_ui.crumbs import _crumb


# ── Subtitle and Dub outline badges on browse cards ──────────────────
_SUBTITLE_BADGE_LANG_FILES = SUBTITLE_BADGE_LANG_FILES
_SUBTITLE_BADGE_ORDER = SUBTITLE_BADGE_ORDER
_SUBTITLE_BADGE_COLORS = SUBTITLE_BADGE_COLORS
_badge_langs_from_label = badge_langs_from_label
_available_subtitle_langs = detect_subtitle_langs
_detect_video_card_badges = detect_video_card_badges


# ── Main App ─────────────────────────────────────────────────────────
class ModernApp(
        SettingsTabMixin, DownloadsTabMixin, PlayerMixin, PreviewMixin,
        BrowseNavMixin, BrowseGridMixin, ctk.CTk):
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
            T('subtitle_zh'), T('subtitle_pt'), T('subtitle_all'),
        ]

    def _subtitle_pref_from_label(self, label):
        return {
            T('subtitle_none'): 'none',
            T('subtitle_ja'): 'ja',
            T('subtitle_en'): 'en',
            T('subtitle_zh'): 'zh',
            T('subtitle_pt'): 'pt',
            T('subtitle_all'): 'all',
        }.get(str(label or ''), 'none')

    def _subtitle_label(self):
        return {
            'none': T('subtitle_none'),
            'ja': T('subtitle_ja'),
            'en': T('subtitle_en'),
            'zh': T('subtitle_zh'),
            'pt': T('subtitle_pt'),
            'all': T('subtitle_all'),
        }.get(config.get_subtitle_pref(), T('subtitle_none'))

    def _recognition_quality_values(self):
        return [
            T('recognition_quality_auto'),
            T('recognition_quality_quality'),
            T('recognition_quality_balanced'),
            T('recognition_quality_fast'),
            T('recognition_quality_colab'),
        ]

    def _recognition_quality_from_label(self, label):
        return normalize_recognition_quality({
            T('recognition_quality_auto'): 'auto',
            T('recognition_quality_quality'): 'quality',
            T('recognition_quality_balanced'): 'balanced',
            T('recognition_quality_fast'): 'fast',
            T('recognition_quality_colab'): 'colab',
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
            'colab': T('recognition_quality_colab'),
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
