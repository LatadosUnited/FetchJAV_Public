<script lang="ts">
  // The tags of one video: its chips (× takes one off), a box to type a new
  // one, and the user's other tags to add with a click. Saved on each change.
  import { onMount } from "svelte";
  import { tags as tagsApi, type VideoRef } from "$lib/api";
  import { t } from "$lib/i18n.svelte";
  import { tagState, tagsChanged } from "$lib/tags.svelte";

  let { video, onclose }: { video: VideoRef; onclose: () => void } = $props();

  let mine = $state<string[]>([]);
  let draft = $state("");
  let error = $state("");
  let busy = $state(false);
  let input: HTMLInputElement | undefined = $state();

  const others = $derived(
    tagState.all.filter((x) => !mine.some((m) => m.toLowerCase() === x.name.toLowerCase())),
  );

  onMount(async () => {
    input?.focus();
    try {
      mine = await tagsApi.of(video.url);
    } catch (e) {
      error = String(e instanceof Error ? e.message : e);
    }
  });

  async function save(next: string[]) {
    busy = true;
    error = "";
    try {
      const r = await tagsApi.set(video, next);
      mine = r.tags;
      tagsChanged(r.all);
    } catch (e) {
      error = String(e instanceof Error ? e.message : e);
    } finally {
      busy = false;
    }
  }

  function add(name: string) {
    const clean = name.replace(/\s+/g, " ").trim();
    if (!clean) return;
    draft = "";
    if (mine.some((m) => m.toLowerCase() === clean.toLowerCase())) return;
    save([...mine, clean]);
  }

  function submit(e: Event) {
    e.preventDefault();
    add(draft);
    input?.focus();
  }

  function onkey(e: KeyboardEvent) {
    if (e.key === "Escape") onclose();
  }
</script>

<svelte:window onkeydown={onkey} />

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="backdrop" onclick={(e) => e.target === e.currentTarget && onclose()}>
  <div class="dialog" role="dialog" aria-modal="true" aria-label={t("tags_title")}>
    <h3>{t("tags_title")}</h3>
    <p class="video" title={video.title}>{video.title || video.url}</p>

    <div class="chips">
      {#each mine as name (name)}
        <span class="chip on">
          {name}
          <button onclick={() => save(mine.filter((m) => m !== name))} disabled={busy} aria-label="×">×</button>
        </span>
      {:else}
        <span class="none">{t("tags_none")}</span>
      {/each}
    </div>

    <form onsubmit={submit}>
      <input bind:this={input} bind:value={draft} maxlength="40" placeholder={t("tag_add_placeholder")} />
      <button type="submit" class="btn" disabled={busy || !draft.trim()}>{t("tag_add_btn")}</button>
    </form>

    {#if others.length}
      <div class="chips others">
        {#each others as x (x.name)}
          <button class="chip" onclick={() => add(x.name)} disabled={busy}>+ {x.name}</button>
        {/each}
      </div>
    {/if}

    {#if error}<p class="error">{error}</p>{/if}

    <div class="foot">
      <button class="btn primary" onclick={onclose}>{t("done_btn")}</button>
    </div>
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 50;
    background: rgba(0, 0, 0, 0.55);
    display: grid;
    place-items: center;
  }
  .dialog {
    user-select: text;
    width: min(460px, calc(100vw - 32px));
    max-height: calc(100vh - 64px);
    overflow: auto;
    background: var(--bg-card);
    border: 1px solid var(--border-hover);
    border-radius: var(--card-radius);
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  h3 {
    margin: 0;
    font-size: 16px;
  }
  .video {
    margin: 0;
    font-size: 12px;
    color: var(--text-dim);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 10px;
    border: 1px solid var(--border-hover);
    border-radius: 14px;
    background: transparent;
    font-size: 13px;
  }
  .chip.on {
    border-color: var(--accent);
    padding-right: 4px;
  }
  .chip.on button {
    border: none;
    background: transparent;
    font-size: 15px;
    line-height: 1;
    padding: 0 4px;
    cursor: pointer;
  }
  button.chip:hover {
    background: var(--bg-card-hover);
  }
  .others {
    max-height: 120px;
    overflow: auto;
  }
  .none {
    font-size: 13px;
    color: var(--text-dim);
  }
  form {
    display: flex;
    gap: 8px;
  }
  form input {
    flex: 1;
    min-width: 0;
    height: 38px;
    padding: 0 12px;
    background: var(--bg-input);
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    outline: none;
  }
  form input:focus {
    border-color: var(--accent);
  }
  form input::placeholder {
    color: var(--text-dim);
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
  .btn:hover:not(:disabled) {
    background: var(--bg-card-hover);
  }
  .btn:disabled {
    opacity: 0.5;
  }
  .btn.primary {
    border-color: var(--accent);
    color: var(--accent);
  }
  .btn.primary:hover {
    background: var(--accent-dim);
  }
  .error {
    margin: 0;
    color: var(--error);
    font-size: 13px;
  }
  .foot {
    display: flex;
    justify-content: flex-end;
  }
</style>
