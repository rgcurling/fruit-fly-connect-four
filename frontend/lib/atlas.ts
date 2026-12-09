/**
 * Loads the static display atlas (10,000 real FlyWire neurons) once per page.
 * Built by `backend/brain/atlas.py`; spikes from the backend index into it.
 */

import { BrainAtlas } from "./types";

let atlasPromise: Promise<BrainAtlas> | null = null;

export function loadAtlas(): Promise<BrainAtlas> {
  if (!atlasPromise) {
    atlasPromise = fetch("/brain/atlas.json")
      .then((r) => {
        if (!r.ok) throw new Error(`atlas request failed: ${r.status}`);
        return r.json() as Promise<BrainAtlas>;
      })
      .catch((error) => {
        atlasPromise = null; // allow a retry on the next mount
        throw error;
      });
  }
  return atlasPromise;
}
