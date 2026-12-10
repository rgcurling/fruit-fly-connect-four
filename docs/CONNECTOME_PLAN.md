# Connectome Plan: replace the placeholder fly with a real fruit fly brain

This is the brief for Claude Code. Read it fully before doing anything.

## 1. Goal

Replace `PlaceholderFlyModel` (hand-written heuristic + synthetic telemetry) with a model whose moves come from a whole-brain spiking simulation of the adult *Drosophila* brain built from the FlyWire connectome. Stretch goal: train it with biologically plausible learning so we can honestly say "we trained a digital fruit fly brain to play Connect Four."

This build is also being filmed for a YouTube video (channel: CurlingCommits). The working rules in section 3 exist so the process makes good, honest footage.

## 2. Current state (do not break)

- `backend/models/placeholder.py` defines the seam:
  - `FlyModel.predict(board, player=FLY) -> PolicyOutput`
  - `PolicyOutput(column: int, scores: List[float] (length 7, 0 for full columns), activity: ActivityTrace, model: str, notes: str)`
  - `ActivityTrace(neurons_fired, spikes, motor_spikes, sim_time_ms)` (all ints)
  - `get_fly_model()` returns the process-wide model.
- Board: 6x7, row 0 is the top, values `0` empty, `1` human, `-1` fly (`FLY`).
- `backend/main.py` exposes `/move`, `/health`, `/new-game`. The response schema must not change.
- 45 backend tests must keep passing. Game rules live in `backend/game/logic.py` (no framework imports).
- Frontend calls only `requestFlyMove`. Do not touch the frontend until M4.
- `backend/game/bot.py` (`HeuristicFlyBot`) stays: it becomes a benchmark opponent.

## 3. Working rules (important)

1. **Milestones are gates.** Finish one milestone, report results (numbers, plots, surprises), commit, tag, then STOP and wait for Ryan before starting the next.
2. **Commit small and often** with descriptive messages. Tag each milestone: `m1-feasibility`, `m2-encoding`, `m3-first-moves`, `m4-integrated`, `m5-benchmarks`, `m6-learning`, `v1`.
3. **Keep a build log.** Append to `docs/BUILD_LOG.md` after every meaningful step: timestamp, what was tried, what happened, what it looked like, numbers. Failures and surprises are the most important entries. Never delete failed attempts from the log.
4. **Make it visible.** Every milestone produces at least one visual artifact in `docs/figures/` (PNG or short MP4/GIF): raster plots, activity on real neuron positions, win-rate curves, side-by-side comparisons. These become video footage.
5. **Honesty.** Never present heuristic or synthetic output as connectome output. Model names and `notes` must state exactly what drives the move (e.g. "FlyWire v783 LIF, fixed weights, readout: argmax over 7 descending-neuron groups"). Keep the placeholder selectable for comparison via an env var `FLY_MODEL=placeholder|connectome|connectome-shuffled|connectome-trained`.
6. **Ask before** downloads over 1 GB, installing system-level packages, or changing the API schema.
7. **Explain decisions.** When choosing input/output neurons, simulation parameters or learning rules, write a short rationale in the build log with the trade-offs considered. Ryan will narrate these choices.
8. **Recording (clips only).** Sessions are NOT recorded continuously; only short clips of notable moments.
   - At the start of each session run `./rec.sh start` (repo root symlink to `~/channel/channel-tools/rec.sh`). It launches OBS and starts a 2-minute replay buffer held in RAM; nothing is written to disk.
   - Wrap fly test runs (first simulation, first spikes, first move, the fly after a change) with `./rec.sh clip-start "label"` / `./rec.sh clip-stop`. For unplanned moments (surprising result, striking failure) run `./rec.sh save-replay "label"`. Note each clip in `docs/BUILD_LOG.md` with the time.
   - Run `./rec.sh stop` when Ryan ends the session.
   - Never put secrets, API keys or anything unrelated to this project on screen while recording.
9. Python 3.13 backend. Put new code under `backend/brain/` (simulation, encoding, decoding, learning) with tests under `backend/tests/`. Keep heavy dependencies in `backend/requirements-brain.txt`, separate from the API requirements.

## 4. Milestones

### M1: Feasibility (riskiest, do first)
- Use the open whole-brain leaky integrate-and-fire model from Shiu et al., *Nature* 2024 ("A Drosophila computational brain model reveals sensorimotor processing"), code at `github.com/philshiu/Drosophila_brain_model` (Brian2). Read its README to find the exact FlyWire connectivity and neuron annotation files it needs (prefer FlyWire release v783) and where to download them.
- Write `backend/brain/benchmark.py`: stimulate ~50 chosen sensory neurons with Poisson input for 150 ms of simulated time; report total neurons that spiked, total spikes, top 20 most active neurons with cell types, and wall-clock time (setup vs simulation separately).
- Try Brian2 runtime and C++ standalone modes; report which is faster on this Mac (Apple Silicon).
- **Done when:** one 150 ms simulation runs, with timings reported. Target: under ~10 s per decision after setup.
- **If too slow:** propose (do not implement yet) options: restrict to the subgraph within k synapses of chosen inputs/outputs; a PyTorch sparse LIF reimplementation on MPS; shorter windows.
- Figure: raster plot of the run.

### M2: Board to brain (encoding)
- Choose an input population and map the board to Poisson firing rates. Evaluate at least two options and recommend one:
  - **Olfactory projection neurons (PNs)**: feed the mushroom body (Kenyon cells), which is the fly's learning center. Best for M6.
  - **Visual columns**: retinotopic; "the fly sees the board."
- Encoding must distinguish empty / own piece / opponent piece for all 42 cells and should be symmetric under left-right board mirroring where sensible.
- **Done when:** same board gives reproducible activity (fixed seed); different boards give measurably different activity (report a distance metric across 100 random positions).
- Figure: activity for two different boards on real neuron positions.

### M3: Brain to move (decoding)
- Choose 7 output groups (e.g. mushroom body output neurons (MBONs) or descending neurons), count spikes over a window, `scores` = normalized group activity, mask full columns to 0, choose argmax legal column (random tie-break, seeded).
- Implement `ConnectomeFlyModel(FlyModel)` in `backend/models/connectome.py` returning real `ActivityTrace` values from the run (neurons_fired, spikes, motor_spikes = spikes in output groups, sim_time_ms = simulated time).
- **Done when:** 100% legal moves across 200 random positions; tests added.
- Record the first 10 moves on an empty board and what they look like. "It always plays column 3" is a valid, important result: log it.

### M4: Integrate into the app
- `get_fly_model()` selects via `FLY_MODEL` env var; default stays placeholder until Ryan switches it.
- Frontend: replace the synthetic point cloud in `ConnectomeCanvas.tsx` with real neuron soma positions (downsampled, e.g. 10k points) colored by region, lighting up with real spikes returned from the backend. Extend the API only if needed, additively, and ask first.
- Update the README "What is a placeholder" table honestly.
- **Done when:** the full game runs end to end on the connectome model with the real activity panel.

### M5: Benchmarks
- `backend/brain/tournament.py`: 100 games each (fly plays both first and second): connectome vs random, connectome vs `HeuristicFlyBot`, and **connectome-shuffled** (degree-preserving shuffle of the connectome, same encoder/decoder) vs random.
- Report win/draw/loss with confidence intervals. The shuffled control answers "does the real wiring matter?"
- Figure: results bar chart; table in the build log.

### M6 (stretch): Learning with the fly's own learning circuit
- Freeze all weights except Kenyon cell to MBON synapses. Implement a three-factor, dopamine-style rule (eligibility trace x reward), reward +1 win, -1 loss, 0 draw. Train against random, then against the heuristic.
- Track win rate over training games; compare to M5 baselines and to the shuffled connectome with the same learning rule.
- **Done when:** a win-rate-over-games curve exists, positive or not. Model name `connectome-trained` with notes stating exactly which synapses changed.
- Figure: learning curve; before/after MBON weight change visualization.

### M7: Final
- Clean showcase run, README updated with results, credits and licenses, tag `v1`.

## 5. Credits and licenses (verify, do not assume)
- FlyWire connectome: Dorkenwald et al., "Neuronal wiring diagram of an adult brain," *Nature* 634 (2024). Check the data license and required attribution.
- Brain model: Shiu et al., *Nature* 2024. Check the code license before vendoring; prefer cloning as a dependency or reimplementing with attribution.
- FlyBody (already credited, Apache 2.0).
- Add a "Credits" section to the README.

## 6. Out of scope
- Physics-based motor control of the 3D fly body.
- Any data, code or systems from Ryan's employer.
- Claims about real insect intelligence beyond what the experiments show.
