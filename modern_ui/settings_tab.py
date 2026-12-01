"""Settings tab of the modern UI: layout builder and its event handlers.

Mixed into gui_modern.ModernApp; methods rely on attributes ModernApp sets up.
"""

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

import config
from locales import LANGUAGES, T, get_lang, state_label, ui_font
from subtitle.cache import SubtitleCache
from subtitle_engine import prefetch_subtitle_models
from translation_settings_ui import translation_provider_summary
from ui_theme import (
    ACCENT, ACCENT_DIM, ACCENT_HOVER,
    BG_CARD, BG_CARD_HOVER, BG_DARK, BG_INPUT,
    BORDER, BORDER_CARD, BORDER_HOVER, CARD_RADIUS, CONTROL_RADIUS,
    ERROR_C, SUCCESS, TEXT_DIM, TEXT_PRI, TEXT_SEC, WARNING, WHITE,
)

from modern_ui.downloads import CSV_PATH, MAX_CONCURRENT
from modern_ui.resources import resolve_resource_path as _resolve_resource_path
from modern_ui.sites import SITES
from modern_ui.widgets import ToolTip

SETTINGS_INLINE_HELP_WRAP = 620


class SettingsTabMixin:
    # ── Settings Tab ─────────────────────────────────────────────────
        # ── Settings Tab (Group 75 2-Column Sidebar Layout) ──────────────
    def _build_settings_tab(self):
        tab = self._tab_frames['settings']

        outer = ctk.CTkScrollableFrame(
            tab, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        outer.pack(fill='both', expand=True)

        content = ctk.CTkFrame(outer, fg_color='transparent')
        content.pack(fill='both', expand=True, padx=40, pady=24)



        # Main 2-Column Settings Card
        main_card = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                                 border_width=1, border_color=BORDER_CARD, height=608)
        main_card.pack(fill='x', expand=False)
        main_card.pack_propagate(False)
        self._settings_main_card = main_card

        # Left Sidebar Navigation (Fully visible auto-expanding width & height)
        left_nav = ctk.CTkFrame(main_card, width=210, fg_color='transparent')
        left_nav.pack(side='left', fill='y', padx=12, pady=16)
        left_nav.pack_propagate(False)
        self._settings_left_nav = left_nav

        # Vertical Divider Line
        ctk.CTkFrame(main_card, width=1, fg_color=BORDER).pack(
            side='left', fill='y', pady=12)

        # Right Detail Pane (Scrollable so all options fit cleanly)
        self._settings_detail_pane = ctk.CTkScrollableFrame(
            main_card, fg_color='transparent',
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._settings_detail_pane.pack(side='left', fill='both', expand=True, padx=12, pady=12)

        # Standard Settings UI Layout Metrics
        SETTINGS_LABEL_WIDTH = 130
        SETTINGS_ACTION_PADX = 140
        SETTINGS_CONTROL_PADX = 10
        SETTINGS_DESC_PADX = (140, 20)
        SETTINGS_DESC_PADY = (2, 10)
        SETTINGS_ROW_PADY = (4, 2)
        SETTINGS_CONTROL_H = 34
        SETTINGS_MENU_H = 36
        SETTINGS_PAGE_PADX = (0, 18)
        SETTINGS_PAGE_PADY = (0, 8)

        # Header rhythm: page title, optional inline description, divider
        SETTINGS_HDR_TITLE_PADY = (0, 2)
        SETTINGS_HDR_DESC_PADY = (2, 6)
        SETTINGS_DIVIDER_PADY = (8, 14)
        SETTINGS_DIVIDER_DESC_PADY = (4, 14)

        # Section, action and footer rhythm
        SETTINGS_SECTION_PADY = (12, 4)
        SETTINGS_ACTION_ROW_PADY = (10, 4)
        SETTINGS_TRAILING_DESC_PADY = (6, 8)
        SETTINGS_FOOTER_DIVIDER_PADY = (14, 12)
        SETTINGS_CARD_PADY = (14, 8)

        # Inner page rendering methods inside _build_settings_tab for source inspection parity
        def render_update_page(container):
            self._build_update_card(container)

        def render_general_page(container):
            grp = ctk.CTkFrame(container, fg_color='transparent')
            grp.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            grp_hdr = ctk.CTkFrame(grp, fg_color='transparent')
            grp_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(grp_hdr, text=T('general_settings_title'),
                         font=(ui_font(), 15, 'bold'),
                         text_color=TEXT_PRI).pack(side='left')

            ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_PADY)

            # Theme Selection (System Theme, Dark Theme, Light Theme)
            row_theme = ctk.CTkFrame(grp, fg_color='transparent')
            row_theme.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_theme, text=T('theme_setting_title'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')

            self._theme_var = ctk.StringVar(value=self._theme_display_name(self._theme_mode))
            self._theme_menu = ctk.CTkOptionMenu(
                row_theme,
                values=['System Theme', 'Dark Theme', 'Light Theme'],
                variable=self._theme_var,
                command=self._on_theme_select,
                width=160, height=SETTINGS_MENU_H,
                corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11))
            self._theme_menu.pack(side='left', padx=SETTINGS_CONTROL_PADX)

            ctk.CTkLabel(grp, text=T('theme_setting_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(
                             anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Language Selection
            row_lang = ctk.CTkFrame(grp, fg_color='transparent')
            row_lang.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_lang, text=T('language_setting_title'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')

            self._lang_var = ctk.StringVar(value=self._lang_name_by_code.get(get_lang(), 'English'))
            self._lang_menu = ctk.CTkOptionMenu(
                row_lang,
                values=[name for _, name in LANGUAGES],
                variable=self._lang_var,
                command=self._on_lang_change,
                width=160, height=SETTINGS_MENU_H,
                corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11))
            self._lang_menu.pack(side='left', padx=SETTINGS_CONTROL_PADX)

            ctk.CTkLabel(grp, text=T('language_setting_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(
                             anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Notice / Guidance Card for Korean Language Source Support
            korean_notice_card = ctk.CTkFrame(
                grp, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                border_width=1, border_color=BORDER_CARD
            )
            korean_notice_card.pack(fill='x', pady=SETTINGS_CARD_PADY)

            korean_notice_inner = ctk.CTkFrame(korean_notice_card, fg_color='transparent')
            korean_notice_inner.pack(fill='x', padx=16, pady=12)

            ctk.CTkLabel(
                korean_notice_inner, text=T('korean_support_notice_title'),
                font=(ui_font(), 11, 'bold'), text_color=TEXT_PRI, anchor='w'
            ).pack(anchor='w', pady=(0, 4))

            ctk.CTkLabel(
                korean_notice_inner, text=T('korean_support_notice_desc'),
                text_color=TEXT_SEC, font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP - 30,
                justify='left', anchor='w'
            ).pack(anchor='w')

        def render_download_page(container):
            grp = ctk.CTkFrame(container, fg_color='transparent')
            grp.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            grp_hdr = ctk.CTkFrame(grp, fg_color='transparent')
            grp_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(grp_hdr, text=T('download_settings'),
                         font=(ui_font(), 15, 'bold'),
                         text_color=TEXT_PRI).pack(side='left')

            ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_PADY)

            # Save location
            row_dest = ctk.CTkFrame(grp, fg_color='transparent')
            row_dest.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_dest, text=T('save_location_setting'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            ctk.CTkEntry(row_dest, textvariable=self._dest_var,
                         height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                         fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                         text_color=TEXT_PRI).pack(side='left', fill='x', expand=True, padx=(SETTINGS_CONTROL_PADX, 8))
            ctk.CTkButton(row_dest, text=T('browse_folder'), width=64, height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                          fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                          hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                          font=(ui_font(), 10, 'bold'),
                          command=self._pick_dest).pack(side='left')
            ctk.CTkLabel(grp, text=T('save_location_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(
                             anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Speed limit
            row_speed = ctk.CTkFrame(grp, fg_color='transparent')
            row_speed.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_speed, text=T('speed_limit_setting'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            ctk.CTkOptionMenu(row_speed, values=self._speed_values(),
                              variable=self._speed_var,
                              command=self._on_speed_change, width=160, height=SETTINGS_MENU_H,
                              corner_radius=CONTROL_RADIUS,
                              fg_color=BG_CARD, button_color=BG_CARD,
                              button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                              dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                              dropdown_text_color=WHITE, dynamic_resizing=False,
                              font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)).pack(
                                  side='left', padx=SETTINGS_CONTROL_PADX)
            ctk.CTkLabel(grp, text=T('speed_limit_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(
                             anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Concurrent downloads
            row_conc = ctk.CTkFrame(grp, fg_color='transparent')
            row_conc.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_conc, text=T('concurrent_setting'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            self._conc_var = ctk.StringVar(value=str(self._dlmgr.max_concurrent))
            self._conc_entry = ctk.CTkEntry(
                row_conc, textvariable=self._conc_var, width=80, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
                border_color=BORDER, border_width=1,
                text_color=TEXT_PRI, justify='center')
            self._conc_entry.pack(side='left', padx=SETTINGS_CONTROL_PADX)
            self._conc_entry.bind('<Return>', self._on_conc_change)
            self._conc_entry.bind('<FocusOut>', self._on_conc_change)
            ctk.CTkLabel(row_conc, text=T('max_n', n=MAX_CONCURRENT),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10)).pack(side='left', padx=(8, 0))
            ctk.CTkLabel(grp, text=T('concurrent_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(
                             anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Segment workers
            row_workers = ctk.CTkFrame(grp, fg_color='transparent')
            row_workers.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(
                row_workers, text=T('max_workers_per_video_setting'),
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                width=SETTINGS_LABEL_WIDTH, anchor='w').pack(side='left')
            self._workers_var = ctk.StringVar(
                value=str(config.get_max_workers_per_video()))
            self._workers_entry = ctk.CTkEntry(
                row_workers, textvariable=self._workers_var, width=80, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
                border_color=BORDER, border_width=1,
                text_color=TEXT_PRI, justify='center')
            self._workers_entry.pack(side='left', padx=SETTINGS_CONTROL_PADX)
            self._workers_entry.bind('<Return>', self._on_workers_change)
            self._workers_entry.bind('<FocusOut>', self._on_workers_change)
            ctk.CTkLabel(
                row_workers,
                text=T('max_n', n=config.MAX_WORKERS_PER_VIDEO),
                text_color=TEXT_DIM, font=(ui_font(), 10)).pack(side='left', padx=(8, 0))
            ctk.CTkLabel(
                grp,
                text=T('max_workers_per_video_desc', n=config.MAX_WORKERS_PER_VIDEO),
                text_color=TEXT_DIM, font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Resolution preference
            row_res = ctk.CTkFrame(grp, fg_color='transparent')
            row_res.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_res, text=T('resolution_setting'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            self._res_var = ctk.StringVar(value=self._resolution_label())
            ctk.CTkOptionMenu(row_res,
                              values=self._resolution_values(),
                              variable=self._res_var,
                              command=self._on_res_change, width=180, height=SETTINGS_MENU_H,
                              corner_radius=CONTROL_RADIUS,
                              fg_color=BG_CARD, button_color=BG_CARD,
                              button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                              dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                              dropdown_text_color=WHITE, dynamic_resizing=False,
                              font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)).pack(
                                  side='left', padx=SETTINGS_CONTROL_PADX)

            # Shared output filename policy (Browser and SmallTool)
            row_filename = ctk.CTkFrame(grp, fg_color='transparent')
            row_filename.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_filename, text=T('filename_mode_setting'),
                         text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                         width=SETTINGS_LABEL_WIDTH, anchor='w').pack(side='left')
            self._filename_mode_var = ctk.StringVar(
                value=self._filename_mode_label())
            ctk.CTkOptionMenu(row_filename,
                              values=self._filename_mode_values(),
                              variable=self._filename_mode_var,
                              command=self._on_filename_mode_change,
                              width=180, height=SETTINGS_MENU_H,
                              corner_radius=CONTROL_RADIUS,
                              fg_color=BG_CARD, button_color=BG_CARD,
                              button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                              dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                              dropdown_text_color=WHITE, dynamic_resizing=False,
                              font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)).pack(
                                  side='left', padx=SETTINGS_CONTROL_PADX)
            ctk.CTkLabel(
                grp, text=T('filename_mode_desc'), text_color=TEXT_DIM,
                font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

        def render_proxy_page(container):
            proxy = ctk.CTkFrame(container, fg_color='transparent')
            proxy.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            proxy_hdr = ctk.CTkFrame(proxy, fg_color='transparent')
            proxy_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(proxy_hdr, text=T('proxy_card_title'),
                         font=(ui_font(), 15, 'bold'),
                         text_color=TEXT_PRI).pack(side='left')
            ctk.CTkLabel(proxy, text=T('proxy_card_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(anchor='w', pady=SETTINGS_HDR_DESC_PADY)

            ctk.CTkFrame(proxy, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_DESC_PADY)

            self._proxy_var = ctk.StringVar(value=config.get_proxy_url())
            row_proxy = ctk.CTkFrame(proxy, fg_color='transparent')
            row_proxy.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_proxy, text=T('proxy_url_label'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            ctk.CTkEntry(
                row_proxy, textvariable=self._proxy_var,
                placeholder_text=T('proxy_url_placeholder'),
                height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                text_color=TEXT_PRI).pack(side='left', fill='x', expand=True, padx=SETTINGS_CONTROL_PADX)

            proxy_actions = ctk.CTkFrame(proxy, fg_color='transparent')
            proxy_actions.pack(fill='x', pady=SETTINGS_ACTION_ROW_PADY)
            ctk.CTkButton(
                proxy_actions, text=T('proxy_save'), width=74, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color='transparent',
                border_width=1, border_color=ACCENT,
                hover_color=BG_CARD_HOVER, text_color=ACCENT,
                font=(ui_font(), 10, 'bold'),
                command=self._on_proxy_save).pack(
                    side='left', padx=(SETTINGS_ACTION_PADX, 8))
            ctk.CTkButton(
                proxy_actions, text=T('proxy_windows'), width=96, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                command=self._on_proxy_windows).pack(side='left', padx=(0, 8))
            ctk.CTkButton(
                proxy_actions, text=T('proxy_clear'), width=74, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                command=self._on_proxy_clear).pack(side='left')
            self._proxy_status_lbl = ctk.CTkLabel(
                proxy_actions, text='', text_color=TEXT_SEC, font=(ui_font(), 10))
            self._proxy_status_lbl.pack(side='left', padx=12)
            self._refresh_proxy_status()

        def render_subtitle_page(container):
            grp = ctk.CTkFrame(container, fg_color='transparent')
            grp.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            grp_hdr = ctk.CTkFrame(grp, fg_color='transparent')
            grp_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(grp_hdr, text=T('subtitle_settings_title') if 'subtitle_settings_title' in T.__code__.co_varnames else 'Subtitles & AI',
                         font=(ui_font(), 15, 'bold'),
                         text_color=TEXT_PRI).pack(side='left')

            ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_PADY)

            # Subtitles
            row_subtitle = ctk.CTkFrame(grp, fg_color='transparent')
            row_subtitle.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_subtitle, text=T('subtitle_setting'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            self._subtitle_var = ctk.StringVar(value=self._subtitle_label())
            ctk.CTkOptionMenu(
                row_subtitle, values=self._subtitle_values(),
                variable=self._subtitle_var, command=self._on_subtitle_change,
                width=230, height=SETTINGS_MENU_H, corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)).pack(
                    side='left', padx=SETTINGS_CONTROL_PADX)
            ctk.CTkLabel(
                grp, text=T('subtitle_desc'), text_color=TEXT_DIM,
                font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Recognition quality
            row_recognition = ctk.CTkFrame(grp, fg_color='transparent')
            row_recognition.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(
                row_recognition, text=T('recognition_quality_setting'),
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                width=SETTINGS_LABEL_WIDTH, anchor='w').pack(side='left')
            self._recognition_quality_var = ctk.StringVar(
                value=self._recognition_quality_label())
            ctk.CTkOptionMenu(
                row_recognition, values=self._recognition_quality_values(),
                variable=self._recognition_quality_var,
                command=self._on_recognition_quality_change,
                width=230, height=SETTINGS_MENU_H, corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)).pack(
                    side='left', padx=SETTINGS_CONTROL_PADX)
            ctk.CTkLabel(
                grp, text=T('recognition_quality_desc'), text_color=TEXT_DIM,
                font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Subtitle translation provider
            row_translation = ctk.CTkFrame(grp, fg_color='transparent')
            row_translation.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(
                row_translation, text=T('translation_provider_setting'),
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                width=SETTINGS_LABEL_WIDTH, anchor='w').pack(side='left')
            self._translation_provider_status_lbl = ctk.CTkLabel(
                row_translation,
                text=translation_provider_summary(),
                text_color=TEXT_SEC, font=(ui_font(), 10),
                anchor='w')
            self._translation_provider_status_lbl.pack(
                side='left', fill='x', expand=True, padx=SETTINGS_CONTROL_PADX)
            ctk.CTkButton(
                row_translation, text=T('translation_provider_configure'),
                width=90, height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                command=self._open_translation_settings).pack(side='right')
            ctk.CTkLabel(
                grp, text=T('translation_provider_desc'),
                text_color=TEXT_DIM,
                font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Pre-download local models
            row_prefetch = ctk.CTkFrame(grp, fg_color='transparent')
            row_prefetch.pack(fill='x', pady=SETTINGS_ROW_PADY)
            self._subtitle_prefetch_btn = ctk.CTkButton(
                row_prefetch, text=T('subtitle_prefetch_button'),
                width=96, height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                command=self._prefetch_subtitle_models)
            self._subtitle_prefetch_btn.pack(side='left', padx=(SETTINGS_ACTION_PADX, SETTINGS_CONTROL_PADX))
            self._subtitle_prefetch_status = ctk.CTkLabel(
                row_prefetch, text='', text_color=TEXT_SEC,
                font=(ui_font(), 10), anchor='w')
            self._subtitle_prefetch_status.pack(
                side='left', fill='x', expand=True)
            if getattr(self, '_subtitle_prefetching', False):
                self._subtitle_prefetch_btn.configure(state='disabled')
            self._subtitle_prefetch_status.configure(
                text=getattr(self, '_subtitle_prefetch_status_text', ''))
            ctk.CTkLabel(
                grp, text=T('subtitle_prefetch_desc'),
                text_color=TEXT_DIM,
                font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Remove all downloaded subtitles
            row_clear_subs = ctk.CTkFrame(grp, fg_color='transparent')
            row_clear_subs.pack(fill='x', pady=SETTINGS_ROW_PADY)
            self._subtitle_clear_btn = ctk.CTkButton(
                row_clear_subs, text=T('clear_downloaded_subtitles_button'),
                width=120, height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=ACCENT, font=(ui_font(), 10, 'bold'),
                command=self._remove_all_downloaded_subtitles)
            self._subtitle_clear_btn.pack(side='left', padx=(SETTINGS_ACTION_PADX, SETTINGS_CONTROL_PADX))
            self._subtitle_clear_status = ctk.CTkLabel(
                row_clear_subs, text='', text_color=TEXT_SEC,
                font=(ui_font(), 10), anchor='w')
            self._subtitle_clear_status.pack(
                side='left', fill='x', expand=True)
            self._update_subtitle_cache_status()
            ctk.CTkLabel(
                grp, text=T('clear_downloaded_subtitles_desc'),
                text_color=TEXT_DIM,
                font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w').pack(
                    anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # ── Hardcoded Video OCR Subtitle Extractor (No Border) ──
            row_ocr_toggle = ctk.CTkFrame(grp, fg_color='transparent')
            row_ocr_toggle.pack(fill='x', pady=SETTINGS_ROW_PADY)

            ctk.CTkLabel(
                row_ocr_toggle, text=T('video_ocr_toggle'),
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                width=SETTINGS_LABEL_WIDTH, anchor='w'
            ).pack(side='left')

            self._video_ocr_enabled_var = ctk.BooleanVar(value=config.get_video_ocr_enabled())
            self._video_ocr_switch = ctk.CTkSwitch(
                row_ocr_toggle,
                text=T('video_ocr_enable_switch'),
                variable=self._video_ocr_enabled_var,
                command=self._on_video_ocr_toggle,
                font=(ui_font(), 11, 'bold'),
                text_color=TEXT_PRI,
                progress_color=ACCENT,
            )
            self._video_ocr_switch.pack(side='left', padx=SETTINGS_CONTROL_PADX)

            ctk.CTkLabel(
                grp, text=T('video_ocr_desc'),
                text_color=TEXT_DIM, font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP,
                justify='left', anchor='w'
            ).pack(anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_DESC_PADY)

            # Row: OCR Backend & Target Language
            row_ocr_cfg = ctk.CTkFrame(grp, fg_color='transparent')
            row_ocr_cfg.pack(fill='x', pady=SETTINGS_ROW_PADY)

            ctk.CTkLabel(
                row_ocr_cfg, text=T('video_ocr_backend_label'),
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                width=SETTINGS_LABEL_WIDTH, anchor='w'
            ).pack(side='left')

            self._video_ocr_backend_var = ctk.StringVar(value=self._video_ocr_backend_label())
            ctk.CTkOptionMenu(
                row_ocr_cfg, values=self._video_ocr_backend_values(),
                variable=self._video_ocr_backend_var,
                command=self._on_video_ocr_backend_change,
                width=165, height=SETTINGS_MENU_H, corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
            ).pack(side='left', padx=(SETTINGS_CONTROL_PADX, 16))

            ctk.CTkLabel(
                row_ocr_cfg, text=T('video_ocr_lang_label') + ':',
                text_color=TEXT_PRI, font=(ui_font(), 11, 'bold'),
                anchor='w'
            ).pack(side='left', padx=(0, 8))

            self._video_ocr_lang_var = ctk.StringVar(value=self._video_ocr_lang_label())
            ctk.CTkOptionMenu(
                row_ocr_cfg, values=self._video_ocr_lang_values(),
                variable=self._video_ocr_lang_var,
                command=self._on_video_ocr_lang_change,
                width=165, height=SETTINGS_MENU_H, corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
            ).pack(side='left')

            # Row: Trigger mode & Manual Action
            row_ocr_mode = ctk.CTkFrame(grp, fg_color='transparent')
            row_ocr_mode.pack(fill='x', pady=SETTINGS_ROW_PADY)

            ctk.CTkLabel(
                row_ocr_mode, text=T('video_ocr_automode_label'),
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                width=SETTINGS_LABEL_WIDTH, anchor='w'
            ).pack(side='left')

            self._video_ocr_automode_var = ctk.StringVar(value=self._video_ocr_automode_label())
            ctk.CTkOptionMenu(
                row_ocr_mode, values=self._video_ocr_automode_values(),
                variable=self._video_ocr_automode_var,
                command=self._on_video_ocr_automode_change,
                width=220, height=SETTINGS_MENU_H, corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD, button_color=BG_CARD,
                button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                dropdown_text_color=WHITE, dynamic_resizing=False,
                font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)
            ).pack(side='left', padx=SETTINGS_CONTROL_PADX)

            self._video_ocr_extract_btn = ctk.CTkButton(
                row_ocr_mode, text=T('video_ocr_extract_btn'),
                width=140, height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                command=self._extract_video_ocr_dialog
            )
            self._video_ocr_extract_btn.pack(side='left', padx=(0, 10))

            self._video_ocr_extract_status = ctk.CTkLabel(
                row_ocr_mode, text='', text_color=TEXT_SEC,
                font=(ui_font(), 10), anchor='w'
            )
            self._video_ocr_extract_status.pack(side='left', fill='x', expand=True)

            # Notice / Important Guidance Card
            notice_card = ctk.CTkFrame(
                grp, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                border_width=1, border_color=BORDER_CARD
            )
            notice_card.pack(fill='x', pady=SETTINGS_CARD_PADY)

            notice_inner = ctk.CTkFrame(notice_card, fg_color='transparent')
            notice_inner.pack(fill='x', padx=16, pady=12)

            ctk.CTkLabel(
                notice_inner, text=T('subtitle_notice_title'),
                font=(ui_font(), 11, 'bold'), text_color=TEXT_PRI, anchor='w'
            ).pack(anchor='w', pady=(0, 4))

            ctk.CTkLabel(
                notice_inner, text=T('subtitle_notice_desc'),
                text_color=TEXT_SEC, font=(ui_font(), 10),
                wraplength=SETTINGS_INLINE_HELP_WRAP - 30,
                justify='left', anchor='w'
            ).pack(anchor='w')

        def render_cf_page(container):
            cf = ctk.CTkFrame(container, fg_color='transparent')
            cf.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            cf_hdr = ctk.CTkFrame(cf, fg_color='transparent')
            cf_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(cf_hdr, text=T('cf_card_title'),
                         font=(ui_font(), 15, 'bold'),
                         text_color=TEXT_PRI).pack(side='left')
            ctk.CTkLabel(cf, text=T('cf_card_desc'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(anchor='w', pady=SETTINGS_HDR_DESC_PADY)

            ctk.CTkFrame(cf, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_DESC_PADY)

            hosts = sorted({h for mirrors in config.MIRRORS.values() for h in mirrors})
            default_host = hosts[0] if hosts else ''
            self._cf_host_var = ctk.StringVar(value=default_host)
            self._cf_cookie_var = ctk.StringVar()
            self._cf_ua_var = ctk.StringVar()

            row_host = ctk.CTkFrame(cf, fg_color='transparent')
            row_host.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_host, text=T('cf_host_label'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            ctk.CTkOptionMenu(row_host, values=hosts,
                              variable=self._cf_host_var,
                              command=self._on_cf_host_change, width=220, height=SETTINGS_MENU_H,
                              corner_radius=CONTROL_RADIUS,
                              fg_color=BG_CARD, button_color=BG_CARD,
                              button_hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                              dropdown_fg_color=BG_CARD, dropdown_hover_color=ACCENT,
                              dropdown_text_color=WHITE, dynamic_resizing=False,
                              font=(ui_font(), 11, 'bold'), dropdown_font=(ui_font(), 11)).pack(
                                  side='left', padx=SETTINGS_CONTROL_PADX)

            row_cookie = ctk.CTkFrame(cf, fg_color='transparent')
            row_cookie.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_cookie, text=T('cf_cookie_label'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            ctk.CTkEntry(row_cookie, textvariable=self._cf_cookie_var,
                         height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                         fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                         text_color=TEXT_PRI).pack(side='left', fill='x', expand=True, padx=SETTINGS_CONTROL_PADX)

            row_ua = ctk.CTkFrame(cf, fg_color='transparent')
            row_ua.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(row_ua, text=T('cf_ua_label'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            ctk.CTkEntry(row_ua, textvariable=self._cf_ua_var,
                         height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                         fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                         text_color=TEXT_PRI).pack(side='left', fill='x', expand=True, padx=SETTINGS_CONTROL_PADX)

            cf_actions = ctk.CTkFrame(cf, fg_color='transparent')
            cf_actions.pack(fill='x', pady=SETTINGS_ACTION_ROW_PADY)
            ctk.CTkButton(cf_actions, text=T('cf_save'), width=74, height=SETTINGS_CONTROL_H,
                          corner_radius=CONTROL_RADIUS, fg_color='transparent',
                          border_width=1, border_color=ACCENT,
                          hover_color=BG_CARD_HOVER, text_color=ACCENT,
                          font=(ui_font(), 10, 'bold'),
                          command=self._on_cf_save).pack(
                              side='left', padx=(SETTINGS_ACTION_PADX, 8))
            ctk.CTkButton(cf_actions, text=T('cf_clear'), width=74, height=SETTINGS_CONTROL_H,
                          corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
                          border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                          text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                          command=self._on_cf_clear).pack(
                              side='left')
            self._cf_status_lbl = ctk.CTkLabel(cf_actions, text='', text_color=TEXT_SEC,
                                               font=(ui_font(), 10))
            self._cf_status_lbl.pack(side='left', padx=12)

            ctk.CTkLabel(cf, text=T('cf_card_desc_long'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(
                             anchor='w', padx=SETTINGS_DESC_PADX, pady=SETTINGS_TRAILING_DESC_PADY)

        def render_queue_page(container):
            box = ctk.CTkFrame(container, fg_color='transparent')
            box.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            hdr = ctk.CTkFrame(box, fg_color='transparent')
            hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(hdr, text=T('queue_settings_title') if 'queue_settings_title' in T.__code__.co_varnames else 'Save Download Queue',
                         font=(ui_font(), 15, 'bold'), text_color=TEXT_PRI).pack(side='left')
            ctk.CTkLabel(box, text=T('queue_card_desc'),
                         text_color=TEXT_DIM, font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(anchor='w', pady=SETTINGS_HDR_DESC_PADY)

            ctk.CTkFrame(box, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_DESC_PADY)

            path_row = ctk.CTkFrame(box, fg_color='transparent')
            path_row.pack(fill='x', pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(path_row, text=T('queue_path_label'), text_color=TEXT_PRI,
                         font=(ui_font(), 12, 'bold'), width=SETTINGS_LABEL_WIDTH,
                         anchor='w').pack(side='left')
            self._queue_path_var = ctk.StringVar(value=CSV_PATH)
            entry = ctk.CTkEntry(path_row, textvariable=self._queue_path_var,
                         height=SETTINGS_CONTROL_H, corner_radius=CONTROL_RADIUS,
                         fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                         text_color=TEXT_PRI)
            entry.pack(side='left', fill='x', expand=True, padx=SETTINGS_CONTROL_PADX)
            entry.configure(state='readonly')

            actions = ctk.CTkFrame(box, fg_color='transparent')
            actions.pack(fill='x', pady=SETTINGS_ACTION_ROW_PADY)
            ctk.CTkButton(
                actions, text=T('open_queue_folder'), width=120, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 10, 'bold'),
                command=self._open_queue_folder
            ).pack(side='left', padx=(SETTINGS_ACTION_PADX, 8))
            ctk.CTkButton(
                actions, text=T('clear_saved_queue'), width=120, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=ACCENT, font=(ui_font(), 10, 'bold'),
                command=self._clear_saved_queue
            ).pack(side='left')

        def render_about_page(container):
            box = ctk.CTkFrame(container, fg_color='transparent')
            box.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            hdr_row = ctk.CTkFrame(box, fg_color='transparent')
            hdr_row.pack(anchor='w', fill='x', pady=SETTINGS_HDR_TITLE_PADY)

            logo_p = _resolve_resource_path('logo.png')
            if not os.path.exists(logo_p):
                logo_p = _resolve_resource_path(os.path.join('img', 'logo.png'))
            if os.path.exists(logo_p):
                try:
                    about_logo_pil = Image.open(logo_p)
                    about_logo_img = ctk.CTkImage(
                        light_image=about_logo_pil, dark_image=about_logo_pil, size=(44, 44))
                    ctk.CTkLabel(hdr_row, image=about_logo_img, text='').pack(side='left', padx=(0, 12))
                except Exception:
                    pass

            text_col = ctk.CTkFrame(hdr_row, fg_color='transparent')
            text_col.pack(side='left', fill='y')
            ctk.CTkLabel(text_col, text="FetchJAV", font=(ui_font(), 18, 'bold'), text_color=ACCENT).pack(anchor='w')
            ctk.CTkLabel(text_col, text="Modern High-Speed JAV Downloader", text_color=TEXT_SEC, font=(ui_font(), 11)).pack(anchor='w', pady=(2, 0))

            ctk.CTkFrame(box, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_PADY)
            ctk.CTkLabel(box, text="• Supports JableTV, MissAV & SupJav", text_color=TEXT_PRI, font=(ui_font(), 11)).pack(anchor='w', padx=(4, 0), pady=SETTINGS_ROW_PADY)
            ctk.CTkLabel(box, text="• Multi-threaded chunk downloading & Whisper auto-subtitles", text_color=TEXT_PRI, font=(ui_font(), 11)).pack(anchor='w', padx=(4, 0), pady=SETTINGS_ROW_PADY)

        def render_saved_page(container):
            for w in container.winfo_children():
                w.destroy()

            grp = ctk.CTkFrame(container, fg_color='transparent')
            grp.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            grp_hdr = ctk.CTkFrame(grp, fg_color='transparent')
            grp_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)

            ctk.CTkLabel(
                grp_hdr, text=T('saved_settings_title'),
                font=(ui_font(), 15, 'bold'),
                text_color=TEXT_PRI
            ).pack(side='left')

            saved_items = config.get_saved_videos()

            def _on_export():
                from tkinter import filedialog
                path = filedialog.asksaveasfilename(
                    parent=self,
                    title=T('saved_export_title'),
                    defaultextension='.json',
                    filetypes=[('JSON', '*.json'), ('All files', '*.*')],
                    initialfile='saved_videos.json',
                )
                if not path:
                    return
                count = config.export_saved_videos(path)
                if hasattr(self, '_status_lbl') and self._status_lbl:
                    self._status_lbl.configure(text=T('saved_export_done', n=count))

            def _on_import():
                from tkinter import filedialog
                path = filedialog.askopenfilename(
                    parent=self,
                    title=T('saved_import_title'),
                    filetypes=[('JSON', '*.json'), ('All files', '*.*')],
                )
                if not path:
                    return
                count = config.import_saved_videos(path)
                if count > 0:
                    if hasattr(self, '_status_lbl') and self._status_lbl:
                        self._status_lbl.configure(text=T('saved_import_done', n=count))
                else:
                    if hasattr(self, '_status_lbl') and self._status_lbl:
                        self._status_lbl.configure(text=T('saved_import_none'))
                render_saved_page(container)

            btn_style = dict(
                height=28, width=65,
                corner_radius=CONTROL_RADIUS, fg_color='transparent',
                border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                font=(ui_font(), 10),
            )

            ctk.CTkButton(
                grp_hdr, text='↓ ' + T('saved_export'), **btn_style,
                command=_on_export,
            ).pack(side='right', padx=(4, 0))

            ctk.CTkButton(
                grp_hdr, text='↑ ' + T('saved_import'), **btn_style,
                command=_on_import,
            ).pack(side='right', padx=(4, 0))

            if saved_items:
                def _on_clear_all():
                    config.clear_saved_videos()
                    render_saved_page(container)

                ctk.CTkButton(
                    grp_hdr, text=T('saved_clear_all'), height=28, width=70,
                    corner_radius=CONTROL_RADIUS, fg_color='transparent',
                    border_width=1, border_color=BORDER_HOVER,
                    hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                    font=(ui_font(), 10),
                    command=_on_clear_all
                ).pack(side='right')

            ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_PADY)

            if not saved_items:
                empty_card = ctk.CTkFrame(grp, fg_color=BG_CARD, corner_radius=CARD_RADIUS, border_width=1, border_color=BORDER_CARD)
                empty_card.pack(fill='x', pady=SETTINGS_CARD_PADY, padx=SETTINGS_PAGE_PADX)
                ctk.CTkLabel(
                    empty_card, text=T('saved_empty_msg'), font=(ui_font(), 11), text_color=TEXT_SEC, justify='center'
                ).pack(pady=(0, 20))
                return

            for item in saved_items:
                url = item.get('url', '')
                title = item.get('title') or url
                site_name = item.get('site_name') or ''
                duration = item.get('duration') or ''

                item_card = ctk.CTkFrame(
                    grp, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                    border_width=1, border_color=BORDER_CARD
                )
                item_card.pack(fill='x', pady=4)

                card_inner = ctk.CTkFrame(item_card, fg_color='transparent')
                card_inner.pack(fill='x', padx=12, pady=10)

                left_info = ctk.CTkFrame(card_inner, fg_color='transparent')
                left_info.pack(side='left', fill='both', expand=True)

                title_row = ctk.CTkFrame(left_info, fg_color='transparent')
                title_row.pack(anchor='w', fill='x')

                if site_name:
                    ctk.CTkLabel(
                        title_row, text=site_name, text_color=WHITE,
                        fg_color=ACCENT, corner_radius=4, height=20, padx=6,
                        font=(ui_font(), 9, 'bold')
                    ).pack(side='left', padx=(0, 6))

                saved_title_lbl = ctk.CTkLabel(
                    title_row, text=title, text_color=TEXT_PRI,
                    font=(ui_font(), 12, 'bold'), anchor='w', wraplength=350, justify='left'
                )
                saved_title_lbl.pack(side='left', fill='x', expand=True)
                ToolTip(saved_title_lbl, title)

                if duration or url:
                    sub_info = duration if duration else url
                    ctk.CTkLabel(
                        left_info, text=sub_info, text_color=TEXT_DIM,
                        font=(ui_font(), 10), anchor='w'
                    ).pack(anchor='w', pady=(2, 0))

                right_btns = ctk.CTkFrame(card_inner, fg_color='transparent')
                right_btns.pack(side='right', padx=(10, 0))

                def _open_item_preview(target_item=item):
                    self._select_tab('browse')
                    self._open_preview(target_item)

                def _remove_item(target_url=url):
                    config.remove_saved_video(target_url)
                    render_saved_page(container)

                def _queue_item(target_url=url):
                    if target_url not in getattr(self, '_selected_urls', set()):
                        self._toggle_select(target_url)
                    if hasattr(self, '_status_lbl') and self._status_lbl:
                        self._status_lbl.configure(text=T('added_to_queue'))

                ctk.CTkButton(
                    right_btns, text=T('open_preview'), height=28, width=65,
                    corner_radius=CONTROL_RADIUS, fg_color=ACCENT,
                    hover_color=ACCENT_HOVER, text_color=WHITE,
                    font=(ui_font(), 10, 'bold'),
                    command=_open_item_preview
                ).pack(side='left', padx=(0, 4))

                ctk.CTkButton(
                    right_btns, text='+ ' + T('add_to_queue'), height=28, width=80,
                    corner_radius=CONTROL_RADIUS, fg_color='transparent',
                    border_width=1, border_color=BORDER_HOVER,
                    hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                    font=(ui_font(), 10),
                    command=_queue_item
                ).pack(side='left', padx=(0, 4))

                ctk.CTkButton(
                    right_btns, text='Remove', height=28, width=60,
                    corner_radius=CONTROL_RADIUS, fg_color='transparent',
                    border_width=1, border_color=BORDER_HOVER,
                    hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                    font=(ui_font(), 10),
                    command=_remove_item
                ).pack(side='left')

        def render_history_page(container):
            for w in container.winfo_children():
                w.destroy()

            v_hist = config.get_view_history()
            dl_hist = config.get_download_history()

            scroll = ctk.CTkFrame(container, fg_color='transparent')
            scroll.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            trash_icon = None
            img_dir_dest = _resolve_resource_path('img')
            t_light_p = os.path.join(img_dir_dest, 'icon_trash_light.png')
            t_dark_p = os.path.join(img_dir_dest, 'icon_trash_dark.png')
            if os.path.exists(t_light_p) and os.path.exists(t_dark_p):
                trash_icon = ctk.CTkImage(
                    light_image=Image.open(t_light_p),
                    dark_image=Image.open(t_dark_p),
                    size=(14, 14)
                )

            tab_bar = ctk.CTkFrame(scroll, fg_color='transparent')
            tab_bar.pack(fill='x', pady=(0, 8))

            active_tab = tk.StringVar(value='view')

            def _show_view():
                active_tab.set('view')
                view_btn.configure(fg_color=BG_CARD_HOVER, text_color=TEXT_PRI)
                dl_btn.configure(fg_color='transparent', text_color=TEXT_SEC)
                view_content.pack(fill='both', expand=True)
                dl_content.pack_forget()

            def _show_download():
                active_tab.set('download')
                dl_btn.configure(fg_color=BG_CARD_HOVER, text_color=TEXT_PRI)
                view_btn.configure(fg_color='transparent', text_color=TEXT_SEC)
                dl_content.pack(fill='both', expand=True)
                view_content.pack_forget()

            view_btn = ctk.CTkButton(
                tab_bar, text=T('recent_view_history'), width=160, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color=BG_CARD_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
                command=_show_view)
            view_btn.pack(side='left', padx=(0, 4))

            def _clear_active():
                if active_tab.get() == 'view':
                    config.clear_view_history()
                else:
                    config.clear_download_history()
                render_history_page(container)

            clear_btn = ctk.CTkButton(
                tab_bar, text=T('clear_history'), height=26, width=90,
                corner_radius=CONTROL_RADIUS, fg_color='transparent',
                border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                font=(ui_font(), 10), command=_clear_active
            )
            clear_btn.pack(side='right', padx=(8, 6))

            dl_btn = ctk.CTkButton(
                tab_bar, text=T('recent_download_history'), width=180, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color='transparent', hover_color=BG_CARD_HOVER,
                text_color=TEXT_SEC, font=(ui_font(), 12),
                command=_show_download)
            dl_btn.pack(side='left', padx=(4, 0))

            ctk.CTkFrame(scroll, height=1, fg_color=BORDER).pack(fill='x', pady=(0, 10))

            view_content = ctk.CTkFrame(scroll, fg_color='transparent')
            dl_content = ctk.CTkFrame(scroll, fg_color='transparent')

            # ── VIEW HISTORY CONTENT ─────────────────────────────────────────
            if not v_hist:
                empty1 = ctk.CTkFrame(view_content, fg_color=BG_CARD, corner_radius=CARD_RADIUS, border_width=1, border_color=BORDER_CARD)
                empty1.pack(fill='both', expand=True, pady=(0, 16))
                ctk.CTkLabel(empty1, text=T('no_history'), font=(ui_font(), 11), text_color=TEXT_SEC).pack(pady=16)
            else:
                card1 = ctk.CTkFrame(view_content, fg_color=BG_CARD, corner_radius=CARD_RADIUS, border_width=1, border_color=BORDER_CARD)
                card1.pack(fill='both', expand=True, pady=(0, 16))

                for idx, item in enumerate(v_hist[:30]):
                    url = item.get('url', '')
                    title = item.get('title') or url
                    site_name = item.get('site_name') or ''

                    row = ctk.CTkFrame(card1, fg_color='transparent')
                    row.pack(fill='x', expand=True, padx=(12, 16), pady=8)

                    left_f = ctk.CTkFrame(row, fg_color='transparent')
                    left_f.pack(side='left', fill='both', expand=True)

                    if site_name:
                        ctk.CTkLabel(
                            left_f, text=f"[{site_name}]", text_color=ACCENT,
                            font=(ui_font(), 10, 'bold')).pack(side='left', padx=(0, 8))

                    v_hist_lbl = ctk.CTkLabel(
                        left_f, text=title, text_color=TEXT_PRI,
                        font=(ui_font(), 11), anchor='w', wraplength=460, justify='left')
                    v_hist_lbl.pack(side='left', fill='x', expand=True)
                    ToolTip(v_hist_lbl, title)

                    right_f = ctk.CTkFrame(row, fg_color='transparent')
                    right_f.pack(side='right', fill='y', padx=(8, 0))

                    def _open_hist_item(target_item=item):
                        self._select_tab('browse')
                        self._open_preview(target_item)

                    def _remove_view_item(target_url=url):
                        config.remove_view_history(target_url)
                        render_history_page(container)

                    ctk.CTkButton(
                        right_f, text=T('open_preview'), height=26, width=65,
                        corner_radius=CONTROL_RADIUS, fg_color='transparent',
                        border_width=1, border_color=BORDER_HOVER,
                        hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                        font=(ui_font(), 10), command=_open_hist_item
                    ).pack(side='left', padx=(0, 6))

                    ctk.CTkButton(
                        right_f, text='', height=26, width=32,
                        corner_radius=CONTROL_RADIUS, fg_color='transparent',
                        border_width=1, border_color=BORDER_HOVER,
                        hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                        image=trash_icon, command=_remove_view_item
                    ).pack(side='left', padx=(0, 2))

                    if idx < len(v_hist[:30]) - 1:
                        ctk.CTkFrame(card1, height=1, fg_color=BORDER_CARD).pack(fill='x', padx=12)

            # ── DOWNLOAD HISTORY CONTENT ────────────────────────────────────
            if not dl_hist:
                empty2 = ctk.CTkFrame(dl_content, fg_color=BG_CARD, corner_radius=CARD_RADIUS, border_width=1, border_color=BORDER_CARD)
                empty2.pack(fill='both', expand=True, pady=(0, 16))
                ctk.CTkLabel(empty2, text=T('no_history'), font=(ui_font(), 11), text_color=TEXT_SEC).pack(pady=16)
            else:
                card2 = ctk.CTkFrame(dl_content, fg_color=BG_CARD, corner_radius=CARD_RADIUS, border_width=1, border_color=BORDER_CARD)
                card2.pack(fill='both', expand=True, pady=(0, 16))

                for idx, item in enumerate(dl_hist[:30]):
                    url = item.get('url', '')
                    name = item.get('name') or url
                    dest = item.get('dest') or ''
                    state = state_label(item.get('state') or 'DOWNLOADED')

                    row = ctk.CTkFrame(card2, fg_color='transparent')
                    row.pack(fill='x', expand=True, padx=(12, 16), pady=8)

                    left_f = ctk.CTkFrame(row, fg_color='transparent')
                    left_f.pack(side='left', fill='both', expand=True)

                    ctk.CTkLabel(
                        left_f, text=f"[{state}]", text_color=SUCCESS,
                        font=(ui_font(), 10, 'bold')).pack(side='left', padx=(0, 8))

                    dl_hist_lbl = ctk.CTkLabel(
                        left_f, text=name, text_color=TEXT_PRI,
                        font=(ui_font(), 11), anchor='w', wraplength=420, justify='left')
                    dl_hist_lbl.pack(side='left', fill='x', expand=True)
                    ToolTip(dl_hist_lbl, name)

                    right_f = ctk.CTkFrame(row, fg_color='transparent')
                    right_f.pack(side='right', fill='y', padx=(8, 0))

                    def _locate_dl_item(target_dest=dest, target_name=name):
                        if not target_dest:
                            messagebox.showinfo(T('locate_title'), T('locate_no_folder'))
                            return
                        folder = os.path.abspath(target_dest)
                        if not os.path.isdir(folder):
                            messagebox.showinfo(T('locate_title'), T('locate_folder_missing'))
                            return
                        expected = os.path.join(folder, target_name + '.mp4')
                        if os.path.exists(expected):
                            import subprocess, platform
                            system = platform.system()
                            try:
                                if system == 'Windows':
                                    subprocess.Popen(['explorer', '/select,', expected])
                                elif system == 'Darwin':
                                    subprocess.Popen(['open', '-R', expected])
                                else:
                                    subprocess.Popen(['xdg-open', folder])
                            except OSError as e:
                                messagebox.showerror(T('open_folder_failed_title'), str(e))
                        else:
                            messagebox.showinfo(T('locate_title'), T('locate_file_missing'))

                    def _remove_dl_item(target_url=url):
                        config.remove_download_history(target_url)
                        render_history_page(container)

                    ctk.CTkButton(
                        right_f, text=T('locate_title'), height=26, width=60,
                        corner_radius=CONTROL_RADIUS, fg_color='transparent',
                        border_width=1, border_color=BORDER_HOVER,
                        hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                        font=(ui_font(), 10), command=_locate_dl_item
                    ).pack(side='left', padx=(0, 6))

                    ctk.CTkButton(
                        right_f, text='', height=26, width=32,
                        corner_radius=CONTROL_RADIUS, fg_color='transparent',
                        border_width=1, border_color=BORDER_HOVER,
                        hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                        image=trash_icon, command=_remove_dl_item
                    ).pack(side='left', padx=(0, 2))

                    if idx < len(dl_hist[:30]) - 1:
                        ctk.CTkFrame(card2, height=1, fg_color=BORDER_CARD).pack(fill='x', padx=12)

            view_content.pack(fill='both', expand=True)
            dl_content.pack_forget()

        def render_sources_page(container):
            grp = ctk.CTkFrame(container, fg_color='transparent')
            grp.pack(fill='both', expand=True, padx=SETTINGS_PAGE_PADX, pady=SETTINGS_PAGE_PADY)

            grp_hdr = ctk.CTkFrame(grp, fg_color='transparent')
            grp_hdr.pack(fill='x', pady=SETTINGS_HDR_TITLE_PADY)
            ctk.CTkLabel(grp_hdr, text='Sources',
                         font=(ui_font(), 15, 'bold'),
                         text_color=TEXT_PRI).pack(side='left')
            ctk.CTkLabel(grp, text='Activate or deactivate video sources. '
                         'Deactivated sources are removed from the site selector.',
                         text_color=TEXT_DIM,
                         font=(ui_font(), 10),
                         wraplength=SETTINGS_INLINE_HELP_WRAP,
                         justify='left', anchor='w').pack(anchor='w', pady=SETTINGS_HDR_DESC_PADY)
            ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_DIVIDER_DESC_PADY)

            _all_site_names = list(SITES.keys())
            if not hasattr(self, '_inactive_sites'):
                self._inactive_sites = set()

            _BTN_INACTIVE_BORDER = BORDER_HOVER
            _BTN_ACTIVE_BORDER = ACCENT
            _BTN_ACTIVE_BG = ('#FDE8EC', '#2B161B')
            _BTN_INACTIVE_BG = 'transparent'
            _BTN_INACTIVE_TEXT = TEXT_DIM
            _BTN_ACTIVE_TEXT = ACCENT

            self._source_btns = {}
            self._source_status_lbls = {}

            for site_name in _all_site_names:
                row = ctk.CTkFrame(grp, fg_color='transparent')
                row.pack(fill='x', pady=SETTINGS_ROW_PADY)

                is_active = site_name not in self._inactive_sites

                status_lbl = ctk.CTkLabel(
                    row, text='●' if is_active else '○',
                    text_color=ACCENT if is_active else TEXT_DIM,
                    font=(ui_font(), 10, 'bold'), width=20)
                status_lbl.pack(side='left', padx=(0, 8))
                self._source_status_lbls[site_name] = status_lbl

                def _make_toggle(name=site_name):
                    def _toggle():
                        if name in self._inactive_sites:
                            self._inactive_sites.discard(name)
                        else:
                            self._inactive_sites.add(name)
                        config.set_inactive_sites(self._inactive_sites)
                        self._rebuild_site_selector()
                        self._refresh_source_btn_styles()
                    return _toggle

                btn = ctk.CTkButton(
                    row, text=site_name, width=130, height=SETTINGS_CONTROL_H,
                    corner_radius=CONTROL_RADIUS,
                    border_width=2,
                    border_color=_BTN_ACTIVE_BORDER if is_active else _BTN_INACTIVE_BORDER,
                    fg_color=_BTN_ACTIVE_BG if is_active else _BTN_INACTIVE_BG,
                    text_color=_BTN_ACTIVE_TEXT if is_active else _BTN_INACTIVE_TEXT,
                    hover_color=_BTN_ACTIVE_BG if is_active else BG_CARD_HOVER,
                    font=(ui_font(), 11, 'bold'),
                    command=_make_toggle())
                btn.pack(side='left')
                self._source_btns[site_name] = btn

            def _refresh_source_btn_styles(self_ref=self):
                for name, b in self_ref._source_btns.items():
                    is_active = name not in self_ref._inactive_sites
                    try:
                        b.configure(
                            border_color=_BTN_ACTIVE_BORDER if is_active else _BTN_INACTIVE_BORDER,
                            fg_color=_BTN_ACTIVE_BG if is_active else _BTN_INACTIVE_BG,
                            text_color=_BTN_ACTIVE_TEXT if is_active else _BTN_INACTIVE_TEXT,
                            hover_color=_BTN_ACTIVE_BG if is_active else BG_CARD_HOVER,
                        )
                    except Exception:
                        pass
                for name, lbl in self_ref._source_status_lbls.items():
                    is_active = name not in self_ref._inactive_sites
                    try:
                        lbl.configure(
                            text='●' if is_active else '○',
                            text_color=ACCENT if is_active else TEXT_DIM)
                    except Exception:
                        pass

            self._refresh_source_btn_styles = _refresh_source_btn_styles

            def _activate_all():
                self._inactive_sites.clear()
                config.set_inactive_sites(self._inactive_sites)
                self._rebuild_site_selector()
                self._refresh_source_btn_styles()

            ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', pady=SETTINGS_FOOTER_DIVIDER_PADY)
            ctk.CTkButton(
                grp, text='Enable All Sources', width=180, height=SETTINGS_CONTROL_H,
                corner_radius=CONTROL_RADIUS,
                border_width=2, border_color=ACCENT,
                fg_color=ACCENT_DIM, hover_color=BG_CARD_HOVER,
                text_color=ACCENT, font=(ui_font(), 11, 'bold'),
                command=_activate_all).pack(anchor='w', pady=SETTINGS_ROW_PADY)

        self._settings_page_renderers = {
            'update': render_update_page,
            'general': render_general_page,
            'sources': render_sources_page,
            'saved': render_saved_page,
            'history': render_history_page,
            'subtitle': render_subtitle_page,
            'download': render_download_page,
            'proxy': render_proxy_page,
            'cf': render_cf_page,
            'queue': render_queue_page,
            'about': render_about_page,
        }

        # Navigation Categories
        self._settings_categories = [
            ('update', '', T('update_settings_title') if 'update_settings_title' in T.__code__.co_varnames else 'Update'),
            ('general', '', T('general_settings_title') if 'general_settings_title' in T.__code__.co_varnames else 'General'),
            ('sources', '', 'Sources'),
            ('saved', '', T('saved_settings_title') if 'saved_settings_title' in T.__code__.co_varnames else 'Saved'),
            ('history', '', T('history_settings_title')),
            ('download', '', T('download_settings')),
            ('subtitle', '', T('subtitle_settings_title') if 'subtitle_settings_title' in T.__code__.co_varnames else 'Subtitles & AI'),
            ('proxy', '', T('proxy_card_title')),
            ('cf', '', T('cf_card_title')),
            ('queue', '', T('queue_settings_title') if 'queue_settings_title' in T.__code__.co_varnames else 'Save Download Queue'),
            ('about', '', 'About')
        ]

        self._settings_nav_btns = {}
        self._active_settings_cat = 'update'
        self._settings_left_nav = left_nav

        for cat_key, cat_icon, cat_label in self._settings_categories:
            nav_text = f"{cat_icon}  {cat_label}".strip() if cat_icon else f"  {cat_label}"
            btn = ctk.CTkButton(
                left_nav, text=nav_text,
                fg_color=BG_CARD_HOVER if cat_key == 'update' else 'transparent',
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI if cat_key == 'update' else TEXT_SEC,
                anchor='w',
                font=(ui_font(), 12, 'bold' if cat_key == 'update' else 'normal'),
                height=38, corner_radius=CONTROL_RADIUS,
                command=lambda k=cat_key: self._switch_settings_cat(k))
            btn.pack(fill='x', pady=3)
            self._settings_nav_btns[cat_key] = btn

        # Display initial category and align responsive layout
        self._switch_settings_cat('update')
        self._update_responsive_nav()

    def _switch_settings_cat(self, selected_cat: str):
        self._active_settings_cat = selected_cat
        nav_btns = getattr(self, '_settings_nav_btns', {})
        for k, b in nav_btns.items():
            is_act = (k == selected_cat)
            try:
                b.configure(
                    fg_color=BG_CARD_HOVER if is_act else 'transparent',
                    text_color=TEXT_PRI if is_act else TEXT_SEC,
                    font=(ui_font(), 12, 'bold' if is_act else 'normal')
                )
            except Exception:
                pass

        # Clear detail pane
        pane = getattr(self, '_settings_detail_pane', None)
        if not pane:
            return
        for w in pane.winfo_children():
            w.destroy()

        renderer = getattr(self, '_settings_page_renderers', {}).get(selected_cat)
        if renderer:
            # Defer widget build one tick so sidebar highlight updates
            # immediately without blocking the UI thread on heavy pages.
            def _do_render(_r=renderer, _p=pane):
                try:
                    _r(_p)
                except Exception:
                    pass
                try:
                    _p._parent_canvas.yview_moveto(0)
                    _p.after(40, lambda: (
                        _p._parent_canvas.configure(
                            scrollregion=_p._parent_canvas.bbox("all"))
                        if _p.winfo_exists() else None
                    ))
                except Exception:
                    pass
            self.after(0, _do_render)

    def _on_cf_host_change(self, host):
        ov = config.get_cf_override(host) or {}
        self._cf_cookie_var.set(ov.get('cookie', ''))
        self._cf_ua_var.set(ov.get('ua', ''))

    def _refresh_proxy_status(self, saved=False):
        lbl = getattr(self, '_proxy_status_lbl', None)
        if not lbl:
            return
        mode = config.get_proxy_mode()
        if mode == 'manual' and config.get_proxy_url():
            text, color = T('proxy_enabled'), SUCCESS
        elif mode == 'system':
            _display_url, status = config.refresh_system_proxy()
            if status == 'detected':
                text, color = T('proxy_windows_enabled'), SUCCESS
            elif status == 'pac':
                text, color = T('proxy_windows_pac'), WARNING
            elif status == 'invalid':
                text, color = T('proxy_windows_invalid'), ERROR_C
            else:
                text, color = T('proxy_windows_missing'), WARNING
        else:
            text, color = T('proxy_disabled'), TEXT_DIM
        if saved:
            text = f"{T('proxy_saved')} · {text}"
        try:
            lbl.configure(text=text, text_color=color)
        except Exception:
            pass

    def _on_proxy_save(self):
        try:
            value = config.set_proxy_url(self._proxy_var.get())
        except (OSError, ValueError):
            self._proxy_status_lbl.configure(
                text=T('proxy_invalid'), text_color=ERROR_C)
            return
        self._proxy_var.set(value)
        self._refresh_proxy_status(saved=True)

    def _on_proxy_windows(self):
        try:
            config.set_proxy_mode('system')
        except OSError:
            self._proxy_status_lbl.configure(
                text=T('proxy_invalid'), text_color=ERROR_C)
            return
        self._refresh_proxy_status(saved=True)

    def _on_proxy_clear(self):
        try:
            config.set_proxy_url('')
        except OSError:
            self._proxy_status_lbl.configure(
                text=T('proxy_invalid'), text_color=ERROR_C)
            return
        self._proxy_var.set('')
        self._refresh_proxy_status()

    def _on_cf_save(self):
        host = self._cf_host_var.get()
        config.set_cf_override(host, self._cf_cookie_var.get(), self._cf_ua_var.get())
        self._refresh_cf_status()
        lbl = getattr(self, '_cf_status_lbl', None)
        if lbl:
            try:
                current = lbl.cget('text')
                lbl.configure(text=f"{T('cf_saved')} | {current}")
            except Exception:
                pass

    def _on_cf_clear(self):
        host = self._cf_host_var.get()
        config.clear_cf_override(host)
        self._cf_cookie_var.set('')
        self._cf_ua_var.set('')
        self._refresh_cf_status()

    def _refresh_cf_status(self):
        lbl = getattr(self, '_cf_status_lbl', None)
        if not lbl:
            return
        hosts = config.cf_override_hosts()
        try:
            if hosts:
                lbl.configure(text=T('cf_status', hosts=', '.join(hosts)))
            else:
                lbl.configure(text=T('cf_status_none'))
        except Exception:
            pass

    def _on_speed_change(self, val):
        from M3U8Sites.M3U8Crawler import speed_limiter
        val = str(val)
        if val == T('unlimited') or not val[:1].isdigit():
            self._speed_mbps = 0
            speed_limiter.set_limit(0)
            return
        try:
            mbps = float(val.split()[0])
        except (ValueError, IndexError):
            return
        self._speed_mbps = mbps
        speed_limiter.set_limit(mbps)

    def _on_res_change(self, val):
        from M3U8Sites.M3U8Crawler import set_resolution_pref
        pref = self._resolution_pref_from_label(val)
        set_resolution_pref(pref)
        config.set_resolution_pref(pref)

    def _on_filename_mode_change(self, val):
        mode = config.set_filename_mode(
            self._filename_mode_from_label(val))
        self._filename_mode_var.set(self._filename_mode_label(mode))

    def _on_subtitle_change(self, val):
        config.set_subtitle_pref(self._subtitle_pref_from_label(val))

    def _on_recognition_quality_change(self, val):
        quality = self._recognition_quality_from_label(val)
        quality = config.set_recognition_quality(quality)
        self._recognition_quality_var.set(
            self._recognition_quality_label(quality))

    def _on_video_ocr_toggle(self):
        enabled = bool(self._video_ocr_enabled_var.get())
        config.set_video_ocr_enabled(enabled)

    def _on_video_ocr_lang_change(self, val):
        lang = self._video_ocr_lang_from_label(val)
        config.set_video_ocr_lang(lang)

    def _on_video_ocr_backend_change(self, val):
        backend = self._video_ocr_backend_from_label(val)
        config.set_video_ocr_backend(backend)

    def _on_video_ocr_automode_change(self, val):
        mode = self._video_ocr_automode_from_label(val)
        config.set_video_ocr_auto_mode(mode)

    def _extract_video_ocr_dialog(self):
        from tkinter import filedialog, messagebox
        file_path = filedialog.askopenfilename(
            parent=self,
            title=T('video_ocr_extract_title'),
            filetypes=[
                ("Video files", "*.mp4;*.mkv;*.ts;*.avi;*.mov;*.flv;*.webm"),
                ("All files", "*.*"),
            ]
        )
        if not file_path or not os.path.exists(file_path):
            return

        lang = config.get_video_ocr_lang()
        backend = config.get_video_ocr_backend()
        base, _ = os.path.splitext(file_path)
        out_srt = f"{base}.zh-TW.srt" if 'zh' in lang else f"{base}.srt"

        if hasattr(self, '_video_ocr_extract_status'):
            self._video_ocr_extract_status.configure(
                text=T('video_ocr_running'), text_color=ACCENT)
        if hasattr(self, '_video_ocr_extract_btn'):
            self._video_ocr_extract_btn.configure(state='disabled')

        def _worker():
            try:
                import video_ocr
                extractor = video_ocr.VideoOCRExtractor(backend=backend)
                def _prog(pct, msg):
                    if hasattr(self, '_video_ocr_extract_status'):
                        self.after(0, lambda: self._video_ocr_extract_status.configure(
                            text=f"{int(pct)}% - {msg}", text_color=TEXT_SEC))

                ok = extractor.extract_from_video(
                    video_path=file_path,
                    output_srt_path=out_srt,
                    lang=lang,
                    progress_cb=_prog,
                    cancel_check=lambda: getattr(self, '_is_closing', False)
                )
                if ok and os.path.exists(out_srt):
                    def _on_done():
                        if hasattr(self, '_video_ocr_extract_status'):
                            self._video_ocr_extract_status.configure(
                                text=f"{T('video_ocr_success')} ({os.path.basename(out_srt)})",
                                text_color=SUCCESS)
                        if hasattr(self, '_video_ocr_extract_btn'):
                            self._video_ocr_extract_btn.configure(state='normal')
                        messagebox.showinfo(
                            T('video_ocr_card_title'),
                            f"{T('video_ocr_success')}\n\n{out_srt}",
                            parent=self
                        )
                    self.after(0, _on_done)
                else:
                    def _on_fail():
                        if hasattr(self, '_video_ocr_extract_status'):
                            self._video_ocr_extract_status.configure(
                                text=T('video_ocr_failed'), text_color=WARNING)
                        if hasattr(self, '_video_ocr_extract_btn'):
                            self._video_ocr_extract_btn.configure(state='normal')
                    self.after(0, _on_fail)
            except Exception as e:
                # Bind now: Python clears ``e`` before the Tk callback runs.
                def _on_err(err=str(e)):
                    if hasattr(self, '_video_ocr_extract_status'):
                        self._video_ocr_extract_status.configure(
                            text=f"{T('video_ocr_failed')}: {err}", text_color=WARNING)
                    if hasattr(self, '_video_ocr_extract_btn'):
                        self._video_ocr_extract_btn.configure(state='normal')
                self.after(0, _on_err)

        threading.Thread(target=_worker, daemon=True).start()


    def _prefetch_subtitle_models(self):
        if getattr(self, '_subtitle_prefetching', False):
            return
        if not messagebox.askyesno(
                T('subtitle_prefetch_confirm_title'),
                T('subtitle_prefetch_confirm_body')):
            return
        self._subtitle_prefetching = True
        self._subtitle_prefetch_status_text = T('subtitle_prefetch_started')
        self._subtitle_prefetch_btn.configure(state='disabled')
        self._subtitle_prefetch_status.configure(
            text=self._subtitle_prefetch_status_text)
        threading.Thread(
            target=self._prefetch_subtitle_models_worker,
            daemon=True).start()

    def _prefetch_subtitle_models_worker(self):
        stage_keys = {
            'runtime': 'subtitle_stage_runtime',
            'model': 'subtitle_stage_model',
            'translation_model': 'subtitle_stage_translation_model',
        }

        def _progress(stage, percent):
            text = T(stage_keys.get(stage, stage))
            if percent is not None:
                text = f'{text} · {percent}%'
            self.after(0, lambda: self._set_subtitle_prefetch_status(text))

        try:
            summary = prefetch_subtitle_models(
                progress_callback=_progress,
                cancel_check=lambda: self._is_closing)
            status = T('subtitle_prefetch_done')
            if not summary.get('translation'):
                status = (
                    f"{status} · {T('subtitle_prefetch_translation_skipped')}")
            self.after(
                0, lambda: self._set_subtitle_prefetch_status(status))
        except Exception as exc:
            message = str(exc or '').strip() or exc.__class__.__name__
            self.after(0, lambda: self._set_subtitle_prefetch_status(
                T('subtitle_prefetch_error', error=message)))
        finally:
            self._subtitle_prefetching = False
            self.after(
                0, lambda: self._set_subtitle_prefetch_button_enabled())

    def _set_subtitle_prefetch_status(self, text):
        self._subtitle_prefetch_status_text = text
        label = getattr(self, '_subtitle_prefetch_status', None)
        if label is not None:
            try:
                label.configure(text=text)
            except Exception:
                pass

    def _set_subtitle_prefetch_button_enabled(self):
        if getattr(self, '_subtitle_prefetching', False):
            return
        btn = getattr(self, '_subtitle_prefetch_btn', None)
        if btn is not None:
            try:
                btn.configure(state='normal')
            except Exception:
                pass

    def _update_subtitle_cache_status(self):
        lbl = getattr(self, '_subtitle_clear_status', None)
        if lbl is None:
            return
        try:
            cache = SubtitleCache()
            stats = cache.get_cache_stats()
            count = stats.get('file_count', 0)
            bytes_total = stats.get('total_bytes', 0)
            if count > 0:
                size_mb = bytes_total / (1024 * 1024)
                if size_mb >= 0.1:
                    size_str = f"{size_mb:.1f} MB"
                else:
                    size_kb = max(1, round(bytes_total / 1024))
                    size_str = f"{size_kb} KB"
                lbl.configure(text=T('clear_downloaded_subtitles_count', count=count, size=size_str))
            else:
                lbl.configure(text=T('clear_downloaded_subtitles_empty'))
        except Exception:
            pass

    def _remove_all_downloaded_subtitles(self):
        try:
            cache = SubtitleCache()
            stats = cache.get_cache_stats()
            count = stats.get('file_count', 0)
            if count == 0:
                messagebox.showinfo(
                    T('clear_downloaded_subtitles_title'),
                    T('clear_downloaded_subtitles_already_empty'))
                return
            if not messagebox.askyesno(
                T('clear_downloaded_subtitles_confirm_title'),
                T('clear_downloaded_subtitles_confirm_body')):
                return

            removed = cache.clear_all()
            self._update_subtitle_cache_status()
            if getattr(self, '_status_lbl', None) is not None:
                self._status_lbl.configure(text=T('clear_downloaded_subtitles_done', count=removed))
            messagebox.showinfo(
                T('clear_downloaded_subtitles_title'),
                T('clear_downloaded_subtitles_done', count=removed))
        except Exception as exc:
            messagebox.showerror(
                T('clear_downloaded_subtitles_title'),
                str(exc))

    def _on_conc_change(self, _event=None):
        try:
            requested = int(self._conc_var.get().strip())
        except (AttributeError, TypeError, ValueError):
            self._conc_var.set(str(self._dlmgr.max_concurrent))
            return
        value = config.set_download_concurrency(requested)
        self._dlmgr.max_concurrent = value
        self._conc_var.set(str(value))

    def _commit_workers_preference(self):
        current = config.get_max_workers_per_video()
        var = self.__dict__.get('_workers_var')
        if var is None:
            return current
        try:
            requested = int(var.get().strip())
        except (AttributeError, TypeError, ValueError):
            value = current
        else:
            value = config.set_max_workers_per_video(requested)
        var.set(str(value))
        return value

    def _on_workers_change(self, _event=None):
        self._commit_workers_preference()

    def _pick_dest(self):
        d = filedialog.askdirectory(parent=self)
        if d:
            self._dest_var.set(d)

    def _open_dest_folder(self):
        import subprocess, platform
        dest = self._dest_var.get() or 'download'
        folder = os.path.abspath(dest)
        if not os.path.isdir(folder):
            messagebox.showerror(T('open_folder_failed_title'), folder)
            return
        system = platform.system()
        try:
            if system == 'Windows':
                os.startfile(folder)
            elif system == 'Darwin':
                subprocess.Popen(['open', folder])
            else:
                subprocess.Popen(['xdg-open', folder])
        except OSError as e:
            messagebox.showerror(T('open_folder_failed_title'), str(e))

    def _open_queue_folder(self):
        import subprocess, platform
        folder = os.path.dirname(config.queue_csv_path())
        system = platform.system()
        try:
            os.makedirs(folder, exist_ok=True)
            if system == 'Windows':
                os.startfile(folder)
            elif system == 'Darwin':
                subprocess.Popen(['open', folder])
            else:
                subprocess.Popen(['xdg-open', folder])
        except OSError as e:
            messagebox.showerror(T('open_folder_failed_title'), str(e))

    def _clear_saved_queue(self):
        if not messagebox.askyesno(T('clear_saved_queue'),
                                   T('clear_saved_queue_confirm')):
            return
        self._dlmgr.clear_all()
        self._dl_gen += 1
        self._last_download_save_sig = None
        try:
            self._dlmgr.save_csv(CSV_PATH)
            if getattr(self, '_status_lbl', None) is not None:
                self._status_lbl.configure(text=T('clear_saved_queue_done'))
            messagebox.showinfo(T('clear_saved_queue'), T('clear_saved_queue_done'))
        except Exception as e:
            messagebox.showerror(T('clear_saved_queue_failed'), str(e))
        finally:
            self._refresh_downloads(schedule=False)
