<script lang="ts">
  // Settings > Proxy: The network proxy for every request.
  import { t } from "$lib/i18n.svelte";
  import { set, store } from "./store.svelte";

  const snap = $derived(store.snap!);
  // Draft of the URL field, reset to the saved value after each change.
  let proxyUrl = $state("");
  $effect(() => {
    proxyUrl = snap.proxy.url;
  });
</script>

<h2>{t("proxy_card_title")}</h2>
<div class="card">
  <p class="desc block">{t("proxy_card_desc")}</p>
  <div class="row">
    <span class="name">{t("proxy_url_label")}</span>
    <input
      class="wide mono"
      bind:value={proxyUrl}
      placeholder={t("proxy_url_placeholder")}
      spellcheck="false"
    />
  </div>
  <div class="row">
    <span class="status {snap.proxy.level}">{snap.proxy.status}</span>
    <div class="buttons">
      <button class="btn primary" onclick={() => set("proxy", { mode: "manual", url: proxyUrl }, t("proxy_saved"))}>
        {t("proxy_save")}
      </button>
      <button class="btn" onclick={() => set("proxy", { mode: "system" })}>{t("proxy_windows")}</button>
      <button class="btn" onclick={() => set("proxy", { mode: "direct" })}>{t("proxy_clear")}</button>
    </div>
  </div>
</div>
