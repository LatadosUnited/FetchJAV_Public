<script lang="ts">
  // The grid of video cards, with the heading of a tag or a Search From All
  // result, and the loading / error / empty messages.
  import { untrack } from "svelte";
  import { t } from "$lib/i18n.svelte";
  import { editTags, tagState } from "$lib/tags.svelte";
  import VideoCard from "$lib/VideoCard.svelte";
  import { browse } from "./browse.svelte";

  let width = $state(1280);
  // ui_theme.browse_columns_for_width
  const columns = $derived(width >= 1500 ? 4 : width >= 980 ? 3 : width >= 480 ? 2 : 1);

  let renameTo = $state("");

  // A tag changed somewhere (editor, rename): the listed tag's videos may have too.
  $effect(() => {
    const v = tagState.version;
    untrack(() => {
      if (v && browse.tagView && !browse.renaming) browse.loadPage();
    });
  });

  function startRename() {
    renameTo = browse.tagView;
    browse.renaming = true;
  }

  function rename(e: Event) {
    e.preventDefault();
    browse.renameTag(renameTo);
  }
</script>

<svelte:window bind:innerWidth={width} />

<main class="grid" style:--cols={columns}>
  {#if browse.tagView}
    <div class="heading">
      {#if browse.renaming}
        <form class="rename" onsubmit={rename}>
          <!-- svelte-ignore a11y_autofocus -->
          <input
            bind:value={renameTo}
            maxlength="40"
            autofocus
            aria-label={t("tag_rename_prompt", { name: browse.tagView })}
            onkeydown={(e) => e.key === "Escape" && (browse.renaming = false)}
          />
          <button type="submit" class="btn primary">{t("done_btn")}</button>
        </form>
      {:else}
        <h2>#{browse.tagView}</h2>
        <span class="note">{t("tag_videos_n", { n: browse.tagViewCount })}</span>
        <button class="btn small push" onclick={startRename}>{t("tag_rename")}</button>
        <button class="btn small" onclick={() => browse.deleteTag()}>{t("tag_delete")}</button>
      {/if}
    </div>
  {/if}
  {#if browse.allQuery}
    <div class="heading">
      <h2>{t("search_all_title")}: {browse.allQuery}</h2>
      {#if browse.failedSites.length}
        <span class="note">{t("search_all_failed", { sites: browse.failedSites.join(", ") })}</span>
      {/if}
    </div>
  {/if}
  {#if browse.loading && browse.videos.length === 0}
    <div class="msg"><div class="spinner"></div></div>
  {:else if browse.error}
    <p class="msg error">{browse.error}</p>
  {:else if !browse.loading && browse.videos.length === 0 && browse.listing}
    <p class="msg">{t("no_results")}</p>
  {/if}
  {#each browse.videos as v (v.url)}
    <VideoCard
      video={v}
      selected={browse.selected.has(v.url)}
      onselect={() => browse.toggleSelect(v.url)}
      saved={browse.savedUrls.has(v.url)}
      onpreview={() => browse.openPreview(browse.cardRef(v))}
      onfavorite={() => browse.toggleFavorite(browse.cardRef(v))}
      ontag={() => editTags(browse.cardRef(v))}
    />
  {/each}
  {#if browse.loading && browse.videos.length}<div class="veil"></div>{/if}
</main>

<style>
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
  .note {
    font-size: 12px;
    color: var(--text-dim);
  }
  .heading .btn.small {
    align-self: center;
  }
  .push {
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
</style>
