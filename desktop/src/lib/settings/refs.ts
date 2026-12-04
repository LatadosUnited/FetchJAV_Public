import type { HistoryItem, SavedVideo, VideoRef } from "$lib/api";

/** A saved video or history entry, as the preview opens it. */
export const videoRef = (v: SavedVideo | HistoryItem): VideoRef => ({
  url: v.url,
  title: (v as HistoryItem).name || v.title || v.url,
  thumbnail: v.thumbnail,
  duration: v.duration,
  site: v.site_name,
});
