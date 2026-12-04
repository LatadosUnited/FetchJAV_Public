<script lang="ts">
  import "$lib/theme.css";
  import { onMount, untrack } from "svelte";
  import {
    api,
    connect,
    downloads,
    saved,
    tags as tagsApi,
    type Category,
    type SidebarGroup,
    type Site,
    type Video,
    type VideoRef,
  } from "$lib/api";
  import DownloadsTab from "$lib/DownloadsTab.svelte";
  import { loadI18n, t } from "$lib/i18n.svelte";
  import PreviewView from "$lib/PreviewView.svelte";
  import SettingsTab from "$lib/SettingsTab.svelte";
  import TagEditor from "$lib/TagEditor.svelte";
  import { editTags, reloadTags, tagsChanged, tagState } from "$lib/tags.svelte";
  import { prefs } from "$lib/prefs.svelte";
  import { icon } from "$lib/theme.svelte";
  import TitleBar, { type Tab } from "$lib/TitleBar.svelte";
  import { checkForUpdates } from "$lib/update.svelte";
  import VideoCard from "$lib/VideoCard.svelte";

  let boot = $state<"connecting" | "ready" | "failed">("connecting");
  let bootError = $state("");
  let tab = $state<Tab>("browse");

  let sites = $state<Site[]>([]);
  let site = $state("");
  let categories = $state<Category[]>([]);
  let sidebarTitle = $state("");
  let groups = $state<SidebarGroup[]>([]);
  let expanded = $state<Record<string, boolean>>({});
  // "My tags": the user's own tags (video_tags.py), above the site's groups.
  let myTagsOpen = $state(true);
  let tagView = $state(""); // the tag whose videos the grid lists
  let renaming = $state(false);
  let renameTo = $state("");
  const tagViewCount = $derived(
    tagState.all.find((x) => x.name.toLowerCase() === tagView.toLowerCase())?.count ?? 0,
  );

  let base = $state(""); // category, tag or search URL being listed
  let query = $state("");
  // The search shown in the grid, so later pages keep its ranking.
  let siteQuery = $state("");
  // Search From All (browse_nav.py): the compass toggles the mode; a search
  // made in it lists every active site's results, tagged with their site.
  let searchAllMode = $state(false);
  let allQuery = $state("");
  let failedSites = $state<string[]>([]);
  let settingsSection = $state("general");
  let page = $state(1);
  let jumpTo = $state("");
  let videos = $state<Video[]>([]);
  let selected = $state<Set<string>>(new Set());
  let loading = $state(false);
  let error = $state("");
  let toast = $state("");
  // Download queue status line (modern_ui/downloads_tab._refresh_downloads).
  let queueStatus = $state("");

  // Preview page: the open video and the ones it was reached from (Back).
  let previewStack = $state<VideoRef[]>([]);
  const previewVideo = $derived(previewStack.at(-1) ?? null);
  let savedUrls = $state<Set<string>>(new Set());

  // The preview stays mounted on other tabs; don't keep playing out of sight.
  $effect(() => {
    if (tab !== "browse") document.querySelector<HTMLVideoElement>(".preview video")?.pause();
  });

  let width = $state(1280);
  // ui_theme.browse_columns_for_width
  const columns = $derived(width >= 1500 ? 4 : width >= 980 ? 3 : width >= 480 ? 2 : 1);
  const currentSite = $derived(sites.find((s) => s.key === site));
  const categoryValue = $derived(categories.some((c) => c.url === base) ? base : "");

  // Answers to requests that a newer click has superseded are dropped.
  let generation = 0;

  onMount(async () => {
    try {
      await connect();
      await loadI18n();
      sites = await api.sites();
      boot = "ready";
      reloadSaved();
      reloadTags();
      checkForUpdates(); // quietly; a badge shows in the title bar
      if (sites.length) selectSite(sites[0].key);
    } catch (e) {
      bootError = String(e instanceof Error ? e.message : e);
      boot = "failed";
    }
  });

  async function run<T>(task: () => Promise<T>, apply: (v: T) => void) {
    const gen = ++generation;
    loading = true;
    error = "";
    try {
      const v = await task();
      if (gen === generation) apply(v);
    } catch (e) {
      if (gen === generation) error = String(e instanceof Error ? e.message : e);
    } finally {
      if (gen === generation) loading = false;
    }
  }

  function selectSite(key: string) {
    previewStack = [];
    tagView = "";
    allQuery = "";
    siteQuery = "";
    site = key;
    categories = [];
    groups = [];
    expanded = {};
    videos = [];
    selected = new Set();
    query = "";
    run(
      () => api.categories(key),
      (cats) => {
        categories = cats;
        if (cats.length) openListing(cats[0].url);
      },
    );
    api
      .sidebar(key)
      .then((r) => {
        if (site !== key) return;
        sidebarTitle = r.title;
        groups = r.groups;
      })
      .catch(() => {});
  }

  function openListing(url: string) {
    previewStack = [];
    tagView = "";
    allQuery = "";
    siteQuery = "";
    base = url;
    page = 1;
    loadPage();
  }

  function loadPage() {
    if (tagView) {
      const name = tagView;
      run(() => tagsApi.videos(name), showVideos);
      return;
    }
    if (allQuery) {
      const [q, p] = [allQuery, page];
      run(
        () => api.searchAll(q, p),
        (r) => {
          failedSites = r.failed;
          showVideos(r.videos);
        },
      );
      return;
    }
    const [s, b, p, q] = [site, base, page, siteQuery];
    run(() => api.page(s, b, p, q), showVideos);
  }

  function showVideos(v: Video[]) {
    videos = v;
    document.querySelector(".grid")?.scrollTo({ top: 0 });
  }

  function search(e?: Event) {
    e?.preventDefault();
    const q = query.trim();
    if (!q) return;
    previewStack = [];
    page = 1;
    selected = new Set();
    tagView = "";
    if (searchAllMode) {
      allQuery = q;
      siteQuery = "";
      base = "";
      failedSites = [];
      videos = [];
      loadPage();
      return;
    }
    allQuery = "";
    siteQuery = q;
    const s = site;
    run(
      () => api.search(s, q, 1),
      (r) => {
        base = r.base;
        showVideos(r.videos);
      },
    );
  }

  /** A tag of "My tags": every video carrying it, on one page. */
  function openTag(name: string) {
    previewStack = [];
    allQuery = "";
    siteQuery = "";
    base = "";
    tagView = name;
    renaming = false;
    page = 1;
    selected = new Set();
    videos = [];
    loadPage();
  }

  // A tag changed somewhere (editor, rename): the listed tag's videos may have too.
  $effect(() => {
    const v = tagState.version;
    untrack(() => {
      if (v && tagView && !renaming) loadPage();
    });
  });

  async function renameTag(e: Event) {
    e.preventDefault();
    const name = renameTo.replace(/\s+/g, " ").trim();
    if (!name || !tagView) return;
    try {
      const all = await tagsApi.rename(tagView, name);
      renaming = false;
      tagView = all.find((x) => x.name.toLowerCase() === name.toLowerCase())?.name ?? name;
      tagsChanged(all);
    } catch (err) {
      showToast(String(err instanceof Error ? err.message : err));
    }
  }

  async function deleteTag() {
    const name = tagView;
    if (!confirm(t("tag_delete_confirm", { name, n: tagViewCount }))) return;
    try {
      tagsChanged(await tagsApi.remove(name));
      const first = categories[0]?.url;
      if (first) openListing(first);
      else {
        tagView = "";
        videos = [];
      }
    } catch (err) {
      showToast(String(err instanceof Error ? err.message : err));
    }
  }

  function goto(p: number) {
    if (tagView) return;
    if (p < 1 || loading || (!base && !allQuery)) return;
    page = p;
    loadPage();
  }

  function jump(e: Event) {
    e.preventDefault();
    const n = parseInt(jumpTo, 10);
    if (n >= 1) goto(n);
    jumpTo = "";
  }

  function toggleSelect(url: string) {
    const next = new Set(selected);
    if (!next.delete(url)) next.add(url);
    selected = next;
  }

  function selectMenu(value: string) {
    if (value === "all") selected = new Set(videos.map((v) => v.url));
    if (value === "none") selected = new Set();
  }

  let toastTimer: ReturnType<typeof setTimeout>;
  function showToast(text: string) {
    toast = text;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (toast = ""), 2200);
  }

  function reloadSaved() {
    saved
      .urls()
      .then((urls) => (savedUrls = new Set(urls)))
      .catch(() => {});
  }

  /** Sources changed in Settings: refresh the site pills, keep the site if still on. */
  async function reloadSites() {
    try {
      sites = await api.sites();
      if (!sites.some((s) => s.key === site) && sites.length) selectSite(sites[0].key);
    } catch (e) {
      showToast(String(e instanceof Error ? e.message : e));
    }
  }

  async function reloadLanguage() {
    await loadI18n();
    const key = site;
    if (!key) return;
    api.categories(key).then((c) => site === key && (categories = c)).catch(() => {});
    api
      .sidebar(key)
      .then((r) => {
        if (site !== key) return;
        sidebarTitle = r.title;
        groups = r.groups;
      })
      .catch(() => {});
  }

  /** From Settings (saved videos, history): show the video's preview. */
  function previewFromSettings(v: VideoRef) {
    previewStack = [v];
    tab = "browse";
  }

  function cardRef(v: Video): VideoRef {
    return { url: v.url, title: v.title, thumbnail: v.thumbnail, duration: v.duration, site: v.site || site };
  }

  /** The compass: turning it off leaves a Search From All result. */
  function toggleSearchAll() {
    searchAllMode = !searchAllMode;
    if (!searchAllMode && allQuery) {
      allQuery = "";
      failedSites = [];
      const first = categories[0]?.url;
      if (first) openListing(first);
    }
  }

  function showUpdate() {
    settingsSection = "about";
    tab = "settings";
  }

  function openPreview(v: VideoRef) {
    if (previewVideo?.url === v.url) return;
    previewStack = [...previewStack, v];
  }

  async function toggleFavorite(v: VideoRef) {
    try {
      const on = await saved.toggle(v);
      const next = new Set(savedUrls);
      if (on) next.add(v.url);
      else next.delete(v.url);
      savedUrls = next;
      showToast(on ? t("video_saved_toast") : t("video_removed_toast"));
    } catch (e) {
      showToast(String(e instanceof Error ? e.message : e));
    }
  }

  async function queueOne(v: VideoRef, start: boolean) {
    try {
      const names = v.title ? { [v.url]: v.title } : {};
      const { added } = await downloads.add([v.url], names, start, prefs.dest);
      showToast(added ? (start ? t("queue_started_one") : t("queue_added_one")) : t("queue_already"));
    } catch (e) {
      showToast(String(e instanceof Error ? e.message : e));
    }
  }

  /** Add to Queue (start = false) or Download Selected (start = true). */
  async function queueSelected(start: boolean) {
    if (!selected.size) return showToast(t("select_videos_first"));
    const urls = [...selected];
    const names = Object.fromEntries(
      videos.filter((v) => selected.has(v.url)).map((v) => [v.url, v.title]),
    );
    try {
      const { added } = await downloads.add(urls, names, start, prefs.dest);
      selected = new Set();
      showToast(start ? t("queue_started_n", { n: added }) : t("queue_added_n", { n: added }));
    } catch (e) {
      showToast(String(e instanceof Error ? e.message : e));
    }
  }
</script>

<svelte:window bind:innerWidth={width} />

<div class="shell">
  <TitleBar
    bind:tab
    onhome={() => (tab = "browse")}
    onrefresh={() => (base || allQuery || tagView) && loadPage()}
    onupdate={showUpdate}
  />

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
      <DownloadsTab onstatus={(t) => (queueStatus = t)} />
      <footer><span class="status">{queueStatus || t("status_ready")}</span></footer>
    </div>

    {#if tab === "settings"}
      <div class="view">
        <SettingsTab
          bind:section={settingsSection}
          onopenvideo={previewFromSettings}
          onsiteschange={reloadSites}
          onsavedchange={reloadSaved}
          onlangchange={reloadLanguage}
        />
      </div>
    {/if}

    <div class="view" class:hidden={tab !== "browse"}>
    <div class="toolbar">
      <div class="sites">
        {#each sites as s (s.key)}
          <button class:active={s.key === site} onclick={() => s.key !== site && selectSite(s.key)}>
            {s.key}
          </button>
        {/each}
      </div>

      <div class="dropdown category">
        <select value={categoryValue} onchange={(e) => openListing(e.currentTarget.value)}>
          {#if !categoryValue}<option value="" disabled hidden>—</option>{/if}
          {#each categories as c (c.url)}
            <option value={c.url}>{c.name}</option>
          {/each}
        </select>
      </div>

      <form class="search" onsubmit={search}>
        <input
          placeholder={t("search_placeholder")}
          bind:value={query}
          disabled={!currentSite?.search && !searchAllMode}
        />
        <button
          type="button"
          class="compass"
          class:on={searchAllMode}
          onclick={toggleSearchAll}
          title={searchAllMode ? t("search_all_tip_on") : t("search_all_tip_off")}
          aria-pressed={searchAllMode}
        >
          <img src={icon(searchAllMode ? "icon_compass_on" : "icon_compass")} alt="" />
        </button>
        <button type="submit" title={t("search_btn")}><img src="/icons/icon_search.png" alt="" /></button>
      </form>

      <div class="dropdown select-all">
        <select
          value=""
          onchange={(e) => {
            selectMenu(e.currentTarget.value);
            e.currentTarget.value = "";
          }}
        >
          <option value="" disabled hidden>{t("select_all_btn")}</option>
          <option value="all">{t("select_all_btn")}</option>
          <option value="none">{t("unselect_all_btn")}</option>
        </select>
      </div>

      <button class="btn" onclick={() => queueSelected(false)}>{t("add_to_queue")}</button>
      <button class="btn primary" onclick={() => queueSelected(true)}>{t("download_selected")}</button>
    </div>

    {#if previewVideo}
      <PreviewView
        video={previewVideo}
        saved={savedUrls.has(previewVideo.url)}
        pool={videos.map(cardRef)}
        browseSite={site}
        allSites={!!allQuery}
        onback={() => (previewStack = previewStack.slice(0, -1))}
        onopen={openPreview}
        onfavorite={toggleFavorite}
        onqueue={queueOne}
      />
    {/if}
    <div class="body" class:hidden={!!previewVideo}>
      <aside>
        <button class="group mytags" class:open={myTagsOpen} onclick={() => (myTagsOpen = !myTagsOpen)}>
          <span class="arrow">{myTagsOpen ? "▾" : "▸"}</span>{t("my_tags")} ({tagState.all.length})
        </button>
        {#if myTagsOpen}
          {#each tagState.all as x (x.name)}
            <button class="tag" class:active={x.name === tagView} onclick={() => openTag(x.name)}>
              #&nbsp;{x.name} <span class="count">{x.count}</span>
            </button>
          {:else}
            <p class="hint">{t("tags_sidebar_empty")}</p>
          {/each}
        {/if}
        <h3><img src={icon("icon_tag_accent")} alt="" />{sidebarTitle || t("sidebar_title")}</h3>
        {#each groups as g (g.name)}
          {@const open = !!expanded[g.name]}
          <button
            class="group"
            class:open
            onclick={() => (expanded = { ...expanded, [g.name]: !open })}
          >
            <span class="arrow">{open ? "▾" : "▸"}</span>{g.name} ({g.items.length})
          </button>
          {#if open}
            {#each g.items as it (it.url)}
              <button class="tag" class:active={it.url === base} onclick={() => openListing(it.url)}>
                •&nbsp;&nbsp;{it.name}
              </button>
            {/each}
          {/if}
        {/each}
      </aside>

      <main class="grid" style:--cols={columns}>
        {#if tagView}
          <div class="heading">
            {#if renaming}
              <form class="rename" onsubmit={renameTag}>
                <!-- svelte-ignore a11y_autofocus -->
                <input bind:value={renameTo} maxlength="40" autofocus aria-label={t("tag_rename_prompt", { name: tagView })}
                  onkeydown={(e) => e.key === "Escape" && (renaming = false)} />
                <button type="submit" class="btn primary">{t("done_btn")}</button>
              </form>
            {:else}
              <h2>#{tagView}</h2>
              <span class="failed">{t("tag_videos_n", { n: tagViewCount })}</span>
              <button class="btn small" onclick={() => ((renameTo = tagView), (renaming = true))}>{t("tag_rename")}</button>
              <button class="btn small" onclick={deleteTag}>{t("tag_delete")}</button>
            {/if}
          </div>
        {/if}
        {#if allQuery}
          <div class="heading">
            <h2>{t("search_all_title")}: {allQuery}</h2>
            {#if failedSites.length}
              <span class="failed">{t("search_all_failed", { sites: failedSites.join(", ") })}</span>
            {/if}
          </div>
        {/if}
        {#if loading && videos.length === 0}
          <div class="msg"><div class="spinner"></div></div>
        {:else if error}
          <p class="msg error">{error}</p>
        {:else if !loading && videos.length === 0 && (base || allQuery || tagView)}
          <p class="msg">{t("no_results")}</p>
        {/if}
        {#each videos as v (v.url)}
          <VideoCard
            video={v}
            selected={selected.has(v.url)}
            onselect={() => toggleSelect(v.url)}
            saved={savedUrls.has(v.url)}
            onpreview={() => openPreview(cardRef(v))}
            onfavorite={() => toggleFavorite(cardRef(v))}
            ontag={() => editTags(cardRef(v))}
          />
        {/each}
        {#if loading && videos.length}<div class="veil"></div>{/if}
      </main>
    </div>

    <footer class:hidden={!!previewVideo}>
      <span class="status">{selected.size ? t("n_selected", { n: selected.size }) : loading ? t("loading_browse") : queueStatus || t("status_ready")}</span>
      <nav>
        <button onclick={() => goto(1)} disabled={page <= 1 || loading}>{t("first_page")}</button>
        <button onclick={() => goto(page - 1)} disabled={page <= 1 || loading}>{t("prev_page")}</button>
        <span class="page">{t("page_n", { n: page })}</span>
        <button class="next" onclick={() => goto(page + 1)} disabled={loading || videos.length === 0 || !!tagView}>
          {t("next_page")}
        </button>
        <form onsubmit={jump}>
          <input bind:value={jumpTo} inputmode="numeric" aria-label={t("page_n", { n: "" }).trim()} />
          <button type="submit">{t("go_btn")}</button>
        </form>
      </nav>
    </footer>
    </div>
  {/if}

  {#if tagState.editing}
    {#key tagState.editing.url}
      <TagEditor video={tagState.editing} onclose={() => (tagState.editing = null)} />
    {/key}
  {/if}

  {#if toast}<div class="toast">{toast}</div>{/if}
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
  .view.hidden,
  .body.hidden,
  footer.hidden {
    display: none;
  }

  /* ── toolbar ─────────────────────────────────────────────── */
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
  .search img {
    width: 18px;
    height: 18px;
  }

  .btn {
    height: 38px;
    padding: 0 16px;
    white-space: nowrap;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    font-size: 13px;
  }
  .btn:hover {
    background: var(--bg-card-hover);
  }
  .btn.primary {
    border-color: var(--accent);
    color: var(--accent);
  }
  .btn.primary:hover {
    background: var(--accent-dim);
  }

  /* ── body: sidebar + grid ───────────────────────────────── */
  .body {
    flex: 1;
    min-height: 0;
    display: flex;
  }
  aside {
    width: 190px;
    flex-shrink: 0;
    overflow-y: auto;
    padding: 6px 6px 12px;
  }
  aside h3 {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 6px 8px 14px;
    font-size: 15px;
    color: var(--accent);
  }
  aside h3 img {
    width: 18px;
    height: 18px;
  }
  .group,
  .tag {
    display: block;
    width: 100%;
    text-align: left;
    background: none;
    border: 1px solid transparent;
    border-radius: var(--control-radius);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .group {
    height: 32px;
    margin: 2px 0;
    padding: 0 8px;
    font-size: 13px;
  }
  .group .arrow {
    display: inline-block;
    width: 14px;
    font-size: 9px;
    color: var(--text-2);
  }
  .group:hover {
    background: var(--bg-card-hover);
  }
  .group.open {
    background: var(--bg-card);
    border-color: var(--border);
    color: var(--accent);
    font-weight: 700;
  }
  .tag {
    height: 26px;
    padding: 0 10px 0 18px;
    font-size: 12px;
    color: var(--text-2);
    border-radius: 6px;
  }
  .tag:hover {
    background: var(--accent-dim);
  }
  .tag.active {
    color: var(--accent);
    font-weight: 700;
  }
  .group.mytags {
    color: var(--accent);
    font-weight: 700;
  }
  .tag .count {
    float: right;
    color: var(--text-dim);
    font-weight: 400;
  }
  .hint {
    margin: 2px 10px 10px 18px;
    font-size: 11px;
    line-height: 1.4;
    color: var(--text-dim);
    white-space: normal;
  }

  .grid {
    flex: 1;
    min-width: 0;
    position: relative;
    overflow-y: auto;
    padding: 4px 14px 16px 6px;
    display: grid;
    grid-template-columns: repeat(var(--cols), minmax(0, 1fr));
    gap: 16px;
    align-content: start;
  }
  .heading {
    grid-column: 1 / -1;
    display: flex;
    align-items: baseline;
    gap: 14px;
    margin: 2px 2px -4px;
  }
  .heading h2 {
    margin: 0;
    font-size: 16px;
    color: var(--accent);
  }
  .failed {
    font-size: 12px;
    color: var(--text-dim);
  }
  .btn.small {
    height: 28px;
    padding: 0 12px;
    font-size: 12px;
    align-self: center;
  }
  .heading .btn.small:first-of-type {
    margin-left: auto;
  }
  .rename {
    display: flex;
    gap: 8px;
    width: 100%;
    max-width: 420px;
  }
  .rename input {
    flex: 1;
    min-width: 0;
    height: 34px;
    padding: 0 10px;
    background: var(--bg-input);
    border: 1px solid var(--accent);
    border-radius: var(--control-radius);
    outline: none;
  }
  .search .compass.on {
    background: var(--accent-dim);
  }
  .veil {
    position: fixed;
    inset: 0;
    background: color-mix(in srgb, var(--bg) 35%, transparent);
    pointer-events: none;
  }
  .msg {
    grid-column: 1 / -1;
    display: flex;
    justify-content: center;
    margin-top: 120px;
    color: var(--text-2);
  }
  .msg.error {
    color: var(--accent);
  }

  /* ── footer ──────────────────────────────────────────────── */
  footer {
    height: 38px;
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 16px;
    background: var(--bg-header);
    border-top: 1px solid var(--border);
  }
  .status {
    font: 12px var(--mono);
    color: var(--text-2);
  }
  footer nav,
  footer form {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  footer button {
    background: none;
    border: none;
    padding: 4px 8px;
    color: var(--text-2);
    font-size: 13px;
  }
  footer button:hover:not(:disabled) {
    color: var(--text);
  }
  footer button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  footer .page {
    padding: 0 10px;
    font-weight: 700;
  }
  footer .next {
    color: var(--accent);
  }
  footer form {
    margin-left: 14px;
  }
  footer input {
    width: 48px;
    height: 24px;
    text-align: center;
    background: var(--bg-input);
    border: none;
    border-bottom: 2px solid var(--accent);
    outline: none;
  }

  /* ── misc ────────────────────────────────────────────────── */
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
  .spinner {
    width: 28px;
    height: 28px;
    border: 3px solid var(--border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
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
