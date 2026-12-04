// What every Settings section shares: the settings snapshot from the core,
// set() to change one value, and the message shown under the section.
import { settings, type SettingsSnapshot } from "$lib/api";
import { errorText } from "$lib/errors";

export const store = $state<{
  snap: SettingsSnapshot | null;
  message: { text: string; error: boolean } | null;
}>({ snap: null, message: null });

let timer: ReturnType<typeof setTimeout>;

/** Show a message under the section for a moment. */
export function flash(text: string, error = false) {
  store.message = { text, error };
  clearTimeout(timer);
  timer = setTimeout(() => (store.message = null), 2600);
}

/** Show a failure the same way. */
export function flashError(e: unknown) {
  flash(errorText(e), true);
}

/** Change one setting; the core answers with the new snapshot. */
export async function set(key: string, value: unknown, done?: string): Promise<boolean> {
  try {
    store.snap = await settings.set(key, value);
    if (done) flash(done);
    return true;
  } catch (e) {
    flashError(e);
    return false;
  }
}
