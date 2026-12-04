# FetchJAV desktop (Rust + Tauri)

Phase 1 of the move from customtkinter to Rust/Tauri: a new UI (Svelte + TypeScript)
in a Tauri shell, talking to the existing Python core over a local HTTP API.

```
desktop/
├── src/                 Svelte UI (src/lib/api.ts = client for the Python core)
│   ├── routes/+page.svelte  App shell: title bar, tabs, tag editor, toast
│   ├── lib/browse/      Browse tab: browse.svelte.ts (state), Toolbar, Sidebar, Grid, Pager
│   ├── lib/settings/    Settings sections, one file each, with store.svelte.ts and settings.css
│   └── lib/             Downloads tab, preview, player, cards, shared stores (tags, toast)
├── src-tauri/           Rust shell; src/sidecar.rs starts and stops the Python core
└── sidecar/
    ├── fetchjav_api.py  Local API over the repo's site adapters (modern_ui/sites.py)
    ├── downloads_api.py Download queue over modern_ui/downloads.DownloadManager
    ├── preview_api.py   Preview streams (video_preview.py), details, saved videos
    └── settings_api.py  Settings, history and saved-video lists (config.py)
```

## How it works

1. On startup, `sidecar.rs` makes a random token and runs
   `python -u sidecar/fetchjav_api.py` with `FETCHJAV_API_TOKEN` set, from the
   repository root (so the default `download` folder is the old app's).
2. The Python server binds to `127.0.0.1` on a free port and prints
   `FETCHJAV_API_READY port=<n>`.
3. The UI calls the `api_status` command until it is `ready`, then calls the API
   with the `X-FetchJAV-Token` header (`?token=` for `/thumb`, used by `<img>`).
4. When the app exits, Rust closes Python's stdin. Python marks running downloads
   for resume, saves the queue and exits; Rust kills it after 5 s if it has not.

API (GET): `/health`, `/sites`, `/categories?site=`, `/sidebar?site=`,
`/page?site=&base=&page=[&q=]`, `/search?site=&q=&page=`, `/search-all?q=&page=`,
`/thumb?url=`, `/downloads`, `/saved`, `/settings`, `/history`, `/subtitles`, `/tags`, `/tags/videos?tag=`, `/tags/of?url=`,
`/update/check`, `/update/status`.
API (POST, JSON body): `/downloads/add`, `/downloads/url`, `/downloads/retry`,
`/tags/set`, `/tags/rename`, `/tags/delete`, `/downloads/remove`, `/downloads/cancel-all`, `/downloads/clear`,
`/downloads/speed`, `/downloads/open-folder`, `/downloads/subtitles`, `/preview/open`, `/preview/details`,
`/preview/category`, `/preview/series`, `/saved/toggle`, `/settings`,
`/subtitles`, `/subtitles/test`, `/update/install`.

## Sites read through yt-dlp

Pornhub (`M3U8Sites/SitePornhub.py`) and XHamster (`M3U8Sites/SiteXHamster.py`)
have tabs like the other sites: their listings, search and categories are read
from the site (Pornhub's HTML, XHamster's embedded `window.initials` JSON), and
the video page is handed to yt-dlp (`M3U8Sites/ytdlp_source.py`) to find the
streams. Playback takes the HLS stream. Pornhub downloads take the progressive
MP4 with the cookies and User-Agent yt-dlp used (the CDN refuses it without
them; its HLS is fMP4, which M3U8Crawler cannot download). XHamster's MP4 stops
at 720p but its HLS is .ts up to 1080p, so its downloads take the HLS and keep
the MP4 as the fallback.
A link from any other site yt-dlp supports can be pasted into the download
queue (`M3U8Sites/SiteYtDlp.py`); only streams with audio and video together
are used. Keep yt-dlp current: sites change and its updates follow them.

## Search From All

The compass in the search box turns on Search From All
(`modern_ui/browse_nav.py`): a search then runs on every active site at once
(`/search-all`), the results are merged with exact code and title matches first
(the old app's ranking, also used for one-site searches), and each card shows
its site. Sites that are blocked or fail are named above the grid. Picking a
site, category or tag, or turning the compass off, leaves the result.

## Preview player

`Preview` on a card opens the preview page (`src/lib/PreviewView.svelte`): the
sidecar resolves the stream with `video_preview.resolve_preview_source` and
serves it through `PreviewProxyServer` (headers, segment cache, prefetch), which
sends CORS headers for the desktop app only. `src/lib/Player.svelte` plays it
with hls.js (MP4 streams play directly). Keys: Space/K play, ←/→ 10 s, F full
screen, M mute. Hearts edit the same saved-video list as the old app.

Below the info card, as in `modern_ui/preview.py`: "More from this category"
(three videos sharing the most tags with the open one; tags of untagged
candidates are looked up on jav.guru, at most 8, for up to 15 s) and "More from
this series" (every part found by `video_identity.extract_series_info` among
the candidates, HanimeTV's catalog and a site search for the series name,
sorted by part). Candidates are the related videos, the grid, saved videos and
view history, from the site being browsed, or from every site after a Search
From All. The series search across all sites can take some 20-30 s.

## Downloads

The Download tab uses the same `DownloadManager`, queue file
(`%APPDATA%\FetchJAV\download_queue.csv`), concurrency setting and resume rules
as the customtkinter app, so both show the same history. **Do not run both apps
at the same time**: each one rewrites the queue file.

## AI subtitles (Google Colab)

The desktop app makes subtitles only on the Colab notebook
(`colab/FetchJAV_Qwen_API.ipynb`, see the main README), never on this PC:
speech recognition uses the classic app's **Colab GPU (sends audio)** quality
and translation its **Google Colab** OpenAI-compatible profile, so the same
URL and key serve both, and both apps share them.

1. Run the notebook with **RECONHECIMENTO** checked in step 1.
2. In Settings > Subtitles & AI, pick the subtitles you want, paste the URL and
   key the notebook prints and press **Save** (this selects Colab for
   recognition and translation). **Test connection** checks the key and
   whether speech recognition is on.

After each download, `DownloadManager`'s subtitle queue extracts the audio
with ffmpeg, sends it in 5-minute FLAC chunks to the notebook, has the text
translated there, and writes `.ja.srt`, `.en.srt`, `.zh-TW.srt` (OpenCC on
this PC) or `.pt-BR.srt` next to the video. The Download tab shows the
subtitle states and queue. If recognition or translation is set to anything
else (for example back to local in the classic app), new downloads finish
without subtitles instead of running a model here. The notebook URL changes
every time it starts: paste the new one and save again.

`desktop/sidecar/subtitles_api.py` holds the settings; the work is the classic
app's `subtitle_engine.py` and `remote_asr.py`. `tests/test_desktop_subtitles.py`
runs it end to end against the real Colab gateway with a fake Whisper and a
fake translation model.

## Running (development)

Requirements: Rust, Node 20+, Python 3.10+, and WebView2 on Windows
(`webkit2gtk-4.1` on Linux).

```powershell
cd desktop
py -m venv sidecar\.venv
sidecar\.venv\Scripts\python -m pip install -r sidecar\requirements.txt
npm install
npm run tauri dev
```

Python lookup order: `FETCHJAV_PYTHON`, then `sidecar/.venv`, then `python` on PATH.

To test the API alone:

```powershell
sidecar\.venv\Scripts\python sidecar\fetchjav_api.py --token devtoken-1234567890 --no-stdin-watch
```

With that running (and `npm run dev`), the UI also works in a normal browser,
which is handy for UI work:
`http://localhost:1420/?api=http://127.0.0.1:<port>&token=devtoken-1234567890`
(window buttons do nothing there).

## Building the installer

```powershell
cd desktop
npm run tauri build
```

`beforeBuildCommand` first runs `npm run build:core`
(`scripts/build-core.mjs`): PyInstaller turns the core into
`sidecar/dist/fetchjav-core/` (one folder with `fetchjav-core.exe`, Python,
curl_cffi and ffmpeg, about 140 MB). Tauri ships that folder as the `core/`
resource, and `lib.rs` starts `core/fetchjav-core.exe` when it exists. The
installer (`FetchJAV Desktop_<version>_x64-setup.exe`, about 47 MB) lands in
`src-tauri/target/release/bundle/nsis/`. It installs for the current user only
(no admin prompt) into `%LOCALAPPDATA%\FetchJAV Desktop`, apart from the old
app's `%LOCALAPPDATA%\FetchJAV` data folder, and the program is `FetchJAV.exe`.

The installed app saves downloads to `%USERPROFILE%\Downloads\FetchJAV` by
default (running from source keeps the old `download` folder).

## Settings

`src/lib/SettingsTab.svelte` lists the sections, each in `src/lib/settings/`: General (language, theme), Sources (active sites),
Download (folder, simultaneous downloads, per-video workers, quality, filename
format, speed), Network proxy, Cloudflare, Saved Videos, History and About
(with Updates).
Values are read and written through `config.py`, so they are the old app's
preferences.

## Languages

Every UI text goes through `t()` (`src/lib/i18n.svelte.ts`), filled from the
core's `/i18n` route, so both apps share `locales.py`: English, 繁體中文,
简体中文, 日本語, 한국어 and Português (Brasil) (`locales_pt_br.py`). Strings
that only the desktop app needs are in `locales_desktop.py`, for every language.
Changing the language in Settings switches the whole UI at once, including the
font (`locales.FONTS`) and the site-provided category and tag-group names
(`site_i18n.py`).

## Look and feel

The UI copies the customtkinter app (`gui_modern.py`, `modern_ui/`): both
palettes from `ui_theme.py` are in `src/lib/theme.css`, and the icons in
`static/icons/` are copies of the ones in `img/` (`icon(name)` in
`src/lib/theme.svelte.ts` picks the `_dark` or `_light` file). The window is
frameless and `src/lib/TitleBar.svelte` draws the title bar, as the old app does.

The theme (system, dark or light) is the old app's `theme` preference: the
title-bar button cycles it like `gui_modern.py`'s, and Settings > General has
the same three choices.

## Updates

At start the app checks the latest GitHub release (`updater.check_latest`, the
old app's check) for a desktop installer, `FetchJAV Desktop_<version>_x64-setup.exe`
as `tauri build` names it, newer than the running version (the Rust shell passes
it as `FETCHJAV_DESKTOP_VERSION`). The old app's `.exe` on the same release is
ignored. When one is found a badge shows in the title bar; Settings > About >
Updates can download and start the installer, which replaces the app (installed
app only; from source it only links the release page). To publish an update,
attach the NSIS installer from `src-tauri/target/release/bundle/nsis/` to the
release that GitHub marks as latest.

## Not done yet

- Code signing: the installer and executables are unsigned, so Windows
  SmartScreen warns on first run.
- Linux/macOS packages: the config only builds the Windows NSIS installer.
- Subtitles only on Colab (no local recognition or translation), and none in
  the preview player (CC).
- Settings not ported yet: saved videos import/export, other translation
  providers (OpenAI, Anthropic, Gemini) and the video OCR options.
- Updates are not signed or verified beyond the old updater's checks (size, `MZ`
  header); Tauri's signed updater plugin would need a signing key.
- The save folder is kept in the UI's local storage, not in the old app's settings.
- Tag names have no Portuguese or Korean translations yet (they show in English).
