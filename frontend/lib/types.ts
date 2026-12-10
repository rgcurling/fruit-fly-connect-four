/**
 * Shared types for the Connect Four client.
 *
 * The API types mirror the FastAPI response models exactly. They are the
 * contract that will survive the swap from the placeholder heuristic to a
 * connectome-derived model, so keep them in sync with `backend/main.py`.
 */

export const ROWS = 6;
export const COLS = 7;

/** 1 = human, -1 = fly, 0 = empty. */
export type Player = 1 | -1;
export type Cell = Player | 0;
export type Board = Cell[][];

export const EMPTY = 0 as const;
export const HUMAN = 1 as const;
export const FLY = -1 as const;

/** Coordinates as [row, column]; row 0 is the top of the board. */
export type Coord = [number, number];

export type GameStatus =
  | "your-move"
  | "fly-thinking"
  /** Decision made; the fly's body is carrying the piece to the column. */
  | "fly-moving"
  | "human-win"
  | "fly-win"
  | "draw"
  | "error";

/**
 * Telemetry for one fly "thought". Synthetic for the placeholder model,
 * counted from the simulation for the connectome model (check `model`).
 */
export interface Activity {
  neurons_fired: number;
  spikes: number;
  motor_spikes: number;
  sim_time_ms: number;
}

/**
 * Which displayed neurons fired during one simulated decision (connectome
 * models only). Indices refer to the static atlas at `/brain/atlas.json`.
 */
export interface BrainActivity {
  atlas: string;
  sim_time_ms: number;
  neurons: number[];
  spike_counts: number[];
  first_spike_ms: number[];
  last_spike_ms: number[];
  /** Atlas indices the board stimulated. */
  driven: number[];
}

/** Response body of `POST /move`. */
export interface MoveResponse {
  column: number;
  scores: number[];
  activity: Activity;
  model: string;
  notes: string;
  /** Null for the placeholder model. Added in API 0.2.0 (additive). */
  brain_activity?: BrainActivity | null;
}

/** The static display atlas: 10,000 real FlyWire neurons. */
export interface BrainAtlas {
  id: string;
  source: string;
  n_total: number;
  regions: string[];
  /** Width / height of the front view. */
  aspect: number;
  /** Quantised 0..1000, front view; y grows downward (ventral). */
  x: number[];
  y: number[];
  region: number[];
  /** Readout column (0..6) for decoder neurons, -1 otherwise. */
  readout: number[];
}

/** True when the move came from a connectome simulation rather than the placeholder. */
export const isConnectomeModel = (model: string | null | undefined): boolean =>
  !!model && model.startsWith("connectome");

/** Short on-screen label for whichever fly model the backend is running. */
export const policyLabel = (model: string | null | undefined): string => {
  if (!isConnectomeModel(model)) return "placeholder policy";
  if (model!.includes("trained")) return "trained FlyWire brain";
  if (model!.includes("shuffled")) return "scrambled FlyWire wiring";
  return "real FlyWire fly brain";
};

export interface HealthResponse {
  status: string;
  version: string;
  model: string;
  rows: number;
  cols: number;
}

export interface SessionScore {
  human: number;
  fly: number;
  draws: number;
}

/** Which stage the brain visualisation should render. */
export type BrainPhase = "idle" | "thinking";
