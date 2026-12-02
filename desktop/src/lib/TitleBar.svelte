<script lang="ts">
  // Custom title bar, as in gui_modern.py: logo, centered tabs, refresh and
  // window buttons. The window itself has no native decorations.
  import { getCurrentWindow } from "@tauri-apps/api/window";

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
    { key: "browse", label: "Browse", icon: "explore" },
    { key: "download", label: "Download", icon: "download" },
    { key: "settings", label: "Settings", icon: "settings" },
  ];
</script>

<header data-tauri-drag-region>
  <button class="brand" onclick={onhome} title="Browse">
    <img class="logo" src="/icons/logo.png" alt="" />
    <span>Fetch</span>
    <img class="jav" src="/icons/jav_gradient_dark.png" alt="JAV" />
  </button>

  <nav data-tauri-drag-region>
    {#each tabs as t (t.key)}
      <button class="tab" class:active={tab === t.key} onclick={() => (tab = t.key)}>
        <img src="/icons/icon_{t.icon}_{tab === t.key ? 'active' : 'inactive'}.png" alt="" />
        {t.label}
      </button>
    {/each}
  </nav>

  <div class="right">
    <button class="icon refresh" onclick={onrefresh} title="Refresh">
      <img src="/icons/icon_refresh_dark.png" alt="Refresh" />
    </button>
    <button class="win" onclick={() => win.minimize()} aria-label="Minimize">
      <svg viewBox="0 0 10 10"><path d="M1 5h8" /></svg>
    </button>
    <button class="win" onclick={() => win.toggleMaximize()} aria-label="Maximize">
      <svg viewBox="0 0 10 10"><path d="M3 1h6v6M1 3h6v6H1z" /></svg>
    </button>
    <button class="win close" onclick={() => win.close()} aria-label="Close">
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
