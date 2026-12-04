// The short message shown at the bottom of the window ("Video saved", ...).
export const toast = $state({ text: "" });

let timer: ReturnType<typeof setTimeout>;

export function showToast(text: string) {
  toast.text = text;
  clearTimeout(timer);
  timer = setTimeout(() => (toast.text = ""), 2200);
}
