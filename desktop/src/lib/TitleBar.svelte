<script lang="ts">
  // Custom title bar, as in gui_modern.py: logo, centered tabs, refresh and
  // window buttons. The window itself has no native decorations.
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import { t } from "$lib/i18n.svelte";

  export type Tab = "browse" | "download" | "settings";

  let {
    tab = $bindable<Tab>("browse"),
    onhome,
    onrefresh,
  }: { tab?: Tab; onhome: () => void; onrefresh: () => void } = $props();

  // Looked up on click so the UI also renders in a plain browser (dev only).
  const win = {
    minimize: () => getCurrentWindow().minimize(),
    toggleMaximize: () => getCurrentWindow().toggleMaximize(),
    close: () => getCurrentWindow().close(),
  };
  const tabs: { key: Tab; label: string; icon: string }[] = [
    { key: "browse", label: "tab_browse", icon: "explore" },
    { key: "download", label: "tab_download", icon: "download" },
    { key: "settings", label: "tab_settings", icon: "settings" },
  ];
</script>

<header data-tauri-drag-region>
  <button class="brand" onclick={onhome} title={t("tab_browse")}>
    <img class="logo" src="/icons/logo.png" alt="" />
    <span>Fetch</span>
    <img class="jav" src="/icons/jav_gradient_dark.png" alt="JAV" />
  </button>

  <nav data-tauri-drag-region>
    {#each tabs as tb (tb.key)}
      <button class="tab" class:active={tab === tb.key} onclick={() => (tab = tb.key)}>
        <img src="/icons/icon_{tb.icon}_{tab === tb.key ? 'active' : 'inactive'}.png" alt="" />
        {t(tb.label)}
      </button>
    {/each}
  </nav>

  <div class="right">
    <button class="icon refresh" onclick={onrefresh} title={t("refresh_btn")}>
      <img src="/icons/icon_refresh_dark.png" alt={t("refresh_btn")} />
    </button>
    <button class="win" onclick={() => win.minimize()} aria-label={t("window_minimize")}>
      <svg viewBox="0 0 10 10"><path d="M1 5h8" /></svg>
    </button>
    <button class="win" onclick={() => win.toggleMaximize()} aria-label={t("window_maximize")}>
      <svg viewBox="0 0 10 10"><path d="M3 1h6v6M1 3h6v6H1z" /></svg>
    </button>
    <button class="win close" onclick={() => win.close()} aria-label={t("window_close")}>
      <svg viewBox="0 0 10 10"><path d="M1 1l8 8M9 1l-8 8" /></svg>
    </button>
  </div>
</header>

<style>
  header {
    height: 50px;
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    background: var(--bg-header);
    border-bottom: 1px solid var(--border);
  }
  button {
    background: none;
    border: none;
    padding: 0;
  }

  .brand {
    justify-self: start;
    display: flex;
    align-items: center;
    gap: 6px;
    margin-left: 16px;
    font-size: 17px;
    font-weight: 700;
  }
  .logo {
    width: 22px;
    height: 22px;
    transform: rotate(-90deg);
  }
  .jav {
    width: 32px;
    height: 17px;
    margin: -8px 0 0 -5px;
  }

  nav {
    display: flex;
    gap: 28px;
  }
  .tab {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 15px;
    color: var(--text-2);
    padding: 6px 2px;
  }
  .tab:hover {
    color: var(--text);
  }
  .tab.active {
    color: var(--accent);
  }
  .tab img {
    width: 18px;
    height: 18px;
  }

  .right {
    justify-self: end;
    display: flex;
    align-items: center;
    height: 100%;
  }
  .refresh {
    margin-right: 12px;
    opacity: 0.85;
  }
  .refresh:hover {
    opacity: 1;
  }
  .refresh img {
    width: 18px;
    height: 18px;
    display: block;
  }
  .win {
    width: 46px;
    height: 100%;
    display: grid;
    place-items: center;
  }
  .win:hover {
    background: var(--bg-card-hover);
  }
  .win.close:hover {
    background: #e81123;
  }
  .win svg {
    width: 11px;
    height: 11px;
    fill: none;
    stroke: var(--text);
    stroke-width: 1;
  }
</style>
