<script lang="ts">
  // Settings > History: Recent downloads and viewed videos.
  import { onMount } from "svelte";
  import { api, settings, type HistoryItem, type VideoRef } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { videoRef } from "./refs";

  let { onopenvideo }: { onopenvideo: (v: VideoRef) => void } = $props();
  let history = $state<{ downloads: HistoryItem[]; views: HistoryItem[] }>({ downloads: [], views: [] });

  onMount(async () => {
    history = await settings.history().catch(() => ({ downloads: [], views: [] }));
  });

  async function clearHistory(kind: "downloads" | "views") {
    if (!confirm(t("history_clear_confirm"))) return;
    history = await settings.historyClear(kind);
  }

  const when = (ts?: number) => (ts ? new Date(ts * 1000).toLocaleString() : "");
</script>

{#each [["downloads", t("recent_download_history")], ["views", t("recent_view_history")]] as [kind, title] (kind)}
  {@const items = history[kind as "downloads" | "views"]}
  <div class="head">
    <h2>{title} <small>{items.length}</small></h2>
    {#if items.length}
      <button class="btn danger" onclick={() => clearHistory(kind as "downloads" | "views")}>
        {t("clear_history")}
      </button>
    {/if}
  </div>
  {#if items.length === 0}<p class="empty">{t("no_history")}</p>{/if}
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
          <button class="btn" onclick={() => onopenvideo(videoRef(h))}>{t("open_preview")}</button>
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
