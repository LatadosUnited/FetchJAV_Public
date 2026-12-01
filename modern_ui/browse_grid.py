"""Browse grid: page results, video cards, thumbnails, selection, hearts and paging.

Mixed into gui_modern.ModernApp; methods rely on attributes ModernApp sets up.
"""

import os
import threading
import tkinter as tk

import customtkinter as ctk
from PIL import Image

import config
import M3U8Sites
from locales import T, ui_font
from subtitle.cache import SubtitleCache
from ui_theme import (
    ACCENT, ACCENT_DIM, ACCENT_HOVER,
    BG_CARD, BG_CARD_HOVER, BG_SIDEBAR, BORDER_CARD, BORDER_HOVER, CARD_RADIUS,
    SUCCESS, TEXT_DIM, TEXT_PRI, TEXT_SEC, WHITE,
)
from video_identity import (
    detect_video_card_badges as _detect_video_card_badges,
    trusted_chinese_subtitle_evidence,
)

from modern_ui.crumbs import _crumb
from modern_ui.images import (
    _create_height_fitted_hd_ctk_image, _fetch_thumbnail, _fit_card_button_font,
)
from modern_ui.resources import resolve_resource_path as _resolve_resource_path
from modern_ui.widgets import ToolTip

GRID_BUILD_BATCH = 8


class BrowseGridMixin:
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
