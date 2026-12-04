<script lang="ts">
  // The app shell: title bar, start-up, the Browse / Download / Settings
  // tabs, the tag editor and the toast. Browse lives in $lib/browse/.
  import "$lib/theme.css";
  import { onMount } from "svelte";
  import { connect, type VideoRef } from "$lib/api";
  import { browse } from "$lib/browse/browse.svelte";
  import Grid from "$lib/browse/Grid.svelte";
  import Pager from "$lib/browse/Pager.svelte";
  import Sidebar from "$lib/browse/Sidebar.svelte";
  import Toolbar from "$lib/browse/Toolbar.svelte";
  import DownloadsTab from "$lib/DownloadsTab.svelte";
  import { errorText } from "$lib/errors";
  import { loadI18n, t } from "$lib/i18n.svelte";
  import PreviewView from "$lib/PreviewView.svelte";
  import SettingsTab from "$lib/SettingsTab.svelte";
  import StatusBar from "$lib/StatusBar.svelte";
  import TagEditor from "$lib/TagEditor.svelte";
  import { reloadTags, tagState } from "$lib/tags.svelte";
  import TitleBar, { type Tab } from "$lib/TitleBar.svelte";
  import { toast } from "$lib/toast.svelte";
  import { checkForUpdates } from "$lib/update.svelte";

  let boot = $state<"connecting" | "ready" | "failed">("connecting");
  let bootError = $state("");
  let tab = $state<Tab>("browse");
  let settingsSection = $state("general");
  // Download queue status line (modern_ui/downloads_tab._refresh_downloads).
  let queueStatus = $state("");

  const browseStatus = $derived(
    browse.selected.size
      ? t("n_selected", { n: browse.selected.size })
      : browse.loading
        ? t("loading_browse")
        : queueStatus || t("status_ready"),
  );

  // The preview stays mounted on other tabs; don't keep playing out of sight.
  $effect(() => {
    if (tab !== "browse") document.querySelector<HTMLVideoElement>(".preview video")?.pause();
  });

  onMount(async () => {
    try {
      await connect();
      await loadI18n();
      await browse.start();
      boot = "ready";
      reloadTags();
      checkForUpdates(); // quietly; a badge shows in the title bar
    } catch (e) {
      bootError = errorText(e);
      boot = "failed";
    }
  });

  /** From Settings (saved videos, history): show the video's preview. */
  function previewFromSettings(v: VideoRef) {
    browse.previewStack = [v];
    tab = "browse";
  }

  async function reloadLanguage() {
    await loadI18n();
    browse.reloadLanguage();
  }

  function showUpdate() {
    settingsSection = "about";
    tab = "settings";
  }
</script>

<div class="shell">
  <TitleBar bind:tab onhome={() => (tab = "browse")} onrefresh={() => browse.refresh()} onupdate={showUpdate} />

  {#if boot === "connecting"}
    <div class="center"><div class="spinner"></div><p>{t("app_starting")}</p></div>
  {:else if boot === "failed"}
    <div class="center">
      <h2>{t("app_start_failed")}</h2>
      <pre>{bootError}</pre>
    </div>
  {:else}
    <!-- Kept mounted so the queue keeps polling and the status line stays current. -->
    <div class="view" class:hidden={tab !== "download"}>
      <DownloadsTab onstatus={(text) => (queueStatus = text)} />
      <StatusBar text={queueStatus || t("status_ready")} />
    </div>

    {#if tab === "settings"}
      <div class="view">
        <SettingsTab
          bind:section={settingsSection}
          onopenvideo={previewFromSettings}
          onsiteschange={() => browse.reloadSites()}
          onsavedchange={() => browse.reloadSaved()}
          onlangchange={reloadLanguage}
        />
      </div>
    {/if}

    <div class="view" class:hidden={tab !== "browse"}>
      <Toolbar />
      {#if browse.previewVideo}
        <PreviewView
          video={browse.previewVideo}
          saved={browse.savedUrls.has(browse.previewVideo.url)}
          pool={browse.videos.map((v) => browse.cardRef(v))}
          browseSite={browse.site}
          allSites={!!browse.allQuery}
          onback={() => browse.back()}
          onopen={(v) => browse.openPreview(v)}
          onfavorite={(v) => browse.toggleFavorite(v)}
          onqueue={(v, start) => browse.queueOne(v, start)}
        />
      {/if}
      <!-- Hidden, not removed, under the preview: Back finds the grid as it was. -->
      <div class="view" class:hidden={!!browse.previewVideo}>
        <div class="body">
          <Sidebar />
          <Grid />
        </div>
        <StatusBar text={browseStatus}><Pager /></StatusBar>
      </div>
    </div>
  {/if}

  {#if tagState.editing}
    {#key tagState.editing.url}
      <TagEditor video={tagState.editing} onclose={() => (tagState.editing = null)} />
    {/key}
  {/if}

  {#if toast.text}<div class="toast">{toast.text}</div>{/if}
</div>

<style>
  .shell {
    display: flex;
    flex-direction: column;
    height: 100vh;
    position: relative;
  }
  .view {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .view.hidden {
    display: none;
  }
  .body {
    flex: 1;
    min-height: 0;
    display: flex;
  }

  .center {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 12px;
  }
  .center pre {
    max-width: 80vw;
    white-space: pre-wrap;
    color: var(--text-2);
    user-select: text;
  }
  .toast {
    position: absolute;
    left: 50%;
    bottom: 54px;
    transform: translateX(-50%);
    padding: 8px 16px;
    background: var(--bg-card-hover);
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    font-size: 13px;
  }
</style>
