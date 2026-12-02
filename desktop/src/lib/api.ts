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
}
export interface SidebarGroup {
  name: string;
  items: { name: string; url: string }[];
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

export const api = {
  sites: () => get<{ sites: Site[] }>("/sites").then((r) => r.sites),
  categories: (site: string) =>
    get<{ categories: Category[] }>("/categories", { site }).then((r) => r.categories),
  sidebar: (site: string) =>
    get<{ title: string; groups: SidebarGroup[] }>("/sidebar", { site }),
  page: (site: string, base: string, page: number) =>
    get<{ videos: Video[] }>("/page", { site, base, page }).then((r) => r.videos),
  search: (site: string, q: string, page: number) =>
    get<{ videos: Video[]; base: string }>("/search", { site, q, page }),
  thumbUrl: (url: string) =>
    conn && url.startsWith("https://")
      ? `${conn.base}/thumb?${new URLSearchParams({ token: conn.token, url })}`
      : url,
};
