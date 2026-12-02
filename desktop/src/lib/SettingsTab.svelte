<script lang="ts">
  // Settings tab, after modern_ui/settings_tab.py. Values live in the same
  // preference files as the customtkinter app; texts come from locales.py.
  import { onMount } from "svelte";
  import { getVersion } from "@tauri-apps/api/app";
  import { open as pickFolder } from "@tauri-apps/plugin-dialog";
  import { openUrl } from "@tauri-apps/plugin-opener";
  import {
    api,
    downloads,
    inTauri,
    settings,
    subtitles,
    type HistoryItem,
    type SubtitleStatus,
    type SubtitleTest,
    type SavedVideo,
    type SettingsSnapshot,
    type VideoRef,
  } from "$lib/api";
  import { prefs, setDest } from "$lib/prefs.svelte";
  import { t } from "$lib/i18n.svelte";
  import { setThemeMode, THEME_MODES, type ThemeMode } from "$lib/theme.svelte";
  import { checkForUpdates, installUpdate, update } from "$lib/update.svelte";

  let {
    section = $bindable<string>("general"),
    onopenvideo,
    onsiteschange,
    onsavedchange,
    onlangchange,
  }: {
    /** Open section; bound so the title bar's update badge can open About. */
    section?: string;
    onopenvideo: (v: VideoRef) => void;
    onsiteschange: () => void;
    onsavedchange: () => void;
    onlangchange: () => Promise<void>;
  } = $props();

  type Section =
    | "general"
    | "sources"
    | "download"
    | "subtitles"
    | "proxy"
    | "cf"
    | "saved"
    | "history"
    | "about";

  let snap = $state<SettingsSnapshot | null>(null);
  let saved = $state<SavedVideo[]>([]);
  let history = $state<{ downloads: HistoryItem[]; views: HistoryItem[] }>({ downloads: [], views: [] });
  let defaultDest = $state("");
  let speed = $state(0);
  let speedChoices = $state<number[]>([0]);
  let version = $state("");
  let message = $state<{ text: string; error: boolean } | null>(null);

  // Draft values for the text fields (saved with their own buttons).
  let proxyUrl = $state("");
  let cfHost = $state("");
  let cfCookie = $state("");
  let cfUa = $state("");
  // Subtitles: the Colab notebook's URL and key (the key is never read back).
  let subs = $state<SubtitleStatus | null>(null);
  let colabUrl = $state("");
  let colabKey = $state("");
  let colabTest = $state<SubtitleTest | null>(null);
  let testing = $state(false);

  /** A locales.py text, or the English fallback when the key is missing. */
  /** locales.py text (the second argument only documents the English). */
  const L = (key: string, _english?: string) => t(key);

  const sections = $derived<[Section, string][]>([
    ["general", L("general_settings_title", "General")],
    ["sources", t("sources_title")],
    ["download", L("download_settings", "Download")],
    ["subtitles", L("subtitle_settings_title", "Subtitles & AI")],
    ["proxy", L("proxy_card_title", "Network proxy")],
    ["cf", t("cf_nav")],
    ["saved", L("saved_settings_title", "Saved Videos")],
    ["history", L("history_settings_title", "History")],
    ["about", t("about")],
  ]);

  onMount(async () => {
    await load();
    if (inTauri) version = await getVersion().catch(() => "");
  });

  async function load() {
    try {
      const [s, d] = await Promise.all([settings.get(), downloads.snapshot()]);
      applySnap(s);
      defaultDest = d.default_dest;
      speed = d.speed;
      speedChoices = d.speed_choices;
    } catch (e) {
      flash(errText(e), true);
    }
  }

  function applySnap(s: SettingsSnapshot) {
    snap = s;
    proxyUrl = s.proxy.url;
    if (!cfHost || !s.cf.hosts.includes(cfHost)) cfHost = s.cf.set[0] ?? s.cf.hosts[0] ?? "";
    loadCf();
  }

  function loadCf() {
    const o = snap?.cf.overrides[cfHost] ?? {};
    cfCookie = o.cookie ?? "";
    cfUa = o.ua ?? "";
  }

  $effect(() => {
    if (section === "saved") refreshSaved();
    if (section === "history") refreshHistory();
    if (section === "subtitles") refreshSubtitles();
  });

  async function refreshSubtitles() {
    try {
      subs = await subtitles.get();
      colabUrl = subs.url;
    } catch (e) {
      flash(errText(e), true);
    }
  }

  async function setSubtitleMode(mode: string) {
    try {
      subs = await subtitles.setMode(mode);
    } catch (e) {
      flash(errText(e), true);
    }
  }

  async function saveColab() {
    try {
      subs = await subtitles.saveColab(colabUrl, colabKey);
      colabUrl = subs.url;
      colabKey = "";
      colabTest = null;
      flash(t("subs_saved"));
    } catch (e) {
      flash(errText(e), true);
    }
  }

  async function testColab() {
    testing = true;
    colabTest = null;
    try {
      colabTest = await subtitles.test();
    } catch (e) {
      flash(errText(e), true);
    } finally {
      testing = false;
    }
  }

  const testText = (r: SubtitleTest) =>
    r.ok
      ? r.asr
        ? t("subs_test_ok", { model: r.model ?? "" })
        : t("subs_test_no_asr")
      : r.error === "key"
        ? t("subs_test_key")
        : r.error === "unreachable"
          ? t("subs_test_unreachable")
          : r.error === "not_configured"
            ? t("subs_status_url")
            : t("subs_test_error", { code: r.error ?? "" });

  async function refreshSaved() {
    saved = await settings.saved().catch(() => []);
  }
  async function refreshHistory() {
    history = await settings.history().catch(() => ({ downloads: [], views: [] }));
  }

  const errText = (e: unknown) => String(e instanceof Error ? e.message : e);
  let flashTimer: ReturnType<typeof setTimeout>;
  function flash(text: string, error = false) {
    message = { text, error };
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => (message = null), 2600);
  }

  async function set(key: string, value: unknown, done?: string) {
    try {
      applySnap(await settings.set(key, value));
      if (done) flash(done);
      return true;
    } catch (e) {
      flash(errText(e), true);
      return false;
    }
  }

  async function changeTheme(mode: ThemeMode) {
    setThemeMode(mode);
    await set("theme", mode);
  }

  /** Status line of the Updates card (gui_modern.py's update texts). */
  const updateText = $derived.by(() => {
    if (update.install === "downloading") return t("update_downloading", { pct: update.pct });
    if (update.install === "started") return t("update_restarting");
    if (update.install === "failed") return t("update_failed");
    if (update.checking) return t("update_checking");
    const r = update.result;
    if (!r) return t("update_idle");
    if (r.state === "uptodate") return t("update_uptodate");
    if (r.state === "failed") return t("update_failed");
    return t("update_available", { version: `v${r.version}` }) + (r.can_install ? "" : ` — ${t("update_from_source")}`);
  });

  function openReleasePage() {
    const page = update.result?.page;
    if (!page) return;
    if (inTauri) openUrl(page).catch((e) => flash(errText(e), true));
    else window.open(page, "_blank");
  }

  /** Save the language, then switch the whole UI to it. */
  async function changeLanguage(code: string) {
    if (await set("lang", code)) await onlangchange();
  }

  async function toggleSite(key: string) {
    if (!snap) return;
    const inactive = snap.sites.filter((s) => !s.active).map((s) => s.key);
    const next = inactive.includes(key) ? inactive.filter((k) => k !== key) : [...inactive, key];
    if (await set("inactive_sites", next)) onsiteschange();
  }

  async function browseDest() {
    if (!inTauri) return;
    const picked = await pickFolder({ directory: true, defaultPath: prefs.dest || defaultDest || undefined });
    if (typeof picked === "string" && picked) setDest(picked);
  }

  async function setSpeed(mbps: number) {
    try {
      await downloads.setSpeed(mbps);
      speed = mbps;
    } catch (e) {
      flash(errText(e), true);
    }
  }

  async function removeSaved(url: string) {
    saved = await settings.savedRemove(url);
    onsavedchange();
  }
  async function clearSaved() {
    if (!confirm(t("saved_clear_confirm"))) return;
    await settings.savedClear();
    saved = [];
    onsavedchange();
  }
  async function clearHistory(kind: "downloads" | "views") {
    if (!confirm(t("history_clear_confirm"))) return;
    history = await settings.historyClear(kind);
  }

  const resolutionLabel = (r: string) =>
    r === "highest"
      ? L("resolution_highest", "Highest")
      : r === "lowest"
        ? L("resolution_lowest", "Lowest")
        : `${r}p`;

  const when = (ts?: number) => (ts ? new Date(ts * 1000).toLocaleString() : "");
  const ref = (v: SavedVideo | HistoryItem): VideoRef => ({
    url: v.url,
    title: (v as HistoryItem).name || v.title || v.url,
    thumbnail: v.thumbnail,
    duration: v.duration,
    site: v.site_name,
  });
</script>

<div class="settings">
  <nav>
    {#each sections as [key, label] (key)}
      <button class:active={section === key} onclick={() => (section = key)}>{label}</button>
    {/each}
  </nav>

  <div class="content">
    {#if !snap}
      <div class="spinner"></div>
    {:else if section === "general"}
      <h2>{L("general_settings_title", "General")}</h2>
      <div class="card">
        <div class="row">
          <div class="text">
            <span class="name">{L("language_setting_title", "Language")}</span>
            <span class="desc">{L("language_setting_desc", "Change application display language")}</span>
          </div>
          <div class="dropdown">
            <select value={snap.lang} onchange={(e) => changeLanguage(e.currentTarget.value)}>
              {#each snap.languages as l (l.code)}<option value={l.code}>{l.name}</option>{/each}
            </select>
          </div>
        </div>
        <div class="row">
          <div class="text">
            <span class="name">{L("theme_setting_title", "Theme")}</span>
            <span class="desc">{L("theme_setting_desc", "Choose application appearance mode")}</span>
          </div>
          <div class="dropdown">
            <select value={snap.theme} onchange={(e) => changeTheme(e.currentTarget.value as ThemeMode)}>
              {#each THEME_MODES as m (m)}<option value={m}>{t(`theme_${m}`)}</option>{/each}
            </select>
          </div>
        </div>
      </div>
    {:else if section === "sources"}
      <h2>{t("sources_title")}</h2>
      <div class="card">
        <p class="desc block">{t("sources_desc")}</p>
        {#each snap.sites as s (s.key)}
          <div class="row">
            <span class="name">{s.key}</span>
            <button class="switch" class:on={s.active} onclick={() => toggleSite(s.key)} aria-label="Toggle {s.key}">
              <span></span>
            </button>
          </div>
        {/each}
      </div>
    {:else if section === "download"}
      <h2>{L("download_settings", "Download Settings")}</h2>
      <div class="card">
        <div class="row">
          <div class="text">
            <span class="name">{L("save_location_setting", "Save Location")}</span>
            <span class="desc mono">{prefs.dest || defaultDest}</span>
          </div>
          <div class="buttons">
            <button class="btn" onclick={() => downloads.openFolder(prefs.dest).catch((e) => flash(errText(e), true))}>
              {L("open_queue_folder", "Open Folder")}
            </button>
            <button class="btn" onclick={browseDest} disabled={!inTauri}>{L("browse_folder", "Browse")}</button>
          </div>
        </div>
        <div class="row">
          <div class="text">
            <span class="name">{L("concurrent_setting", "Concurrent Downloads")}</span>
            <span class="desc">{L("concurrent_desc", "Videos downloaded at the same time")}</span>
          </div>
          <input
            class="number"
            type="number"
            min="1"
            max={snap.concurrency_max}
            value={snap.concurrency}
            onchange={(e) => set("concurrency", Number(e.currentTarget.value))}
          />
        </div>
        <div class="row">
          <div class="text">
            <span class="name">{L("max_workers_per_video_setting", "Per-video workers")}</span>
            <span class="desc">{L("max_workers_per_video_desc", "")}</span>
          </div>
          <input
            class="number"
            type="number"
            min="1"
            max={snap.workers_max}
            value={snap.workers}
            onchange={(e) => set("workers", Number(e.currentTarget.value))}
          />
        </div>
        <div class="row">
          <span class="name">{L("resolution_setting", "Video Quality")}</span>
          <div class="dropdown">
            <select value={snap.resolution} onchange={(e) => set("resolution", e.currentTarget.value)}>
              {#each snap.resolutions as r (r)}<option value={r}>{resolutionLabel(r)}</option>{/each}
            </select>
          </div>
        </div>
        <div class="row">
          <div class="text">
            <span class="name">{L("filename_mode_setting", "Filename format")}</span>
            <span class="desc">{L("filename_mode_desc", "")}</span>
          </div>
          <div class="dropdown">
            <select value={snap.filename_mode} onchange={(e) => set("filename_mode", e.currentTarget.value)}>
              <option value="full-title">{L("filename_mode_full", "Full title")}</option>
              <option value="code-only">{L("filename_mode_code", "Code only")}</option>
            </select>
          </div>
        </div>
        <div class="row">
          <div class="text">
            <span class="name">{L("speed_limit_setting", "Speed Limit")}</span>
            <span class="desc">{L("speed_limit_desc", "")} {t("speed_until_close")}</span>
          </div>
          <div class="dropdown">
            <select value={speed} onchange={(e) => setSpeed(Number(e.currentTarget.value))}>
              {#each speedChoices as m (m)}
                <option value={m}>{m === 0 ? L("unlimited", "Unlimited") : `${m} MB/s`}</option>
              {/each}
            </select>
          </div>
        </div>
      </div>
    {:else if section === "subtitles"}
      <h2>{L("subtitle_settings_title", "Subtitles & AI")}</h2>
      {#if !subs}
        <div class="spinner"></div>
      {:else}
        <div class="card">
          <div class="row">
            <div class="text">
              <span class="name">{t("subs_mode_label")}</span>
              <span class="desc">{t("subs_mode_desc")}</span>
            </div>
            <div class="dropdown">
              <select value={subs.mode} onchange={(e) => setSubtitleMode(e.currentTarget.value)}>
                {#each subs.modes as m (m)}<option value={m}>{t(`subtitle_${m}`)}</option>{/each}
              </select>
            </div>
          </div>
          <p class="status-line" class:ok={subs.ready}>
            {subs.ready
              ? t("subs_status_ready")
              : subs.reason === "url"
                ? t("subs_status_url")
                : subs.reason === "key"
                  ? t("subs_status_key")
                  : t("subs_status_not_selected")}
          </p>
        </div>

        <h2>Google Colab</h2>
        <div class="card">
          <p class="desc block">{t("subs_colab_desc")}</p>
          <div class="row">
            <span class="name">{t("subs_url_label")}</span>
            <input
              class="wide mono"
              bind:value={colabUrl}
              placeholder="https://….trycloudflare.com/v1/chat/completions"
              spellcheck="false"
            />
          </div>
          <div class="row">
            <span class="name">{t("subs_key_label")}</span>
            <input
              class="wide mono"
              type="password"
              bind:value={colabKey}
              placeholder={subs.key_saved ? t("translation_key_state_saved_short") : ""}
              autocomplete="off"
              spellcheck="false"
            />
          </div>
          <div class="row">
            <span class="status" class:ok={colabTest?.ok && colabTest.asr} class:error={colabTest && !colabTest.ok}>
              {testing ? t("subs_testing") : colabTest ? testText(colabTest) : ""}
            </span>
            <div class="buttons">
              <button class="btn primary" onclick={saveColab} disabled={!colabUrl.trim()}>{t("subs_save")}</button>
              <button class="btn" onclick={testColab} disabled={testing || !subs.url}>{t("subs_test")}</button>
            </div>
          </div>
          <p class="note">{t("subs_privacy")}</p>
        </div>
      {/if}
    {:else if section === "proxy"}
      <h2>{L("proxy_card_title", "Network proxy")}</h2>
      <div class="card">
        <p class="desc block">{L("proxy_card_desc", "")}</p>
        <div class="row">
          <span class="name">{L("proxy_url_label", "Proxy URL")}</span>
          <input
            class="wide mono"
            bind:value={proxyUrl}
            placeholder={L("proxy_url_placeholder", "e.g. 127.0.0.1:7890")}
            spellcheck="false"
          />
        </div>
        <div class="row">
          <span class="status {snap.proxy.level}">{snap.proxy.status}</span>
          <div class="buttons">
            <button class="btn primary" onclick={() => set("proxy", { mode: "manual", url: proxyUrl }, L("proxy_saved", "Saved"))}>
              {L("proxy_save", "Save")}
            </button>
            <button class="btn" onclick={() => set("proxy", { mode: "system" })}>{L("proxy_windows", "Windows")}</button>
            <button class="btn" onclick={() => set("proxy", { mode: "direct" })}>{L("proxy_clear", "Disable")}</button>
          </div>
        </div>
      </div>
    {:else if section === "cf"}
      <h2>{L("cf_card_title", "Cloudflare Bypass (Advanced)")}</h2>
      <div class="card">
        <p class="desc block">{L("cf_card_desc", "")}</p>
        <p class="desc block small">{L("cf_card_desc_long", "")}</p>
        <div class="row">
          <span class="name">{L("cf_host_label", "Host")}</span>
          <div class="dropdown">
            <select bind:value={cfHost} onchange={loadCf}>
              {#each snap.cf.hosts as h (h)}<option value={h}>{h}{snap.cf.set.includes(h) ? " ●" : ""}</option>{/each}
            </select>
          </div>
        </div>
        <div class="row">
          <span class="name">{L("cf_cookie_label", "cf_clearance Cookie")}</span>
          <input class="wide mono" bind:value={cfCookie} spellcheck="false" />
        </div>
        <div class="row">
          <span class="name">{L("cf_ua_label", "User-Agent")}</span>
          <input class="wide mono" bind:value={cfUa} spellcheck="false" />
        </div>
        <div class="row">
          <span class="status">{snap.cf.set.length ? snap.cf.set.join(", ") : L("cf_status_none", "None set")}</span>
          <div class="buttons">
            <button
              class="btn primary"
              onclick={() => set("cf", { host: cfHost, cookie: cfCookie, ua: cfUa }, L("cf_saved", "Saved"))}
            >
              {L("cf_save", "Save")}
            </button>
            <button class="btn" onclick={() => set("cf", { host: cfHost, cookie: "", ua: "" })}>{L("cf_clear", "Clear")}</button>
          </div>
        </div>
      </div>
    {:else if section === "saved"}
      <div class="head">
        <h2>{L("saved_settings_title", "Saved Videos")} <small>{saved.length}</small></h2>
        {#if saved.length}<button class="btn danger" onclick={clearSaved}>{L("saved_clear_all", "Clear All")}</button>{/if}
      </div>
      {#if saved.length === 0}
        <p class="empty">{L("saved_empty_msg", "No saved videos yet.")}</p>
      {/if}
      <div class="list">
        {#each saved as v (v.url)}
          <div class="item">
            <div class="thumb">{#if v.thumbnail}<img src={api.thumbUrl(v.thumbnail)} alt="" loading="lazy" />{/if}</div>
            <div class="text">
              <span class="name">{v.title || v.url}</span>
              <span class="desc">{[v.site_name, v.duration].filter(Boolean).join(" · ")}</span>
            </div>
            <div class="buttons">
              <button class="btn" onclick={() => onopenvideo(ref(v))}>{L("open_preview", "Preview")}</button>
              <button class="icon-btn" onclick={() => removeSaved(v.url)} aria-label="Remove">✕</button>
            </div>
          </div>
        {/each}
      </div>
    {:else if section === "history"}
      {#each [["downloads", L("recent_download_history", "Recent Download History")], ["views", L("recent_view_history", "Recent View Video History")]] as [kind, title] (kind)}
        {@const items = history[kind as "downloads" | "views"]}
        <div class="head">
          <h2>{title} <small>{items.length}</small></h2>
          {#if items.length}
            <button class="btn danger" onclick={() => clearHistory(kind as "downloads" | "views")}>
              {L("clear_history", "Clear History")}
            </button>
          {/if}
        </div>
        {#if items.length === 0}<p class="empty">{L("no_history", "No history recorded")}</p>{/if}
        <div class="list">
          {#each items as h (h.url)}
            <div class="item">
              {#if kind === "views"}
                <div class="thumb">{#if h.thumbnail}<img src={api.thumbUrl(h.thumbnail)} alt="" loading="lazy" />{/if}</div>
              {/if}
              <div class="text">
                <span class="name">{h.name || h.title || h.url}</span>
                <span class="desc">
                  {kind === "downloads" ? [h.label, h.dest].filter(Boolean).join(" · ") : when(h.timestamp)}
                </span>
              </div>
              <div class="buttons">
                <button class="btn" onclick={() => onopenvideo(ref(h))}>{L("open_preview", "Preview")}</button>
                <button
                  class="icon-btn"
                  onclick={async () => (history = await settings.historyRemove(kind as "downloads" | "views", h.url))}
                  aria-label="Remove">✕</button
                >
              </div>
            </div>
          {/each}
        </div>
      {/each}
    {:else if section === "about"}
      <h2>{t("about")}</h2>
      <div class="card">
        <div class="row"><span class="name">FetchJAV Desktop</span><span class="mono">{version || "dev"}</span></div>
        <div class="row">
          <div class="text">
            <span class="name">{L("queue_path_label", "File location")}</span>
            <span class="desc">{L("queue_card_desc", "")}</span>
            <span class="desc mono">{snap.paths.queue}</span>
          </div>
          <button class="btn" onclick={() => settings.openDataFolder().catch((e) => flash(errText(e), true))}>
            {L("open_queue_folder", "Open Folder")}
          </button>
        </div>
        <p class="note">{t("settings_shared_note")}</p>
      </div>

      <h2>{L("update_card_title", "Updates")}</h2>
      <div class="card">
        <div class="row">
          <div class="text">
            <span class="name">{t("update_current", { version: update.result?.current || version || "dev" })}</span>
            <span class="desc" class:ok={update.result?.state === "available"}>{updateText}</span>
            {#if update.result?.notes}<span class="desc small">{update.result.notes}</span>{/if}
          </div>
          <div class="buttons">
            {#if update.result?.state === "available"}
              {#if update.result.can_install}
                <button
                  class="btn primary"
                  onclick={installUpdate}
                  disabled={update.install === "downloading" || update.install === "started"}
                >
                  {L("update_now_btn", "Update now")}
                </button>
              {/if}
              <button class="btn" onclick={openReleasePage}>{t("update_open_page")}</button>
            {/if}
            <button class="btn" onclick={checkForUpdates} disabled={update.checking || update.install === "downloading"}>
              {L("update_check_btn", "Check for updates")}
            </button>
          </div>
        </div>
      </div>
    {/if}

    {#if message}<div class="message" class:error={message.error}>{message.text}</div>{/if}
  </div>
</div>

<style>
  .settings {
    flex: 1;
    min-height: 0;
    display: flex;
  }
  nav {
    width: 200px;
    flex-shrink: 0;
    padding: 16px 8px;
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  nav button {
    /* Longer translations (pt-BR, ja) may wrap to two lines. */
    min-height: 36px;
    padding: 7px 14px;
    line-height: 1.3;
    text-align: left;
    background: none;
    border: 1px solid transparent;
    border-radius: var(--control-radius);
    color: var(--text-2);
    font-size: 14px;
  }
  nav button:hover {
    background: var(--bg-card-hover);
    color: var(--text);
  }
  nav button.active {
    background: var(--bg-card);
    border-color: var(--border);
    color: var(--accent);
    font-weight: 700;
  }

  .content {
    flex: 1;
    min-width: 0;
    overflow-y: auto;
    padding: 16px 28px 28px;
    position: relative;
  }
  h2 {
    margin: 4px 0 14px;
    font-size: 18px;
  }
  h2 small {
    font-size: 13px;
    color: var(--text-dim);
    font-weight: 400;
    margin-left: 6px;
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: 8px;
  }

  .card {
    max-width: 860px;
    padding: 6px 20px;
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
  }
  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 14px 0;
    border-bottom: 1px solid var(--border);
  }
  .row:last-child {
    border-bottom: none;
  }
  .text {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }
  .name {
    font-weight: 700;
  }
  .desc {
    color: var(--text-dim);
    font-size: 12px;
    line-height: 1.45;
  }
  .desc.block {
    display: block;
    margin: 12px 0 4px;
  }
  .desc.small {
    font-size: 11px;
  }
  .desc.ok {
    color: var(--success);
    font-weight: 700;
  }
  .card + h2 {
    margin-top: 26px;
  }
  .mono {
    font-family: var(--mono);
    word-break: break-all;
    user-select: text;
  }
  .note {
    margin: 12px 0;
    color: var(--text-dim);
    font-size: 12px;
    line-height: 1.5;
  }

  input,
  select {
    height: 34px;
    padding: 0 10px;
    background: var(--bg-input);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
    outline: none;
  }
  input:focus {
    border-color: var(--border-hover);
  }
  .number {
    width: 80px;
    text-align: center;
  }
  .wide {
    flex: 1;
    max-width: 520px;
    user-select: text;
  }
  .dropdown {
    position: relative;
  }
  .dropdown::after {
    content: "";
    position: absolute;
    right: 12px;
    top: 50%;
    width: 7px;
    height: 7px;
    border: solid var(--text-2);
    border-width: 0 1.5px 1.5px 0;
    transform: translateY(-70%) rotate(45deg);
    pointer-events: none;
  }
  .dropdown select {
    appearance: none;
    min-width: 170px;
    padding-right: 32px;
    cursor: pointer;
  }
  select option {
    background: var(--bg-card);
  }

  .buttons {
    display: flex;
    gap: 8px;
    flex-shrink: 0;
  }
  .btn {
    height: 34px;
    padding: 0 14px;
    white-space: nowrap;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
  }
  .btn:hover:not(:disabled) {
    background: var(--bg-card-hover);
  }
  .btn:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .btn.primary {
    border-color: var(--accent);
    color: var(--accent);
  }
  .btn.danger {
    color: var(--error);
  }
  .icon-btn {
    width: 34px;
    height: 34px;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    color: var(--text-dim);
  }
  .icon-btn:hover {
    background: var(--bg-card-hover);
  }

  .switch {
    width: 42px;
    height: 24px;
    padding: 2px;
    border: none;
    border-radius: 12px;
    background: var(--border-hover);
    transition: background 0.2s;
  }
  .switch span {
    display: block;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: #fff;
    transition: transform 0.2s;
  }
  .switch.on {
    background: var(--accent);
  }
  .switch.on span {
    transform: translateX(18px);
  }

  .status {
    color: var(--text-dim);
  }
  .status.ok {
    color: var(--success);
  }
  .status.warn {
    color: var(--warning);
  }
  .status.error {
    color: var(--error);
  }
  .status-line {
    margin: 6px 0 0;
    padding: 10px 0 2px;
    border-top: 1px solid var(--border);
    color: var(--warning);
    font-size: 12px;
  }
  .status-line.ok {
    color: var(--success);
  }
  .row .status {
    flex: 1;
    min-width: 0;
    font-size: 12px;
  }

  .list {
    max-width: 980px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin-bottom: 20px;
  }
  .item {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 8px 12px;
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
  }
  .item .text {
    flex: 1;
  }
  .item .name {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .thumb {
    width: 112px;
    aspect-ratio: 16 / 9;
    flex-shrink: 0;
    background: #000;
    border-radius: 4px;
    overflow: hidden;
  }
  .thumb img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }
  .empty {
    color: var(--text-dim);
    white-space: pre-line;
    margin: 6px 0 20px;
  }

  .message {
    position: sticky;
    bottom: 0;
    margin-top: 16px;
    max-width: 860px;
    padding: 10px 14px;
    background: var(--success-dim);
    border: 1px solid var(--success);
    border-radius: var(--control-radius);
    color: var(--success);
  }
  .message.error {
    background: var(--error-dim);
    border-color: var(--error);
    color: var(--error);
  }
  .spinner {
    width: 28px;
    height: 28px;
    margin: 60px auto;
    border: 3px solid var(--border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
