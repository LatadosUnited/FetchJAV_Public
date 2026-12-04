<script lang="ts">
  // Settings > General: Language and theme.
  import { t } from "$lib/i18n.svelte";
  import { setThemeMode, THEME_MODES, type ThemeMode } from "$lib/theme.svelte";
  import { set, store } from "./store.svelte";

  let { onlangchange }: { onlangchange: () => Promise<void> } = $props();
  const snap = $derived(store.snap!);

  /** Save the language, then switch the whole UI to it. */
  async function changeLanguage(code: string) {
    if (await set("lang", code)) await onlangchange();
  }

  async function changeTheme(mode: ThemeMode) {
    setThemeMode(mode);
    await set("theme", mode);
  }
</script>

<h2>{t("general_settings_title")}</h2>
<div class="card">
  <div class="row">
    <div class="text">
      <span class="name">{t("language_setting_title")}</span>
      <span class="desc">{t("language_setting_desc")}</span>
    </div>
    <div class="dropdown">
      <select value={snap.lang} onchange={(e) => changeLanguage(e.currentTarget.value)}>
        {#each snap.languages as l (l.code)}<option value={l.code}>{l.name}</option>{/each}
      </select>
    </div>
  </div>
  <div class="row">
    <div class="text">
      <span class="name">{t("theme_setting_title")}</span>
      <span class="desc">{t("theme_setting_desc")}</span>
    </div>
    <div class="dropdown">
      <select value={snap.theme} onchange={(e) => changeTheme(e.currentTarget.value as ThemeMode)}>
        {#each THEME_MODES as m (m)}<option value={m}>{t(`theme_${m}`)}</option>{/each}
      </select>
    </div>
  </div>
</div>
