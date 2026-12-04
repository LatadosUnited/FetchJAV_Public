<script lang="ts">
  // Settings > Cloudflare: Cloudflare cookies and User-Agent per mirror (advanced).
  import { t } from "$lib/i18n.svelte";
  import { set, store } from "./store.svelte";

  const snap = $derived(store.snap!);
  let cfHost = $state("");
  let cfCookie = $state("");
  let cfUa = $state("");

  // After each change: keep the host if it is still listed, and reload its drafts.
  $effect(() => {
    const cf = snap.cf;
    if (!cfHost || !cf.hosts.includes(cfHost)) cfHost = cf.set[0] ?? cf.hosts[0] ?? "";
    loadCf();
  });

  function loadCf() {
    const o = snap.cf.overrides[cfHost] ?? {};
    cfCookie = o.cookie ?? "";
    cfUa = o.ua ?? "";
  }
</script>

<h2>{t("cf_card_title")}</h2>
<div class="card">
  <p class="desc block">{t("cf_card_desc")}</p>
  <p class="desc block small">{t("cf_card_desc_long")}</p>
  <div class="row">
    <span class="name">{t("cf_host_label")}</span>
    <div class="dropdown">
      <select bind:value={cfHost} onchange={loadCf}>
        {#each snap.cf.hosts as h (h)}<option value={h}>{h}{snap.cf.set.includes(h) ? " ●" : ""}</option>{/each}
      </select>
    </div>
  </div>
  <div class="row">
    <span class="name">{t("cf_cookie_label")}</span>
    <input class="wide mono" bind:value={cfCookie} spellcheck="false" />
  </div>
  <div class="row">
    <span class="name">{t("cf_ua_label")}</span>
    <input class="wide mono" bind:value={cfUa} spellcheck="false" />
  </div>
  <div class="row">
    <span class="status">{snap.cf.set.length ? snap.cf.set.join(", ") : t("cf_status_none")}</span>
    <div class="buttons">
      <button
        class="btn primary"
        onclick={() => set("cf", { host: cfHost, cookie: cfCookie, ua: cfUa }, t("cf_saved"))}
      >
        {t("cf_save")}
      </button>
      <button class="btn" onclick={() => set("cf", { host: cfHost, cookie: "", ua: "" })}>{t("cf_clear")}</button>
    </div>
  </div>
</div>
