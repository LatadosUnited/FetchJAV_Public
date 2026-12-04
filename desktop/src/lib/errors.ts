/** The text to show for a failed request or action. */
export function errorText(e: unknown): string {
  return String(e instanceof Error ? e.message : e);
}
