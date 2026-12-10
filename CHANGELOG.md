# Changelog

All notable changes to this project will be documented here.

## [1.0.1] - 2026-12-10

### Fixed
- The header and score bar still said "placeholder policy"; they now name the
  model the backend reports (e.g. "trained FlyWire brain").
- On desktop the page now fits the window, so the board and brain panel no
  longer run off a 1080p screen once the fly's column scores appear.
- The Next.js dev badge is hidden; page description updated.

## [1.0.0] - 2026-12-09

The fly is a whole-brain simulation of the FlyWire connectome. Full detail,
including failures, in `docs/BUILD_LOG.md`.

### Added
- Whole-brain leaky integrate-and-fire simulation of FlyWire v783 (138,639
  neurons, 15.1M connections; Shiu et al. 2024 model) in Brian2, built once and
  rerun per move (~0.5 s). Reproduces the paper's sugar -> MN9 result.
- Board encoder onto the LC/LPLC visual projection neurons (retinotopic, one
  cell-type family per piece state) and a readout from 7 mirror-paired groups of
  descending neurons (M2-M3).
- `FLY_MODEL` = `placeholder` | `connectome` | `connectome-shuffled` |
  `connectome-trained`. API 0.2.0 adds the optional `brain_activity` field.
- Brain panel showing 10,000 real neurons at their FlyWire positions replaying
  each move's actual spikes (M4).
- Degree-preserving shuffled-wiring control and 100-game tournaments with
  Wilson intervals and Fisher tests (M5).
- Three-factor reward learning on the 140,413 synapses onto the readout neurons,
  a curriculum trainer, tactics tests and rendered video footage (M6).

### Results
- Untrained: beats random play 70/100 (by stacking towers), 0/100 vs the bot.
- Trained: real wiring 70 -> 76/79 vs random (not significant), shuffled
  57 -> 85; still 0/100 vs the bot; blocks less than before. A habit, not tactics.

### Changed
- Backend split into `brain/` (runtime), `brain/experiments/` (milestone CLIs,
  figures, stats) and `brain/assets/` (committed data); `models/` split into
  `base`, `placeholder`, `connectome`, `registry`. Lint with ruff.


## [0.2.0] - 2026-09-16

The board became a real-time 3D scene.

### Added
- Three.js scene rendered with React Three Fiber: an extruded board with all
  forty-two holes punched through it, chips that fall and settle, a low-poly
  fly hovering overhead, and an instanced grass field drawn in one call.
- Orbit controls, with a pointer-travel threshold so an orbit drag is never
  mistaken for a column click.
- A camera rig that reframes the board for the current canvas aspect, so the
  board is never cropped on a phone.
- WebGL fallback: without a context the game renders the flat CSS board and
  stays fully playable.
- Per-column score bars in the activity panel, fed by the score vector the API
  already returned but the UI never showed.

### Changed
- Connectome visualisation rewritten: about nine thousand points, rim-weighted
  optic lobe shells, batched by region and brightness so a frame costs a couple
  of dozen draw-state changes.
- Telemetry moved into a single instrument-style row.
- Header compacted to one line.
- Status bar moved inside the game panel.

### Notes
- Still no connectome data. The header names the male *Drosophila* CNS
  connectome as the next target, not as something that is running.

## [0.1.0] - 2026-09-16

First playable milestone.

### Added
- Connect Four rules in `backend/game/logic.py`, with 45 tests covering wins in
  all four directions, draws, full columns and board validation.
- Placeholder heuristic fly opponent (`backend/game/bot.py`): takes wins, blocks
  losses, avoids gifting a win, then scores positions with a windowed heuristic.
- `FlyModel` protocol and `PlaceholderFlyModel` (`backend/models/placeholder.py`)
  as the seam for a future connectome-derived model.
- FastAPI service exposing `/health`, `/new-game` and `/move`.
- Next.js frontend: playable board with chip-drop animation, hover previews,
  winner banner, session counters, accessible column buttons and status bar.
- Animated connectome-style activity panel with staged sensory to motor
  activation, legend and telemetry sourced from the backend response.

### Notes
- No connectome data is used yet. Activity telemetry is synthetic and labelled
  as such in the UI.
