<script lang="ts">
  // First / Prev / page / Next and "go to page", in the browse status bar.
  import { t } from "$lib/i18n.svelte";
  import { browse } from "./browse.svelte";

  let jumpTo = $state("");

  function jump(e: Event) {
    e.preventDefault();
    const n = parseInt(jumpTo, 10);
    if (n >= 1) browse.goto(n);
    jumpTo = "";
  }
</script>

<nav>
  <button onclick={() => browse.goto(1)} disabled={browse.page <= 1 || browse.loading}>{t("first_page")}</button>
  <button onclick={() => browse.goto(browse.page - 1)} disabled={browse.page <= 1 || browse.loading}>
    {t("prev_page")}
  </button>
  <span class="page">{t("page_n", { n: browse.page })}</span>
  <button
    class="next"
    onclick={() => browse.goto(browse.page + 1)}
    disabled={browse.loading || browse.videos.length === 0 || !!browse.tagView}
  >
    {t("next_page")}
  </button>
  <form onsubmit={jump}>
    <input bind:value={jumpTo} inputmode="numeric" aria-label={t("page_n", { n: "" }).trim()} />
    <button type="submit">{t("go_btn")}</button>
  </form>
</nav>

<style>
  nav,
  form {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  button {
    background: none;
    border: none;
    padding: 4px 8px;
    color: var(--text-2);
    font-size: 13px;
  }
  button:hover:not(:disabled) {
    color: var(--text);
  }
  button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .page {
    padding: 0 10px;
    font-weight: 700;
  }
  .next {
    color: var(--accent);
  }
  form {
    margin-left: 14px;
  }
  input {
    width: 48px;
    height: 24px;
    text-align: center;
    background: var(--bg-input);
    border: none;
    border-bottom: 2px solid var(--accent);
    outline: none;
  }
</style>
