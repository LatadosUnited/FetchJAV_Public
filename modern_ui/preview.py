"""Video preview page: open/navigate, metadata chips, series and related videos.

Mixed into gui_modern.ModernApp; methods rely on attributes ModernApp sets up.
"""

import re
import threading
import tkinter as tk

import customtkinter as ctk

import config
import M3U8Sites
from locales import T, ui_font
from metadata_fetcher import fetch_video_metadata
from subtitle.cache import SubtitleCache
from ui_theme import (
    ACCENT, BG_CARD, BG_CARD_HOVER, BG_DARK, BG_SIDEBAR,
    BORDER, BORDER_CARD, BORDER_HOVER, CARD_RADIUS, CONTROL_RADIUS,
    ERROR_C, SUCCESS, SUCCESS_DIM, TEXT_DIM, TEXT_PRI, TEXT_SEC, WHITE,
)
from video_identity import (
    detect_video_card_badges as _detect_video_card_badges,
    extract_series_info,
    is_same_series,
    video_code,
)
from video_preview import PreviewSource, resolve_preview_source

from modern_ui.colors import _brighten, _dim_color
from modern_ui.images import _fetch_actress_portrait, _make_circular_avatar
from modern_ui.sites import SITES
from modern_ui.widgets import ToolTip


class PreviewMixin:
    def _find_video_by_url(self, url: str) -> dict:
        for video in getattr(self, '_videos', []):
            if video.get('url') == url:
                return dict(video)
        return {'url': url, 'title': url}

    def _open_preview_for_url(self, url: str):
        self._open_preview(self._find_video_by_url(url))

    def _open_preview(self, video: dict, is_back_nav: bool = False):
        url = str((video or {}).get('url') or '').strip()
        if not url:
            return

        if not hasattr(self, '_preview_stack'):
            self._preview_stack = []

        if not is_back_nav:
            if not self._preview_stack or (self._preview_stack[-1].get('url') != video.get('url')):
                self._preview_stack.append(dict(video or {}))

        if not hasattr(self, '_preview_gen'):
            self._preview_gen = 0
        self._preview_gen += 1
        gen = self._preview_gen
        self._preview_video = dict(video or {})
        self._preview_source = None
        self._set_browse_mode('preview')
        self._render_preview_loading(self._preview_video)

        def _resolve():
            source = resolve_preview_source(url, self._preview_video)
            try:
                self.after(0, lambda: self._apply_preview_source(gen, source))
            except Exception:
                pass
            self._enrich_preview_metadata(self._preview_video, source, gen)

        threading.Thread(target=_resolve, daemon=True).start()

    def _preview_navigate_back(self):
        stack = getattr(self, '_preview_stack', [])
        if len(stack) > 1:
            stack.pop()
            prev_video = stack[-1]
            self._open_preview(prev_video, is_back_nav=True)
        else:
            self._preview_stack = []
            self._set_browse_mode('grid')

    def _enrich_preview_metadata(self, video: dict, source: PreviewSource, gen: int):
        """Scrape accurate metadata for the preview info pane: the video's own detail
        page (JableTV / MissAV / SupJav) plus cross-site lookup for missing fields and
        an actress photo. Then refresh the info card in place on the main thread."""
        try:
            enriched = fetch_video_metadata(video)
        except Exception:
            enriched = {}

        if isinstance(enriched, dict) and enriched:
            for k, v in enriched.items():
                if v and not self._preview_video.get(k):
                    self._preview_video[k] = v
            if gen == getattr(self, '_preview_gen', 0):
                try:
                    self.after(0, self._refresh_preview_info)
                except Exception:
                    pass

        # Related-video cross-search (MissAV / SupJav) to feed the recommendation rows
        title_or_url = f"{video.get('title', '')} {video.get('url', '')} {source.page_url}"
        m = re.search(r'([a-zA-Z]{2,6}-\d{3,5})', title_or_url, re.IGNORECASE)
        code = m.group(1).upper() if m else ''
        if code:
            related = []
            seen = set()
            try:
                from M3U8Sites.SiteSupJav import SupJavBrowser
                for rv in SupJavBrowser.search(code) or []:
                    if not isinstance(rv, dict):
                        continue
                    u = rv.get('url', '')
                    if u and u not in seen:
                        seen.add(u)
                        related.append(rv)
            except Exception:
                pass
            if related:
                self._preview_video['related_vids'] = related

    def _preview_list(self, *keys):
        """Collect unique, non-empty values across several metadata keys."""
        v_dict = getattr(self, '_preview_video', {}) or {}
        vals = []
        for k in keys:
            raw = v_dict.get(k)
            if isinstance(raw, (list, tuple, set)):
                for x in raw:
                    s = str(x).strip()
                    if s and s not in vals:
                        vals.append(s)
            else:
                s = str(raw or '').strip()
                if s and s not in vals:
                    vals.append(s)
        return vals

    def _preview_info_payload(self) -> dict:
        """Current values for the preview info card (shared by render + refresh)."""
        v_dict = getattr(self, '_preview_video', {}) or {}
        source = getattr(self, '_preview_source', None)
        page_url = getattr(source, 'page_url', '') if source is not None else ''
        url = str(v_dict.get('url') or page_url or '')

        def _join(*keys):
            vals = self._preview_list(*keys)
            return ', '.join(vals) or 'N/A'

        actor_val = _join('actor', 'stars', 'star')
        actress_val = _join('actress', 'actresses', 'model', 'models', 'cast')
        director_val = _join('director', 'directors')
        studio_val = _join('studio', 'maker', 'publisher', 'production')
        if studio_val == 'N/A':
            studio_val = str(getattr(source, 'site_name', '') if source is not None else '') or 'N/A'

        tags_val = _join('tags', 'categories', 'keywords')

        duration_val = 'N/A'
        if source is not None and getattr(source, 'duration', ''):
            duration_val = str(source.duration)
        elif v_dict.get('duration'):
            duration_val = str(v_dict.get('duration'))
        fmt_val = str((getattr(source, 'media_kind', '') if source is not None else '') or v_dict.get('media_kind') or 'HLS').upper()
        stream_val = str(getattr(source, 'media_url', '') if source is not None else '') or 'N/A'

        return {
            'actor': actor_val,
            'actress': actress_val,
            'director': director_val,
            'studio': studio_val,
            'tags': tags_val,
            'duration': duration_val,
            'format': fmt_val,
            'url': url,
            'stream': stream_val,
        }

    def _render_preview_chips(self, kind: str, items, urls=None):
        """Render plain hoverable text links (actress / director / studio / tag)
        in the info card. Hovering turns the text into the prime color; clicking
        runs a quick search for everything the entity is part of."""
        flow = (self._preview_chip_rows or {}).get(kind)
        if flow is None or not flow.winfo_exists():
            return
        try:
            for w in flow.winfo_children():
                try:
                    w.destroy()
                except tk.TclError:
                    pass
        except tk.TclError:
            return
        if not items:
            ctk.CTkLabel(
                flow, text='N/A', text_color=TEXT_PRI,
                font=(ui_font(), 11)).pack(side='left')
            return
        for idx, name in enumerate(items):
            name = str(name).strip()
            if not name:
                continue
            url = ''
            if urls and idx < len(urls):
                url = str(urls[idx] or '').strip()

            chip_box = ctk.CTkFrame(flow, fg_color='transparent')
            chip_box.pack(side='left', padx=(0, 8), pady=2)

            link = ctk.CTkLabel(
                chip_box, text=name, text_color=TEXT_PRI,
                font=(ui_font(), 11))
            link.pack(side='left', padx=(0, 2))
            try:
                link.configure(cursor='hand2')
            except Exception:
                pass
            link.bind('<Button-1>',
                      lambda e, k=kind, n=name, u=url: self._open_entity_page(k, n, u))
            link.bind('<Enter>',
                      lambda e, w=link: w.configure(text_color=ACCENT))
            link.bind('<Leave>',
                      lambda e, w=link: w.configure(text_color=TEXT_PRI))

    def _refresh_preview_info(self):
        """Update the info card value labels and actress photo after enrichment."""
        if getattr(self, '_is_closing', False):
            return
        if getattr(self, '_browse_mode', '') != 'preview':
            return
        labels = getattr(self, '_preview_info_labels', None)
        if not labels:
            return
        payload = self._preview_info_payload()
        for key in ('actor', 'duration', 'format', 'url', 'stream'):
            lbl = labels.get(key)
            if lbl is None:
                continue
            try:
                if not lbl.winfo_exists():
                    continue
                lbl.configure(text=payload[key])
            except tk.TclError:
                return

        # Rebuild the clickable chips for actress / director / studio / tags.
        self._render_preview_chips('actress',
                                   self._preview_list('actress', 'actresses', 'model', 'models', 'cast'),
                                   (self._preview_video or {}).get('actress_urls') or [])
        self._render_preview_chips('director',
                                   self._preview_list('director', 'directors'))
        self._render_preview_chips('studio',
                                   self._preview_list('studio', 'maker', 'publisher', 'production'))
        self._render_preview_chips('tags',
                                   self._preview_list('tags', 'categories', 'keywords'))

        photo_urls = (self._preview_video or {}).get('actress_photos') or []
        if not photo_urls:
            single = (self._preview_video or {}).get('actress_photo') or ''
            if single:
                photo_urls = [single]
        if photo_urls:
            self._load_actress_photos(photo_urls)

        # Now that the current video's tags are known, re-rank the category row.
        self._refresh_category_cards()

    def _load_actress_photos(self, photo_urls):
        """Fetch actress portraits in the background and show them as circular
        avatars in an inline, horizontally scrollable row in the info card."""
        if getattr(self, '_is_closing', False):
            return
        urls = []
        for u in (photo_urls or []):
            s = str(u or '').strip()
            if s and s not in urls:
                urls.append(s)
        if not urls:
            return
        gen = getattr(self, '_preview_gen', 0)
        scroll = getattr(self, '_preview_photos_scroll', None)
        if scroll is None or not scroll.winfo_exists():
            return
        already = set(getattr(scroll, '_added_urls', []))
        urls = [u for u in urls if u not in already]
        if not urls:
            return
        names = [str(x).strip() for x in
                 ((self._preview_video or {}).get('actress') or []) if str(x).strip()]
        actress_urls = [str(x).strip() for x in
                        ((self._preview_video or {}).get('actress_urls') or []) if str(x).strip()]

        def _worker():
            if self._is_closing or gen != getattr(self, '_preview_gen', 0):
                return
            results = []
            for i, u in enumerate(urls):
                if self._is_closing or gen != getattr(self, '_preview_gen', 0):
                    return
                img = _fetch_actress_portrait(u)
                if img is not None:
                    name = names[i] if i < len(names) else ''
                    page_url = actress_urls[i] if i < len(actress_urls) else ''
                    results.append((u, name, page_url))
            if not results:
                return

            def _open(n, pu):
                self._open_entity_page('actress', n, pu)

            def _apply():
                if self._is_closing or gen != getattr(self, '_preview_gen', 0):
                    return
                scroll = getattr(self, '_preview_photos_scroll', None)
                if scroll is None or not scroll.winfo_exists():
                    return
                try:
                    if not getattr(self, '_preview_photos_shown', False):
                        try:
                            scroll.grid(row=1, column=0, sticky='ew', pady=(12, 0))
                        except tk.TclError:
                            return
                        self._preview_photos_shown = True
                    diameter = 88
                    for u, name, page_url in results:
                        if not scroll.winfo_exists():
                            return
                        img = _fetch_actress_portrait(u)
                        if img is None:
                            continue
                        ctk_img = _make_circular_avatar(img, diameter)
                        holder = ctk.CTkFrame(scroll, fg_color='transparent')
                        holder.pack(side='left', padx=(0, 10), pady=6)
                        lbl = ctk.CTkLabel(holder, text='', width=diameter, height=diameter)
                        lbl.pack()
                        lbl.configure(image=ctk_img)
                        lbl._ctk_img_ref = ctk_img
                        added = getattr(scroll, '_added_urls', None)
                        if added is None:
                            added = []
                            scroll._added_urls = added
                        added.append(u)
                        if name:
                            try:
                                lbl.configure(cursor='hand2')
                            except Exception:
                                pass
                            lbl.bind('<Button-1>', lambda e, n=name, pu=page_url: _open(n, pu))
                            name_lbl = ctk.CTkLabel(
                                holder, text=name, text_color=TEXT_PRI,
                                font=(ui_font(), 9), wraplength=diameter, justify='center')
                            name_lbl.pack(anchor='center', pady=(4, 0))
                            try:
                                name_lbl.configure(cursor='hand2')
                            except Exception:
                                pass
                            name_lbl.bind('<Button-1>', lambda e, n=name, pu=page_url: _open(n, pu))
                            name_lbl.bind('<Enter>',
                                          lambda e, w=name_lbl: w.configure(text_color=ACCENT))
                            name_lbl.bind('<Leave>',
                                          lambda e, w=name_lbl: w.configure(text_color=TEXT_PRI))
                except Exception:
                    pass

            self._ui(_apply)

        try:
            self._thumb_executor.submit(_worker)
        except RuntimeError:
            pass

    def _video_tag_set(self, v) -> set:
        """Normalized lowercase tag set for a video dict (any of the tag keys)."""
        out = set()
        if not isinstance(v, dict):
            return out
        for k in ('tags', 'categories', 'keywords'):
            raw = v.get(k)
            if isinstance(raw, (list, tuple, set)):
                for x in raw:
                    s = str(x).strip().lower()
                    if s:
                        out.add(s)
            elif raw:
                for part in str(raw).split(','):
                    s = part.strip().lower()
                    if s:
                        out.add(s)
        return out

    def _rank_category_pool(self, pool):
        """Sort candidate videos by how many tags they share with the current
        video, tie-broken by the original rotation order."""
        cur_tags = self._video_tag_set(getattr(self, '_preview_video', {}))

        def _score(c):
            return (-len((c.get('_tag_set') or set()) & cur_tags), c.get('_tag_order', 0))

        return sorted(pool, key=_score)

    def _render_more_category_cards(self, cat_grid, display_vids, gen):
        """Render (or re-render) the 3 'More from this category' cards."""
        if self._is_closing or gen != getattr(self, '_preview_gen', 0):
            return
        if cat_grid is None or not cat_grid.winfo_exists():
            return
        try:
            for child in cat_grid.winfo_children():
                try:
                    child.destroy()
                except tk.TclError:
                    pass
            for c in range(3):
                cat_grid.grid_columnconfigure(c, weight=1, uniform='cat_cols')
        except tk.TclError:
            return

        for v_idx, v_item in enumerate(display_vids[:3]):
            v_url = v_item.get('url', '')
            v_title = v_item.get('title', '')
            v_dur = v_item.get('duration', '')
            v_thumb = v_item.get('thumbnail') or v_item.get('img') or v_item.get('poster_url') or v_item.get('cover_url') or ''

            v_card = ctk.CTkFrame(
                cat_grid, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                border_width=1, border_color=BORDER_CARD)
            v_card.grid(row=0, column=v_idx, padx=4, sticky='nsew')
            v_thumb_holder = ctk.CTkFrame(v_card, fg_color=BG_SIDEBAR, height=180, corner_radius=6)
            v_thumb_holder.pack(fill='x', padx=4, pady=(4, 0))
            v_thumb_holder.pack_propagate(False)

            v_cover_url = v_item.get('cover_url') or ''
            has_v_cover = bool(v_cover_url and v_cover_url != v_thumb)

            v_lbl = ctk.CTkLabel(v_thumb_holder, text='', text_color=TEXT_DIM, font=(ui_font(), 9))
            v_lbl.pack(fill='both', expand=True)
            if v_thumb:
                self._load_thumb_async(
                    v_thumb, v_lbl, self._preview_gen, self._build_gen,
                    getattr(self, '_site_key', ''), enable_blur=has_v_cover)

            v_dur_lbl = ctk.CTkLabel(
                v_thumb_holder, text=f' {v_dur} ' if v_dur else '', text_color=WHITE, fg_color='#000000',
                corner_radius=3, font=('Consolas', 8, 'bold'))
            if v_dur:
                v_dur_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-4, y=-4)
            elif v_url and ('hanime.tv' in v_url.lower() or 'tnaflix.com' in v_url.lower()):
                def _fetch_cat_dur_bg(card_url=v_url, card_lbl=v_dur_lbl, card_dict=v_item, my_pgen=getattr(self, '_preview_gen', 0)):
                    try:
                        resolved_dur = self._resolve_video_duration_fast(card_url)
                        if resolved_dur and my_pgen == getattr(self, '_preview_gen', 0):
                            card_dict['duration'] = resolved_dur
                            def _apply():
                                try:
                                    if card_lbl.winfo_exists():
                                        card_lbl.configure(text=f' {resolved_dur} ')
                                        card_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-4, y=-4)
                                        card_lbl.lift()
                                except Exception:
                                    pass
                            self.after(0, _apply)
                    except Exception:
                        pass
                if hasattr(self, '_dur_executor') and self._dur_executor:
                    self._dur_executor.submit(_fetch_cat_dur_bg)
                else:
                    threading.Thread(target=_fetch_cat_dur_bg, daemon=True).start()

            v_cover_widgets = []
            if has_v_cover:
                vcov_w, vcov_h = 114, 166
                vcov_frame = ctk.CTkFrame(
                    v_thumb_holder, fg_color='#0a0a0f',
                    corner_radius=4,
                    border_width=1,
                    border_color='#404055',
                    width=vcov_w, height=vcov_h)
                vcov_frame.place(relx=0.0, rely=0.5, anchor='w', x=6)
                vcov_frame.pack_propagate(False)

                vcov_lbl = ctk.CTkLabel(vcov_frame, text='', fg_color='transparent')
                vcov_lbl.pack(fill='both', expand=True)

                self._load_cover_overlay_async(
                    v_cover_url, vcov_lbl, vcov_w, vcov_h,
                    self._preview_gen, self._build_gen, getattr(self, '_site_key', '')
                )
                v_cover_widgets = [vcov_frame, vcov_lbl]

            # Subtitle and Dub outline badges — bottom-left of thumbnail
            try:
                _sub_cache = SubtitleCache()
            except Exception:
                _sub_cache = None
            _sub_dest_var = getattr(self, '_dest_var', None)
            _sub_dest = _sub_dest_var.get() if _sub_dest_var is not None else getattr(self, '_dest', '')
            _sub_listing_url = getattr(self, '_current_base_url', '')
            try:
                card_badges = _detect_video_card_badges(
                    v_item, dest=_sub_dest, cache=_sub_cache,
                    listing_url=_sub_listing_url)
            except Exception:
                card_badges = []
            sub_badge_widgets = []
            if card_badges:
                _bx = 126 if has_v_cover else 5
                for b in card_badges:
                    _text = b['text']
                    _color = b['color']
                    _w = max(26, len(_text) * 7 + 10)
                    _badge = ctk.CTkLabel(
                        v_thumb_holder, text=_text,
                        width=_w, height=16, corner_radius=2,
                        border_width=1, border_color=_color,
                        fg_color=('#101018', '#101018'), text_color=_color,
                        font=('Consolas', 8, 'bold'))
                    _badge.place(relx=0, rely=1.0, anchor='sw', x=_bx, y=-4)
                    _badge.lift()
                    sub_badge_widgets.append(_badge)
                    _bx += _w + 4

            v_info = ctk.CTkFrame(v_card, fg_color='transparent')
            v_info.pack(fill='x', padx=8, pady=(6, 8))

            v_title_lbl = ctk.CTkLabel(
                v_info, text=v_title, text_color=TEXT_PRI,
                font=(ui_font(), 10, 'bold'), wraplength=220, justify='left', anchor='w')
            v_title_lbl.pack(anchor='w', fill='x', pady=(0, 4))
            ToolTip(v_title_lbl, v_title)

            v_badges = ctk.CTkFrame(v_info, fg_color='transparent')
            v_badges.pack(anchor='w', fill='x')

            ctk.CTkLabel(
                v_badges, text=getattr(self, '_site_key', 'JAVXY'), text_color=TEXT_DIM,
                fg_color=BG_SIDEBAR, corner_radius=4, height=18, padx=6,
                font=(ui_font(), 9, 'bold')).pack(side='left')

            v_is_saved = config.is_video_saved(v_url)
            v_heart_img = getattr(self, '_heart_active_icon', None) if v_is_saved else getattr(self, '_heart_icon', None)
            v_heart_text = '' if v_heart_img else ('🔖' if v_is_saved else '🏷')

            v_heart_btn = ctk.CTkButton(
                v_badges, text=v_heart_text, image=v_heart_img,
                width=24, height=22, corner_radius=4,
                fg_color='transparent',
                border_width=0,
                hover_color=BG_CARD_HOVER, text_color=ACCENT if v_is_saved else TEXT_PRI,
            )
            v_heart_btn.configure(
                command=lambda item=v_item, u=v_url, b=v_heart_btn: self._on_card_heart_click(item, u, b)
            )
            v_heart_btn.pack(side='right')

            def _bind_v(widget, item=v_item):
                widget.bind('<Button-1>', lambda e: self._open_preview(item))
                widget.configure(cursor='hand2')

            _bind_v(v_card)
            _bind_v(v_thumb_holder)
            _bind_v(v_lbl)
            for _cw in v_cover_widgets:
                _bind_v(_cw)
            _bind_v(v_info)
            for _bw in sub_badge_widgets:
                _bind_v(_bw)

            if has_v_cover:
                v_lbl._enable_blur = True
                def _on_cat_enter(_e=None, lbl=v_lbl):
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

                def _on_cat_leave(_e=None, c=v_card, lbl=v_lbl):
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

                for _w in (v_card, v_thumb_holder, v_lbl, v_info, v_title_lbl, v_heart_btn, *v_cover_widgets, *sub_badge_widgets):
                    try:
                        _w.bind('<Enter>', _on_cat_enter, add='+')
                        _w.bind('<Leave>', _on_cat_leave, add='+')
                    except Exception:
                        pass

    def _render_more_series_cards(self, series_frame, series_grid, series_count_lbl, series_vids, gen):
        """Render the 'More from this series' cards sorted by part / episode number."""
        if self._is_closing or gen != getattr(self, '_preview_gen', 0):
            return
        if series_frame is None or not series_frame.winfo_exists():
            return
        if not series_vids or len(series_vids) <= 0:
            try:
                series_frame.pack_forget()
            except Exception:
                pass
            return

        cur_url = (getattr(self, '_preview_video', {}) or {}).get('url', '')

        # Sort series videos by their part number ascending (1, 2, 3...)
        def _series_sort_key(v):
            part = v.get('_series_part', 0)
            if not part:
                _, part, _ = extract_series_info(v)
            return (part if part > 0 else 999999, str(v.get('title', '')))

        sorted_vids = sorted(series_vids, key=_series_sort_key)

        try:
            for child in series_grid.winfo_children():
                try:
                    child.destroy()
                except tk.TclError:
                    pass

            columns = 3
            for c in range(columns):
                series_grid.grid_columnconfigure(c, weight=1, uniform='series_cols')
        except tk.TclError:
            return

        if series_count_lbl and series_count_lbl.winfo_exists():
            parts_txt = f'({len(sorted_vids)} {"parts" if len(sorted_vids) > 1 else "part"})'
            series_count_lbl.configure(text=parts_txt)

        try:
            series_frame.pack(fill='x', pady=(4, 16))
        except Exception:
            pass

        for v_idx, v_item in enumerate(sorted_vids):
            row_idx = v_idx // columns
            col_idx = v_idx % columns

            v_url = v_item.get('url', '')
            v_title = v_item.get('title', '')
            v_dur = v_item.get('duration', '')
            v_thumb = v_item.get('thumbnail') or v_item.get('img') or v_item.get('poster_url') or v_item.get('cover_url') or ''
            part_label = v_item.get('_series_label') or ''
            if not part_label:
                _, _, part_label = extract_series_info(v_item)

            is_current = bool(v_url and v_url == cur_url)

            v_card = ctk.CTkFrame(
                series_grid, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                border_width=2 if is_current else 1,
                border_color=ACCENT if is_current else BORDER_CARD)
            v_card.grid(row=row_idx, column=col_idx, padx=4, pady=4, sticky='nsew')

            v_thumb_holder = ctk.CTkFrame(v_card, fg_color=BG_SIDEBAR, height=180, corner_radius=6)
            v_thumb_holder.pack(fill='x', padx=4, pady=(4, 0))
            v_thumb_holder.pack_propagate(False)

            s_cover_url = v_item.get('cover_url') or ''
            has_s_cover = bool(s_cover_url and s_cover_url != v_thumb)

            v_lbl = ctk.CTkLabel(v_thumb_holder, text='', text_color=TEXT_DIM, font=(ui_font(), 9))
            v_lbl.pack(fill='both', expand=True)
            if v_thumb:
                self._load_thumb_async(
                    v_thumb, v_lbl, self._preview_gen, self._build_gen,
                    v_item.get('site_name') or getattr(self, '_site_key', ''),
                    enable_blur=has_s_cover
                )

            # Part / Episode badge at top-left
            if part_label:
                badge_bg = ACCENT if is_current else '#2563EB'
                ctk.CTkLabel(
                    v_thumb_holder, text=f' {part_label} ', text_color=WHITE,
                    fg_color=badge_bg, corner_radius=3,
                    font=('Consolas', 9, 'bold')).place(relx=0.0, rely=0.0, anchor='nw', x=4, y=4)

            if is_current:
                ctk.CTkLabel(
                    v_thumb_holder, text=' NOW PLAYING ', text_color=WHITE,
                    fg_color=ACCENT, corner_radius=3,
                    font=('Consolas', 8, 'bold')).place(relx=1.0, rely=0.0, anchor='ne', x=-4, y=4)

            v_dur_lbl = ctk.CTkLabel(
                v_thumb_holder, text=f' {v_dur} ' if v_dur else '', text_color=WHITE, fg_color='#000000',
                corner_radius=3, font=('Consolas', 8, 'bold'))
            if v_dur:
                v_dur_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-4, y=-4)
            elif v_url and ('hanime.tv' in v_url.lower() or 'tnaflix.com' in v_url.lower()):
                def _fetch_ser_dur_bg(card_url=v_url, card_lbl=v_dur_lbl, card_dict=v_item, my_pgen=getattr(self, '_preview_gen', 0)):
                    try:
                        resolved_dur = self._resolve_video_duration_fast(card_url)
                        if resolved_dur and my_pgen == getattr(self, '_preview_gen', 0):
                            card_dict['duration'] = resolved_dur
                            def _apply():
                                try:
                                    if card_lbl.winfo_exists():
                                        card_lbl.configure(text=f' {resolved_dur} ')
                                        card_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-4, y=-4)
                                        card_lbl.lift()
                                except Exception:
                                    pass
                            self.after(0, _apply)
                    except Exception:
                        pass
                if hasattr(self, '_dur_executor') and self._dur_executor:
                    self._dur_executor.submit(_fetch_ser_dur_bg)
                else:
                    threading.Thread(target=_fetch_ser_dur_bg, daemon=True).start()

            s_cover_widgets = []
            if has_s_cover:
                scov_w, scov_h = 114, 166
                scov_frame = ctk.CTkFrame(
                    v_thumb_holder, fg_color='#0a0a0f',
                    corner_radius=4,
                    border_width=1,
                    border_color='#404055',
                    width=scov_w, height=scov_h)
                scov_frame.place(relx=0.0, rely=0.5, anchor='w', x=6)
                scov_frame.pack_propagate(False)

                scov_lbl = ctk.CTkLabel(scov_frame, text='', fg_color='transparent')
                scov_lbl.pack(fill='both', expand=True)

                self._load_cover_overlay_async(
                    s_cover_url, scov_lbl, scov_w, scov_h,
                    self._preview_gen, self._build_gen,
                    v_item.get('site_name') or getattr(self, '_site_key', '')
                )
                s_cover_widgets = [scov_frame, scov_lbl]

            # Subtitle and Dub badges
            try:
                _sub_cache = SubtitleCache()
            except Exception:
                _sub_cache = None
            _sub_dest_var = getattr(self, '_dest_var', None)
            _sub_dest = _sub_dest_var.get() if _sub_dest_var is not None else getattr(self, '_dest', '')
            _sub_listing_url = getattr(self, '_current_base_url', '')
            try:
                card_badges = _detect_video_card_badges(
                    v_item, dest=_sub_dest, cache=_sub_cache,
                    listing_url=_sub_listing_url)
            except Exception:
                card_badges = []
            sub_badge_widgets = []
            if card_badges:
                _bx = 126 if has_s_cover else 5
                for b in card_badges:
                    _text = b['text']
                    _color = b['color']
                    _w = max(26, len(_text) * 7 + 10)
                    _badge = ctk.CTkLabel(
                        v_thumb_holder, text=_text,
                        width=_w, height=16, corner_radius=2,
                        border_width=1, border_color=_color,
                        fg_color=('#101018', '#101018'), text_color=_color,
                        font=('Consolas', 8, 'bold'))
                    _badge.place(relx=0, rely=1.0, anchor='sw', x=_bx, y=-4)
                    _badge.lift()
                    sub_badge_widgets.append(_badge)
                    _bx += _w + 4

            v_info = ctk.CTkFrame(v_card, fg_color='transparent')
            v_info.pack(fill='x', padx=8, pady=(6, 8))

            v_title_lbl = ctk.CTkLabel(
                v_info, text=v_title, text_color=TEXT_PRI,
                font=(ui_font(), 10, 'bold'), wraplength=220, justify='left', anchor='w')
            v_title_lbl.pack(anchor='w', fill='x', pady=(0, 4))
            ToolTip(v_title_lbl, v_title)

            v_badges = ctk.CTkFrame(v_info, fg_color='transparent')
            v_badges.pack(anchor='w', fill='x')

            card_site = v_item.get('site_name') or config.site_name_from_url(v_url) or getattr(self, '_site_key', 'JAVXY')
            ctk.CTkLabel(
                v_badges, text=card_site, text_color=TEXT_DIM,
                fg_color=BG_SIDEBAR, corner_radius=4, height=18, padx=6,
                font=(ui_font(), 9, 'bold')).pack(side='left')

            v_is_saved = config.is_video_saved(v_url)
            v_heart_img = getattr(self, '_heart_active_icon', None) if v_is_saved else getattr(self, '_heart_icon', None)
            v_heart_text = '' if v_heart_img else ('🔖' if v_is_saved else '🏷')

            v_heart_btn = ctk.CTkButton(
                v_badges, text=v_heart_text, image=v_heart_img,
                width=24, height=22, corner_radius=4,
                fg_color='transparent',
                border_width=0,
                hover_color=BG_CARD_HOVER, text_color=ACCENT if v_is_saved else TEXT_PRI,
            )
            v_heart_btn.configure(
                command=lambda item=v_item, u=v_url, b=v_heart_btn: self._on_card_heart_click(item, u, b)
            )
            v_heart_btn.pack(side='right')

            def _bind_v(widget, item=v_item):
                widget.bind('<Button-1>', lambda e: self._open_preview(item))
                widget.configure(cursor='hand2')

            _bind_v(v_card)
            _bind_v(v_thumb_holder)
            _bind_v(v_lbl)
            for _cw in s_cover_widgets:
                _bind_v(_cw)
            _bind_v(v_info)
            _bind_v(v_title_lbl)
            for _bw in sub_badge_widgets:
                _bind_v(_bw)

            if has_s_cover:
                v_lbl._enable_blur = True
                def _on_ser_enter(_e=None, lbl=v_lbl):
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

                def _on_ser_leave(_e=None, c=v_card, lbl=v_lbl):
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

                for _w in (v_card, v_thumb_holder, v_lbl, v_info, v_title_lbl, v_heart_btn, *s_cover_widgets, *sub_badge_widgets):
                    try:
                        _w.bind('<Enter>', _on_ser_enter, add='+')
                        _w.bind('<Leave>', _on_ser_leave, add='+')
                    except Exception:
                        pass

    def _discover_series_videos_bg(self, series_base, series_frame, series_grid, series_count_lbl,
                                   existing_vids, seen_urls, gen):
        """Perform background search across site to discover all episodes in the series."""
        def _worker():
            site_key = getattr(self, '_site_key', 'MissAV')
            cur_vid = getattr(self, '_preview_video', {}) or {}
            is_search_all = bool(getattr(self, '_search_all_mode', False) or getattr(self, '_search_all_active', False))
            target_sites = list(SITES.keys()) if is_search_all else [site_key]
            new_found = []

            # 1. If HanimeTV in target_sites or (is_search_all and current video is HanimeTV)
            if 'HanimeTV' in target_sites or (not is_search_all and (site_key == 'HanimeTV' or 'hanime.tv' in str(cur_vid.get('url', '')).lower())):
                try:
                    from M3U8Sites.SiteHanimeTV import _load_catalog, _load_duration_cache
                    cat = _load_catalog()
                    dur_cache = _load_duration_cache()
                    for item in cat:
                        slug = str(item.get('slug') or '')
                        name = item.get('name') or slug
                        cand_url = f'https://hanime.tv/videos/hentai/{slug}'
                        if cand_url in seen_urls:
                            continue
                        cand = {
                            'title': name,
                            'url': cand_url,
                            'thumbnail': item.get('poster_url') or item.get('cover_url') or '',
                            'img': item.get('poster_url') or item.get('cover_url') or '',
                            'duration': dur_cache.get(slug) or '',
                            'site_name': 'HanimeTV',
                        }
                        if is_same_series(cand, cur_vid):
                            _, p_num, p_lbl = extract_series_info(cand)
                            cand['_series_part'] = p_num
                            cand['_series_label'] = p_lbl
                            seen_urls.add(cand_url)
                            new_found.append(cand)
                except Exception:
                    pass

            # 2. General site search across target sites
            for s_key in target_sites:
                if s_key == 'HanimeTV':
                    continue  # Already handled via in-memory catalog
                browser_cls = SITES.get(s_key, {}).get('browser')
                if browser_cls and hasattr(browser_cls, 'search'):
                    search_terms = [series_base]
                    words = series_base.split()
                    if len(words) >= 3:
                        search_terms.append(' '.join(words[:2]))
                    for term in search_terms:
                        try:
                            extra_vids = browser_cls.search(term)
                        except Exception:
                            extra_vids = []
                        if isinstance(extra_vids, list):
                            for ev in extra_vids:
                                if not isinstance(ev, dict):
                                    continue
                                ev_url = (ev.get('url') or ev.get('page_url') or '').strip()
                                if ev_url and ev_url not in seen_urls and is_same_series(ev, cur_vid):
                                    _, p_num, p_lbl = extract_series_info(ev)
                                    ev['_series_part'] = p_num
                                    ev['_series_label'] = p_lbl
                                    ev['site_name'] = ev.get('site_name') or s_key
                                    seen_urls.add(ev_url)
                                    new_found.append(ev)

            if not new_found:
                return

            all_series = list(existing_vids) + new_found

            def _apply():
                if self._is_closing or gen != getattr(self, '_preview_gen', 0):
                    return
                self._render_more_series_cards(series_frame, series_grid, series_count_lbl, all_series, gen)

            try:
                self._ui(_apply, gen=gen)
            except Exception:
                pass

        try:
            threading.Thread(target=_worker, daemon=True).start()
        except Exception:
            pass

    def _enrich_category_tags(self, cat_grid, gen):
        """Fetch tags for a bounded set of category candidates in the background,
        then re-rank the row once tag data arrives."""
        pool = getattr(self, '_preview_category_pool', None)
        if not pool or getattr(self, '_preview_category_enriching', False):
            return
        self._preview_category_enriching = True
        to_fetch = []
        for v in pool:
            if v.get('_tag_set'):
                continue
            code = video_code(v)
            if not code:
                continue
            to_fetch.append((v, code))
        if not to_fetch:
            return
        to_fetch = to_fetch[:8]

        def _fetch_one(item):
            v, code = item
            try:
                from metadata_fetcher import fetch_tags_for_code
                return v, fetch_tags_for_code(code)
            except Exception:
                return v, []

        def _worker():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            results = {}
            try:
                with ThreadPoolExecutor(max_workers=4) as ex:
                    futs = [ex.submit(_fetch_one, it) for it in to_fetch]
                    try:
                        for f in as_completed(futs, timeout=15):
                            v, tags = f.result()
                            results[id(v)] = tags
                    except Exception:
                        pass
            except Exception:
                pass

            def _apply():
                if self._is_closing or gen != getattr(self, '_preview_gen', 0):
                    return
                for v, _code in to_fetch:
                    tags = results.get(id(v)) or []
                    v['tags'] = list(tags)
                    v['_tag_set'] = {str(t).strip().lower() for t in tags if str(t).strip()}
                try:
                    self._refresh_category_cards(cat_grid)
                except Exception:
                    pass
            try:
                self._ui(_apply)
            except Exception:
                pass

        try:
            threading.Thread(target=_worker, daemon=True).start()
        except Exception:
            self._preview_category_enriching = False

    def _refresh_category_cards(self, cat_grid=None):
        """Re-rank the category pool with the latest tag data and re-render it."""
        if self._is_closing or getattr(self, '_browse_mode', '') != 'preview':
            return
        gen = getattr(self, '_preview_gen', 0)
        if getattr(self, '_preview_category_gen', -1) != gen:
            return
        cat_grid = cat_grid or getattr(self, '_preview_category_grid', None)
        if cat_grid is None or not cat_grid.winfo_exists():
            return
        pool = getattr(self, '_preview_category_pool', None) or []
        ranked = self._rank_category_pool(pool)
        if not ranked:
            return
        self._render_more_category_cards(cat_grid, ranked[:3], gen)

    def _clear_preview_area(self):
        self._stop_preview_player()
        self._preview_canvas = None
        area = getattr(self, '_preview_area', None)
        if not area:
            return
        for child in area.winfo_children():
            try:
                child.destroy()
            except tk.TclError:
                pass
        self._preview_thumb_refs = []

    def _render_preview_loading(self, video: dict):
        self._clear_preview_area()
        area = self._preview_area

        shell = ctk.CTkFrame(area, fg_color=BG_DARK, corner_radius=0)
        shell.pack(fill='both', expand=True, padx=16, pady=16)

        top_bar = ctk.CTkFrame(shell, fg_color='transparent')
        top_bar.pack(fill='x', pady=(0, 8))
        ctk.CTkButton(
            top_bar, text='←  ' + T('preview_back'), width=140, height=32,
            fg_color='transparent', hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, border_width=1, border_color=BORDER_HOVER,
            corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 11, 'bold'),
            command=lambda: self._set_browse_mode('grid')).pack(side='left')

        box = ctk.CTkFrame(
            shell, fg_color=BG_CARD, border_width=1,
            border_color=BORDER_CARD, corner_radius=CARD_RADIUS)
        box.pack(fill='both', expand=True, pady=(8, 0))

        title = str((video or {}).get('title') or '')
        ctk.CTkLabel(
            box, text=T('preview_loading'), text_color=ACCENT,
            font=(ui_font(), 16, 'bold')).pack(expand=True, pady=(60, 10))

        if title:
            ctk.CTkLabel(
                box, text=title, text_color=TEXT_PRI,
                font=(ui_font(), 14), wraplength=680,
                justify='center').pack(pady=(0, 60), padx=24)

    def _apply_preview_source(self, gen: int, source: PreviewSource):
        if getattr(self, '_is_closing', False) or gen != getattr(self, '_preview_gen', 0):
            return
        self._preview_source = source
        self._render_preview_detail(source)

    def _render_preview_detail(self, source: PreviewSource):
        self._clear_preview_area()
        area = self._preview_area

        shell = ctk.CTkFrame(area, fg_color=BG_DARK, corner_radius=0)
        shell.pack(fill='both', expand=True, padx=(12, 0), pady=0)

        # Single Scroll Container: video player & related videos scroll together using one scroll bar
        main_scroll = ctk.CTkScrollableFrame(
            shell, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        main_scroll.pack(fill='both', expand=True)

        split = ctk.CTkFrame(main_scroll, fg_color='transparent')
        split.pack(fill='both', expand=True)

        # Right Sidebar Pane (Related Videos) - packed FIRST with width=340
        right_sidebar = ctk.CTkFrame(split, width=340, fg_color='transparent')
        right_sidebar.pack(side='right', fill='y', padx=(0, 24))

        # Left Main Pane (Video Player + Info + Bottom Category Cards) - packed SECOND with expand=True
        left_main = ctk.CTkFrame(split, fg_color='transparent')
        left_main.pack(side='left', fill='both', expand=True, padx=(0, 16))

        # ── 1. EMBEDDED VIDEO PLAYER FRAME ─────────────────────────────────
        player_container = ctk.CTkFrame(
            left_main, fg_color='#000000', corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD, height=560)
        player_container.pack(fill='x', pady=(0, 12))
        player_container.pack_propagate(False)
        self._player_container_ref = player_container
        self._bind_player_keyboard_controls(player_container)

        # Canvas for VLC embedding
        canvas = tk.Canvas(player_container, bg='#000000', highlightthickness=0)
        canvas.pack(fill='both', expand=True)
        canvas.bind('<Double-Button-1>', self._toggle_fullscreen_player, add='+')
        self._preview_canvas = canvas

        # Control overlay bar below canvas
        self._build_player_controls(player_container, fullscreen=False)

        # Start in-app VLC player if stream is playable
        if source.is_playable:
            vlc_ok = self._init_vlc_player(source.media_url, source.headers, canvas)
            if vlc_ok:
                self._bind_player_keyboard_controls(player_container)
                self._bind_player_keyboard_controls(canvas)
            else:
                self._show_preview_player_fallback(canvas, player_container, source)
        else:
            ctk.CTkLabel(
                canvas, text=source.error or T('preview_no_source'),
                text_color=ERROR_C, font=(ui_font(), 14, 'bold')).place(relx=0.5, rely=0.5, anchor='center')

        # ── 2. VIDEO TITLE & ACTION ROW ─────────────────────────────────────
        title_box = ctk.CTkFrame(left_main, fg_color='transparent')
        title_box.pack(fill='x', pady=(0, 8))

        title_text = source.title or (self._preview_video or {}).get('title', '') or source.page_url

        # Selectable Title (User can select text with cursor and copy via Ctrl+C)
        t_len = len(title_text)
        tb_height = 32 if t_len <= 50 else (54 if t_len <= 100 else (76 if t_len <= 160 else 98))
        title_tb = ctk.CTkTextbox(
            title_box,
            fg_color='transparent',
            border_width=0,
            wrap='word',
            activate_scrollbars=False,
            font=(ui_font(), 16, 'bold'),
            text_color=TEXT_PRI,
            height=tb_height
        )
        try:
            title_tb._textbox.configure(padx=0, pady=0)
        except Exception:
            pass
        title_tb.insert('1.0', title_text)
        title_tb.configure(state='disabled')
        title_tb.pack(fill='x', pady=(0, 6), anchor='w')

        meta_row = ctk.CTkFrame(title_box, fg_color='transparent')
        meta_row.pack(fill='x')

        badges = ctk.CTkFrame(meta_row, fg_color='transparent')
        badges.pack(side='left')

        if source.site_name:
            ctk.CTkLabel(
                badges, text=source.site_name, text_color=WHITE,
                fg_color=ACCENT, corner_radius=4, height=22, padx=8,
                font=(ui_font(), 10, 'bold')).pack(side='left', padx=(0, 6))

        format_str = (source.media_kind or 'HLS').upper()
        ctk.CTkLabel(
            badges, text=format_str, text_color=TEXT_PRI,
            fg_color=BG_CARD, border_width=1, border_color=BORDER_CARD,
            corner_radius=4, height=22, padx=8,
            font=(ui_font(), 10)).pack(side='left', padx=(0, 6))

        dur_str = source.duration or (self._preview_video or {}).get('duration', '') or ''
        if dur_str:
            ctk.CTkLabel(
                badges, text=dur_str, text_color=TEXT_PRI,
                fg_color=BG_CARD, border_width=1, border_color=BORDER_CARD,
                corner_radius=4, height=22, padx=8,
                font=(ui_font(), 10)).pack(side='left')

        try:
            preview_vid = dict(getattr(self, '_preview_video', None) or {})
            preview_vid['url'] = preview_vid.get('url') or source.page_url
            preview_vid['title'] = preview_vid.get('title') or source.title
            _sub_dest_var = getattr(self, '_dest_var', None)
            _sub_dest = _sub_dest_var.get() if _sub_dest_var is not None else getattr(self, '_dest', '')
            card_badges = _detect_video_card_badges(preview_vid, dest=_sub_dest)
            for b in card_badges:
                _text = b['text']
                _color = b['color']
                ctk.CTkLabel(
                    badges, text=_text, text_color=_color,
                    fg_color=('#101018', '#101018'), border_width=1, border_color=_color,
                    corner_radius=4, height=22, padx=8,
                    font=('Consolas', 10, 'bold')).pack(side='left', padx=(6, 0))
        except Exception:
            pass

        url = source.page_url or (self._preview_video or {}).get('url', '')

        # Automatically record view history
        config.add_view_history({
            'url': url,
            'title': title_text,
            'thumbnail': source.thumbnail or (self._preview_video or {}).get('thumbnail', '') or (self._preview_video or {}).get('img', ''),
            'duration': dur_str,
            'site_name': source.site_name or (self._preview_video or {}).get('site_name', ''),
        })

        actions_right = ctk.CTkFrame(meta_row, fg_color='transparent')
        actions_right.pack(side='right')

        def _add_to_queue_direct():
            dest = getattr(self, '_dest_var', None)
            dest_val = dest.get() if dest else 'download'
            evidence = self._source_subtitle_evidence_for_video(self._preview_video) if hasattr(self, '_source_subtitle_evidence_for_video') else ()

            items_now = getattr(self, '_dlmgr').get_items() if hasattr(self, '_dlmgr') else []
            curr_item = next((i for i in items_now if i.url == url), None)

            status_lbl = getattr(self, '_status_lbl', None)
            if curr_item is not None:
                self._dlmgr.remove_item(url)
                if status_lbl:
                    status_lbl.configure(text=f"🗑 Removed from queue: {title_text[:40]}")
            else:
                if url and M3U8Sites.VaildateUrl(url):
                    self._dlmgr.add_item(
                        url, state='等待中', dest=dest_val,
                        source_subtitle_evidence=evidence
                    )
                if status_lbl:
                    status_lbl.configure(text=f"📋 {T('add_to_queue')}: {title_text[:40]}")

            self._update_preview_action_buttons()

        def _direct_download():
            dest = getattr(self, '_dest_var', None)
            dest_val = dest.get() if dest else 'download'
            evidence = self._source_subtitle_evidence_for_video(self._preview_video) if hasattr(self, '_source_subtitle_evidence_for_video') else ()

            items_now = getattr(self, '_dlmgr').get_items() if hasattr(self, '_dlmgr') else []
            curr_item = next((i for i in items_now if i.url == url), None)

            is_enqueued = False
            if curr_item is not None:
                is_active = (hasattr(self._dlmgr, '_active') and url in self._dlmgr._active)
                is_pending = (hasattr(self._dlmgr, '_pending') and any(t.url == url for t in self._dlmgr._pending))
                is_downloading_state = (curr_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中'))
                is_enqueued = is_active or is_pending or is_downloading_state

            status_lbl = getattr(self, '_status_lbl', None)
            if curr_item is not None and curr_item.state == '已下載':
                # Download is completed: redirect user to the download page
                self._select_tab('download')
                return
            elif is_enqueued:
                self._dlmgr.remove_item(url)
                if status_lbl:
                    status_lbl.configure(text=f"🛑 Download cancelled: {title_text[:40]}")
            else:
                if url and M3U8Sites.VaildateUrl(url):
                    self._dlmgr.add_item(
                        url, state='等待中', dest=dest_val,
                        source_subtitle_evidence=evidence
                    )
                    self._dlmgr.enqueue(url, dest_val)
                if status_lbl:
                    status_lbl.configure(text=f"🚀 {T('preview_downloading')}: {title_text[:40]}")

            self._update_preview_action_buttons()

        is_saved = config.is_video_saved(url)

        def _toggle_save():
            v_info = {
                'url': url,
                'title': title_text,
                'thumbnail': source.thumbnail or (self._preview_video or {}).get('thumbnail', '') or (self._preview_video or {}).get('img', ''),
                'duration': dur_str,
                'site_name': source.site_name or (self._preview_video or {}).get('site_name', ''),
            }
            new_saved = config.toggle_saved_video(v_info)
            status_lbl = getattr(self, '_status_lbl', None)
            if status_lbl:
                status_lbl.configure(text=T('video_saved_toast') if new_saved else T('video_removed_toast'))
            p_btn = getattr(self, '_preview_heart_btn', None)
            if p_btn:
                self._animate_heart_btn(p_btn, new_saved)
            self._update_card_heart_btn(url, animate=False)
            if getattr(self, '_active_settings_cat', '') == 'saved':
                self._switch_settings_cat('saved')

        # Bookmark save button
        heart_img = getattr(self, '_heart_active_icon', None) if is_saved else getattr(self, '_heart_icon', None)
        heart_text = '' if heart_img else ('🔖' if is_saved else '🏷')
        self._preview_heart_btn = ctk.CTkButton(
            actions_right, text=heart_text,
            image=heart_img,
            width=34, height=32,
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent',
            border_width=1,
            border_color=ACCENT if is_saved else BORDER_HOVER,
            hover_color=BG_CARD_HOVER,
            text_color=ACCENT if is_saved else TEXT_PRI,
            command=_toggle_save
        )
        self._preview_heart_btn.pack(side='left', padx=(0, 6))

        # Add to Queue button (Separate queue functionality, solid green when active)
        self._preview_q_btn = ctk.CTkButton(
            actions_right, text=' ' + T('add_to_queue'), height=32, width=110,
            image=getattr(self, '_plus_icon', None),
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI,
            font=(ui_font(), 10),
            command=_add_to_queue_direct
        )
        self._preview_q_btn.pack(side='left', padx=(0, 6))

        # Download button (Ghost button style)
        self._preview_dl_btn = ctk.CTkButton(
            actions_right, text=' ' + T('download_btn'), height=32, width=110,
            image=getattr(self, '_dl_icon', None),
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            font=(ui_font(), 10, 'bold'),
            command=_direct_download
        )
        self._preview_dl_btn.pack(side='left')

        # Synchronize action button visuals with download manager state
        self._update_preview_action_buttons()

        # ── 3. INFO & DESCRIPTION PANE ──────────────────────────────────────
        info_card = ctk.CTkFrame(
            left_main, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD)
        info_card.pack(fill='x', pady=(0, 16))

        info_hdr = ctk.CTkFrame(info_card, fg_color='transparent')
        info_hdr.pack(fill='x', padx=16, pady=(12, 8))
        ctk.CTkLabel(
            info_hdr, text='Info', text_color=ACCENT,
            font=(ui_font(), 13, 'bold')).pack(side='left')

        ctk.CTkFrame(info_card, height=1, fg_color=BORDER).pack(fill='x', padx=16)

        info_body = ctk.CTkFrame(info_card, fg_color='transparent')
        info_body.pack(fill='x', padx=16, pady=12)
        info_body.grid_columnconfigure(0, weight=1)

        desc_box = ctk.CTkFrame(info_body, fg_color='transparent')
        desc_box.grid(row=0, column=0, sticky='nsew')

        self._preview_info_labels = {}
        self._preview_chip_rows = {}

        def _chips_row(label, kind, items, urls=None):
            r = ctk.CTkFrame(desc_box, fg_color='transparent')
            r.pack(fill='x', pady=4)
            ctk.CTkLabel(
                r, text=label, text_color=TEXT_DIM,
                font=(ui_font(), 11, 'bold'), width=120, anchor='w').pack(side='left')
            flow = ctk.CTkFrame(r, fg_color='transparent')
            flow.pack(side='left', fill='x', expand=True)
            self._preview_chip_rows[kind] = flow
            self._render_preview_chips(kind, items, urls)

        def _desc_row(label, val, can_copy=False, key=''):
            r = ctk.CTkFrame(desc_box, fg_color='transparent')
            r.pack(fill='x', pady=4)
            ctk.CTkLabel(
                r, text=label, text_color=TEXT_DIM,
                font=(ui_font(), 11, 'bold'), width=120, anchor='w').pack(side='left')
            val_lbl = ctk.CTkLabel(
                r, text=val, text_color=TEXT_PRI,
                font=(ui_font(), 11), anchor='w', wraplength=400, justify='left')
            val_lbl.pack(side='left', fill='x', expand=True)
            if key:
                self._preview_info_labels[key] = val_lbl

            if can_copy:
                def _copy():
                    try:
                        self.clipboard_clear()
                        self.clipboard_append(val)
                    except Exception:
                        pass
                ctk.CTkButton(
                    r, text='Copy', width=48, height=22,
                    corner_radius=4, fg_color='transparent',
                    border_width=1, border_color=BORDER_HOVER,
                    hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                    font=(ui_font(), 9), command=_copy).pack(side='right', padx=(6, 0))

        # Metadata fields: Actor, Actress, Director, Studio, Tags, Duration, Format, URL
        payload = self._preview_info_payload()
        _desc_row('Actor:', payload['actor'], key='actor')
        _chips_row('Actress:', 'actress',
                   self._preview_list('actress', 'actresses', 'model', 'models', 'cast'),
                   (self._preview_video or {}).get('actress_urls') or [])
        _chips_row('Director:', 'director',
                   self._preview_list('director', 'directors'))
        _chips_row('Studio:', 'studio',
                   self._preview_list('studio', 'maker', 'publisher', 'production'))
        _chips_row('Tags:', 'tags',
                   self._preview_list('tags', 'categories', 'keywords'))
        _desc_row('Duration:', payload['duration'], key='duration')
        _desc_row('Media Format:', payload['format'], key='format')
        _desc_row('Page URL:', payload['url'], can_copy=True, key='url')
        _desc_row('Media Stream:', payload['stream'], can_copy=True, key='stream')

        # Actress portraits — inline, horizontally scrollable row below the
        # Media Stream link, arranged in the order of the actresses.
        photos_scroll = ctk.CTkScrollableFrame(
            info_body, fg_color='transparent',
            orientation='horizontal', height=138,
            corner_radius=6,
            scrollbar_button_color=BG_SIDEBAR,
            scrollbar_button_hover_color=BG_CARD_HOVER)
        self._preview_photos_scroll = photos_scroll
        self._preview_photos_shown = False

        photos = (self._preview_video or {}).get('actress_photos') or []
        single = (self._preview_video or {}).get('actress_photo') or ''
        if photos or single:
            self._load_actress_photos(photos or [single])

        # ── 4. "MORE FROM THIS CATEGORY" BOTTOM SECTION ─────────────────────
        cat_hdr = ctk.CTkFrame(left_main, fg_color='transparent')
        cat_hdr.pack(fill='x', pady=(4, 6))
        ctk.CTkLabel(
            cat_hdr, text=T('preview_more_from_category', fallback='More from this category'),
            text_color=TEXT_PRI,
            font=(ui_font(), 13, 'bold')).pack(side='left')

        cat_grid = ctk.CTkFrame(left_main, fg_color='transparent')
        cat_grid.pack(fill='x', pady=(0, 16))
        for c in range(3):
            cat_grid.grid_columnconfigure(c, weight=1, uniform='cat_cols')

        # ── 4b. "MORE FROM THIS SERIES" BOTTOM SECTION ──────────────────────
        series_frame = ctk.CTkFrame(left_main, fg_color='transparent')
        series_hdr = ctk.CTkFrame(series_frame, fg_color='transparent')
        series_hdr.pack(fill='x', pady=(4, 6))
        ctk.CTkLabel(
            series_hdr, text=T('preview_more_from_series', fallback='More from this series'),
            text_color=TEXT_PRI,
            font=(ui_font(), 13, 'bold')).pack(side='left')
        series_count_lbl = ctk.CTkLabel(
            series_hdr, text='', text_color=TEXT_DIM,
            font=(ui_font(), 10, 'bold'))
        series_count_lbl.pack(side='left', padx=(8, 0))

        series_grid = ctk.CTkFrame(series_frame, fg_color='transparent')
        series_grid.pack(fill='x', pady=(0, 16))

        # Collect candidate pool for recommendations (direct related + browse grid + saved + view history)
        current_url = url
        all_candidates = []
        seen_cand_urls = set()
        is_search_all = bool(getattr(self, '_search_all_mode', False) or getattr(self, '_search_all_active', False))
        selected_site = getattr(self, '_site_key', '') or config.site_name_from_url(current_url) or (self._preview_video or {}).get('site_name', '')
        norm_sel_site = (selected_site or '').lower()

        def _add_cand(v):
            if not isinstance(v, dict):
                return
            u = (v.get('url') or v.get('page_url') or '').strip()
            if not u or u == current_url or u in seen_cand_urls:
                return
            cand_site = (v.get('site_name') or v.get('site') or config.site_name_from_url(u) or '').lower()
            if not is_search_all and norm_sel_site and cand_site and cand_site != norm_sel_site:
                return
            seen_cand_urls.add(u)
            cand_tags = []
            for k in ('tags', 'categories', 'keywords'):
                raw = v.get(k)
                if isinstance(raw, (list, tuple, set)):
                    for x in raw:
                        s = str(x).strip()
                        if s and s not in cand_tags:
                            cand_tags.append(s)
                elif raw:
                    for part in str(raw).split(','):
                        s = part.strip()
                        if s and s not in cand_tags:
                            cand_tags.append(s)
            all_candidates.append({
                'url': u,
                'title': v.get('title') or u,
                'thumbnail': v.get('thumbnail') or v.get('img') or '',
                'duration': v.get('duration') or '',
                'site_name': v.get('site_name') or config.site_name_from_url(u),
                'tags': cand_tags,
                'cover_url': v.get('cover_url') or '',
            })

        for v in (self._preview_video or {}).get('related_vids', []):
            _add_cand(v)

        for v in getattr(self, '_videos', []):
            _add_cand(v)

        for v in config.get_saved_videos():
            _add_cand(v)

        for v in config.get_view_history():
            _add_cand(v)

        # HanimeTV instant in-memory catalog candidate backfill
        if (selected_site == 'HanimeTV' or 'hanime.tv' in current_url.lower()) and len(all_candidates) < 25:
            try:
                from M3U8Sites.SiteHanimeTV import _load_catalog, _load_duration_cache
                cat = _load_catalog()
                dur_cache = _load_duration_cache()
                for item in cat:
                    slug = str(item.get('slug') or '')
                    cand_url = f'https://hanime.tv/videos/hentai/{slug}'
                    _add_cand({
                        'title': item.get('name') or slug,
                        'url': cand_url,
                        'thumbnail': item.get('poster_url') or item.get('cover_url') or '',
                        'img': item.get('poster_url') or item.get('cover_url') or '',
                        'duration': dur_cache.get(slug) or '',
                        'site_name': 'HanimeTV',
                        'cover_url': item.get('poster_url') or item.get('cover_url') or '',
                        'tags': item.get('tags') or item.get('genres') or [],
                    })
                    if len(all_candidates) >= 30:
                        break
            except Exception:
                pass

        # Fallback series search if candidate pool is small (< 16 items)
        if len(all_candidates) < 16:
            import re
            code_m = re.search(r'([a-zA-Z]{2,6})[\-_ ]*\d{3,5}', title_text or url, re.IGNORECASE)
            search_term = code_m.group(1).upper() if code_m else ''
            if search_term:
                try:
                    target_sites = list(SITES.keys()) if is_search_all else [selected_site or getattr(self, '_site_key', 'MissAV')]
                    for s_k in target_sites:
                        browser_cls = SITES.get(s_k, {}).get('browser')
                        if browser_cls and hasattr(browser_cls, 'search'):
                            extra_vids = browser_cls.search(search_term)
                            if isinstance(extra_vids, list):
                                for ev in extra_vids:
                                    _add_cand(ev)
                except Exception:
                    pass

        # If still < 16, search using tags from the preview video
        if len(all_candidates) < 16:
            v_tags = (self._preview_video or {}).get('tags') or []
            tag_terms = [t for t in v_tags if isinstance(t, str) and len(t) >= 2]
            target_sites = list(SITES.keys()) if is_search_all else [selected_site or getattr(self, '_site_key', 'MissAV')]
            for term in tag_terms[:2]:
                for s_k in target_sites:
                    try:
                        browser_cls = SITES.get(s_k, {}).get('browser')
                        if browser_cls and hasattr(browser_cls, 'search'):
                            extra_vids = browser_cls.search(term)
                            if isinstance(extra_vids, list):
                                for ev in extra_vids:
                                    _add_cand(ev)
                    except Exception:
                        pass
                if len(all_candidates) >= 20:
                    break

        # Dynamic rotation per preview session so every session shows fresh related videos
        shift = (getattr(self, '_preview_gen', 0) * 3) % max(len(all_candidates), 1)
        rotated_pool = all_candidates[shift:] + all_candidates[:shift]

        # "More from this category": prefer the videos sharing the most tags with
        # the currently played video. Same-code cross-site copies are excluded.
        current_code = video_code(self._preview_video or {})
        tag_pool = []
        for i, v in enumerate(rotated_pool):
            if current_code and video_code(v) == current_code:
                continue
            v['_tag_set'] = self._video_tag_set(v)
            v['_tag_order'] = i
            tag_pool.append(v)
        self._preview_category_pool = tag_pool
        self._preview_category_grid = cat_grid
        self._preview_category_gen = getattr(self, '_preview_gen', 0)
        self._preview_category_enriching = False

        ranked = self._rank_category_pool(tag_pool)
        display_vids = ranked[:3] or rotated_pool[:3]
        used_category_urls = {v['url'] for v in display_vids}

        self._render_more_category_cards(cat_grid, display_vids, self._preview_gen)
        self._enrich_category_tags(cat_grid, self._preview_gen)

        # Series Detection & Discovery
        cur_series_base, cur_series_part, cur_series_label = extract_series_info(self._preview_video or {})
        initial_series_vids = []
        seen_series_urls = set()

        if cur_series_base:
            cur_item = dict(self._preview_video or {})
            cur_item['_series_part'] = cur_series_part
            cur_item['_series_label'] = cur_series_label
            if current_url:
                cur_item['url'] = current_url
                seen_series_urls.add(current_url)
                initial_series_vids.append(cur_item)

            for cand in all_candidates:
                cand_u = (cand.get('url') or cand.get('page_url') or '').strip()
                if cand_u and cand_u not in seen_series_urls and is_same_series(cand, self._preview_video):
                    _, cand_p, cand_l = extract_series_info(cand)
                    cand['_series_part'] = cand_p
                    cand['_series_label'] = cand_l
                    seen_series_urls.add(cand_u)
                    initial_series_vids.append(cand)

        if len(initial_series_vids) >= 1:
            self._render_more_series_cards(series_frame, series_grid, series_count_lbl, initial_series_vids, self._preview_gen)
        else:
            series_frame.pack_forget()

        if cur_series_base:
            self._discover_series_videos_bg(
                cur_series_base, series_frame, series_grid, series_count_lbl,
                initial_series_vids, seen_series_urls, self._preview_gen
            )

        # ── 5. RELATED VIDEOS (DYNAMIC RESPONSIVE CONTAINER) ─────────────────
        bottom_related = ctk.CTkFrame(left_main, fg_color='transparent')
        bottom_related.pack(fill='x', pady=(8, 16))

        related_candidates = [v for v in rotated_pool if v['url'] not in used_category_urls]
        related_vids = list(related_candidates[:10])
        if len(related_vids) < 10:
            for v in rotated_pool:
                if v not in related_vids and v.get('url') != current_url:
                    related_vids.append(v)
                    if len(related_vids) >= 10:
                        break
        if not related_vids:
            related_vids = list(rotated_pool[:10])

        self._preview_left_main = left_main
        self._preview_right_sidebar = right_sidebar
        self._preview_bottom_related = bottom_related
        self._preview_related_vids = related_vids
        self._preview_related_pool = rotated_pool
        self._preview_shown_related_urls = {v.get('url') for v in related_vids if v.get('url')}
        self._preview_layout_mode = None
        self._preview_layout_cols = None

        try:
            w = self.winfo_width() / max(self._get_window_scaling(), 1.0)
            if w <= 1:
                w = 1200
        except Exception:
            w = 1200

        self._update_preview_layout(w)

    def _update_preview_action_buttons(self):
        if getattr(self, '_browse_mode', '') != 'preview':
            return
        preview_source = getattr(self, '_preview_source', None)
        url = (preview_source.page_url if preview_source else '') or (getattr(self, '_preview_video', {}) or {}).get('url', '')
        if not url:
            return

        items = getattr(self, '_dlmgr').get_items() if hasattr(self, '_dlmgr') else []
        dl_item = next((i for i in items if i.url == url), None)

        q_btn = getattr(self, '_preview_q_btn', None)
        dl_btn = getattr(self, '_preview_dl_btn', None)

        # Check if item is enqueued/actively downloading
        is_enqueued = False
        if dl_item is not None:
            is_active = (hasattr(self._dlmgr, '_active') and url in self._dlmgr._active)
            is_pending = (hasattr(self._dlmgr, '_pending') and any(t.url == url for t in self._dlmgr._pending))
            is_dl_state = (dl_item.state in ('下載中', '準備中', '字幕準備中', '字幕辨識中', '字幕翻譯中', '已下載'))
            is_enqueued = is_active or is_pending or is_dl_state

        # Green "Download Selected" style tokens for active/queued state
        GREEN_BG = SUCCESS_DIM
        GREEN_BORDER = SUCCESS
        GREEN_HOVER = ('#D4EAD9', '#254A36')
        GREEN_TEXT = SUCCESS

        # Accent "Download Selected" style tokens for idle download button
        _acc = ACCENT[0] if isinstance(ACCENT, (tuple, list)) else str(ACCENT or '')
        _acc_dark = ACCENT[1] if isinstance(ACCENT, (tuple, list)) else str(ACCENT or '')
        ACCENT_BG = (_dim_color(_acc, '#FFFFFF', 0.12), _dim_color(_acc_dark, '#16161B', 0.18))
        ACCENT_BORDER = ACCENT
        ACCENT_HOVER_COLOR = (_brighten(ACCENT_BG[0], 1.08), _brighten(ACCENT_BG[1], 1.08))
        ACCENT_TEXT = ACCENT

        # 1. Update Add to Queue Button: Green "Download Selected" style when queued, outline when not.
        if q_btn:
            try:
                if q_btn.winfo_exists():
                    if dl_item is not None:
                        q_btn.configure(
                            text=' ' + T('add_to_queue'),
                            image=getattr(self, '_plus_icon', None),
                            fg_color=GREEN_BG,
                            border_width=1,
                            border_color=GREEN_BORDER,
                            hover_color=GREEN_HOVER,
                            text_color=GREEN_TEXT,
                            width=110,
                            font=(ui_font(), 10, 'bold')
                        )
                    else:
                        q_btn.configure(
                            text=' ' + T('add_to_queue'),
                            image=getattr(self, '_plus_icon', None),
                            fg_color='transparent',
                            border_width=1,
                            border_color=BORDER_HOVER,
                            hover_color=BG_CARD_HOVER,
                            text_color=TEXT_PRI,
                            width=110,
                            font=(ui_font(), 10)
                        )
            except Exception:
                pass

        # 2. Update Download Button: Green "Download Selected" style with "Downloading (52%)" WITHOUT ICON when downloading/enqueued!
        if dl_btn:
            try:
                if dl_btn.winfo_exists():
                    if is_enqueued and dl_item is not None:
                        st = dl_item.progress
                        state = dl_item.state
                        if state == '已下載':
                            dl_btn.configure(
                                text=f"{T('download_btn')} (100%)",
                                image=None,
                                fg_color=GREEN_BG,
                                border_width=1,
                                border_color=GREEN_BORDER,
                                hover_color=GREEN_HOVER,
                                text_color=GREEN_TEXT,
                                width=130,
                                font=(ui_font(), 10, 'bold')
                            )
                        else:
                            pct = max(0, min(100, int(st)))
                            dl_text = f"{T('preview_downloading')} ({pct}%)"
                            dl_btn.configure(
                                text=dl_text,
                                image=None,  # No icon inside download button when downloading!
                                fg_color=GREEN_BG,
                                border_width=1,
                                border_color=GREEN_BORDER,
                                hover_color=GREEN_HOVER,
                                text_color=GREEN_TEXT,
                                width=140,
                                font=(ui_font(), 10, 'bold')
                            )
                    else:
                        dl_btn.configure(
                            text=' ' + T('download_btn'),
                            image=getattr(self, '_dl_icon', None),
                            fg_color='transparent',
                            border_width=1,
                            border_color=BORDER_HOVER,
                            hover_color=BG_CARD_HOVER,
                            text_color=TEXT_PRI,
                            width=110,
                            font=(ui_font(), 10, 'bold')
                        )
            except Exception:
                pass

    def _shuffle_preview_related(self):
        if getattr(self, '_browse_mode', '') != 'preview':
            return
        pool = list(getattr(self, '_preview_related_pool', []) or [])
        cur_url = (getattr(self, '_preview_video', {}) or {}).get('url', '')
        shown = set(getattr(self, '_preview_shown_related_urls', set()))

        pool = [v for v in pool if v.get('url') and v.get('url') != cur_url]
        if not pool:
            return

        import random
        unseen = [v for v in pool if v.get('url') not in shown]
        if len(unseen) >= 10:
            new_selection = random.sample(unseen, 10)
        elif unseen:
            filler = [v for v in pool if v.get('url') not in {u.get('url') for u in unseen}]
            new_selection = unseen + random.sample(filler, min(10 - len(unseen), len(filler)))
        else:
            shown.clear()
            new_selection = random.sample(pool, min(10, len(pool)))

        if len(new_selection) < 10:
            for v in pool:
                if v not in new_selection and v.get('url') != cur_url:
                    new_selection.append(v)
                    if len(new_selection) >= 10:
                        break

        for v in new_selection:
            shown.add(v.get('url'))
        self._preview_shown_related_urls = shown
        self._preview_related_vids = new_selection
        self._preview_layout_mode = None
        self._preview_layout_cols = None
        try:
            w = self.winfo_width() / max(self._get_window_scaling(), 1.0)
            if w <= 1:
                w = 1200
        except Exception:
            w = 1200
        self._update_preview_layout(w)

    def _update_preview_layout(self, logical_width: float):
        if getattr(self, '_browse_mode', '') != 'preview':
            return

        left_main = getattr(self, '_preview_left_main', None)
        right_sidebar = getattr(self, '_preview_right_sidebar', None)
        bottom_container = getattr(self, '_preview_bottom_related', None)
        related_vids = getattr(self, '_preview_related_vids', [])

        if not left_main or not right_sidebar or not bottom_container:
            return

        if logical_width >= 750:
            target_mode = 'side_by_side'
            target_cols = 1
        elif logical_width >= 560:
            target_mode = 'bottom_grid'
            target_cols = 2
        else:
            target_mode = 'bottom_grid'
            target_cols = 1

        curr_mode = getattr(self, '_preview_layout_mode', None)
        curr_cols = getattr(self, '_preview_layout_cols', None)

        if curr_mode == target_mode and curr_cols == target_cols:
            return

        self._preview_layout_mode = target_mode
        self._preview_layout_cols = target_cols

        # Clear existing children of right_sidebar and bottom_container
        for w in list(right_sidebar.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass

        for w in list(bottom_container.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass

        if target_mode == 'side_by_side':
            bottom_container.pack_forget()
            left_main.pack_forget()
            right_sidebar.pack_forget()
            right_sidebar.configure(width=340)
            right_sidebar.pack(side='right', fill='y', padx=(0, 24))
            left_main.pack(side='left', fill='both', expand=True, padx=(0, 16))

            hdr_frame = ctk.CTkFrame(right_sidebar, fg_color='transparent')
            hdr_frame.pack(fill='x', padx=10, pady=(12, 10))

            ctk.CTkButton(
                hdr_frame,
                text='←',
                width=24,
                height=24,
                corner_radius=4,
                fg_color='transparent',
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI,
                font=(ui_font(), 15, 'bold'),
                command=self._preview_navigate_back
            ).pack(side='left', padx=(0, 6))

            ctk.CTkLabel(
                hdr_frame, text='Related Videos', text_color=TEXT_PRI,
                font=(ui_font(), 14, 'bold')).pack(side='left', padx=(0, 8))

            shuffle_btn = ctk.CTkButton(
                hdr_frame,
                text='Shuffle',
                width=60,
                height=24,
                corner_radius=12,
                fg_color=BG_CARD,
                border_width=1,
                border_color=BORDER,
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_SEC,
                font=(ui_font(), 10, 'bold'),
                command=self._shuffle_preview_related
            )
            shuffle_btn.pack(side='right', padx=(8, 0))

            for rv in related_vids:
                self._render_single_related_card(right_sidebar, rv, is_grid=False)
        else:
            right_sidebar.pack_forget()
            left_main.pack_forget()
            left_main.pack(side='left', fill='both', expand=True, padx=(0, 16))
            bottom_container.pack(fill='x', pady=(8, 16))
            hdr_frame = ctk.CTkFrame(bottom_container, fg_color='transparent')
            hdr_frame.pack(fill='x', pady=(12, 8))

            ctk.CTkButton(
                hdr_frame,
                text='←',
                width=24,
                height=24,
                corner_radius=4,
                fg_color='transparent',
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI,
                font=(ui_font(), 15, 'bold'),
                command=self._preview_navigate_back
            ).pack(side='left', padx=(0, 6))

            ctk.CTkLabel(
                hdr_frame, text='Related Videos', text_color=TEXT_PRI,
                font=(ui_font(), 14, 'bold')).pack(side='left', padx=(0, 8))

            shuffle_btn = ctk.CTkButton(
                hdr_frame,
                text='Shuffle',
                width=60,
                height=24,
                corner_radius=12,
                fg_color=BG_CARD,
                border_width=1,
                border_color=BORDER,
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_SEC,
                font=(ui_font(), 10, 'bold'),
                command=self._shuffle_preview_related
            )
            shuffle_btn.pack(side='right', padx=(8, 0))

            grid_frame = ctk.CTkFrame(bottom_container, fg_color='transparent')
            grid_frame.pack(fill='x', pady=(0, 16))

            row_frame = None
            for idx, rv in enumerate(related_vids):
                col_idx = idx % target_cols
                if col_idx == 0:
                    row_frame = ctk.CTkFrame(grid_frame, fg_color='transparent')
                    row_frame.pack(fill='x', pady=4)
                    for c in range(target_cols):
                        row_frame.grid_columnconfigure(c, weight=1, uniform='rel_cols')
                self._render_single_related_card(row_frame, rv, is_grid=True, cols=target_cols, col_idx=col_idx)

    def _render_single_related_card(self, parent, rv: dict, is_grid: bool = False, cols: int = 1, col_idx: int = 0):
        r_url = rv.get('url', '')
        r_title = rv.get('title', '')
        r_dur = rv.get('duration', '')
        r_thumb = rv.get('thumbnail') or rv.get('img') or rv.get('poster_url') or rv.get('cover_url') or ''
        r_is_sel = r_url in getattr(self, '_selected_urls', set())

        rcard = ctk.CTkFrame(
            parent, fg_color=BG_CARD,
            corner_radius=CARD_RADIUS,
            border_width=2 if r_is_sel else 1,
            border_color=ACCENT if r_is_sel else BORDER_CARD)

        if is_grid:
            rcard.grid(row=0, column=col_idx, padx=4, pady=4, sticky='nsew')
            img_height = 115 if cols == 3 else (135 if cols == 2 else 155)
            wrap_w = 200 if cols == 3 else (310 if cols == 2 else 540)
        else:
            rcard.pack(fill='x', padx=2, pady=6)
            img_height = 180
            wrap_w = 320

        r_cover_url = rv.get('cover_url') or ''
        has_r_cover = bool(r_cover_url and r_cover_url != r_thumb)

        # Top Preview Image Container (framed preview holder)
        rthumb_holder = ctk.CTkFrame(rcard, fg_color='#0a0a0d', height=img_height, corner_radius=6)
        rthumb_holder.pack(fill='x', padx=6, pady=(6, 0))
        rthumb_holder.pack_propagate(False)

        rlbl = ctk.CTkLabel(rthumb_holder, text='', text_color=TEXT_DIM, font=(ui_font(), 9))
        rlbl.pack(fill='both', expand=True)
        if r_thumb:
            self._load_thumb_async(
                r_thumb, rlbl, self._preview_gen, self._build_gen,
                getattr(self, '_site_key', ''), enable_blur=has_r_cover)

        r_dur_lbl = ctk.CTkLabel(
            rthumb_holder, text=f' {r_dur} ' if r_dur else '', text_color=WHITE, fg_color='#000000',
            corner_radius=4, font=('Consolas', 8, 'bold'))
        if r_dur:
            r_dur_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-4, y=-4)
        elif r_url and ('hanime.tv' in r_url.lower() or 'tnaflix.com' in r_url.lower()):
            def _fetch_rel_dur_bg(card_url=r_url, card_lbl=r_dur_lbl, card_dict=rv, my_pgen=getattr(self, '_preview_gen', 0)):
                try:
                    resolved_dur = self._resolve_video_duration_fast(card_url)
                    if resolved_dur and my_pgen == getattr(self, '_preview_gen', 0):
                        card_dict['duration'] = resolved_dur
                        def _apply():
                            try:
                                if card_lbl.winfo_exists():
                                    card_lbl.configure(text=f' {resolved_dur} ')
                                    card_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-4, y=-4)
                                    card_lbl.lift()
                            except Exception:
                                pass
                        self.after(0, _apply)
                except Exception:
                    pass
            if hasattr(self, '_dur_executor') and self._dur_executor:
                self._dur_executor.submit(_fetch_rel_dur_bg)
            else:
                threading.Thread(target=_fetch_rel_dur_bg, daemon=True).start()

        r_cover_widgets = []
        if has_r_cover:
            if is_grid:
                rcov_h = 86 if cols == 3 else (102 if cols == 2 else 118)
                rcov_w = int(round(rcov_h * 0.68))
            else:
                rcov_h = 166
                rcov_w = 114
            rcov_frame = ctk.CTkFrame(
                rthumb_holder, fg_color='#0a0a0f',
                corner_radius=4,
                border_width=1,
                border_color='#404055',
                width=rcov_w, height=rcov_h)
            rcov_frame.place(relx=0.0, rely=0.5, anchor='w', x=6)
            rcov_frame.pack_propagate(False)

            rcov_lbl = ctk.CTkLabel(rcov_frame, text='', fg_color='transparent')
            rcov_lbl.pack(fill='both', expand=True)

            self._load_cover_overlay_async(
                r_cover_url, rcov_lbl, rcov_w, rcov_h,
                self._preview_gen, self._build_gen, getattr(self, '_site_key', '')
            )
            r_cover_widgets = [rcov_frame, rcov_lbl]

        # Subtitle and Dub outline badges — bottom-left of thumbnail
        try:
            _sub_cache = SubtitleCache()
        except Exception:
            _sub_cache = None
        _sub_dest_var = getattr(self, '_dest_var', None)
        _sub_dest = _sub_dest_var.get() if _sub_dest_var is not None else getattr(self, '_dest', '')
        _sub_listing_url = getattr(self, '_current_base_url', '')
        try:
            card_badges = _detect_video_card_badges(
                rv, dest=_sub_dest, cache=_sub_cache,
                listing_url=_sub_listing_url)
        except Exception:
            card_badges = []
        sub_badges = []
        if card_badges:
            _bx = (rcov_w + 10) if has_r_cover else 5
            for b in card_badges:
                _text = b['text']
                _color = b['color']
                _w = max(26, len(_text) * 7 + 10)
                _badge = ctk.CTkLabel(
                    rthumb_holder, text=_text,
                    width=_w, height=16, corner_radius=2,
                    border_width=1, border_color=_color,
                    fg_color=('#101018', '#101018'), text_color=_color,
                    font=('Consolas', 8, 'bold'))
                _badge.place(
                    relx=0, rely=1.0, anchor='sw', x=_bx, y=-4)
                _badge.lift()
                sub_badges.append(_badge)
                _bx += _w + 4

        # Details Section
        rinfo = ctk.CTkFrame(rcard, fg_color='transparent')
        rinfo.pack(fill='x', padx=8, pady=(6, 8))

        r_title_lbl = ctk.CTkLabel(
            rinfo, text=r_title, text_color=TEXT_PRI,
            font=(ui_font(), 10, 'bold'), wraplength=wrap_w, justify='left')
        r_title_lbl.pack(anchor='w', fill='x', pady=(0, 4))
        ToolTip(r_title_lbl, r_title)

        rbadges = ctk.CTkFrame(rinfo, fg_color='transparent')
        rbadges.pack(anchor='w', fill='x')

        ctk.CTkLabel(
            rbadges, text=getattr(self, '_site_key', 'JAVXY'), text_color=TEXT_DIM,
            fg_color=BG_SIDEBAR, corner_radius=4, height=18, padx=6,
            font=(ui_font(), 9, 'bold')).pack(side='left', padx=(0, 6))

        ctk.CTkLabel(
            rbadges, text='1080p', text_color=TEXT_DIM,
            fg_color=BG_SIDEBAR, corner_radius=4, height=18, padx=6,
            font=(ui_font(), 9)).pack(side='left')

        r_is_saved = config.is_video_saved(r_url)
        r_heart_img = getattr(self, '_heart_active_icon', None) if r_is_saved else getattr(self, '_heart_icon', None)
        r_heart_text = '' if r_heart_img else ('🔖' if r_is_saved else '🏷')

        r_heart_btn = ctk.CTkButton(
            rbadges, text=r_heart_text, image=r_heart_img,
            width=24, height=22, corner_radius=4,
            fg_color='transparent',
            border_width=0,
            hover_color=BG_CARD_HOVER, text_color=ACCENT if r_is_saved else TEXT_PRI,
        )
        r_heart_btn.configure(
            command=lambda item=rv, u=r_url, b=r_heart_btn: self._on_card_heart_click(item, u, b)
        )
        r_heart_btn.pack(side='right')

        def _bind_rv(widget, item=rv, frame=rcard, sel=r_is_sel):
            widget.bind('<Button-1>', lambda e: self._open_preview(item))
            widget.configure(cursor='hand2')
            def _on_enter(e):
                if not sel:
                    frame.configure(border_color=BORDER_HOVER)
            def _on_leave(e):
                if not sel:
                    frame.configure(border_color=BORDER_CARD)
            try:
                widget.bind('<Enter>', _on_enter, add='+')
                widget.bind('<Leave>', _on_leave, add='+')
            except Exception:
                pass

        _bind_rv(rcard)
        _bind_rv(rthumb_holder)
        _bind_rv(rlbl)
        for _cw in r_cover_widgets:
            _bind_rv(_cw)
        _bind_rv(rinfo)
        for _bw in sub_badges:
            _bind_rv(_bw)

        if has_r_cover:
            rlbl._enable_blur = True
            def _on_rel_enter(_e=None, lbl=rlbl):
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

            def _on_rel_leave(_e=None, c=rcard, lbl=rlbl):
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

            for _w in (rcard, rthumb_holder, rlbl, rinfo, r_title_lbl, r_heart_btn, *r_cover_widgets, *sub_badges):
                try:
                    _w.bind('<Enter>', _on_rel_enter, add='+')
                    _w.bind('<Leave>', _on_rel_leave, add='+')
                except Exception:
                    pass
