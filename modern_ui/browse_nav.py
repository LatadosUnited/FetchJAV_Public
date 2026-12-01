"""Browse tab navigation: tab layout, sites and categories, page loading,
search, Hanime1 filters, entity pages (actress/director/studio/tag) and sidebar.

Mixed into gui_modern.ModernApp; methods rely on attributes ModernApp sets up.
"""

import re
import threading
import tkinter as tk

import customtkinter as ctk

import config
import site_i18n
from M3U8Sites.M3U8Crawler import MirrorsBlockedError
from M3U8Sites.SiteHanime1 import HANIME1_FILTER_TAG_GROUPS, Hanime1Browser
from M3U8Sites.SiteHanimeTV import HanimeTVBrowser
from M3U8Sites.SiteJableTV import JableTVBrowser
from M3U8Sites.SiteMissAV import MissAVBrowser
from M3U8Sites.SiteSupJav import SupJavBrowser
from M3U8Sites.SiteTnaFlix import TnaFlixBrowser
from locales import T, ui_font
from ui_theme import (
    ACCENT, ACCENT_DIM, ACCENT_HOVER,
    BG_CARD, BG_CARD_HOVER, BG_DARK, BG_INPUT, BG_SECTION, BG_SIDEBAR,
    BORDER, BORDER_CARD, BORDER_HOVER, CARD_RADIUS, CONTROL_RADIUS,
    TEXT_DIM, TEXT_PRI, TEXT_SEC, WHITE,
)

from modern_ui.crumbs import _crumb
from modern_ui.sites import (
    SITES, _ALL_SITE_KEYS, JABLE_EN_TAG_GROUPS, MISS_AV_HEADER_NAV,
    fetch_page_data,
)
from modern_ui.widgets import SiteSelectorBar, ToolTip


class BrowseNavMixin:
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
            (getattr(self, '_current_page_entity', None) or {}).get('name', '')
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
