// State and actions of the Browse tab: the site, its categories and sidebar,
// what the grid lists (a category, a search, Search From All, or one of the
// user's tags), paging, selection and the preview stack. The toolbar,
// sidebar, grid and pager components read and call this one object.
import {
  api,
  downloads,
  saved,
  tags as tagsApi,
  type Category,
  type SidebarGroup,
  type Site,
  type Video,
  type VideoRef,
} from "$lib/api";
import { errorText } from "$lib/errors";
import { t } from "$lib/i18n.svelte";
import { prefs } from "$lib/prefs.svelte";
import { tagsChanged, tagState } from "$lib/tags.svelte";
import { showToast } from "$lib/toast.svelte";

class Browse {
  sites = $state<Site[]>([]);
  site = $state("");
  categories = $state<Category[]>([]);
  sidebarTitle = $state("");
  groups = $state<SidebarGroup[]>([]);
  expanded = $state<Record<string, boolean>>({});
  myTagsOpen = $state(true);

  base = $state(""); // category, tag or search URL being listed
  query = $state(""); // the search box
  siteQuery = $state(""); // the search shown in the grid, so later pages keep its ranking
  // Search From All (browse_nav.py): the compass toggles the mode; a search
  // made in it lists every active site's results, tagged with their site.
  searchAllMode = $state(false);
  allQuery = $state("");
  failedSites = $state<string[]>([]);
  tagView = $state(""); // one of the user's tags, whose videos the grid lists
  renaming = $state(false);

  page = $state(1);
  videos = $state<Video[]>([]);
  selected = $state<Set<string>>(new Set());
  loading = $state(false);
  error = $state("");

  // Preview page: the open video and the ones it was reached from (Back).
  previewStack = $state<VideoRef[]>([]);
  savedUrls = $state<Set<string>>(new Set());

  previewVideo = $derived(this.previewStack.at(-1) ?? null);
  currentSite = $derived(this.sites.find((s) => s.key === this.site));
  categoryValue = $derived(this.categories.some((c) => c.url === this.base) ? this.base : "");
  tagViewCount = $derived(
    tagState.all.find((x) => x.name.toLowerCase() === this.tagView.toLowerCase())?.count ?? 0,
  );
  /** Something is listed, so Refresh and "no results" apply. */
  listing = $derived(!!(this.base || this.allQuery || this.tagView));

  // Answers to requests that a newer click has superseded are dropped.
  #generation = 0;

  async #run<T>(task: () => Promise<T>, apply: (v: T) => void) {
    const gen = ++this.#generation;
    this.loading = true;
    this.error = "";
    try {
      const v = await task();
      if (gen === this.#generation) apply(v);
    } catch (e) {
      if (gen === this.#generation) this.error = errorText(e);
    } finally {
      if (gen === this.#generation) this.loading = false;
    }
  }

  #showVideos(v: Video[]) {
    this.videos = v;
    document.querySelector(".grid")?.scrollTo({ top: 0 });
  }

  /** Leave whatever the grid listed (search, Search From All, a tag). */
  #leaveListing() {
    this.previewStack = [];
    this.allQuery = "";
    this.siteQuery = "";
    this.tagView = "";
  }

  async start() {
    this.sites = await api.sites();
    this.reloadSaved();
    if (this.sites.length) this.selectSite(this.sites[0].key);
  }

  selectSite(key: string) {
    this.#leaveListing();
    this.site = key;
    this.categories = [];
    this.groups = [];
    this.expanded = {};
    this.videos = [];
    this.selected = new Set();
    this.query = "";
    // The category list is kept even if a search started meanwhile; only
    // opening the first category gives way to it.
    const gen = ++this.#generation;
    this.loading = true;
    this.error = "";
    api
      .categories(key)
      .then((cats) => {
        if (this.site !== key) return;
        this.categories = cats;
        if (gen !== this.#generation) return;
        if (cats.length) this.openListing(cats[0].url);
        else this.loading = false;
      })
      .catch((e) => {
        if (gen !== this.#generation) return;
        this.error = errorText(e);
        this.loading = false;
      });
    this.#loadSidebar(key);
  }

  #loadSidebar(key: string) {
    api
      .sidebar(key)
      .then((r) => {
        if (this.site !== key) return;
        this.sidebarTitle = r.title;
        this.groups = r.groups;
      })
      .catch(() => {});
  }

  openListing(url: string) {
    this.#leaveListing();
    this.base = url;
    this.page = 1;
    this.loadPage();
  }

  openFirstCategory() {
    const first = this.categories[0]?.url;
    if (first) this.openListing(first);
  }

  loadPage() {
    if (this.tagView) {
      const name = this.tagView;
      this.#run(() => tagsApi.videos(name), (v) => this.#showVideos(v));
      return;
    }
    if (this.allQuery) {
      const [q, p] = [this.allQuery, this.page];
      this.#run(
        () => api.searchAll(q, p),
        (r) => {
          this.failedSites = r.failed;
          this.#showVideos(r.videos);
        },
      );
      return;
    }
    const [s, b, p, q] = [this.site, this.base, this.page, this.siteQuery];
    this.#run(() => api.page(s, b, p, q), (v) => this.#showVideos(v));
  }

  refresh() {
    if (this.listing) this.loadPage();
  }

  search() {
    const q = this.query.trim();
    if (!q) return;
    this.#leaveListing();
    this.page = 1;
    this.selected = new Set();
    if (this.searchAllMode) {
      this.allQuery = q;
      this.base = "";
      this.failedSites = [];
      this.videos = [];
      this.loadPage();
      return;
    }
    this.siteQuery = q;
    const s = this.site;
    this.#run(
      () => api.search(s, q, 1),
      (r) => {
        this.base = r.base;
        this.#showVideos(r.videos);
      },
    );
  }

  /** The compass: turning it off leaves a Search From All result. */
  toggleSearchAll() {
    this.searchAllMode = !this.searchAllMode;
    if (!this.searchAllMode && this.allQuery) {
      this.allQuery = "";
      this.failedSites = [];
      this.openFirstCategory();
    }
  }

  goto(p: number) {
    if (this.tagView || p < 1 || this.loading || (!this.base && !this.allQuery)) return;
    this.page = p;
    this.loadPage();
  }

  // ── the user's tags ─────────────────────────────────────────────
  /** A tag of "My tags": every video carrying it, on one page. */
  openTag(name: string) {
    this.#leaveListing();
    this.base = "";
    this.tagView = name;
    this.renaming = false;
    this.page = 1;
    this.selected = new Set();
    this.videos = [];
    this.loadPage();
  }

  async renameTag(to: string) {
    const name = to.replace(/\s+/g, " ").trim();
    if (!name || !this.tagView) return;
    try {
      const all = await tagsApi.rename(this.tagView, name);
      this.renaming = false;
      this.tagView = all.find((x) => x.name.toLowerCase() === name.toLowerCase())?.name ?? name;
      tagsChanged(all);
    } catch (e) {
      showToast(errorText(e));
    }
  }

  async deleteTag() {
    const name = this.tagView;
    if (!confirm(t("tag_delete_confirm", { name, n: this.tagViewCount }))) return;
    try {
      tagsChanged(await tagsApi.remove(name));
      if (this.categories.length) this.openFirstCategory();
      else {
        this.tagView = "";
        this.videos = [];
      }
    } catch (e) {
      showToast(errorText(e));
    }
  }

  // ── selection, saving, queueing ─────────────────────────────────
  toggleSelect(url: string) {
    const next = new Set(this.selected);
    if (!next.delete(url)) next.add(url);
    this.selected = next;
  }

  selectMenu(value: string) {
    if (value === "all") this.selected = new Set(this.videos.map((v) => v.url));
    if (value === "none") this.selected = new Set();
  }

  cardRef(v: Video): VideoRef {
    return { url: v.url, title: v.title, thumbnail: v.thumbnail, duration: v.duration, site: v.site || this.site };
  }

  reloadSaved() {
    saved
      .urls()
      .then((urls) => (this.savedUrls = new Set(urls)))
      .catch(() => {});
  }

  async toggleFavorite(v: VideoRef) {
    try {
      const on = await saved.toggle(v);
      const next = new Set(this.savedUrls);
      if (on) next.add(v.url);
      else next.delete(v.url);
      this.savedUrls = next;
      showToast(on ? t("video_saved_toast") : t("video_removed_toast"));
    } catch (e) {
      showToast(errorText(e));
    }
  }

  async queueOne(v: VideoRef, start: boolean) {
    try {
      const names = v.title ? { [v.url]: v.title } : {};
      const { added } = await downloads.add([v.url], names, start, prefs.dest);
      showToast(added ? (start ? t("queue_started_one") : t("queue_added_one")) : t("queue_already"));
    } catch (e) {
      showToast(errorText(e));
    }
  }

  /** Add to Queue (start = false) or Download Selected (start = true). */
  async queueSelected(start: boolean) {
    if (!this.selected.size) return showToast(t("select_videos_first"));
    const urls = [...this.selected];
    const names = Object.fromEntries(
      this.videos.filter((v) => this.selected.has(v.url)).map((v) => [v.url, v.title]),
    );
    try {
      const { added } = await downloads.add(urls, names, start, prefs.dest);
      this.selected = new Set();
      showToast(start ? t("queue_started_n", { n: added }) : t("queue_added_n", { n: added }));
    } catch (e) {
      showToast(errorText(e));
    }
  }

  // ── preview ─────────────────────────────────────────────────────
  openPreview(v: VideoRef) {
    if (this.previewVideo?.url === v.url) return;
    this.previewStack = [...this.previewStack, v];
  }

  back() {
    this.previewStack = this.previewStack.slice(0, -1);
  }

  // ── changes made in Settings ───────────────────────────────────
  /** Sources changed: refresh the site pills, keep the site if still on. */
  async reloadSites() {
    try {
      this.sites = await api.sites();
      if (!this.sites.some((s) => s.key === this.site) && this.sites.length) this.selectSite(this.sites[0].key);
    } catch (e) {
      showToast(errorText(e));
    }
  }

  /** Language changed: the category names and sidebar come in it. */
  reloadLanguage() {
    const key = this.site;
    if (!key) return;
    api
      .categories(key)
      .then((c) => this.site === key && (this.categories = c))
      .catch(() => {});
    this.#loadSidebar(key);
  }
}

export const browse = new Browse();
