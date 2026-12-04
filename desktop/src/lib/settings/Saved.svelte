<script lang="ts">
  // Settings > Saved: The saved videos (the heart), to preview or remove.
  import { onMount } from "svelte";
  import { api, settings, type SavedVideo, type VideoRef } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { videoRef } from "./refs";

  let { onopenvideo, onsavedchange }: { onopenvideo: (v: VideoRef) => void; onsavedchange: () => void } = $props();
  let saved = $state<SavedVideo[]>([]);

  onMount(async () => {
    saved = await settings.saved().catch(() => []);
  });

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
</script>

<div class="head">
  <h2>{t("saved_settings_title")} <small>{saved.length}</small></h2>
  {#if saved.length}<button class="btn danger" onclick={clearSaved}>{t("saved_clear_all")}</button>{/if}
</div>
{#if saved.length === 0}
  <p class="empty">{t("saved_empty_msg")}</p>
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
        <button class="btn" onclick={() => onopenvideo(videoRef(v))}>{t("open_preview")}</button>
        <button class="icon-btn" onclick={() => removeSaved(v.url)} aria-label="Remove">✕</button>
      </div>
    </div>
  {/each}
</div>
