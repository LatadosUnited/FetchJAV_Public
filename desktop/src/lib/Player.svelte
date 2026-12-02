<script lang="ts">
  // Video player for the preview page. The old app embeds VLC; here the
  // WebView plays the sidecar's proxied stream, through hls.js for HLS.
  import { onDestroy } from "svelte";
  import Hls from "hls.js";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import { inTauri } from "$lib/api";
  import { t } from "$lib/i18n.svelte";

  let { src, kind, poster }: { src: string; kind: string; poster: string } = $props();

  const VOLUME_KEY = "fetchjav.volume";

  let video = $state<HTMLVideoElement>();
  let shell = $state<HTMLDivElement>();
  let hls: Hls | null = null;

  let playing = $state(false);
  let current = $state(0);
  let duration = $state(0);
  let buffered = $state(0);
  let volume = $state(loadVolume());
  let muted = $state(false);
  let waiting = $state(false);
  let error = $state("");
  let fullscreen = $state(false);
  let seeking = $state(false);
  let idle = $state(false);
  let idleTimer: ReturnType<typeof setTimeout>;

  function loadVolume(): number {
    const v = Number(localStorage.getItem(VOLUME_KEY));
    return Number.isFinite(v) && v > 0 && v <= 1 ? v : 0.8;
  }

  // (Re)attach whenever the source changes.
  $effect(() => {
    const el = video;
    const url = src;
    if (!el || !url) return;
    error = "";
    current = duration = buffered = 0;
    destroyHls();
    if (kind === "hls" && Hls.isSupported()) {
      const h = new Hls({ maxBufferLength: 60, enableWorker: true });
      h.on(Hls.Events.ERROR, (_e, data) => {
        if (!data.fatal) return;
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) h.startLoad();
        else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) h.recoverMediaError();
        else error = t("player_failed", { details: data.details });
      });
      h.loadSource(url);
      h.attachMedia(el);
      hls = h;
    } else {
      el.src = url; // mp4, or native HLS (WebKitGTK on Linux)
    }
    el.volume = volume;
    el.play().catch(() => {});
    return destroyHls;
  });

  function destroyHls() {
    hls?.destroy();
    hls = null;
  }
  onDestroy(destroyHls);

  function toggle() {
    if (!video) return;
    if (video.paused) video.play().catch(() => {});
    else video.pause();
  }

  function seekTo(t: number) {
    if (video && Number.isFinite(t)) video.currentTime = Math.max(0, Math.min(t, duration || t));
  }

  function setVolume(v: number) {
    volume = v;
    muted = v === 0;
    if (video) {
      video.volume = v;
      video.muted = muted;
    }
    localStorage.setItem(VOLUME_KEY, String(v));
  }

  function toggleMute() {
    muted = !muted;
    if (video) video.muted = muted;
  }

  async function toggleFullscreen() {
    const enter = !document.fullscreenElement;
    if (enter) await shell?.requestFullscreen();
    else await document.exitFullscreen();
    // In Tauri the element only fills the window; take the screen too.
    if (inTauri) await getCurrentWindow().setFullscreen(enter).catch(() => {});
  }

  // Esc leaves element fullscreen without our button: follow it.
  function onFullscreenChange() {
    fullscreen = !!document.fullscreenElement;
    if (!fullscreen && inTauri) getCurrentWindow().setFullscreen(false).catch(() => {});
  }

  function onBuffer() {
    const el = video;
    if (!el || !el.buffered.length) return;
    for (let i = 0; i < el.buffered.length; i++) {
      if (el.buffered.start(i) <= el.currentTime + 0.5) buffered = el.buffered.end(i);
    }
  }

  function poke() {
    idle = false;
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => (idle = playing), 2500);
  }

  function onKey(e: KeyboardEvent) {
    const target = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;
    if (e.key === " " || e.key === "k") toggle();
    else if (e.key === "ArrowRight") seekTo(current + 10);
    else if (e.key === "ArrowLeft") seekTo(current - 10);
    else if (e.key === "f") toggleFullscreen();
    else if (e.key === "m") toggleMute();
    else return;
    e.preventDefault();
    poke();
  }

  function clock(s: number): string {
    if (!Number.isFinite(s) || s < 0) s = 0;
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = Math.floor(s % 60);
    const mm = String(m).padStart(2, "0");
    const ss = String(sec).padStart(2, "0");
    return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
  }

  const pct = (v: number) => (duration ? (v / duration) * 100 : 0);
</script>

<svelte:window onkeydown={onKey} />
<svelte:document onfullscreenchange={onFullscreenChange} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="player" class:idle bind:this={shell} onmousemove={poke}>
  <!-- svelte-ignore a11y_media_has_caption -->
  <video
    bind:this={video}
    {poster}
    onclick={toggle}
    ondblclick={toggleFullscreen}
    onplay={() => ((playing = true), poke())}
    onpause={() => ((playing = false), (idle = false))}
    ontimeupdate={() => !seeking && (current = video?.currentTime ?? 0)}
    ondurationchange={() => (duration = video?.duration ?? 0)}
    onprogress={onBuffer}
    onwaiting={() => (waiting = true)}
    onplaying={() => (waiting = false)}
    oncanplay={() => (waiting = false)}
    onerror={() => (error = t("player_error"))}
  ></video>

  {#if error}
    <div class="overlay error">{error}</div>
  {:else if waiting}
    <div class="overlay"><div class="spinner"></div></div>
  {/if}

  <div class="controls">
    <button class="play" onclick={toggle} aria-label={playing ? t("player_pause") : t("player_play")}>
      {#if playing}
        <svg viewBox="0 0 24 24"><path d="M7 5h3v14H7zM14 5h3v14h-3z" /></svg>
      {:else}
        <svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" /></svg>
      {/if}
    </button>
    <span class="time">{clock(current)} / {clock(duration)}</span>

    <div class="seek" style:--pos="{pct(current)}%" style:--buf="{pct(buffered)}%">
      <input
        type="range"
        min="0"
        max={duration || 0}
        step="0.1"
        value={current}
        aria-label={t("player_seek")}
        oninput={(e) => ((seeking = true), (current = Number(e.currentTarget.value)))}
        onchange={(e) => ((seeking = false), seekTo(Number(e.currentTarget.value)))}
      />
    </div>

    <button class="vol-icon" onclick={toggleMute} aria-label={muted ? t("player_unmute") : t("player_mute")}>
      <svg viewBox="0 0 24 24">
        <path d="M4 9h4l5-4v14l-5-4H4z" />
        {#if !muted && volume > 0}<path class="wave" d="M16 9a4 4 0 0 1 0 6" />{/if}
      </svg>
    </button>
    <div class="volume" style:--pos="{(muted ? 0 : volume) * 100}%">
      <input
        type="range"
        min="0"
        max="1"
        step="0.01"
        value={muted ? 0 : volume}
        aria-label={t("player_volume")}
        oninput={(e) => setVolume(Number(e.currentTarget.value))}
      />
    </div>

    <button class="btn" disabled title={t("player_cc_soon")}>CC</button>
    <button class="btn" onclick={toggleFullscreen}>{fullscreen ? t("player_exit_fullscreen") : t("player_fullscreen")}</button>
  </div>
</div>

<style>
  .player {
    position: relative;
    background: #000;
    display: flex;
    flex-direction: column;
    border-radius: 6px;
    overflow: hidden;
  }
  .player:fullscreen {
    border-radius: 0;
  }
  .player.idle {
    cursor: none;
  }
  video {
    width: 100%;
    aspect-ratio: 16 / 9;
    background: #000;
    display: block;
    flex: 1;
    min-height: 0;
  }
  .player:fullscreen video {
    aspect-ratio: auto;
  }
  .overlay {
    position: absolute;
    inset: 0 0 44px;
    display: grid;
    place-items: center;
    pointer-events: none;
  }
  .overlay.error {
    color: var(--accent);
    font-size: 15px;
  }

  .controls {
    height: 44px;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 0 12px;
    background: var(--bg-header);
  }
  .player:fullscreen .controls {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    background: rgba(17, 17, 21, 0.9);
    transition: opacity 0.3s;
  }
  .player:fullscreen.idle .controls {
    opacity: 0;
  }
  button {
    background: none;
    border: none;
    padding: 0;
  }
  svg {
    width: 18px;
    height: 18px;
    fill: var(--text);
  }
  .play,
  .vol-icon {
    width: 28px;
    height: 28px;
    display: grid;
    place-items: center;
  }
  .vol-icon svg {
    fill: var(--text-2);
  }
  .vol-icon .wave {
    fill: none;
    stroke: var(--text-2);
    stroke-width: 2;
  }
  .time {
    font: 12px var(--mono);
    color: var(--text-2);
    white-space: nowrap;
    min-width: 128px;
  }

  .seek,
  .volume {
    position: relative;
    height: 16px;
    display: flex;
    align-items: center;
  }
  .seek {
    flex: 1;
  }
  .volume {
    width: 80px;
  }
  .seek::before,
  .volume::before {
    content: "";
    position: absolute;
    left: 0;
    right: 0;
    height: 3px;
    border-radius: 2px;
    background: linear-gradient(
      to right,
      var(--accent) var(--pos),
      var(--border-hover) var(--pos) var(--buf, var(--pos)),
      var(--border) var(--buf, var(--pos))
    );
  }
  .volume::before {
    background: linear-gradient(to right, var(--text) var(--pos), var(--border) var(--pos));
  }
  input[type="range"] {
    appearance: none;
    position: relative;
    width: 100%;
    height: 16px;
    margin: 0;
    background: transparent;
    cursor: pointer;
  }
  input[type="range"]::-webkit-slider-thumb {
    appearance: none;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--accent);
  }
  .volume input[type="range"]::-webkit-slider-thumb {
    background: #fff;
  }

  .btn {
    height: 28px;
    padding: 0 12px;
    border: 1px solid var(--border-hover);
    border-radius: var(--control-radius);
    font-size: 12px;
    font-weight: 700;
  }
  .btn:hover:not(:disabled) {
    background: var(--bg-card-hover);
  }
  .btn:disabled {
    color: var(--text-dim);
    cursor: default;
  }
  .spinner {
    width: 36px;
    height: 36px;
    border: 3px solid rgba(255, 255, 255, 0.2);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
