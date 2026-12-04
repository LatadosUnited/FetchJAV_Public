// The user's own tags (video_tags.py), shared by the sidebar, the cards and
// the tag editor so a change anywhere shows everywhere.
import { tags as tagsApi, type TagCount, type VideoRef } from "$lib/api";

export const tagState = $state<{ all: TagCount[]; editing: VideoRef | null; version: number }>({
  all: [],
  editing: null,
  version: 0, // bumped on every change, for views listing a tag's videos
});

export async function reloadTags() {
  try {
    tagState.all = await tagsApi.all();
  } catch {
    /* the sidebar keeps what it had */
  }
}

export function editTags(v: VideoRef) {
  tagState.editing = v;
}

/** After a change made through the API: the new list of every tag. */
export function tagsChanged(all: TagCount[]) {
  tagState.all = all;
  tagState.version++;
}
