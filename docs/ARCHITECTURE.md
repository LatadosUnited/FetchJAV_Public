# FetchJAV Repository Architecture

This document describes the layout, history, and integration strategy of the
FetchJAV project so future work (and future upstream syncs) can be done safely.

## Repository layout

```
JableTV/                                   (outer wrapper repo)
└── JableTV-MissAV-Downloader-GUI-2026-master/   (canonical FetchJAV repo — all work happens here)
    ├── gui_modern.py                      FetchJAV UI (ModernApp class) — fetchjav-owned
    ├── modern_ui/                         pieces split out of gui_modern.py (re-exported there) — fetchjav-owned
    │   ├── browse_nav.py                  BrowseNavMixin: browse tab layout, sites/categories, search, entity pages, sidebar
    │   ├── browse_grid.py                 BrowseGridMixin: result grid, cards, thumbnails, selection, paging
    │   ├── settings_tab.py                SettingsTabMixin: settings tab builder + handlers
    │   ├── downloads_tab.py               DownloadsTabMixin: download tab, queue actions, incremental list
    │   ├── player.py                      PlayerMixin: VLC preview player, fullscreen, CC/subtitle menu
    │   ├── preview.py                     PreviewMixin: preview page, metadata chips, series/related videos
    │   ├── downloads.py                   DownloadItem / DownloadManager queue logic (no Tk)
    │   ├── download_queue.py              no Tk: add/start/retry, listing crawl, autosave, shutdown — shared
    │   │                                  with the desktop sidecar (same queue file: run one app at a time)
    │   ├── images.py                      thumbnail + portrait fetching, CTkImage/avatar helpers
    │   ├── widgets.py                     SiteSelectorBar, ToolTip
    │   ├── sites.py                       SITES registry, sidebar nav data, fetch_page_data
    │   ├── browse_logic.py                no Tk: page/search URLs, categories, sidebar groups, search ranking,
    │   │                                  thumbnail headers — shared with the desktop sidecar (desktop/sidecar)
    │   ├── preview_logic.py               no Tk: preview info fields, candidate pool, "more from category/series"
    │   │                                  rules, tag lookups, HanimeTV catalog — shared with the desktop sidecar
    │   ├── resources.py                   resolve_resource_path (img/, logos; dev + PyInstaller)
    │   ├── crumbs.py                      crash-log breadcrumb helper (_crumb)
    │   └── colors.py                      hex color helpers
    ├── colab/                             subtitle translation (Qwen, Hy-MT3) on a remote GPU — fetchjav-owned
    │   ├── qwen_api.py                    authenticated API in front of a loopback-only vLLM (stdlib only)
    │   ├── asr_server.py                  loopback Whisper (faster-whisper) worker behind qwen_api.py
    │   ├── build_notebook.py              embeds qwen_api.py and asr_server.py in the notebook
    │   └── FetchJAV_Qwen_API.ipynb        generated Colab notebook (do not edit by hand)
    ├── ui_theme.py                        FetchJAV theme/design system — fetchjav-owned
    ├── args.py                            CLI flags incl. --hot-reload — shared, hot-reload block via preserve map
    ├── video_preview.py                   in-app video preview player — fetchjav-owned
    ├── metadata_fetcher.py                cross-site metadata search — fetchjav-owned
    ├── hot_reload.py                      dev hot-reload watcher — shared (kept; upstream deleted it)
    ├── updater.py                         self-updater (points at FetchJAV releases) — fetchjav-owned
    ├── translation_settings_ui.py         translation settings screen — fetchjav-owned
    ├── subtitle/                          FetchJAV subtitle package — fetchjav-owned
    ├── M3U8Sites/                         scraper/site adapters — shared (3-way merge)
    │   ├── ytdlp_source.py                finds a page's streams with yt-dlp (no hand-written player parser) — fetchjav-owned
    │   ├── SitePornhub.py                 Pornhub listings/search/categories; streams via ytdlp_source — fetchjav-owned
    │   ├── SiteXHamster.py                XHamster, read from the page's window.initials JSON; streams via ytdlp_source — fetchjav-owned
    │   └── SiteYtDlp.py                   last in siteList: a pasted link from any other site yt-dlp knows — fetchjav-owned
    ├── config.py                          settings + history helpers — shared
    ├── gui.py / jable_smalltool.py / main.py / subtitle_engine.py  shared
    ├── subtitle_common.py / srt_format.py / asr_output.py / subtitle_provenance.py
    │                                      split out of subtitle_engine.py (re-exported there) — fetchjav-owned
    ├── applog.py                          log file for recovered failures (%APPDATA%\FetchJAV\logs);
    │                                      FETCHJAV_LOG_LEVEL=DEBUG adds the expected ones — fetchjav-owned
    ├── app_version.py                     the classic app's version (both windows, crash log, build) — fetchjav-owned
    ├── desktop/                           Tauri desktop app (replacing the customtkinter UI) — fetchjav-owned
    │   ├── src/                           Svelte UI (routes/ + lib/: tabs, player, preview, api.ts client)
    │   ├── src-tauri/                     Rust shell: window, starts the Python core and passes it a token
    │   ├── sidecar/                       the Python core: local HTTP API on 127.0.0.1 (fetchjav_api.py and
    │   │                                  *_api.py), built with PyInstaller (fetchjav-core.spec) into sidecar/dist
    │   └── README.md                      dev setup and release steps
    ├── locales.py                         i18n strings — shared (conflict-prone)
    ├── crashlog.py                        diagnostics — shared (conflict-prone)
    ├── tests/                             pytest suite (~900 tests; pytest.ini limits collection to it) — mix of owned/shared
    ├── test_functions.py / test_multi_dl.py / take_screenshots.py
    │                                      upstream's manual scripts, not part of the suite — upstream-owned
    ├── docs/releases/                     past release notes
    ├── scripts/sync_upstream.py           upstream sync tool (this architecture)
    ├── docs/sync/ownership.json           ownership map consumed by the tool
    └── build_tmp/                         PyInstaller specs and version resources for the classic app
                                           (gen_version.py reads app_version.py)
```

## Git model

- No shared ancestry with upstream: FetchJAV's root commit `360e11a` is a
  squashed fork snapshot and serves as the 3-way merge base.
- `origin` = FetchJAV, `upstream` = Alos21750's project. Sync uses local
  branches only; `main` is the integration branch.
- `docs/sync/ownership.json` partitions files into `fetchjav_owned`,
  `upstream_owned`, and `shared`, plus a `preserve` map for kept-feature blocks —
  the contract that keeps auto-sync safe.

## Feature inventory (FetchJAV-specific)

These are the FetchJAV deliverables that the sync must always preserve:

- **Preview**: in-app video preview player (`video_preview.py`), preview
  browser, `preview_block.txt`; upstream dropped the whole feature.
- **View/download history**: persisted in prefs JSON under `%APPDATA%\FetchJAV`;
  helpers in `config.py` (`get_view_history`, `add_view_history`, …). **User
  data lives outside the repo and is never touched by sync.**
- **Related videos / video identity**: `video_identity.py`, related-video
  section in the browser.
- **Custom UI**: `gui_modern.py` (9.2k lines vs ~4k upstream), `ui_theme.py`
  (custom colors incl. `BG_OVERLAY`/`ACCENT`), translation settings screen,
  modern dialogs/nav/thumbnails, custom icon set in `img/`.
- **Subtitle system**: `subtitle/` package + `subtitle_engine.py` additions
  (sidecar `.ja/.en/.zh-TW.srt` generation), `metadata_fetcher.py`.
- **Hot reload** (`hot_reload.py`, `--hot-reload` flag) — upstream deleted it.
- **Branding**: `README.md`/`README.en.md`, `WINDOWS_SECURITY.md`, logos/favicons.
- **Updater**: downloads releases of *FetchJAV* (`FetchJAV/FetchJAV_Public`),
  not upstream builds.

## Desktop app

The Tauri app reuses the Python code instead of copying it: the sidecar calls
`modern_ui/browse_logic.py`, `preview_logic.py`, `download_queue.py` and
`downloads.py`, the site adapters and the subtitle engine, so a fix there
reaches both UIs. Its local servers accept only requests carrying the token the
Rust shell generated, answer CORS only for the app's own origins
(`desktop/sidecar/app_origin.py`), and the `/thumb` proxy only fetches public
HTTPS hosts. `.github/workflows/desktop-ci.yml` checks the UI, the Rust shell
and the sidecar's tests on every push; the installer is built locally
(`npm run build:core`, then `npm run tauri build`). The desktop app has its own
version, in `desktop/package.json`, `tauri.conf.json` and `Cargo.toml`.

## Key integration surfaces

- Upstream backend improvements worth syncing: scraper robustness in
  `M3U8Sites/`, download/network handling in `browser.py` + `M3U8Crawler.py`,
  translation/LLM stack (`llm_translation.py`, `translation_settings.py`),
  build tooling (`build_tmp/gen_version.py`, spec files), dependency bumps
  (`requirements.txt`).
- Danger spots where auto-merge is unsafe: `ui_theme.py`, `gui_modern.py`,
  `locales.py`, `.gitignore`. These are fetchjav-owned or conflict-prone and are
  always surfaced for manual review. `args.py` is shared but protected by a
  `preserve` rule that re-inserts the `--hot-reload`/`--watch-interval` block.
- Upstream still keeps `DownloadManager`, the thumbnail helpers and
  `SiteSelectorBar`/`ToolTip` inside its `gui_modern.py`. FetchJAV moved them to
  `modern_ui/`, so upstream fixes to those blocks must be ported by hand into
  the matching `modern_ui/*.py` module.
- Likewise, `subtitle_engine.py` stays shared but FetchJAV moved its
  side-effect-free parts out: types and errors (`subtitle_common.py`), SRT
  reading/writing (`srt_format.py`), recognizer-output parsing and VAD windows
  (`asr_output.py`) and subtitle provenance (`subtitle_provenance.py`). An
  upstream change to one of those functions shows up as a conflict in
  `subtitle_engine.py` and must be ported into the matching module. Only code
  the tests never monkeypatch was moved: what they patch must stay in
  `subtitle_engine.py`, or the patches would stop reaching the callers.
  The rest (runtime installs, recognition, translation, generation) is tied
  together through those patched names in both directions, so splitting it
  further means retargeting the tests too; it was left in one file on purpose.
