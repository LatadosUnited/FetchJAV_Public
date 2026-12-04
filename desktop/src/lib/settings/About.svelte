<script lang="ts">
  // Settings > About: Version, data folder and updates.
  import { onMount } from "svelte";
  import { getVersion } from "@tauri-apps/api/app";
  import { openUrl } from "@tauri-apps/plugin-opener";
  import { inTauri, settings } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { checkForUpdates, installUpdate, update } from "$lib/update.svelte";
  import { flashError, store } from "./store.svelte";

  const snap = $derived(store.snap!);
  let version = $state("");

  onMount(async () => {
    if (inTauri) version = await getVersion().catch(() => "");
  });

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
    if (inTauri) openUrl(page).catch(flashError);
    else window.open(page, "_blank");
  }
</script>

<h2>{t("about")}</h2>
<div class="card">
  <div class="row"><span class="name">FetchJAV Desktop</span><span class="mono">{version || "dev"}</span></div>
  <div class="row">
    <div class="text">
      <span class="name">{t("queue_path_label")}</span>
      <span class="desc">{t("queue_card_desc")}</span>
      <span class="desc mono">{snap.paths.queue}</span>
    </div>
    <button class="btn" onclick={() => settings.openDataFolder().catch(flashError)}>
      {t("open_queue_folder")}
    </button>
  </div>
  <p class="note">{t("settings_shared_note")}</p>
</div>

<h2>{t("update_card_title")}</h2>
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
            {t("update_now_btn")}
          </button>
        {/if}
        <button class="btn" onclick={openReleasePage}>{t("update_open_page")}</button>
      {/if}
      <button class="btn" onclick={checkForUpdates} disabled={update.checking || update.install === "downloading"}>
        {t("update_check_btn")}
      </button>
    </div>
  </div>
</div>
