// UI preferences shared by the Browse and Download tabs.

const DEST_KEY = "fetchjav.dest";

function load(key: string): string {
  try {
    return localStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

export const prefs = $state({
  /** Save folder; empty means the core's default ("download"). */
  dest: load(DEST_KEY),
});

export function setDest(dest: string) {
  prefs.dest = dest;
  try {
    localStorage.setItem(DEST_KEY, dest);
  } catch {
    // storage unavailable: keep it for this session only
  }
}
