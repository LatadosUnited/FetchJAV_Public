"""Downloads tab of the modern UI: queue actions and the incremental download list.

Mixed into gui_modern.ModernApp; methods rely on attributes ModernApp sets up
(self._dlmgr, self._dest_var, self._dl_scroll, ...).
"""

import re
import threading
import tkinter as tk

import customtkinter as ctk

import config
import M3U8Sites
from M3U8Sites.M3U8Crawler import MirrorsBlockedError
from M3U8Sites.SiteJableTV import JableTVBrowser
from M3U8Sites.SiteMissAV import MissAVBrowser
from M3U8Sites.SiteSupJav import SupJavBrowser
from locales import T, state_label, ui_font
from ui_theme import (
    ACCENT, ACCENT_DIM, BG_BADGE, BG_CARD, BG_CARD_HOVER, BG_DARK, BG_INPUT,
    BG_SECTION, BORDER, BORDER_CARD, BORDER_HOVER, CARD_RADIUS, CONTROL_RADIUS,
    ERROR_C, ERROR_DIM, SUCCESS, SUCCESS_DIM, TEXT_DIM, TEXT_PRI, TEXT_SEC,
    WARNING, WARNING_DIM, WHITE,
)
from video_identity import trusted_chinese_subtitle_evidence

from modern_ui.downloads import CSV_PATH, DownloadItem, ERR_BLOCKED, _visible_window

MAX_VISIBLE_ROWS = 200
ROW_BUILD_BUDGET = 40


class DownloadsTabMixin:

    # ── Download Tab ─────────────────────────────────────────────────
    def _build_download_tab(self):
        tab = self._tab_frames['download']

        # ── Input section ───────────────────────────────────────────
        input_frame = ctk.CTkFrame(tab, fg_color=BG_SECTION, corner_radius=0)
        input_frame.pack(fill='x')

        # Save location (Save to field with embedded browse & open icons + speed dropdown inline)
        row1 = ctk.CTkFrame(input_frame, fg_color='transparent')
        row1.pack(fill='x', padx=20, pady=(16, 12))

        ctk.CTkLabel(row1, text=T('save_location'), text_color=TEXT_SEC, width=86,
                     font=(ui_font(), 11, 'bold'), anchor='w').pack(side='left')

        # Container for Save To entry with integrated browse & open icons inside
        browse_save_to = ctk.CTkFrame(
            row1, fg_color=BG_INPUT, border_color=BORDER, border_width=1,
            corner_radius=CONTROL_RADIUS, height=36
        )
        browse_save_to.pack(side='left', fill='x', expand=True, padx=(0, 10))
        browse_save_to.pack_propagate(False)

        self._dest_var = ctk.StringVar(value=self._dest)
        dest_entry = ctk.CTkEntry(
            browse_save_to, textvariable=self._dest_var,
            height=34, corner_radius=0,
            fg_color='transparent', border_width=0,
            text_color=TEXT_PRI, font=(ui_font(), 11)
        )
        dest_entry.pack(side='left', fill='x', expand=True, padx=(8, 4))

        # Integrated Browse & Open icons inside entry container
        if getattr(self, '_browse_icon', None):
            btn_browse = ctk.CTkButton(
                browse_save_to, text='', image=self._browse_icon, width=28, height=28,
                fg_color='transparent', hover_color=BG_CARD_HOVER, corner_radius=4,
                command=self._pick_dest
            )
            btn_browse.pack(side='right', padx=(0, 4))
        else:
            btn_browse = ctk.CTkButton(
                browse_save_to, text=T('browse_folder'), width=60, height=28,
                fg_color='transparent', hover_color=BG_CARD_HOVER, corner_radius=4,
                text_color=TEXT_PRI, font=(ui_font(), 10),
                command=self._pick_dest
            )
            btn_browse.pack(side='right', padx=(0, 4))

        if getattr(self, '_open_icon', None):
            btn_open = ctk.CTkButton(
                browse_save_to, text='', image=self._open_icon, width=28, height=28,
                fg_color='transparent', hover_color=BG_CARD_HOVER, corner_radius=4,
                command=self._open_dest_folder
            )
            btn_open.pack(side='right', padx=(0, 2))
        else:
            btn_open = ctk.CTkButton(
                browse_save_to, text=T('open_btn'), width=50, height=28,
                fg_color='transparent', hover_color=BG_CARD_HOVER, corner_radius=4,
                text_color=TEXT_PRI, font=(ui_font(), 10),
                command=self._open_dest_folder
            )
            btn_open.pack(side='right', padx=(0, 2))

        # Speed limit dropdown inline in Row 1 on right
        speed = ctk.CTkFrame(row1, fg_color='transparent')
        speed.pack(side='right')
        ctk.CTkLabel(speed, text=T('speed_limit'), text_color=TEXT_DIM,
                     font=(ui_font(), 10)).pack(side='left', padx=(0, 8))
        self._speed_var = ctk.StringVar(value=self._speed_label())
        ctk.CTkOptionMenu(
            speed, values=self._speed_values(), variable=self._speed_var,
            command=self._on_speed_change, width=118, height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=BG_CARD, button_color=BG_CARD,
            button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
            dropdown_text_color=WHITE, dynamic_resizing=False,
            font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
        ).pack(side='left')

        # Download URL row with inline action controls (Download dropdown, Cancel All, Clear)
        row2 = ctk.CTkFrame(input_frame, fg_color='transparent')
        row2.pack(fill='x', padx=20, pady=(0, 16))

        ctk.CTkLabel(row2, text=T('url_label'), text_color=TEXT_SEC, width=86,
                     font=(ui_font(), 11, 'bold'), anchor='w').pack(side='left')

        self._dl_url_var = ctk.StringVar(value=self._url_input)
        ctk.CTkEntry(
            row2, textvariable=self._dl_url_var,
            height=36, corner_radius=CONTROL_RADIUS,
            fg_color=BG_INPUT, border_color=BORDER, border_width=1,
            text_color=TEXT_PRI, font=('Consolas', 10)
        ).pack(side='left', fill='x', expand=True, padx=(0, 10))

        # Inline actions right side of Row 2
        # Download dropdown (Download & Download All) - styled identically to Home page select dropdown
        dl_opt_single = T('download_btn')
        dl_opt_all = T('download_all_btn')
        self._dl_action_var = ctk.StringVar(value=dl_opt_single)

        def _on_dl_action(choice: str):
            self._dl_action_var.set(choice)
            if choice == dl_opt_all or T('download_all_btn') in choice:
                self._download_all()
            else:
                self._download_url()

        ctk.CTkOptionMenu(
            row2, values=[dl_opt_single, dl_opt_all],
            variable=self._dl_action_var,
            command=_on_dl_action, width=130, height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=BG_CARD, button_color=BG_CARD,
            button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
            dropdown_text_color=WHITE, dynamic_resizing=False,
            font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
        ).pack(side='left', padx=(0, 6))

        ctk.CTkButton(
            row2, text=T('cancel_all'), width=88, height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=ERROR_C,
            command=self._cancel_all
        ).pack(side='left', padx=(0, 6))

        ctk.CTkButton(
            row2, text=T('clear_list'), width=70, height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            command=self._clear_queue
        ).pack(side='left')

        # Separator under input section
        ctk.CTkFrame(tab, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')

        # ── Download list ───────────────────────────────────────────
        self._dl_scroll = ctk.CTkScrollableFrame(
            tab, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._dl_scroll.pack(fill='both', expand=True)

    # ── Download actions ─────────────────────────────────────────────
    def _add_selected_to_queue(self):
        dest = self._dest_var.get() or 'download'
        for url in list(self._selected_urls):
            if M3U8Sites.VaildateUrl(url):
                self._dlmgr.add_item(
                    url, state='等待中', dest=dest,
                    source_subtitle_evidence=(
                        self._selected_source_subtitle_evidence.get(
                            url, ())))
        n = len(self._selected_urls)
        self._clear_selection_in_place()
        print(f'已加入 {n} 部到清單')

    def _download_selected(self):
        dest = self._dest_var.get() or 'download'
        for url in list(self._selected_urls):
            if M3U8Sites.VaildateUrl(url):
                self._dlmgr.add_item(
                    url, state='等待中', dest=dest,
                    source_subtitle_evidence=(
                        self._selected_source_subtitle_evidence.get(
                            url, ())))
                self._dlmgr.enqueue(url, dest)
        n = len(self._selected_urls)
        self._clear_selection_in_place()
        print(f'{n} 部開始下載')

    def _download_url(self):
        url = self._dl_url_var.get().strip()
        if not url:
            return
        # Direct video URL
        if M3U8Sites.VaildateUrl(url):
            dest = self._dest_var.get() or 'download'
            self._dlmgr.add_item(url, state='等待中', dest=dest)
            self._dlmgr.enqueue(url, dest)
            self._dl_url_var.set('')
            return
        # Listing / actress / category URL — crawl all videos
        if self._is_listing_url(url):
            self._dl_url_var.set('')
            self._status_lbl.configure(text=T('crawling_url'))
            dest = self._dest_var.get() or 'download'
            threading.Thread(target=self._crawl_listing, args=(url, dest),
                             daemon=True).start()
            return
        self._status_lbl.configure(text=T('url_not_supported'))
        print(T('url_not_supported') + f': {url}')

    def _is_listing_url(self, url: str) -> bool:
        """Check if URL is a JableTV, MissAV, or SupJav listing/category/actress page."""
        if re.match(r'https://(?:www\.)?supjav\.com/(?:(?:zh|ja)/)?\d+\.html$', url):
            return False
        return (bool(re.match(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/', url)) or
                bool(re.match(r'https://(?:www\.)?(?:missav\.(?:ai|ws|live)|missav123\.com)/', url)) or
                bool(re.match(r'https://(?:www\.)?supjav\.com/', url)))

    def _crawl_listing(self, url: str, dest: str):
        """Crawl a listing URL across all pages; add every video to the queue."""
        gen = self._build_gen
        seen: set[str] = set()
        is_jable = bool(re.match(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/', url))
        is_supjav = bool(re.match(r'https://(?:www\.)?supjav\.com/', url))
        max_pages = 50

        for page in range(1, max_pages + 1):
            if self._is_closing:
                return
            try:
                if is_jable:
                    if page == 1:
                        page_url = url
                    elif '?' in url:
                        page_url = f'{url}&from={page}'
                    else:
                        page_url = f'{url.rstrip("/")}/?from={page}'
                    videos = JableTVBrowser.fetch_page(page_url)
                elif is_supjav:
                    page_url = SupJavBrowser.page_url(url, page)
                    videos = SupJavBrowser.fetch_page(page_url)
                else:
                    page_url = MissAVBrowser.page_url(url, page)
                    videos = MissAVBrowser.fetch_page(page_url)
            except MirrorsBlockedError as e:
                print(f'[crawl] page {page} blocked: {e}')
                self._ui(lambda: self._status_lbl.configure(text=T('mirrors_blocked')),
                         gen=gen)
                return
            except Exception as e:
                print(f'[crawl] page {page} error: {e}')
                break

            if not videos:
                if page == 1:
                    print(f'[crawl] No videos found on first page: {url}')
                break

            new_count = 0
            for v in videos:
                video_url = v.get('url', '')
                if video_url and video_url not in seen and M3U8Sites.VaildateUrl(video_url):
                    seen.add(video_url)
                    new_count += 1
                    name = v.get('title', '')
                    candidate = dict(v)
                    candidate['_site'] = (
                        'JableTV' if is_jable
                        else 'SupJav' if is_supjav
                        else 'MissAV')
                    candidate['_source_listing_url'] = url
                    self._dlmgr.add_item(
                        video_url, name=name, state='等待中', dest=dest,
                        source_subtitle_evidence=(
                            trusted_chinese_subtitle_evidence(candidate)))
                    self._dlmgr.enqueue(video_url, dest)

            if new_count == 0:
                break  # No new videos on this page, stop

            self._ui(lambda n=len(seen): self._status_lbl.configure(
                text=T('crawling_url') + f' ({n})'), gen=gen)

        n = len(seen)
        self._ui(lambda: self._status_lbl.configure(
            text=T('crawl_added', n=n)), gen=gen)

    def _download_all(self):
        # If the URL field has a listing URL, crawl it first
        url = self._dl_url_var.get().strip()
        if url:
            if M3U8Sites.VaildateUrl(url):
                dest = self._dest_var.get() or 'download'
                self._dlmgr.add_item(url, state='等待中', dest=dest)
                self._dlmgr.enqueue(url, dest)
                self._dl_url_var.set('')
            elif self._is_listing_url(url):
                self._dl_url_var.set('')
                self._status_lbl.configure(text=T('crawling_url'))
                dest = self._dest_var.get() or 'download'
                threading.Thread(target=self._crawl_listing, args=(url, dest),
                                 daemon=True).start()
                return
        dest = self._dest_var.get() or 'download'
        count = 0
        for item in self._dlmgr.get_items():
            # Skip items that are already active or completed; queued ('等待中')
            # items still need enqueue() to (re)start them.
            if item.state in (
                    '已下載', '未偵測到日語語音', '下載中', '準備中'):
                continue
            self._dlmgr.enqueue(item.url, item.dest or dest)
            count += 1
        if count:
            print(f'已加入 {count} 個下載任務')

    def _retry_download(self, url: str):
        item = next((i for i in self._dlmgr.get_items() if i.url == url), None)
        if item is None:
            return
        item.progress = 0
        item.speed = ''
        item.error = ''
        self._dlmgr.enqueue(url, item.dest or self._dest_var.get() or 'download')

    def _cancel_all(self):
        self._dlmgr.cancel_all()

    def _clear_queue(self):
        self._dlmgr.clear_all()
        self._dl_gen += 1
        self._last_download_save_sig = None
        self._save_csv_async()
        self._refresh_downloads(schedule=False)

    def _save_csv_async(self):
        """Persist the download queue off the main thread (daemon).

        ``DownloadManager.save_csv`` is internally lock-guarded, so
        overlapping calls simply serialize instead of corrupting the file.
        """
        try:
            threading.Thread(
                target=self._dlmgr.save_csv, args=(CSV_PATH,),
                daemon=True).start()
        except Exception:
            pass

    # ── Download list refresh (incremental — no destroy/rebuild storm) ──
    _STATE_COLORS = {
        '下載中': ACCENT, '準備中': WARNING, '等待中': WARNING,
        '字幕準備中': ACCENT, '字幕辨識中': ACCENT,
        '字幕翻譯中': ACCENT,
        '已下載': SUCCESS, '未偵測到日語語音': TEXT_SEC,
        '未完成': WARNING, '已取消': TEXT_DIM,
        '網址錯誤': ERROR_C, '封鎖/解析失敗': ERROR_C,
    }
    _STATE_BACKGROUNDS = {
        '下載中': ACCENT_DIM, '準備中': WARNING_DIM, '等待中': WARNING_DIM,
        '字幕準備中': ACCENT_DIM, '字幕辨識中': ACCENT_DIM,
        '字幕翻譯中': ACCENT_DIM,
        '已下載': SUCCESS_DIM, '未偵測到日語語音': BG_BADGE,
        '未完成': WARNING_DIM, '已取消': BG_BADGE,
        '網址錯誤': ERROR_DIM, '封鎖/解析失敗': ERROR_DIM,
    }

    def _sync_dl_footer(self, hidden: int):
        if hidden > 0:
            text = T('dl_list_more_not_shown', n=hidden)
            if self._dl_footer_lbl is None:
                self._dl_footer_lbl = ctk.CTkLabel(
                    self._dl_scroll, text=text, text_color=TEXT_DIM,
                    font=(ui_font(), 11))
            else:
                self._dl_footer_lbl.configure(text=text)
            try:
                self._dl_footer_lbl.pack_forget()
            except Exception:
                pass
            self._dl_footer_lbl.pack(fill='x', padx=12, pady=(4, 16))
        elif self._dl_footer_lbl is not None:
            try:
                self._dl_footer_lbl.destroy()
            except Exception:
                pass
            self._dl_footer_lbl = None

    def _build_visible_rows(self, visible: list[DownloadItem]) -> bool:
        built = 0
        more_to_build = False
        for item in visible:
            widgets = self._dl_rows.get(item.url)
            if widgets is not None:
                self._update_dl_row(widgets, item)
                continue
            if built >= ROW_BUILD_BUDGET:
                more_to_build = True
                continue
            try:
                self._dl_rows[item.url] = self._build_dl_row(item)
                built += 1
            except Exception as e:
                print(f'[download row build failed] {item.url}: {e}', flush=True)

        desired_rows = [
            self._dl_rows[i.url]['row']
            for i in visible
            if i.url in self._dl_rows and 'row' in self._dl_rows[i.url]
        ]
        try:
            current_slaves = [
                s for s in self._dl_scroll.pack_slaves()
                if s is not getattr(self, '_dl_empty_lbl', None)
                and s is not getattr(self, '_dl_footer_lbl', None)
            ]
            if current_slaves != desired_rows:
                for r in desired_rows:
                    r.pack_forget()
                    r.pack(fill='x', padx=16, pady=7)
                if self._dl_footer_lbl is not None:
                    self._dl_footer_lbl.pack_forget()
                    self._dl_footer_lbl.pack(fill='x', padx=12, pady=(4, 16))
        except Exception:
            pass

        return more_to_build

    def _arm_dl_drain(self):
        if (self._dl_drain_id is not None or self._is_closing
                or self._rebuilding):
            return
        gen = self._dl_gen
        try:
            self._dl_drain_id = self.after(
                20, lambda g=gen: self._drain_dl_rows(g))
        except tk.TclError:
            self._dl_drain_id = None

    def _drain_dl_rows(self, gen: int):
        self._dl_drain_id = None
        if (self._is_closing or self._rebuilding or gen != self._dl_gen
                or getattr(self, '_dl_scroll', None) is None):
            return
        try:
            items = self._dlmgr.get_items()
            visible = _visible_window(items, MAX_VISIBLE_ROWS)
            visible_set = {i.url for i in visible}

            for url in list(self._dl_rows.keys()):
                if url not in visible_set:
                    widgets = self._dl_rows.pop(url)
                    try:
                        widgets['row'].destroy()
                    except Exception:
                        pass

            if not items:
                self._sync_dl_footer(0)
                return

            more_to_build = self._build_visible_rows(visible)
            self._sync_dl_footer(len(items) - len(visible))
            if more_to_build:
                self._arm_dl_drain()
        except tk.TclError:
            pass

    def _refresh_downloads(self, schedule: bool = True):
        if self._is_closing:
            return
        if (self._rebuilding or getattr(self, '_status_lbl', None) is None
                or getattr(self, '_dl_scroll', None) is None):
            if schedule:
                try:
                    self.after(1000, self._refresh_downloads)
                except tk.TclError:
                    pass
            return
        try:
            items = self._dlmgr.get_items()
            visible = _visible_window(items, MAX_VISIBLE_ROWS)
            visible_set = {i.url for i in visible}

            # Remove rows outside the bounded visible window.
            for url in list(self._dl_rows.keys()):
                if url not in visible_set:
                    widgets = self._dl_rows.pop(url)
                    try:
                        widgets['row'].destroy()
                    except Exception:
                        pass

            # Toggle empty placeholder
            if not items:
                if self._dl_empty_lbl is None:
                    self._dl_empty_lbl = ctk.CTkLabel(
                        self._dl_scroll, text=T('dl_list_empty'),
                        text_color=TEXT_DIM,
                        font=(ui_font(), 13))
                    self._dl_empty_lbl.pack(pady=40)
            else:
                if self._dl_empty_lbl is not None:
                    try:
                        self._dl_empty_lbl.destroy()
                    except Exception:
                        pass
                    self._dl_empty_lbl = None

                more_to_build = self._build_visible_rows(visible)
                self._sync_dl_footer(len(items) - len(visible))
                if more_to_build:
                    self._arm_dl_drain()
            if not items:
                self._sync_dl_footer(0)

            # Update status bar
            a = self._dlmgr.active_count
            p = self._dlmgr.pending_count
            parts = []
            if a:
                parts.append(f'{state_label("下載中")} {a}/{self._dlmgr.max_concurrent}')
            if p:
                parts.append(f'{state_label("等待中")} {p}')
            subtitle_active = self._dlmgr.subtitle_active_count
            subtitle_pending = self._dlmgr.subtitle_pending_count
            if subtitle_active or subtitle_pending:
                parts.append(T(
                    'subtitle_queue_status',
                    active=subtitle_active, pending=subtitle_pending))
            done = sum(
                1 for i in items
                if i.state in {'已下載', '未偵測到日語語音'})
            if done:
                parts.append(f'{state_label("已下載")} {done}')
            self._status_lbl.configure(text='  |  '.join(parts) if parts else T('status_ready'))
            self._autosave_downloads(items)
            self._update_preview_action_buttons()
            self._update_visible_card_download_buttons()
        except Exception as e:
            print(f'[download refresh failed] {e}', flush=True)
        finally:
            if schedule and not self._is_closing:
                try:
                    self.after(1000, self._refresh_downloads)
                except tk.TclError:
                    pass

    def _autosave_downloads(self, items: list[DownloadItem]):
        self._download_autosave_ticks += 1
        if self._download_autosave_ticks < 10:
            return
        self._download_autosave_ticks = 0
        sig = tuple((
            i.url, i.name, i.state, i.progress, i.dest,
            i.source_subtitle_evidence,
        ) for i in items)
        if sig == self._last_download_save_sig:
            return
        try:
            self._save_csv_async()
            self._last_download_save_sig = sig
            for i in items:
                if i.state in ('已下載', '未偵測到日語語音'):
                    config.add_download_history({'url': i.url, 'name': i.name, 'state': i.state, 'dest': i.dest})
        except Exception:
            pass

    def _build_dl_row(self, item: DownloadItem) -> dict:
        """Build one download row once; return widget handles for in-place updates."""
        color = self._STATE_COLORS.get(item.state, TEXT_SEC)
        row = None
        try:
            row = ctk.CTkFrame(
                self._dl_scroll, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                border_width=1, border_color=BORDER_CARD, height=76)
            row.pack(fill='x', padx=16, pady=7)
            row.pack_propagate(False)

            state_holder = ctk.CTkFrame(
                row,
                width=210 if item.state == '未偵測到日語語音' else 92,
                height=32, corner_radius=6,
                fg_color=self._STATE_BACKGROUNDS.get(item.state, BG_BADGE))
            state_holder.pack(side='left', padx=(14, 10))
            state_holder.pack_propagate(False)
            state_lbl = ctk.CTkLabel(
                state_holder, text=state_label(item.state) if item.state else '—',
                text_color=color, font=(ui_font(), 10, 'bold'))
            state_lbl.pack(fill='both', expand=True, padx=6)

            actions = ctk.CTkFrame(row, fg_color='transparent')
            actions.pack(side='right', padx=(6, 14))

            remove_btn = ctk.CTkButton(
                actions, text='✕', width=32, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_DIM, font=('Consolas', 12),
                command=lambda u=item.url: self._dlmgr.remove_item(u))
            remove_btn.pack(side='right')

            retry_btn = ctk.CTkButton(
                actions, text='↻', width=32, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER,
                text_color=ACCENT, font=('Consolas', 14, 'bold'),
                command=lambda u=item.url: self._retry_download(u))

            metrics = ctk.CTkFrame(row, fg_color='transparent')
            metrics.pack(side='right', padx=(6, 2))

            # Progress widgets (created once, packed/unpacked dynamically)
            pb = ctk.CTkProgressBar(metrics, width=150, height=8,
                                    corner_radius=5,
                                    fg_color=BG_INPUT,
                                    progress_color=ACCENT)
            pb.set(max(0.0, min(1.0, item.progress / 100)))
            pct_lbl = ctk.CTkLabel(
                metrics, text='', text_color=TEXT_SEC,
                font=('Consolas', 10, 'bold'), width=46)
            spd_lbl = ctk.CTkLabel(
                metrics, text='', text_color=TEXT_SEC,
                font=('Consolas', 9), width=76)

            text_stack = ctk.CTkFrame(row, fg_color='transparent')
            text_stack.pack(side='left', fill='both', expand=True, padx=(0, 10), pady=10)
            name_lbl = ctk.CTkLabel(
                text_stack, text=item.name or item.url, text_color=TEXT_PRI,
                font=(ui_font(), 11, 'bold'), anchor='w')
            name_lbl.pack(fill='x', anchor='w')
            detail_lbl = ctk.CTkLabel(
                text_stack, text=item.url, text_color=TEXT_DIM,
                font=('Consolas', 9), anchor='w')
            detail_lbl.pack(fill='x', anchor='w', pady=(3, 0))

            widgets = {
                'row': row, 'state_holder': state_holder,
                'state_lbl': state_lbl, 'name_lbl': name_lbl,
                'detail_lbl': detail_lbl, 'metrics': metrics,
                'actions': actions, 'remove_btn': remove_btn,
                'pb': pb, 'pct_lbl': pct_lbl, 'spd_lbl': spd_lbl,
                'retry_btn': retry_btn, '_before_remove': remove_btn,
                'pb_visible': False, 'pct_visible': False, 'spd_visible': False,
                'retry_visible': False,
                'last_state': None, 'last_name': None, 'last_detail': None,
                'last_progress': -1, 'last_speed': None,
            }
            self._update_dl_row(widgets, item)
            return widgets
        except Exception:
            if row is not None:
                try:
                    row.destroy()
                except Exception:
                    pass
            raise

    def _update_dl_row(self, w: dict, item: DownloadItem):
        """Update an existing row's fields in place without rebuilding widgets."""
        # State text + color
        if w['last_state'] != item.state:
            color = self._STATE_COLORS.get(item.state, TEXT_SEC)
            try:
                w['state_holder'].configure(
                    fg_color=self._STATE_BACKGROUNDS.get(item.state, BG_BADGE),
                    width=(
                        210 if item.state == '未偵測到日語語音'
                        else 92))
                w['state_lbl'].configure(
                    text=state_label(item.state) if item.state else '—',
                    text_color=color)
            except Exception:
                return
            w['last_state'] = item.state

        # Name and supporting detail (error or source URL) are separate levels.
        display_name = item.name or item.url
        detail = item.url
        detail_color = TEXT_DIM
        if item.error and item.state in ('未完成', '封鎖/解析失敗', '已下載'):
            err_text = T('blocked_vpn_hint') if item.error == ERR_BLOCKED else item.error
            err = err_text.replace('\n', ' ').strip()
            if len(err) > 110:
                err = err[:107] + '...'
            detail = err
            detail_color = WARNING if item.state == '已下載' else ERROR_C
        if w['last_name'] != display_name:
            try:
                w['name_lbl'].configure(text=display_name)
            except Exception:
                return
            w['last_name'] = display_name
        if w['last_detail'] != detail:
            try:
                w['detail_lbl'].configure(text=detail, text_color=detail_color)
            except Exception:
                return
            w['last_detail'] = detail

        retryable = (item.state in ('未完成', '封鎖/解析失敗', '已取消')
                     or (item.state == '已下載' and bool(item.error)))
        if retryable and not w['retry_visible']:
            w['retry_btn'].pack(side='right', padx=(0, 6))
            w['retry_visible'] = True
        elif not retryable and w['retry_visible']:
            try:
                w['retry_btn'].pack_forget()
            except Exception:
                pass
            w['retry_visible'] = False

        # Progress bar: show only while downloading
        is_downloading = (item.state in {
            '下載中', '字幕準備中', '字幕辨識中', '字幕翻譯中'
        } and item.progress > 0)
        if is_downloading:
            if not w['pb_visible']:
                w['pb'].pack(side='left', padx=(0, 4))
                w['pb_visible'] = True
            if w['last_progress'] != item.progress:
                w['pb'].set(max(0.0, min(1.0, item.progress / 100)))
                w['last_progress'] = item.progress
            pct_text = f'{item.progress}%'
            if not w['pct_visible']:
                w['pct_lbl'].pack(side='left')
                w['pct_visible'] = True
            if w['pct_lbl'].cget('text') != pct_text:
                w['pct_lbl'].configure(text=pct_text)
        else:
            if w['pb_visible']:
                try: w['pb'].pack_forget()
                except Exception: pass
                w['pb_visible'] = False
            if w['pct_visible']:
                try: w['pct_lbl'].pack_forget()
                except Exception: pass
                w['pct_visible'] = False

        # Speed
        if is_downloading and item.speed:
            if not w['spd_visible']:
                w['spd_lbl'].pack(side='left', padx=4)
                w['spd_visible'] = True
            if w['last_speed'] != item.speed:
                w['spd_lbl'].configure(text=item.speed)
                w['last_speed'] = item.speed
        else:
            if w['spd_visible']:
                try: w['spd_lbl'].pack_forget()
                except Exception: pass
                w['spd_visible'] = False
                w['last_speed'] = None
