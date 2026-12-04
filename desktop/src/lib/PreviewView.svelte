<script lang="ts">
  // Preview page, as modern_ui/preview.py: player, title, chips and actions,
  // the Info card, and Related Videos on the right.
  import {
    api,
    preview,
    tags as tagsApi,
    type PreviewDetails,
    type PreviewSource,
    type RelatedVideo,
    type SeriesVideo,
    type VideoRef,
  } from "$lib/api";
  import Player from "$lib/Player.svelte";
  import { t } from "$lib/i18n.svelte";
  import { icon } from "$lib/theme.svelte";
  import { editTags, tagState } from "$lib/tags.svelte";

  let {
    video,
    saved,
    pool = [],
    browseSite = "",
    allSites = false,
    onback,
    onopen,
    onfavorite,
    onqueue,
  }: {
    video: VideoRef;
    saved: boolean;
    /** Videos of the grid the preview was opened from: more related candidates. */
    pool?: VideoRef[];
    /** Site being browsed: "more from" candidates stay on it... */
    browseSite?: string;
    /** ...unless the grid is a Search From All result. */
    allSites?: boolean;
    onback: () => void;
    onopen: (v: VideoRef) => void;
    onfavorite: (v: VideoRef) => void;
    onqueue: (v: VideoRef, start: boolean) => void;
  } = $props();

  let source = $state<PreviewSource | null>(null);
  let details = $state<PreviewDetails | null>(null);
  let loadError = $state("");
  let copied = $state("");
  // The user's own tags on this video, refreshed when any tag changes.
  let myTags = $state<string[]>([]);
  $effect(() => {
    const url = video.url;
    void tagState.version;
    tagsApi
      .of(url)
      .then((list) => url === video.url && (myTags = list))
      .catch(() => {});
  });

  // "More from this category" / "More from this series"; null while loading.
  let category = $state<RelatedVideo[] | null>(null);
  let series = $state<SeriesVideo[] | null>(null);

  // Reload whenever another video is opened; drop answers for older ones.
  $effect(() => {
    const v = video;
    source = null;
    details = null;
    category = null;
    series = null;
    loadError = "";
    preview
      .open(v)
      .then((s) => v === video && (source = s))
      .catch((e) => v === video && (loadError = String(e instanceof Error ? e.message : e)));
    preview
      .details(v)
      .then((d) => {
        if (v !== video) return;
        details = d;
        loadMore(v, d);
      })
      .catch(() => {
        if (v !== video) return;
        category = [];
        series = [];
      });
  });

  /** Both sections use the related videos and the grid as candidates. */
  function loadMore(v: VideoRef, d: PreviewDetails) {
    const body = {
      video: { ...v, title: v.title || d.code },
      site: v.site || browseSite,
      pool: [...d.related.map(related), ...pool],
      tags: d.tags,
      all_sites: allSites,
    };
    preview
      .category(body)
      .then((c) => v === video && (category = c))
      .catch(() => v === video && (category = []));
    preview
      .series(body)
      .then((s) => v === video && (series = s))
      .catch(() => v === video && (series = []));
  }

  const RELATED_SHOWN = 10;
  const CODE_RE = /([a-z]{2,6}-\d{3,5})/i;
  const codeOf = (v: VideoRef) => (CODE_RE.exec(`${v.title ?? ""} ${v.url}`)?.[1] ?? "").toUpperCase();

  // modern_ui/preview.py: site results first, then the current grid; skip the
  // open video and copies of the same code from other sites.
  const relatedList = $derived.by(() => {
    if (!details) return [];
    const own = codeOf({ ...video, title: details.code || video.title });
    // The category row's videos are not repeated here (preview.py).
    const seen = new Set([video.url, ...(category ?? []).map((c) => c.url)]);
    const out: VideoRef[] = [];
    for (const v of [...details.related.map(related), ...pool]) {
      if (seen.has(v.url) || (own && codeOf(v) === own)) continue;
      seen.add(v.url);
      out.push(v);
      if (out.length >= RELATED_SHOWN) break;
    }
    return out;
  });

  const title = $derived(source?.title || video.title || video.url);
  const duration = $derived(source?.duration || video.duration || "");
  const site = $derived(source?.site || video.site || "");

  async function copy(text: string) {
    await navigator.clipboard.writeText(text);
    copied = text;
    setTimeout(() => copied === text && (copied = ""), 1500);
  }

  function rows(d: PreviewDetails | null) {
    const list = (v: string[] | undefined) => (v && v.length ? v : null);
    return [
      [t("preview_actor"), list(d?.actor)],
      [t("preview_actress"), list(d?.actress)],
      [t("preview_director"), list(d?.director)],
      [t("preview_studio"), list(d?.studio) ?? (site ? [site] : null)],
      [t("preview_tags"), list(d?.tags)],
      [t("preview_release_date"), d?.release_date ? [d.release_date] : null],
    ] as [string, string[] | null][];
  }

  function related(r: RelatedVideo): VideoRef {
    return { url: r.url, title: r.title, thumbnail: r.thumbnail, duration: r.duration, site: r.site };
  }
</script>

<div class="preview">
  <section class="main">
    {#if loadError}
      <div class="stage message error">{loadError}</div>
    {:else if !source}
      <div class="stage message">
        {#if video.thumbnail}<img src={api.thumbUrl(video.thumbnail)} alt="" />{/if}
        <div class="spinner"></div>
      </div>
    {:else if source.stream}
      <Player src={source.stream} kind={source.kind} poster={api.thumbUrl(source.thumbnail)} />
    {:else}
      <div class="stage message error">{source.error || t("preview_no_source")}</div>
    {/if}

    <h1>{title}</h1>

    <div class="meta">
      {#if site}<span class="chip site">{site}</span>{/if}
      {#if source?.kind}<span class="chip">{source.kind.toUpperCase()}</span>{/if}
      {#if duration}<span class="chip">{duration}</span>{/if}
      {#each myTags as name (name)}
        <button class="chip mytag" onclick={() => editTags({ ...video, title })}>#{name}</button>
      {/each}
      <div class="actions">
        <button class="heart" class:on={saved} onclick={() => onfavorite({ ...video, title })} aria-label={t("card_save_tip")} title={t("card_save_tip")}>
          {#if saved}<img src={icon("icon_heart_filled")} alt="" />{:else}<img class="mono-icon" src="/icons/icon_heart_white.png" alt="" />{/if}
        </button>
        <button class="heart" onclick={() => editTags({ ...video, title })} aria-label={t("tags_btn_tip")} title={t("tags_btn_tip")}>
          <img src={icon("icon_tag_accent")} alt="" />
        </button>
        <button onclick={() => onqueue({ ...video, title }, false)}><span class="plus">+</span> {t("add_to_queue")}</button>
        <button onclick={() => onqueue({ ...video, title }, true)}>
          <img src={icon("icon_download")} alt="" /> {t("download_btn")}
        </button>
      </div>
    </div>

    <div class="info">
      <h2>{t("preview_info")}</h2>
      {#each rows(details) as [label, values], i (i)}
        <div class="row">
          <span class="label">{label}:</span>
          <span class="values">
            {#if values}
              {#each values as value (value)}<span>{value}</span>{/each}
            {:else if !details}
              <span class="dim">…</span>
            {:else}
              <span>N/A</span>
            {/if}
          </span>
        </div>
      {/each}
      <div class="row">
        <span class="label">{t("preview_duration")}:</span><span class="values"><span>{duration || "N/A"}</span></span>
      </div>
      <div class="row">
        <span class="label">{t("preview_format")}:</span>
        <span class="values"><span>{(source?.kind || "hls").toUpperCase()}</span></span>
      </div>
      <div class="row">
        <span class="label">{t("preview_page_url")}:</span>
        <span class="values mono">{video.url}</span>
        <button class="copy" onclick={() => copy(video.url)}>{copied === video.url ? t("copied") : t("copy_btn")}</button>
      </div>
      {#if source?.media_url}
        <div class="row">
          <span class="label">{t("preview_media_stream")}:</span>
          <span class="values mono">{source.media_url}</span>
          <button class="copy" onclick={() => copy(source!.media_url)}>
            {copied === source.media_url ? t("copied") : t("copy_btn")}
          </button>
        </div>
      {/if}
      {#if details?.actress_photos.length}
        <div class="photos">
          {#each details.actress_photos as photo (photo)}
            <img src={api.thumbUrl(photo)} alt="" loading="lazy" />
          {/each}
        </div>
      {/if}
    </div>

    {#if category === null || category.length}
      <h2 class="more">{t("preview_more_from_category")}</h2>
      {#if category === null}
        <div class="spinner small left"></div>
      {:else}
        <div class="more-grid">
          {#each category as c (c.url)}{@render moreCard(c, "")}{/each}
        </div>
      {/if}
    {/if}

    {#if series && series.length > 1}
      <h2 class="more">
        {t("preview_more_from_series")} <small>{t("series_parts", { n: series.length })}</small>
      </h2>
      <div class="more-grid">
        {#each series as s (s.url)}{@render moreCard(s, s.part_label)}{/each}
      </div>
    {/if}
  </section>

  <aside>
    <button class="back" onclick={onback}><span>←</span> {t("preview_related")}</button>
    {#if !details}
      <div class="spinner small"></div>
    {:else if relatedList.length === 0}
      <p class="dim">{t("preview_no_related")}</p>
    {/if}
    {#each relatedList as r (r.url)}
      <button class="rel" onclick={() => onopen(r)}>
        <div class="cover">
          {#if r.thumbnail}<img src={api.thumbUrl(r.thumbnail)} alt="" loading="lazy" />{/if}
          {#if r.duration}<span class="dur">{r.duration}</span>{/if}
        </div>
        <span class="rtitle">{r.title}</span>
        {#if r.site}<span class="chip small">{r.site}</span>{/if}
      </button>
    {/each}
  </aside>
</div>

{#snippet moreCard(v: RelatedVideo, part: string)}
  {@const current = v.url === video.url}
  <button class="more-card" class:current onclick={() => !current && onopen(related(v))}>
    <div class="cover">
      {#if v.thumbnail}<img src={api.thumbUrl(v.thumbnail)} alt="" loading="lazy" />{/if}
      {#if part}<span class="part">{part}</span>{/if}
      {#if v.duration}<span class="dur">{v.duration}</span>{/if}
    </div>
    <span class="rtitle">{v.title}</span>
    {#if v.site && allSites}<span class="chip small">{v.site}</span>{/if}
  </button>
{/snippet}

<style>
  .preview {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: minmax(0, 1fr) clamp(260px, 26%, 420px);
    gap: 18px;
    padding: 4px 12px 0;
  }
  .main,
  aside {
    overflow-y: auto;
    min-height: 0;
    padding-bottom: 16px;
  }

  .stage {
    aspect-ratio: 16 / 9;
    background: #000;
    border-radius: 6px;
    position: relative;
    display: grid;
    place-items: center;
    overflow: hidden;
  }
  .stage img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: contain;
    opacity: 0.35;
  }
  .stage.error {
    color: var(--accent);
    padding: 20px;
    text-align: center;
  }

  h1 {
    margin: 14px 0 10px;
    font-size: 20px;
    line-height: 1.35;
    user-select: text;
  }
  .meta {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .chip {
    padding: 4px 10px;
    border: 1px solid var(--border);
    border-radius: 4px;
    background: var(--bg-card);
    font-size: 13px;
  }
  .chip.site {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  .chip.small {
    padding: 1px 8px;
    font-size: 12px;
    color: var(--text-2);
  }
  .actions {
    margin-left: auto;
    display: flex;
    gap: 8px;
  }
  .actions button {
    height: 38px;
    padding: 0 16px;
    display: flex;
    align-items: center;
    gap: 8px;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    font-size: 13px;
  }
  .actions button:hover {
    background: var(--bg-card-hover);
  }
  .actions img {
    width: 16px;
    height: 16px;
  }
  .actions .heart {
    padding: 0 12px;
  }
  .chip.mytag {
    cursor: pointer;
    border-color: var(--accent);
    color: var(--accent);
    background: transparent;
  }
  .actions .heart.on {
    border-color: var(--accent);
  }
  .plus {
    font-size: 18px;
    line-height: 1;
  }

  .info {
    margin-top: 16px;
    padding: 16px 22px 20px;
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
  }
  .info h2 {
    margin: 0 0 14px;
    font-size: 17px;
    color: var(--accent);
  }
  .row {
    display: flex;
    align-items: baseline;
    gap: 12px;
    padding: 9px 0;
  }
  .label {
    width: 120px;
    flex-shrink: 0;
    color: var(--text-2);
  }
  .values {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 4px 14px;
    user-select: text;
  }
  .values.mono {
    display: block;
    font: 12px var(--mono);
    word-break: break-all;
  }
  .copy {
    flex-shrink: 0;
    height: 28px;
    padding: 0 14px;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: 6px;
    font-size: 12px;
  }
  .copy:hover {
    background: var(--bg-card-hover);
  }
  .photos {
    display: flex;
    gap: 14px;
    margin-top: 16px;
  }
  .photos img {
    width: 96px;
    height: 96px;
    border-radius: 50%;
    object-fit: cover;
  }
  .dim {
    color: var(--text-dim);
  }

  aside .back {
    display: flex;
    align-items: center;
    gap: 12px;
    margin: 2px 0 12px;
    padding: 4px 6px;
    background: none;
    border: none;
    font-size: 17px;
    font-weight: 700;
  }
  aside .back span {
    font-size: 20px;
  }
  .rel {
    display: flex;
    flex-direction: column;
    gap: 6px;
    width: 100%;
    margin-bottom: 14px;
    padding: 8px;
    text-align: left;
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
  }
  .rel:hover {
    border-color: var(--border-hover);
  }
  .rel .cover {
    position: relative;
    aspect-ratio: 16 / 9;
    background: #000;
    border-radius: 6px;
    overflow: hidden;
  }
  .rel .cover img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }
  .dur {
    position: absolute;
    right: 6px;
    bottom: 6px;
    padding: 3px 7px;
    background: rgba(0, 0, 0, 0.85);
    border-radius: 4px;
    font: 700 11px var(--mono);
    color: #fff;
  }
  .rtitle {
    line-height: 1.35;
    display: -webkit-box;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .spinner {
    width: 32px;
    height: 32px;
    border: 3px solid var(--border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  .spinner.small {
    width: 22px;
    height: 22px;
    margin: 20px auto;
  }
  .spinner.left {
    margin: 10px 4px;
  }

  /* "More from this category / series" rows (preview.py: three columns). */
  h2.more {
    margin: 22px 0 10px;
    font-size: 15px;
  }
  h2.more small {
    margin-left: 6px;
    font-size: 12px;
    color: var(--text-dim);
  }
  .more-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }
  .more-card {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 6px;
    text-align: left;
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
  }
  .more-card:hover {
    border-color: var(--border-hover);
  }
  .more-card.current {
    border: 2px solid var(--accent);
    cursor: default;
  }
  .more-card .cover {
    position: relative;
    aspect-ratio: 16 / 9;
    background: #000;
    border-radius: 6px;
    overflow: hidden;
  }
  .more-card .cover img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }
  .part {
    position: absolute;
    left: 6px;
    top: 6px;
    padding: 2px 7px;
    background: var(--accent);
    border-radius: 4px;
    font-size: 11px;
    font-weight: 700;
    color: #fff;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
