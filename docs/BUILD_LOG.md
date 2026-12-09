# Build log: a real fruit fly brain plays Connect Four

Append-only. Failures and surprises stay in. Times are local (America, Mac M3 / 16 GB, macOS 26.2).

---

## 2026-12-08 21:55 · Session 1 setup

- Recording: no `rec.sh` existed. Installed OBS 33.0.3 (Homebrew cask) and wrote `rec.sh` (lives in `~/channel/channel-tools/`, symlinked into the repo root, gitignored). OBS is driven over obs-websocket on localhost:4455 with a random password stored in an owner-only file.
- **Change of plan (Ryan):** no continuous session recording. Only short clips of test moments: `./rec.sh clip-start "label"` / `clip-stop`, plus a 2-minute in-RAM replay buffer for unplanned moments (`save-replay`). Rule 8 in `docs/CONNECTOME_PLAN.md` updated to match. Also helps disk: only 7 GB free at the start.
- 5 s test clip verified with ffprobe: 1920x1080 H.264 30 fps + AAC, ~600 KB. **Surprise:** the mic track is digital silence (-91 dB): the default input is the MacBook Air built-in mic, likely off with the lid closed. Fine for voice-over later.
- Baseline: 45/45 backend tests pass. Tagged the untouched app as `v0-placeholder` (fbdd6a5).

## 2026-12-08 22:04 · M1: getting the brain model and data

- Brain model: Shiu et al. 2024, `github.com/philshiu/Drosophila_brain_model` @ `91bdd1e` (MIT license). Sparse, shallow clone into `external/` (gitignored), v783 files only: the repo ships the FlyWire v783 graph itself (`Completeness_783.csv` 3 MB, `Connectivity_783.parquet` 101 MB). No download over 1 GB was needed.
- Cell types and soma positions: `flyconnectome/flywire_annotations` Supplemental file 1 (32 MB TSV). The repo has no license file; its README asks to cite Schlegel et al. 2024 and Dorkenwald et al. 2024 (plus Berg et al. 2026, Tastekin et al. 2026, Matsliah et al. 2024 for newer annotations). Check before M7 credits.
- What the data is: **138,639 neurons, 15,091,983 connections (pre/post pairs), 54,492,922 synapses**. 40% of connections are inhibitory (sign from predicted neurotransmitter). Synapse count per connection: median 2, max 2,405. Annotation coverage 99.99%.
- Sensory neurons in the annotations: 11,391 visual, 2,667 mechanosensory, 2,282 olfactory, 336 gustatory, 74 hygrosensory, 29 thermosensory.
- The paper's 21 "sugarR" gustatory neurons (v630 IDs): **20/21 still exist in v783** (one root ID changed between releases). They are annotated `gustatory` LB3b/c/d and LB4b, `side=left` (the paper calls them right; FlyWire flipped its side convention, worth remembering). MN9 (proboscis motor neuron, the paper's headline readout) exists in v783.
- Brian2 2.11.0 installs cleanly on Python 3.13 (with Cython 3.3, numpy 2.5, Apple clang 16).

## 2026-12-08 22:06 · M1: simulator design decisions

- **Build once, run many.** The reference `model.py` rebuilds the whole brain for every trial. For a game we need many short runs on one network, so `backend/brain/sim.py` builds the network once and only changes the input rates between runs (runtime: `store()/restore()`; C++ standalone: `device.run(run_args=...)`, no recompile).
- **Inputs as one `PoissonGroup`** (one source per input neuron, 1:1 synapse, 68.75 mV kick onto `v` = `w_syn * f_poi`), instead of one `PoissonInput` object per neuron. Same input statistics; the rates become a variable, so M2's board encoder can change which neurons are driven, and how hard, without a rebuild. Trade-off: the pool of *possible* input neurons is fixed at build time (they get refractory period 0, like in the reference).
- Model constants are Shiu et al.'s defaults unchanged (v_th -45 mV, v_rest -52 mV, tau_m 20 ms, tau_syn 5 ms, refractory 2.2 ms, delay 1.8 ms, 0.275 mV/synapse, 150 Hz input, dt 0.1 ms). One deviation: the reference reset also writes `w = 0`, which isn't a neuron variable; ours resets `v` and `g` only.
- **Benchmark stimuli** (both on the same built network):
  - `olfactory50`: 50 olfactory receptor neurons (ORNs) sampled with seed 783 from the 2,282 annotated olfactory neurons. Matches the plan's "~50 sensory neurons" and previews the olfactory input option for M2.
  - `sugar`: the paper's sugar GRNs (20 in v783). Chosen as a correctness check because the paper's main result is that they drive MN9 (proboscis extension). If we reproduce that, the simulator is wired right.
- Toy test first (3 neurons: input -> excitatory target, input -> inhibitory target) in both modes: correct propagation, rate changes take effect without recompiling. Runtime mode's first-ever run took 13 s (one-time Cython compile, then cached).

## 2026-12-08 22:08 · M1: FIRST WHOLE-BRAIN SIMULATION (clip saved)

- Clip: `Replay_2026-12-08_22-08-47-first-whole-brain-simulation.mkv` (last 2 min of screen, saved at 22:08:47).
- Runtime mode, 150 ms simulated: **whole process 5.25 s** including loading the data and building all 15.1M connections. Peak memory 2.4 GB. I expected the build to take minutes; Brian2 connects from arrays in one vectorized step.

## 2026-12-08 22:10 · M1: C++ standalone crashed (Brian2 bug), fixed

- `neu.rfc[index_array] = 0*ms` raises `ValueError: truth value of an array is ambiguous` inside Brian2 2.11's `cpp_standalone` device (`variableview_set_with_index_array`). The toy test missed it because it had a single input neuron. Workaround: build the full refractory array in numpy and assign it whole.

## 2026-12-08 22:12 · M1 results (`python -m brain.benchmark`)

Apple M3, 8 cores, 16 GB. 150 ms simulated per run, 3 runs per stimulus, same built network.

| | Runtime (Cython) | C++ standalone |
|---|---|---|
| Load data (parquet + csv) | 0.2-0.4 s | 0.2 s |
| Build network (15.1M connections) | 1.0 s | 0.2 s construct + **3.0 s codegen/compile** |
| One-time Cython compile (cold cache) | ~10-15 s, once ever | n/a |
| **Per decision, olfactory50** | **0.53 s** (first 0.69 s) | 0.85 s (first 1.24 s) |
| **Per decision, sugar** | **0.43 s** | 0.69 s |
| Disk | Cython cache only | 601 MB build dir |
| Runs differ (fresh randomness) | yes | **no: identical spikes every run** (seed baked in at build) |

- **Winner: runtime mode.** It's ~20x under the 10 s/decision target, so none of the "too slow" fallbacks (subgraph, PyTorch/MPS, shorter windows) are needed. Standalone loses because every `device.run` launches a fresh binary that re-reads 15M synapses from disk; its simulation loop is fast, but the I/O eats it. (No OpenMP: Apple clang ships without libomp, and installing it is a system-level change, not worth it at these numbers.)
- **Correctness check passed: MN9 fires 12 spikes in 150 ms (80 Hz)** under sugar-GRN drive, together with other proboscis motor neurons (CB0700, MNx01) and descending neurons DNge031/DNge059. The most active non-input neurons are two CB0248s (central, both sides). Our build reproduces Shiu et al.'s headline result on v783.
- Activity: sugar drives 287-320 neurons (1.6-1.9k spikes); olfactory50 drives **~8,000 neurons (60k spikes)**.
- **Surprise: olfactory drive saturates the antennal lobe.** The top 20 for olfactory50 are all antennal lobe local interneurons (lLN, il3LN, v2LN types) plus both APL neurons at 260-300 Hz, near the model's ceiling (refractory 2.2 ms + reset). The raster shows a recruitment wave from 20-120 ms, then a dense tonic block. Implication for M2: 50 ORNs at 150 Hz is far too strong for an olfactory encoder. We'll need lower rates and/or fewer inputs per cell, or the board will be "all smell, no information". Shiu et al. validated mostly gustatory and mechanosensory pathways, so olfactory behaviour here is untested territory.
- Raster plots: `docs/figures/m1_raster_olfactory50.png`, `docs/figures/m1_raster_sugar.png`. Raw numbers: `docs/results/m1_benchmark_*.json`, `docs/results/m1_top20_*.json`.
- Tests: 50 pass (45 original + 5 new simulator tests on hand-built networks).
