// UI language. Strings come from locales.py through the core's /i18n route,
// so the desktop app and the classic app share one set of translations.
// Reading i18n.strings inside t() keeps every template reactive: switching
// the language in Settings updates the whole UI at once.
import { api } from "$lib/api";
import { setThemeMode } from "$lib/theme.svelte";

// Shown before the core answers (boot screen), and for unknown keys.
const FALLBACK: Record<string, string> = {
  app_starting: "Starting the Python core…",
  app_start_failed: "Could not start the Python core",
};

export const i18n = $state({
  lang: "en",
  strings: {} as Record<string, string>,
  languages: [] as { code: string; name: string }[],
});

/** Translate `key`, filling `{name}` placeholders from `vars`. */
export function t(key: string, vars?: Record<string, string | number>): string {
  let s = i18n.strings[key] ?? FALLBACK[key] ?? key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) s = s.replaceAll(`{${name}}`, String(value));
  }
  return s;
}

/** Load (or reload, after a language change) the strings from the core. */
export async function loadI18n(): Promise<void> {
  const r = await api.i18n();
  i18n.lang = r.lang;
  i18n.strings = r.strings;
  i18n.languages = r.languages;
  const root = document.documentElement;
  root.lang = r.lang;
  // locales.FONTS: the font the classic app uses for this language.
  root.style.setProperty("--font", `"${r.font}", "Segoe UI", system-ui, sans-serif`);
  setThemeMode(r.theme); // the saved theme, shared with the classic app
}
