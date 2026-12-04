<script lang="ts">
  // Settings > Sources: Which sites show in Browse.
  import { t } from "$lib/i18n.svelte";
  import { set, store } from "./store.svelte";

  let { onsiteschange }: { onsiteschange: () => void } = $props();
  const snap = $derived(store.snap!);

  async function toggleSite(key: string) {
    const inactive = snap.sites.filter((s) => !s.active).map((s) => s.key);
    const next = inactive.includes(key) ? inactive.filter((k) => k !== key) : [...inactive, key];
    if (await set("inactive_sites", next)) onsiteschange();
  }
</script>

<h2>{t("sources_title")}</h2>
<div class="card">
  <p class="desc block">{t("sources_desc")}</p>
  {#each snap.sites as s (s.key)}
    <div class="row">
      <span class="name">{s.key}</span>
      <button class="switch" class:on={s.active} onclick={() => toggleSite(s.key)} aria-label="Toggle {s.key}">
        <span></span>
      </button>
    </div>
  {/each}
</div>
