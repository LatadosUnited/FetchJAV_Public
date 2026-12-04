<script lang="ts">
  // Settings > Subtitles: AI subtitles: the mode, and the Google Colab notebook that makes them.
  import { onMount } from "svelte";
  import { subtitles, type SubtitleStatus, type SubtitleTest } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { flash, flashError } from "./store.svelte";

  // The Colab notebook's URL and key (the key is never read back).
  let subs = $state<SubtitleStatus | null>(null);
  let colabUrl = $state("");
  let colabKey = $state("");
  let colabTest = $state<SubtitleTest | null>(null);
  let testing = $state(false);

  onMount(async () => {
    try {
      subs = await subtitles.get();
      colabUrl = subs.url;
    } catch (e) {
      flashError(e);
    }
  });

  async function setSubtitleMode(mode: string) {
    try {
      subs = await subtitles.setMode(mode);
    } catch (e) {
      flashError(e);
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
      flashError(e);
    }
  }

  async function testColab() {
    testing = true;
    colabTest = null;
    try {
      colabTest = await subtitles.test();
    } catch (e) {
      flashError(e);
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
</script>

<h2>{t("subtitle_settings_title")}</h2>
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
