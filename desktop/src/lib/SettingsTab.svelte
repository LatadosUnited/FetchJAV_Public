<script lang="ts">
  // Settings tab, after modern_ui/settings_tab.py: the section list, and the
  // open section from lib/settings/. Values live in the same preference
  // files as the customtkinter app; texts come from locales.py.
  import { onMount } from "svelte";
  import { settings, type VideoRef } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import About from "$lib/settings/About.svelte";
  import Cloudflare from "$lib/settings/Cloudflare.svelte";
  import Download from "$lib/settings/Download.svelte";
  import General from "$lib/settings/General.svelte";
  import History from "$lib/settings/History.svelte";
  import Proxy from "$lib/settings/Proxy.svelte";
  import Saved from "$lib/settings/Saved.svelte";
  import "$lib/settings/settings.css";
  import Sources from "$lib/settings/Sources.svelte";
  import { flashError, store } from "$lib/settings/store.svelte";
  import Subtitles from "$lib/settings/Subtitles.svelte";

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

  const sections = $derived<[string, string][]>([
    ["general", t("general_settings_title")],
    ["sources", t("sources_title")],
    ["download", t("download_settings")],
    ["subtitles", t("subtitle_settings_title")],
    ["proxy", t("proxy_card_title")],
    ["cf", t("cf_nav")],
    ["saved", t("saved_settings_title")],
    ["history", t("history_settings_title")],
    ["about", t("about")],
  ]);

  onMount(async () => {
    try {
      store.snap = await settings.get();
    } catch (e) {
      flashError(e);
    }
  });
</script>

<div class="settings">
  <nav>
    {#each sections as [key, label] (key)}
      <button class:active={section === key} onclick={() => (section = key)}>{label}</button>
    {/each}
  </nav>

  <div class="content">
    {#if !store.snap}
      <div class="spinner"></div>
    {:else if section === "general"}
      <General {onlangchange} />
    {:else if section === "sources"}
      <Sources {onsiteschange} />
    {:else if section === "download"}
      <Download />
    {:else if section === "subtitles"}
      <Subtitles />
    {:else if section === "proxy"}
      <Proxy />
    {:else if section === "cf"}
      <Cloudflare />
    {:else if section === "saved"}
      <Saved {onopenvideo} {onsavedchange} />
    {:else if section === "history"}
      <History {onopenvideo} />
    {:else if section === "about"}
      <About />
    {/if}

    {#if store.message}<div class="message" class:error={store.message.error}>{store.message.text}</div>{/if}
  </div>
</div>

<style>
  .settings {
    --btn-h: 34px;
    --btn-px: 14px;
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
</style>
