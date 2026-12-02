// Update check, shared by the title-bar badge and Settings > About.
// The core looks for a newer desktop installer on the GitHub release
// (desktop/sidecar/update_api.py) and, on "Update now", downloads and starts it.
import { getCurrentWindow } from "@tauri-apps/api/window";
import { inTauri, updates, type UpdateCheck } from "$lib/api";

export const update = $state({
  checking: false,
  result: null as UpdateCheck | null,
  /** idle | downloading | started | failed */
  install: "idle",
  pct: 0,
});

export async function checkForUpdates(): Promise<void> {
  if (update.checking) return;
  update.checking = true;
  try {
    update.result = await updates.check();
  } catch {
    update.result = { state: "failed", current: update.result?.current ?? "" };
  } finally {
    update.checking = false;
  }
}

/** Download the installer, start it, then close the app so it can replace it. */
export async function installUpdate(): Promise<void> {
  if (update.install === "downloading") return;
  try {
    let s = await updates.install();
    update.install = s.state;
    while (s.state === "downloading") {
      update.pct = s.pct;
      await new Promise((r) => setTimeout(r, 500));
      s = await updates.status();
      update.install = s.state;
    }
    if (s.state === "started") {
      // The NSIS installer asks to close a running FetchJAV; leave first.
      setTimeout(() => inTauri && getCurrentWindow().close(), 1500);
    }
  } catch {
    update.install = "failed";
  }
}
