<script lang="ts">
  // Browse toolbar: site pills, category, search (with the Search From All
  // compass), Select All, Add to Queue and Download Selected.
  import { t } from "$lib/i18n.svelte";
  import { icon } from "$lib/theme.svelte";
  import { browse } from "./browse.svelte";

  function search(e: Event) {
    e.preventDefault();
    browse.search();
  }
</script>

<div class="toolbar">
  <div class="sites">
    {#each browse.sites as s (s.key)}
      <button class:active={s.key === browse.site} onclick={() => s.key !== browse.site && browse.selectSite(s.key)}>
        {s.key}
      </button>
    {/each}
  </div>

  <div class="dropdown category">
    <select value={browse.categoryValue} onchange={(e) => browse.openListing(e.currentTarget.value)}>
      {#if !browse.categoryValue}<option value="" disabled hidden>—</option>{/if}
      {#each browse.categories as c (c.url)}
        <option value={c.url}>{c.name}</option>
      {/each}
    </select>
  </div>

  <form class="search" onsubmit={search}>
    <input
      placeholder={t("search_placeholder")}
      bind:value={browse.query}
      disabled={!browse.currentSite?.search && !browse.searchAllMode}
    />
    <button
      type="button"
      class="compass"
      class:on={browse.searchAllMode}
      onclick={() => browse.toggleSearchAll()}
      title={browse.searchAllMode ? t("search_all_tip_on") : t("search_all_tip_off")}
      aria-pressed={browse.searchAllMode}
    >
      <img src={icon(browse.searchAllMode ? "icon_compass_on" : "icon_compass")} alt="" />
    </button>
    <button type="submit" title={t("search_btn")}><img src="/icons/icon_search.png" alt="" /></button>
  </form>

  <div class="dropdown select-all">
    <select
      value=""
      onchange={(e) => {
        browse.selectMenu(e.currentTarget.value);
        e.currentTarget.value = "";
      }}
    >
      <option value="" disabled hidden>{t("select_all_btn")}</option>
      <option value="all">{t("select_all_btn")}</option>
      <option value="none">{t("unselect_all_btn")}</option>
    </select>
  </div>

  <button class="btn" onclick={() => browse.queueSelected(false)}>{t("add_to_queue")}</button>
  <button class="btn primary" onclick={() => browse.queueSelected(true)}>{t("download_selected")}</button>
</div>

<style>
  .toolbar {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
  }
  .sites {
    display: flex;
    gap: 2px;
    padding: 3px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
  }
  .sites button {
    height: 30px;
    padding: 0 14px;
    background: none;
    border: none;
    border-radius: 6px;
    font-size: 13px;
  }
  .sites button:hover {
    background: var(--bg-card-hover);
  }
  .sites button.active {
    background: var(--accent-dim);
    color: var(--accent);
  }

  .dropdown {
    position: relative;
  }
  .dropdown::after {
    content: "";
    position: absolute;
    right: 12px;
    top: 50%;
    width: 7px;
    height: 7px;
    border: solid var(--text-2);
    border-width: 0 1.5px 1.5px 0;
    transform: translateY(-70%) rotate(45deg);
    pointer-events: none;
  }
  .dropdown select {
    appearance: none;
    height: 38px;
    padding: 0 34px 0 12px;
    background: var(--bg-input);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
    cursor: pointer;
  }
  .category select {
    width: 160px;
    text-overflow: ellipsis;
  }
  .select-all select {
    width: 120px;
  }
  .dropdown select:hover {
    border-color: var(--border-hover);
  }
  select option {
    background: var(--bg-card);
  }

  .search {
    flex: 1;
    min-width: 200px;
    display: flex;
    align-items: center;
    height: 38px;
    padding: 0 6px 0 12px;
    background: var(--bg-input);
    border: 1px solid var(--border);
    border-radius: var(--control-radius);
  }
  .search:focus-within {
    border-color: var(--border-hover);
  }
  .search input {
    flex: 1;
    min-width: 0;
    background: none;
    border: none;
    outline: none;
  }
  .search input::placeholder {
    color: var(--text-dim);
  }
  .search button {
    width: 30px;
    height: 30px;
    display: grid;
    place-items: center;
    background: none;
    border: none;
    border-radius: 6px;
  }
  .search button:hover {
    background: var(--bg-card-hover);
  }
  .search .compass.on {
    background: var(--accent-dim);
  }
  .search img {
    width: 18px;
    height: 18px;
  }
</style>
