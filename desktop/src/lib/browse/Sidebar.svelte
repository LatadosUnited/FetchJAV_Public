<script lang="ts">
  // Left sidebar: the user's own tags ("My tags"), then the site's tag groups.
  import { t } from "$lib/i18n.svelte";
  import { tagState } from "$lib/tags.svelte";
  import { icon } from "$lib/theme.svelte";
  import { browse } from "./browse.svelte";
</script>

<aside>
  <button class="group mytags" class:open={browse.myTagsOpen} onclick={() => (browse.myTagsOpen = !browse.myTagsOpen)}>
    <span class="arrow">{browse.myTagsOpen ? "▾" : "▸"}</span>{t("my_tags")} ({tagState.all.length})
  </button>
  {#if browse.myTagsOpen}
    {#each tagState.all as x (x.name)}
      <button class="tag" class:active={x.name === browse.tagView} onclick={() => browse.openTag(x.name)}>
        #&nbsp;{x.name} <span class="count">{x.count}</span>
      </button>
    {:else}
      <p class="hint">{t("tags_sidebar_empty")}</p>
    {/each}
  {/if}

  <h3><img src={icon("icon_tag_accent")} alt="" />{browse.sidebarTitle || t("sidebar_title")}</h3>
  {#each browse.groups as g (g.name)}
    {@const open = !!browse.expanded[g.name]}
    <button class="group" class:open onclick={() => (browse.expanded = { ...browse.expanded, [g.name]: !open })}>
      <span class="arrow">{open ? "▾" : "▸"}</span>{g.name} ({g.items.length})
    </button>
    {#if open}
      {#each g.items as it (it.url)}
        <button class="tag" class:active={it.url === browse.base} onclick={() => browse.openListing(it.url)}>
          •&nbsp;&nbsp;{it.name}
        </button>
      {/each}
    {/if}
  {/each}
</aside>

<style>
  aside {
    width: 190px;
    flex-shrink: 0;
    overflow-y: auto;
    padding: 6px 6px 12px;
  }
  h3 {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 6px 8px 14px;
    font-size: 15px;
    color: var(--accent);
  }
  h3 img {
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
  .group.mytags {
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
</style>
