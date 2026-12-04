<script lang="ts">
  // The bar at the bottom of a tab: a status line, and the tab's own
  // controls on the right (the browse pager).
  import type { Snippet } from "svelte";

  let { text, children }: { text: string; children?: Snippet } = $props();
</script>

<footer>
  <span class="status">{text}</span>
  {@render children?.()}
</footer>

<style>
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
</style>
