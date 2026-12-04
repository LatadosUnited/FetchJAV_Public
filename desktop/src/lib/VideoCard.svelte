<script lang="ts">
  // One browse card, as in modern_ui/browse_grid.py: cover with duration and
  // subtitle badges, two-line title, then heart / Preview / Select.
  import { api, type Video } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { icon } from "$lib/theme.svelte";

  let {
    video,
    selected,
    saved = false,
    onselect,
    onpreview,
    onfavorite,
    ontag,
  }: {
    video: Video;
    selected: boolean;
    saved?: boolean;
    onselect: () => void;
    onpreview: () => void;
    onfavorite: () => void;
    ontag?: () => void;
  } = $props();
</script>

<article class:selected>
  <button class="cover" onclick={onpreview} tabindex="-1">
    {#if video.thumbnail}
      <img src={api.thumbUrl(video.thumbnail)} alt="" loading="lazy" draggable="false" />
    {/if}
    {#if video.badges?.length}
      <div class="badges">
        {#each video.badges as b (b.text)}
          <span style:color={b.color} style:border-color={b.color}>{b.text}</span>
        {/each}
      </div>
    {/if}
    {#if video.duration}<span class="dur">{video.duration}</span>{/if}
    <!-- Source site on Search From All results (browse_grid.py's site chip). -->
    {#if video.site}<span class="site">{video.site}</span>{/if}
  </button>

  <p class="title" title={video.title}>{video.title}</p>

  <div class="actions" class:tagged={!!ontag}>
    <button class="heart" class:on={saved} onclick={onfavorite} aria-label={t("card_save_tip")} title={t("card_save_tip")}>
      {#if saved}<img src={icon("icon_heart_filled")} alt="" />{:else}<img class="mono-icon" src="/icons/icon_heart_white.png" alt="" />{/if}
    </button>
    {#if ontag}
      <button class="heart" onclick={ontag} aria-label={t("tags_btn_tip")} title={t("tags_btn_tip")}>
        <img src={icon("icon_tag_accent")} alt="" />
      </button>
    {/if}
    <button class="text" onclick={onpreview}>{t("preview")}</button>
    <button class="sel" onclick={onselect}>{selected ? t("selected") : t("select")}</button>
  </div>
</article>

<style>
  article {
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--card-radius);
    padding: 8px;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  article:hover {
    border-color: var(--border-hover);
  }
  article.selected {
    border-color: var(--accent);
  }

  .cover {
    position: relative;
    aspect-ratio: 16 / 9;
    padding: 0;
    border: none;
    border-radius: 6px;
    overflow: hidden;
    background: #000;
  }
  .cover img {
    width: 100%;
    height: 100%;
    object-fit: contain; /* whole cover, like modern_ui/images._fit_image */
    display: block;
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
  .site {
    position: absolute;
    left: 7px;
    top: 7px;
    padding: 1px 6px;
    background: #0c0c11;
    border-radius: 4px;
    font: 700 10px var(--mono);
    color: #9a938d;
  }
  .badges {
    position: absolute;
    left: 6px;
    bottom: 6px;
    display: flex;
    gap: 4px;
  }
  .badges span {
    padding: 1px 5px;
    border: 1px solid;
    border-radius: 3px;
    background: rgba(0, 0, 0, 0.75);
    font: 700 10px var(--mono);
  }

  .title {
    margin: 8px 2px 8px;
    min-height: 2.7em;
    line-height: 1.35;
    font-size: 13px;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  .actions {
    display: grid;
    grid-template-columns: 40px 1fr 1fr;
    gap: 6px;
    margin-top: auto;
  }
  .actions.tagged {
    grid-template-columns: 36px 36px 1fr 1fr;
  }
  .actions button {
    height: 30px;
    background: transparent;
    border: 1px solid var(--border-hover);
    border-radius: 15px;
    font-size: 13px;
  }
  .actions button:hover {
    background: var(--bg-card-hover);
  }
  .heart {
    display: grid;
    place-items: center;
  }
  .text,
  .sel {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .heart.on {
    border-color: var(--accent);
  }
  .heart img {
    width: 16px;
    height: 16px;
  }
  .selected .sel {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  .selected .sel:hover {
    background: var(--accent-hover);
  }
</style>
