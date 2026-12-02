// Light / dark / system theme, as gui_modern.py's theme button and the
// Settings "Theme" menu. The choice is the classic app's `theme` preference
// (config.get_theme); a copy in localStorage avoids a flash at start.
export type ThemeMode = "system" | "dark" | "light";
export const THEME_MODES: ThemeMode[] = ["system", "dark", "light"];

const media = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: light)") : null;
const stored = typeof localStorage !== "undefined" ? localStorage.getItem("theme") : null;

export const theme = $state({
  mode: (THEME_MODES.includes(stored as ThemeMode) ? stored : "dark") as ThemeMode,
  /** What "system" currently means. */
  system: (media?.matches ? "light" : "dark") as "light" | "dark",
});

media?.addEventListener("change", (e) => {
  theme.system = e.matches ? "light" : "dark";
  apply();
});

/** The palette in use: "dark" or "light". */
export function resolvedTheme(): "dark" | "light" {
  return theme.mode === "system" ? theme.system : theme.mode;
}

/** An icon from static/icons in the variant for the current palette. */
export function icon(name: string): string {
  return `/icons/${name}_${resolvedTheme()}.png`;
}

function apply() {
  if (typeof document !== "undefined") document.documentElement.dataset.theme = resolvedTheme();
}

export function setThemeMode(mode: ThemeMode) {
  if (!THEME_MODES.includes(mode)) return;
  theme.mode = mode;
  localStorage.setItem("theme", mode);
  apply();
}

/** gui_modern.py's title-bar button: dark → light → system → dark. */
export function nextThemeMode(): ThemeMode {
  return theme.mode === "dark" ? "light" : theme.mode === "light" ? "system" : "dark";
}

apply();
