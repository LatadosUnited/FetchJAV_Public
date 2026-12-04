<script lang="ts">
  // Download tab, as modern_ui/downloads_tab.py: save folder and speed,
  // URL box with Download / Download All, Cancel All, Clear, then the queue.
  import { onDestroy, onMount } from "svelte";
  import { open as pickFolder } from "@tauri-apps/plugin-dialog";
  import { downloads, inTauri, type DownloadItem, type DownloadsSnapshot } from "$lib/api";
  import { prefs, setDest } from "$lib/prefs.svelte";
  import { t } from "$lib/i18n.svelte";
  import { icon } from "$lib/theme.svelte";
  import { editTags } from "$lib/tags.svelte";

  let { onstatus }: { onstatus: (text: string) => void } = $props();

  let snap = $state<DownloadsSnapshot | null>(null);
  let url = $state("");
  let message = $state("");
  let notice = $state("");
  let busy = $state(false);

  const VIDEO_EXTENSIONS = ["mp4", "mkv", "webm", "mov", "avi", "m4v", "ts", "wmv", "flv"];

  const dest = $derived(prefs.dest || snap?.default_dest || "");

  // Colors from modern_ui/downloads_tab._STATE_COLORS / _STATE_BACKGROUNDS.
  const STATE_STYLE: Record<string, [string, string]> = {
    下載中: ["var(--accent)", "var(--accent-dim)"],
    準備中: ["var(--warning)", "var(--warning-dim)"],
    等待中: ["var(--warning)", "var(--warning-dim)"],
    字幕準備中: ["var(--accent)", "var(--accent-dim)"],
    字幕辨識中: ["var(--accent)", "var(--accent-dim)"],
    字幕翻譯中: ["var(--accent)", "var(--accent-dim)"],
    已下載: ["var(--success)", "var(--success-dim)"],
    未偵測到日語語音: ["var(--text-2)", "var(--bg-badge)"],
    未完成: ["var(--warning)", "var(--warning-dim)"],
    已取消: ["var(--text-dim)", "var(--bg-badge)"],
    網址錯誤: ["var(--error)", "var(--error-dim)"],
    "封鎖/解析失敗": ["var(--error)", "var(--error-dim)"],
  };
  const PROGRESS_STATES = new Set(["下載中", "字幕準備中", "字幕辨識中", "字幕翻譯中"]);
  const ERROR_STATES = new Set(["未完成", "封鎖/解析失敗", "已下載"]);

  let timer: ReturnType<typeof setInterval>;
  onMount(() => {
    refresh();
    timer = setInterval(refresh, 1000);
  });
  onDestroy(() => clearInterval(timer));

  async function refresh() {
    try {
      snap = await downloads.snapshot();
      onstatus(statusText(snap));
    } catch (e) {
      onstatus(String(e instanceof Error ? e.message : e));
    }
  }

  // modern_ui/downloads_tab._refresh_downloads status line
  function statusText(s: DownloadsSnapshot): string {
    const parts: string[] = [];
    if (s.status.active) parts.push(`${s.labels.downloading} ${s.status.active}/${s.status.max}`);
    if (s.status.pending) parts.push(`${s.labels.waiting} ${s.status.pending}`);
    if (s.status.subtitles) parts.push(s.status.subtitles);
    if (s.status.done) parts.push(`${s.labels.done} ${s.status.done}`);
    if (s.notice) parts.push(s.notice);
    return parts.length ? parts.join("  |  ") : t("status_ready");
  }

  async function act(task: () => Promise<unknown>) {
    message = "";
    notice = "";
    busy = true;
    try {
      await task();
      await refresh();
    } catch (e) {
      message = String(e instanceof Error ? e.message : e);
    } finally {
      busy = false;
    }
  }

  function submit(all: boolean) {
    const u = url.trim();
    act(async () => {
      await downloads.submitUrl(u, prefs.dest, all);
      url = "";
    });
  }

  async function browse() {
    if (!inTauri) return;
    const picked = await pickFolder({ directory: true, defaultPath: dest || undefined });
    if (typeof picked === "string" && picked) setDest(picked);
  }

  function makeSubtitles(target: { url?: string; path?: string }) {
    act(async () => {
      notice = (await downloads.makeSubtitles(target)).message;
    });
  }

  async function pickVideo() {
    if (!inTauri) return;
    const picked = await pickFolder({
      title: t("subtitle_pick_title"),
      defaultPath: dest || undefined,
      filters: [{ name: t("video_files"), extensions: VIDEO_EXTENSIONS }],
    });
    if (typeof picked === "string" && picked) makeSubtitles({ path: picked });
  }

  function detail(item: DownloadItem): { text: string; color: string } {
    if (item.error && ERROR_STATES.has(item.state)) {
      const err = item.error.length > 110 ? item.error.slice(0, 107) + "..." : item.error;
      return { text: err, color: item.state === "已下載" ? "var(--warning)" : "var(--error)" };
    }
    return { text: item.url, color: "var(--text-dim)" };
  }
</script>

<div class="tab">
  <section class="inputs">
    <div class="row">
      <span class="label">{t("save_location")}</span>
      <div class="field">
        <input value={dest} onchange={(e) => setDest(e.currentTarget.value.trim())} spellcheck="false" />
        <button class="icon" onclick={() => act(() => downloads.openFolder(prefs.dest))} title={t("open_btn")}>
          <img src={icon("icon_open")} alt={t("open_btn")} />
        </button>
        <button class="icon" onclick={browse} title={t("browse_folder")} disabled={!inTauri}>
          <img src={icon("icon_browse")} alt={t("browse_folder")} />
        </button>
      </div>
      <span class="dim">{t("speed_limit")}</span>
      <div class="dropdown">
        <select
          value={snap?.speed ?? 0}
          onchange={(e) => act(() => downloads.setSpeed(Number(e.currentTarget.value)))}
        >
          {#each snap?.speed_choices ?? [0] as mbps (mbps)}
            <option value={mbps}>{mbps === 0 ? t("unlimited") : `${mbps} MB/s`}</option>
          {/each}
        </select>
      </div>
    </div>

    <form class="row" onsubmit={(e) => (e.preventDefault(), submit(false))}>
      <span class="label">{t("url_label")}</span>
      <input class="url" bind:value={url} spellcheck="false" />
      <div class="dropdown action">
        <select
          value=""
          disabled={busy}
          onchange={(e) => {
            const all = e.currentTarget.value === "all";
            e.currentTarget.value = "";
            submit(all);
          }}
        >
          <option value="" disabled hidden>{t("download_btn")}</option>
          <option value="one">{t("download_btn")}</option>
          <option value="all">{t("download_all_btn")}</option>
        </select>
      </div>
      <button type="button" class="btn danger" onclick={() => act(downloads.cancelAll)}>{t("cancel_all")}</button>
      <button type="button" class="btn muted" onclick={() => act(downloads.clear)}>{t("clear_list")}</button>
      <button type="button" class="btn muted" onclick={pickVideo} disabled={!inTauri || busy}>
        {t("subtitle_pick_video")}
      </button>
    </form>
    {#if message}<p class="message">{message}</p>{/if}
    {#if notice}<p class="notice">{notice}</p>{/if}
  </section>

  <div class="list">
    {#if snap && snap.items.length === 0}
      <p class="empty">{t("dl_list_empty")}</p>
    {/if}
    {#each snap?.items ?? [] as item (item.url)}
      {@const [color, bg] = STATE_STYLE[item.state] ?? ["var(--text-2)", "var(--bg-badge)"]}
      {@const d = detail(item)}
      <div class="item">
        <span class="state" class:wide={item.state === "未偵測到日語語音"} style:color style:background={bg}>
          {item.label}
        </span>
        <div class="text">
          <span class="name" title={item.name}>{item.name}</span>
          <span class="detail" style:color={d.color} title={d.text}>{d.text}</span>
        </div>
        {#if PROGRESS_STATES.has(item.state) && item.progress > 0}
          <div class="metrics">
            <div class="bar"><div style:width="{Math.min(100, item.progress)}%"></div></div>
            <span class="pct">{item.progress}%</span>
            {#if item.speed}<span class="spd">{item.speed}</span>{/if}
          </div>
        {/if}
        <div class="actions">
          <button class="tag" onclick={() => editTags({ url: item.url, title: item.name })} title={t("tags_btn_tip")}>
            <img src={icon("icon_tag_accent")} alt="" />
          </button>
          {#if item.can_subtitle}
            <button class="cc" onclick={() => makeSubtitles({ url: item.url })} title={t("subtitle_make_btn")}>CC</button>
          {/if}
          {#if item.retryable}
            <button class="retry" onclick={() => act(() => downloads.retry(item.url))} title={t("retry_btn")}>↻</button>
          {/if}
          <button class="remove" onclick={() => act(() => downloads.remove(item.url))} title={t("remove_btn")}>✕</button>
        </div>
      </div>
    {/each}
    {#if snap?.hidden}
      <p class="empty small">{t("dl_list_more_not_shown", { n: snap.hidden })}</p>
    {/if}
  </div>
</div>

<style>
  .tab {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .inputs {
    background: var(--bg-section);
    border-bottom: 1px solid var(--border);
    padding: 16px 20px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .label {
    width: 86px;
    flex-shrink: 0;
    font-weight: 700;
    color: var(--text-2);
  }
  .dim {
    color: var(--text-dim);
    font-size: 12px;
  }

  .field {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    height: 36px;
    padding: 0 4px 0 8px;
    background: var(--bg-input);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
  }
  .field input {
    flex: 1;
    min-width: 0;
    background: none;
    border: none;
    outline: none;
    user-select: text;
  }
  .icon {
    width: 28px;
    height: 28px;
    display: grid;
    place-items: center;
    background: none;
    border: none;
    border-radius: 4px;
  }
  .icon:hover:not(:disabled) {
    background: var(--bg-card-hover);
  }
  .icon:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .icon img {
    width: 18px;
    height: 18px;
  }

  .url {
    flex: 1;
    min-width: 0;
    height: 36px;
    padding: 0 10px;
    background: var(--bg-input);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
    outline: none;
    font: 12px var(--mono);
    user-select: text;
  }
  .url:focus {
    border-color: var(--border-hover);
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
    width: 118px;
    height: 36px;
    padding: 0 30px 0 12px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
    font-weight: 700;
    cursor: pointer;
  }
  .dropdown.action select {
    width: 130px;
  }
  .dropdown select:hover {
    background: var(--bg-card-hover);
  }

  .btn {
    height: 36px;
    padding: 0 14px;
    white-space: nowrap;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
  }
  .btn:hover {
    background: var(--bg-card-hover);
  }
  .btn.danger {
    color: var(--error);
  }
  .btn.muted {
    color: var(--text-2);
  }
  .message {
    margin: 0 0 0 96px;
    color: var(--error);
  }
  .notice {
    margin: 0 0 0 96px;
    color: var(--success);
  }

  .list {
    flex: 1;
    overflow-y: auto;
    padding: 7px 16px;
  }
  .empty {
    text-align: center;
    color: var(--text-dim);
    font-size: 15px;
    margin: 40px 0;
  }
  .empty.small {
    font-size: 13px;
    margin: 8px 0 16px;
  }

  .item {
    height: 76px;
    box-sizing: border-box;
    margin: 7px 0;
    padding: 0 14px;
    display: flex;
    align-items: center;
    gap: 10px;
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
  }
  .state {
    width: 92px;
    flex-shrink: 0;
    height: 32px;
    display: grid;
    place-items: center;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 700;
    white-space: nowrap;
    overflow: hidden;
  }
  .state.wide {
    width: 210px;
  }
  .text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .name,
  .detail {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .name {
    font-weight: 700;
  }
  .detail {
    font: 11px var(--mono);
    user-select: text;
  }

  .metrics {
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .bar {
    width: 150px;
    height: 8px;
    border-radius: 5px;
    background: var(--bg-input);
    overflow: hidden;
  }
  .bar div {
    height: 100%;
    background: var(--accent);
    border-radius: 5px;
    transition: width 0.4s ease;
  }
  .pct {
    width: 46px;
    text-align: center;
    font: 700 12px var(--mono);
    color: var(--text-2);
  }
  .spd {
    width: 76px;
    font: 11px var(--mono);
    color: var(--text-2);
  }

  .actions {
    display: flex;
    gap: 6px;
  }
  .actions button {
    width: 32px;
    height: 32px;
    display: grid;
    place-items: center;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    font-family: var(--mono);
  }
  .actions button:hover {
    background: var(--bg-card-hover);
  }
  .retry {
    color: var(--accent);
    font-size: 16px;
    font-weight: 700;
  }
  .remove {
    color: var(--text-dim);
    font-size: 13px;
  }
  .tag img {
    width: 15px;
    height: 15px;
  }
  .cc {
    color: var(--accent);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.02em;
  }
</style>
