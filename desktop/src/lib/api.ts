// Client for the Python core (desktop/sidecar/fetchjav_api.py).
import { invoke } from "@tauri-apps/api/core";

export type ApiStatus =
  | { state: "starting" }
  | { state: "ready"; base_url: string; token: string }
  | { state: "failed"; message: string };

export interface Site {
  key: string;
  search: boolean;
}
export interface Category {
  name: string;
  url: string;
  count: number;
}
export interface Badge {
  text: string;
  color: string;
}
export interface Video {
  url: string;
  title: string;
  thumbnail: string;
  duration: string;
  badges: Badge[];
  /** Source site, on Search From All results. */
  site?: string;
}
export interface SidebarGroup {
  name: string;
  items: { name: string; url: string }[];
}

export interface DownloadItem {
  url: string;
  name: string;
  /** Internal state code from modern_ui/downloads.py (Chinese). */
  state: string;
  /** Localized state label. */
  label: string;
  progress: number;
  speed: string;
  error: string;
  dest: string;
  retryable: boolean;
  /** Finished, with the video still on disk: subtitles can be made for it. */
  can_subtitle: boolean;
}
export interface DownloadsSnapshot {
  items: DownloadItem[];
  hidden: number;
  /** `subtitles`: the subtitle queue line ("Subtitles 1, waiting 2"), or "". */
  status: { active: number; pending: number; max: number; done: number; subtitles: string };
  labels: { downloading: string; waiting: string; done: string };
  notice: string;
  speed: number;
  speed_choices: number[];
  default_dest: string;
}

export interface PreviewSource {
  url: string;
  title: string;
  thumbnail: string;
  duration: string;
  site: string;
  /** "hls" or "mp4" */
  kind: string;
  /** Original stream URL (shown in the info card). */
  media_url: string;
  /** Same stream through the local proxy; empty when not playable. */
  stream: string;
  error: string;
  saved: boolean;
}
export interface RelatedVideo {
  url: string;
  title: string;
  thumbnail: string;
  duration: string;
  site: string;
}
/** A "More from this series" card: the related fields plus its part. */
export interface SeriesVideo extends RelatedVideo {
  part_label: string;
}
/** What /preview/category and /preview/series read. */
export interface MoreRequest {
  video: VideoRef;
  /** Site being browsed (candidates from other sites are left out). */
  site: string;
  /** Related videos and the grid's videos. */
  pool: VideoRef[];
  tags?: string[];
  /** Search From All is on: keep candidates from every site. */
  all_sites: boolean;
}
export interface PreviewDetails {
  actor: string[];
  actress: string[];
  director: string[];
  studio: string[];
  tags: string[];
  release_date: string;
  code: string;
  actress_photos: string[];
  related: RelatedVideo[];
}
/** What the preview and saved-video routes need to know about a card. */
export interface VideoRef {
  url: string;
  title?: string;
  thumbnail?: string;
  duration?: string;
  site?: string;
}

/** AI subtitles on the Colab notebook (desktop/sidecar/subtitles_api.py). */
export interface SubtitleStatus {
  mode: string;
  modes: string[];
  /** Notebook URL (tunnel root), "" when not set. */
  url: string;
  key_saved: boolean;
  /** Downloads get subtitles. */
  ready: boolean;
  /** Why not: "url" | "key" | "not_selected" | "". */
  reason: string;
}
export interface SubtitleTest {
  ok: boolean;
  asr?: boolean;
  model?: string;
  /** "not_configured" | "unreachable" | "key" | "invalid" | "http_<code>" */
  error?: string;
}

export interface UpdateCheck {
  state: "available" | "uptodate" | "failed";
  current: string;
  version?: string;
  notes?: string;
  page?: string;
  can_install?: boolean;
}

export interface SettingsSnapshot {
  lang: string;
  theme: "system" | "dark" | "light";
  languages: { code: string; name: string }[];
  sites: { key: string; active: boolean }[];
  concurrency: number;
  concurrency_max: number;
  workers: number;
  workers_max: number;
  resolution: string;
  resolutions: string[];
  filename_mode: string;
  proxy: { mode: string; url: string; status: string; level: "ok" | "warn" | "error" | "off" };
  cf: { hosts: string[]; set: string[]; overrides: Record<string, { cookie?: string; ua?: string }> };
  paths: { data: string; queue: string };
}
export interface HistoryItem {
  url: string;
  name?: string;
  title?: string;
  label?: string;
  dest?: string;
  thumbnail?: string;
  duration?: string;
  site_name?: string;
  timestamp?: number;
}
export interface SavedVideo {
  url: string;
  title?: string;
  thumbnail?: string;
  duration?: string;
  site_name?: string;
}

let conn: { base: string; token: string } | null = null;

export const inTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

/** Wait until the Rust side reports the sidecar as ready (or failed). */
export async function connect(timeoutMs = 60_000): Promise<void> {
  if (!inTauri) {
    // UI development in a plain browser against a sidecar started by hand:
    // http://localhost:1420/?api=http://127.0.0.1:<port>&token=<token>
    const q = new URLSearchParams(location.search);
    const base = q.get("api");
    const token = q.get("token");
    if (!base || !token) throw new Error("Outside Tauri: open with ?api=<sidecar url>&token=<token>");
    conn = { base, token };
    return;
  }
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const s = await invoke<ApiStatus>("api_status");
    if (s.state === "ready") {
      conn = { base: s.base_url, token: s.token };
      return;
    }
    if (s.state === "failed") throw new Error(s.message);
    if (Date.now() > deadline) throw new Error("O núcleo Python demorou demais para iniciar.");
    await new Promise((r) => setTimeout(r, 250));
  }
}

async function get<T>(path: string, params: Record<string, string | number> = {}): Promise<T> {
  if (!conn) throw new Error("API não conectada");
  const qs = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]));
  const res = await fetch(`${conn.base}${path}?${qs}`, {
    headers: { "X-FetchJAV-Token": conn.token },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error ?? `HTTP ${res.status}`);
  return body as T;
}

async function post<T>(path: string, body: object = {}): Promise<T> {
  if (!conn) throw new Error("API não conectada");
  const res = await fetch(`${conn.base}${path}`, {
    method: "POST",
    headers: { "X-FetchJAV-Token": conn.token, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? `HTTP ${res.status}`);
  return data as T;
}

export const downloads = {
  snapshot: () => get<DownloadsSnapshot>("/downloads"),
  /** Queue videos from Browse; `start` begins downloading at once. */
  add: (urls: string[], names: Record<string, string>, start: boolean, dest: string) =>
    post<{ added: number }>("/downloads/add", { urls, names, start, dest }),
  /** The URL box: a video or listing URL; `all` also starts every queued item. */
  submitUrl: (url: string, dest: string, all: boolean) =>
    post<{ queued?: number; crawling?: boolean }>("/downloads/url", { url, dest, all }),
  retry: (url: string) => post("/downloads/retry", { url }),
  remove: (url: string) => post("/downloads/remove", { url }),
  cancelAll: () => post("/downloads/cancel-all"),
  clear: () => post("/downloads/clear"),
  setSpeed: (mbps: number) => post("/downloads/speed", { mbps }),
  openFolder: (dest: string) => post("/downloads/open-folder", { dest }),
  /** Subtitles for a finished row (`url`) or any video file on this PC (`path`). */
  makeSubtitles: (target: { url?: string; path?: string }) =>
    post<{ key: string; name: string; message: string }>("/downloads/subtitles", target),
};

export const preview = {
  open: (v: VideoRef) => post<PreviewSource>("/preview/open", v),
  details: (v: VideoRef) => post<PreviewDetails>("/preview/details", v),
  category: (body: MoreRequest) =>
    post<{ videos: RelatedVideo[] }>("/preview/category", body).then((r) => r.videos),
  series: (body: MoreRequest) =>
    post<{ base: string; videos: SeriesVideo[] }>("/preview/series", body).then((r) => r.videos),
};

export const subtitles = {
  get: () => get<SubtitleStatus>("/subtitles"),
  /** `key` empty keeps the saved one. */
  setMode: (mode: string) => post<SubtitleStatus>("/subtitles", { mode }),
  saveColab: (url: string, key: string) => post<SubtitleStatus>("/subtitles", { colab: { url, key } }),
  test: () => post<SubtitleTest>("/subtitles/test"),
};

export const updates = {
  check: () => get<UpdateCheck>("/update/check"),
  install: () => post<{ state: string; pct: number }>("/update/install"),
  status: () => get<{ state: string; pct: number }>("/update/status"),
};

export const saved = {
  urls: () => get<{ urls: string[] }>("/saved").then((r) => r.urls),
  toggle: (v: VideoRef) => post<{ saved: boolean }>("/saved/toggle", v).then((r) => r.saved),
};

/** The user's own tags on videos (video_tags.py). */
export interface TagCount {
  name: string;
  count: number;
}
export interface TaggedVideo extends Video {
  tags: string[];
}

export const tags = {
  all: () => get<{ tags: TagCount[] }>("/tags").then((r) => r.tags),
  videos: (tag: string) =>
    get<{ videos: TaggedVideo[] }>("/tags/videos", { tag }).then((r) =>
      r.videos.map((v) => ({ ...v, badges: [] })),
    ),
  of: (url: string) =>
    get<{ tags: string[] }>("/tags/of", { url }).then((r) => r.tags),
  /** Give the video exactly these tags; returns its tags and every tag in use. */
  set: (v: VideoRef, list: string[]) => post<{ tags: string[]; all: TagCount[] }>("/tags/set", { ...v, tags: list }),
  rename: (old: string, name: string) =>
    post<{ tags: TagCount[] }>("/tags/rename", { old, new: name }).then((r) => r.tags),
  remove: (name: string) => post<{ tags: TagCount[] }>("/tags/delete", { name }).then((r) => r.tags),
};

export const settings = {
  get: () => get<SettingsSnapshot>("/settings"),
  /** Apply one setting; returns the new snapshot. */
  set: (key: string, value: unknown) => post<SettingsSnapshot>("/settings", { key, value }),
  history: () => get<{ downloads: HistoryItem[]; views: HistoryItem[] }>("/history"),
  historyRemove: (kind: "downloads" | "views", url: string) =>
    post<{ downloads: HistoryItem[]; views: HistoryItem[] }>("/history/remove", { kind, url }),
  historyClear: (kind: "downloads" | "views") =>
    post<{ downloads: HistoryItem[]; views: HistoryItem[] }>("/history/clear", { kind }),
  saved: () => get<{ videos: SavedVideo[] }>("/saved/list").then((r) => r.videos),
  savedRemove: (url: string) => post<{ videos: SavedVideo[] }>("/saved/remove", { url }).then((r) => r.videos),
  savedClear: () => post("/saved/clear"),
  openDataFolder: () => post("/open-data-folder"),
};

export const api = {
  i18n: () =>
    get<{
      lang: string;
      font: string;
      theme: "system" | "dark" | "light";
      languages: { code: string; name: string }[];
      strings: Record<string, string>;
    }>("/i18n"),
  sites: () => get<{ sites: Site[] }>("/sites").then((r) => r.sites),
  categories: (site: string) =>
    get<{ categories: Category[] }>("/categories", { site }).then((r) => r.categories),
  sidebar: (site: string) =>
    get<{ title: string; groups: SidebarGroup[] }>("/sidebar", { site }),
  /** `q`: the search shown, so later pages keep its ranking. */
  page: (site: string, base: string, page: number, q = "") =>
    get<{ videos: Video[] }>("/page", { site, base, page, ...(q ? { q } : {}) }).then((r) => r.videos),
  search: (site: string, q: string, page: number) =>
    get<{ videos: Video[]; base: string }>("/search", { site, q, page }),
  /** Search From All: every active site; `failed` lists the sites that did not load. */
  searchAll: (q: string, page: number) =>
    get<{ videos: Video[]; failed: string[] }>("/search-all", { q, page }),
  thumbUrl: (url: string) =>
    conn && url.startsWith("https://")
      ? `${conn.base}/thumb?${new URLSearchParams({ token: conn.token, url })}`
      : url,
};
