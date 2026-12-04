<script lang="ts">
  // Settings > Download: Save folder, parallel downloads, quality, file names, speed limit.
  import { onMount } from "svelte";
  import { open as pickFolder } from "@tauri-apps/plugin-dialog";
  import { downloads, inTauri } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { prefs, setDest } from "$lib/prefs.svelte";
  import { flashError, set, store } from "./store.svelte";

  const snap = $derived(store.snap!);
  let defaultDest = $state("");
  let speed = $state(0);
  let speedChoices = $state<number[]>([0]);

  onMount(async () => {
    try {
      const d = await downloads.snapshot();
      defaultDest = d.default_dest;
      speed = d.speed;
      speedChoices = d.speed_choices;
    } catch (e) {
      flashError(e);
    }
  });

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
      flashError(e);
    }
  }

  const resolutionLabel = (r: string) =>
    r === "highest" ? t("resolution_highest") : r === "lowest" ? t("resolution_lowest") : `${r}p`;
</script>

<h2>{t("download_settings")}</h2>
<div class="card">
  <div class="row">
    <div class="text">
      <span class="name">{t("save_location_setting")}</span>
      <span class="desc mono">{prefs.dest || defaultDest}</span>
    </div>
    <div class="buttons">
      <button class="btn" onclick={() => downloads.openFolder(prefs.dest).catch(flashError)}>
        {t("open_queue_folder")}
      </button>
      <button class="btn" onclick={browseDest} disabled={!inTauri}>{t("browse_folder")}</button>
    </div>
  </div>
  <div class="row">
    <div class="text">
      <span class="name">{t("concurrent_setting")}</span>
      <span class="desc">{t("concurrent_desc")}</span>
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
      <span class="name">{t("max_workers_per_video_setting")}</span>
      <span class="desc">{t("max_workers_per_video_desc")}</span>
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
    <span class="name">{t("resolution_setting")}</span>
    <div class="dropdown">
      <select value={snap.resolution} onchange={(e) => set("resolution", e.currentTarget.value)}>
        {#each snap.resolutions as r (r)}<option value={r}>{resolutionLabel(r)}</option>{/each}
      </select>
    </div>
  </div>
  <div class="row">
    <div class="text">
      <span class="name">{t("filename_mode_setting")}</span>
      <span class="desc">{t("filename_mode_desc")}</span>
    </div>
    <div class="dropdown">
      <select value={snap.filename_mode} onchange={(e) => set("filename_mode", e.currentTarget.value)}>
        <option value="full-title">{t("filename_mode_full")}</option>
        <option value="code-only">{t("filename_mode_code")}</option>
      </select>
    </div>
  </div>
  <div class="row">
    <div class="text">
      <span class="name">{t("speed_limit_setting")}</span>
      <span class="desc">{t("speed_limit_desc")} {t("speed_until_close")}</span>
    </div>
    <div class="dropdown">
      <select value={speed} onchange={(e) => setSpeed(Number(e.currentTarget.value))}>
        {#each speedChoices as m (m)}
          <option value={m}>{m === 0 ? t("unlimited") : `${m} MB/s`}</option>
        {/each}
      </select>
    </div>
  </div>
</div>
