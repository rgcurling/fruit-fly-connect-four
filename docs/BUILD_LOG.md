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

## 2026-12-08 22:09 · M1: C++ standalone crashed (Brian2 bug), fixed

- `neu.rfc[index_array] = 0*ms` raises `ValueError: truth value of an array is ambiguous` inside Brian2 2.11's `cpp_standalone` device (`variableview_set_with_index_array`). The toy test missed it because it had a single input neuron. Workaround: build the full refractory array in numpy and assign it whole.

## 2026-12-08 22:09 · M1 results (`python -m brain.benchmark`)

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

## 2026-12-08 22:14 · M2 start: two board encoders

Both encoders give every (row, col, state) slot its own input, drive every cell in every state (so an empty board is not silence), and are exactly left-right symmetric: mirroring the board drives the hemisphere/eye-swapped input (tested on 50 random boards).

- **Smell (`pn`)**: 72 bilateral glomerulus types (69 uniglomerular + 3 smallest multiglomerular). A cell on the left half of the board drives the left PN of its type, the mirror cell the right PN of the same type, the centre column both. One PN per type per side (the one with most output synapses) so every slot gets equal drive. First version used all PNs of the type: 1 to 11 neurons per slot, i.e. some cells "shouted" 11x louder. Type-to-slot assignment is a seeded random permutation; there is no natural order of smells.
- **Vision (`visual`), first attempt failed**: R1-6 = empty, R7 = own, R8 = opponent, retinotopy from FlyWire positions. Two problems. (1) Independent row/column quantile bins on a curved sheet left some grid cells with 0 neurons for a state, so that state was invisible there. (2) Plotting the positions showed R7/R8 points scattered along the axons (lamina and medulla mixed): no usable retinotopic map. R1-6 form a clean lamina sheet.
- **Vision, second version**: R1-6 only, 6x7 equal-count patches per eye (rows by dorsal-ventral quantile, then columns by quantile *within each row*), 92-97 neurons per patch per eye. The state is a **brightness code**: empty 0.25, fly's red piece 0.6, human's yellow piece 1.0 x base rate. Rationale: flies are nearly blind to red and yellow is bright in R1-6's range, so a fly would see yellow as brighter than red; empty lowest so pieces stand out. This is a modelling choice, not a measurement. The right eye sees the board mirrored in its own (mirrored) frame, which makes mirroring the board swap the eyes exactly. Trade-off vs. the smell encoder: states differ by *rate*, not by *which* neurons, so they're noisier to tell apart.
- Also checked: my first mirror test failed both encoders, but the test was wrong (it compared neuron counts, and hemispheres have different numbers of neurons per type). Fixed the test, not the encoders.

## 2026-12-08 22:20 · M2: SURPRISE: smell input sends the brain into a runaway state

- Rate sweep, smell encoder, 20 random positions: at **every** input rate (10, 25, 50, 100 Hz) about **9,300-9,600 neurons fire** and the board signal (between-board distance / same-board noise) is **1.03-1.16**, i.e. the boards are barely distinguishable.
- Timeline at 10 Hz (empty board): for the first ~35 ms the 48 driven PNs fire 12 spikes total, as expected. Then at ~40 ms the network **ignites**: ~6,600 spikes per 10 ms from then on, ~3,900 of 5,177 Kenyon cells active, and the input PNs themselves pushed to ~450 Hz by feedback. A dozen PN spikes are enough to tip it.
- Tried: (B) normal 2.2 ms refractory for input neurons (the reference uses 0): still ignites, 7,650 active. (C) B + delete all 293,762 KC->KC connections: still ignites, 7,070 active. Higher input rates only make it ignite sooner (at 100 Hz within the first 30 ms); the plateau is the same ~12k spikes / 30 ms.
- Interpretation: with Shiu et al.'s parameters, the olfactory system (antennal lobe, mushroom body, lateral horn) has a self-sustaining high-activity state that PN input switches on, and it erases what the input was. The model has no adaptation or homeostasis, so nothing turns it off within 150 ms. Shiu et al. validated gustatory and mechanosensory pathways; olfaction wasn't their test case. This explains M1's olfactory run (8,000 neurons). It is a property of the model, not of a real fly.
- Consequence: the smell encoder, as is, cannot carry the board. Fixing it would mean changing the brain model (weaker synapses, inhibition or adaptation), which would break comparability with the published model. Holding that for now.

## 2026-12-08 22:21 · M2: vision from the eye never reaches the brain

- Rate sweep, `visual` (R1-6), 20 positions: no runaway and boards are clearly distinguishable (board signal 1.5 at 25 Hz up to **3.0 at 200 Hz**), but **0 descending neurons and 0 MBONs fire** at any rate. Every active neuron is in the optic lobe.
- Traced it: R1-6 -> L1/L2/L3 (lamina) -> Tm1/Tm2/T1 and stops in the medulla, even at 400 Hz. The readout is 5-6 synapses further. Plausible reasons: early vision is graded (non-spiking) in real flies, which an LIF spiking model handles badly, and each R1-6 has only ~19 output synapses here.
- So **neither of the plan's two options works as-is**: smell reaches the brain but erases the board (runaway); vision from the eye keeps the board but never reaches the brain.

## 2026-12-08 22:24 · M2: option C, drive the optic lobe's *outputs* (visual projection neurons)

- Quick test: driving 32-300 random LC/LPLC neurons (lobula columnar projection neurons: the optic lobe's feature detectors for small objects, looming etc., which project into the central brain) reaches **30-162 descending neurons** with no runaway, scaling smoothly with input. Still "the fly sees the board", one level up: we stimulate the neurons that report *what* the eye sees, rather than photoreceptors.
- Problem: LC cell bodies sit in clusters, not in a map, so their positions say nothing about where they look.
- **Connectome-derived retinotopy**: give eye-layer neurons sheet coordinates from their positions, then let every downstream visual neuron take the synapse-weighted mean coordinate of its inputs, iterated 8 times. The wiring tells us where each LC looks.
  - Validation: propagated coordinates of medulla neurons vs their own (unused) positions: R^2 = 0.86-0.93 (Mi1, Tm1, Tm3, T4a). The map is real.
  - **Surprise 1**: seeding from R1-6, the left eye's LCs and even Mi1 only got dorsal-half coordinates (pile-up at the midline). The left lamina's ventral half does not pass a map on in FlyWire. My guess: incomplete lamina in the FAFB volume. Not verified.
  - **Surprise 2**: the two eyes are rotated relative to each other in the volume, so one shared PCA frame fit the left eye but tilted the right. Fixed with a per-eye PCA plus fixed sign conventions.
  - Final: seed from the medulla's one-per-column neurons (Mi1, Mi4, Mi9, Tm1, Tm2, Tm3; ~4,750 per eye), propagate to all 4,114 LC/LPLC. Both eyes get matching full-field maps. The optic chiasm flips front-back between lamina and medulla, which flips board columns the same way in both eyes, so the mirror symmetry is unchanged.
- Two state codes on the same 6x7 VPN patches:
  - `vpn-brightness`: whole patch, rate 0.25 / 0.6 / 1.0 (as `visual`).
  - `vpn-channels`: the 53 LC/LPLC types split into 3 families balanced by neuron count (17/18/18 types); empty / own / opponent each drive a different family in that cell's patch. States differ by *which feature detectors* fire. 9-16 neurons per patch per eye per state.
- Decision: **input neurons now keep the normal 2.2 ms refractory period** (reference: 0). With 0 they can be driven by network feedback at hundreds of Hz (seen in the PN runaway). A Poisson kick during refractoriness still lands on v and fires right after, so no input is lost; only the max rate is capped (~450 Hz).

Rate sweeps (20 positions, 10 same-board repeats; signal = between-board / same-board distance):

| encoder | rate | active | saturating >200 Hz | DNs active | signal all | signal DNs |
|---|---|---|---|---|---|---|
| pn | 10-100 Hz | 9,300-9,600 | 113-202 | ~150 | 1.03-1.16 | 1.03-1.09 |
| visual | 25-200 Hz | 29-1,256 | 0 | **0** | 1.5-3.0 | n/a |
| vpn-brightness | 50 Hz | 1,472 | 1 | 181 | 1.60 | 1.53 |
| vpn-brightness | 100 Hz | 2,177 | 8 | 200 | 1.98 | 1.75 |
| vpn-channels | 50 Hz | 1,309 | 0 | 169 | 3.09 | 2.01 |
| vpn-channels | 100 Hz | 1,781 | 6 | 187 | 4.18 | 2.68 |
| vpn-channels | **150 Hz** | 2,058 | 19 | 192 | 5.16 | **3.40** |
| vpn-channels | 200 Hz | 2,266 | 35 | 194 | 6.24 | 4.00 |

- "Which neurons" beats "how fast" (channels > brightness at every rate). Signal keeps climbing with rate, partly because Poisson input is relatively less noisy at higher rates; saturation grows too. **Chose 150 Hz**: the published model's default stimulation rate, <1% of active neurons saturating, DN signal 3.4.

> Correction (22:37): several headings above were written with estimated times, up to 26 min off. They are now corrected against file modification times and the OBS log; within-minute accuracy is not guaranteed.

## 2026-12-08 22:34 · M2 results: 100 random positions per encoder

`python -m brain.encoding_eval eval pn=50 visual=200 vpn-brightness=100 vpn-channels=150` (random legal unfinished positions, fly to move; 20 of them re-run with another seed for the noise floor). Distance = 1 - Pearson r of sqrt spike counts over all non-input neurons.

| | smell `pn` 50 Hz | eye `visual` 200 Hz | `vpn-brightness` 100 Hz | **`vpn-channels` 150 Hz** |
|---|---|---|---|---|
| non-input neurons active | 7,876 (runaway) | 1,114 | 2,317 | 2,035 |
| saturating (>200 Hz) | 150 | 0 | 10 | 15 |
| descending neurons active | 138 | **0** | 203 | 188 |
| MBONs active (of 96) | 66 | 0 | 7 | 7 |
| distance between boards | 0.005 | 0.218 | 0.051 | 0.117 |
| distance same board, other seed | 0.004 | 0.069 | 0.022 | 0.020 |
| **board signal, all** | 1.09 | 3.15 | 2.33 | **5.78** |
| **board signal, descending** | 1.02 | n/a | 1.86 | **4.06** |
| board signal, MBONs | 1.20 | n/a | 1.33 | 1.80 |
| same board + same seed = identical spikes | yes | yes | yes | yes |
| wall-clock per 150 ms decision | 0.60 s | 0.54 s | 0.57 s | 0.56 s |

**Done-when checks:** reproducible with a fixed seed (identical spike trains, all encoders), and different boards give measurably different activity: for `vpn-channels` the mean distance between boards is 5.8x the same-board noise floor (4.1x on descending neurons).

**Mirror symmetry of the *brain's* response.** The input is exactly mirror-symmetric (tests). For the response, the first metric (raw activity by cell type x side) was inconclusive: a mirrored board's activity correlated better with the *unswapped* original (0.96) than the side-swapped one (0.90), because the shared baseline pattern dominates. Second try, on residuals (activity minus the 100-position mean), 20 boards (`python -m brain.encoding_eval mirror`):

| residual correlation with mirror(board) | vpn-channels | visual |
|---|---|---|
| side-swapped board | 0.64 | 0.68 |
| unswapped board | 0.68 | 0.91 |
| unrelated board (chance) | 0.03 | -0.04 |

The board-specific response does mirror (0.64, far above chance), but it matches the unswapped response equally well. **What the brain responds to most is the board's *content* (how many empty / own / opponent cells), which mirroring leaves unchanged, more than *where* things are.** Each eye sees the whole board, so composition dominates. Risk for M3: choosing a column needs the *where*. Measure position sensitivity of the readout first.

**Recommendation: `vpn-channels` at 150 Hz.** Only encoder that (a) carries the board into the central brain and descending neurons and (b) doesn't trigger the runaway; best board signal everywhere. Story for the video: "the fly sees the board, and we plug the picture in where the eye hands it to the brain". Honest caveats: we skip the retina and early optic lobe (they don't pass a signal on in this model), and the empty / own / opponent families are an arbitrary split of LC types, not real colour vision.

Figure (clip `2026-12-08_22-36-01-m2-board-activity-figure.mkv`): `docs/figures/m2_activity_two_boards.png`, 3 encoders x 2 boards at real neuron positions. Smell floods the central brain identically for both boards; the eye encoder stays inside the optic lobes; VPN input spreads through the central brain differently per board.

## 2026-12-08 22:39 · M3 start: does the readout layer even see *where* the pieces are?

Checked on the M2 data before designing anything (100 positions, `vpn-channels` 150 Hz):
- 272 descending neurons (DNs) fire on >=10% of positions, split evenly 135 left / 134 right / 3 midline, 149 cell types. Includes **DNa02**, a known steering DN for turning.
- Cross-validated linear fit of each responsive DN's spikes: from piece *counts* only (2 features) median R^2 0.25; from pieces *per column* (14 features) 0.24. Knowing where the pieces are does not help predict DN activity beyond knowing how many there are.
- There is a weak left-right signal: left-minus-right DN spikes vs left-minus-right piece count, r = 0.22.

## 2026-12-08 22:41 · M3: decoder design

- **Readout: descending neurons.** MBONs (the plan's other suggestion) barely respond to this input (7 of 96 active), DNs do (~190), and DNs are the brain's actual output to the body.
- **7 mirror-paired groups.** The 149 responsive DN types are split into 4 sets by a greedy activity balance (set 3 gets half the per-side load because both its sides vote). Set k < 3: left-brain members vote for column k, right-brain members for column 6-k; set 3, both sides, column 3. With the mirror-symmetric encoder this means a mirror-symmetric brain would answer mirrored boards with mirrored moves. Which set gets which column is arbitrary. Group sizes 34-41 neurons.
- **Each group is z-scored against its own baseline** (mean/SD over 100 reference positions, seed 2: not the M2 positions used to pick the pool, nor the M3 test positions). Without this the most active group would win every time, giving "always the same column" by construction instead of by anything the brain does. Baselines: 120-132 spikes per group per 150 ms; left groups (0-2) run slightly hotter than right (4-6), SD 12-23.
- Column = argmax z over legal columns; ties by an RNG seeded from the board. `scores` = sigmoid(z), 0 for full columns. Simulation seed = hash of the board, so the same position always gives the same move (no flicker in the app).
- `backend/brain/decoder_vpn_channels.json` stores groups (as FlyWire root IDs) and baselines. `backend/brain/policy.py` runs the loop; `backend/models/connectome.py` is `ConnectomeFlyModel(FlyModel)`, not yet wired into the app (M4).

## 2026-12-08 22:43 · M3: THE FLY'S FIRST MOVES (clip `2026-12-08_22-43-47-m3-first-fly-moves.mkv`)

- Empty board, app's deterministic seed: **column 0** (the far left edge).
- Empty board, seeds 0-9: **3, 0, 0, 0, 0, 0, 0, 3, 0, 0**: column 0 eight times, column 3 twice.
- A game vs a random human, first 10 fly moves: **0, 3, 5, 3, 3, 3, 1, 1, 1, 1**. Not stuck on one column; it changes with the board, with streaks.
- Interpretation: on an empty board every cell drives the "empty" family identically, and group 0 (left-brain set 0) is most surprised by that. Not a strategy, a bias of the readout on one particular input.

## 2026-12-08 22:48 · M3 results: 200 random positions (`python -m brain.decoding eval`)

Test positions: seed 3 (not used to pick the readout pool or baselines). Chance = what a uniformly random legal move would score. p = two-sided exact binomial vs the mean chance rate (approximate, since chance differs per position).

- **Legal moves: 200/200 (0 illegal).** Done-when condition met. Also covered by tests (full column never chosen, full board rejected).
- **Speed:** 0.49 s per decision on average (max 0.70 s), ~3 s one-time setup.
- **Column use** (fly vs ~29 each for random): 33, 20, 15, **58**, 36, 14, 24 (chi^2 = 48, p < 0.001). It strongly prefers the centre column and avoids 2 and 5. That looks like good Connect Four instinct (the centre is the best column) but it isn't: the centre group is the only one that pools DNs from *both* hemispheres, so its statistics differ from the one-sided groups even after z-scoring. A readout artefact, and I'll say so on camera.

| behaviour (n = 50) | fly | random | p |
|---|---|---|---|
| same move when only the simulation seed changes | **50%** | 15% | 6e-9 |
| mirrored board -> mirrored move | **26%** | 15% | 0.044 |
| takes an available winning move | 12% | 18% | 0.36 |
| blocks the opponent's winning move | 28% | 18% | 0.096 |

- **What this says.** The board genuinely drives the choice (same board -> same move half the time, vs 15% by chance) and there's a weak but real mirror symmetry, so information flows from board to move through the real wiring. But there's **no tactical skill**: it doesn't take wins or block above chance. Expected for fixed, untrained wiring that has never seen Connect Four; nothing in the circuit knows what "four in a row" is.
- Half the decisions change with the seed alone: the 150 ms Poisson input is noisy. The app uses a board-derived seed, so the same position always gets the same move, but that's a choice, not stability of the brain.
- Figure: `docs/figures/m3_moves.png`. Raw: `docs/results/m3_decoding_eval.json`.
- Tests: 79 pass (45 original + 34 brain), including the real model on 5 positions.

**For M4/M5:** the "fixed wiring, no training" fly will likely play close to random in games (M5 will measure it, along with the shuffled-wiring control). M6 learning is where skill could come from, but the plan's KC->MBON learning circuit is nearly silent with this input (7/96 MBONs active); worth rethinking before M6.

## 2026-12-08 23:00 · M4: the real brain is in the app

**What was built** (Ryan chose the plan's full version over keeping the old panel):
- `FLY_MODEL=placeholder|connectome` selects the model at startup (default still `placeholder`). `connectome-shuffled` / `connectome-trained` fail with a clear "arrives in M5 / M6" error. A bad value fails fast at startup.
- **API 0.2.0, additive only** (approved by Ryan): `MoveResponse.brain_activity`, null for the placeholder. For the connectome model, per display-atlas neuron that fired: spike count, first and last spike time, plus which neurons the board stimulated. No existing field changed.
- **Display atlas** (`python -m brain.atlas`): 10,000 of 138,639 neurons at their FlyWire positions (front view), written to `frontend/public/brain/atlas.json` (126 KB), root IDs mirrored in `backend/brain/atlas_v783_10k.json`. Contents: 270 of the 272 readout DNs (2 have no position), 2,745 board-input neurons, every neuron that fired on >=10% of M2 positions, region-proportional random fill. By region: 6,284 optic, 3,148 central, 313 descending/motor, 255 other.
- **Panel**: while the backend computes, the real brain is shown dim and still, labelled "SIMULATING 150 MS OF BRAIN ACTIVITY". No fake spikes. When the answer arrives, the actual 150 ms is replayed 16x slower with a sim-time clock: a neuron flashes at its first spike, stays lit until its last (brighter = more spikes), then keeps a faint afterglow; board-stimulated neurons green; at the end the descending neurons that voted for the chosen column glow red. The placeholder keeps its synthetic cloud and caveat, unchanged.
- The model warms up at server start (brain ready ~3 s after launch); client request timeout raised 10 s -> 30 s for a cold first move.

**Bug caught by running the real app (tests missed it):** Brian2 installs a SIGINT handler when imported, which Python only allows on the main thread. The warm-up thread crashed on import, and the first `/move` (FastAPI runs sync routes in worker threads) would have too. The tests passed only because pytest had already imported Brian2 on the main thread. Fix: import Brian2 on the main thread in the startup hook, then warm up in the background. Brian2's handler hands Ctrl+C to uvicorn's when no simulation is running, so shutdown still works.

**Honesty fix:** my first panel caption read "3,016 of these 10,000 neurons fired", which suggests ~30% of the brain is active; really it's ~2% (3,134 of 138,639). The atlas over-samples neurons that usually fire. Caption now says "... of the 10,000 shown fired (view favours active neurons)", and the README says the same.

**End-to-end check** (backend `FLY_MODEL=connectome` + `next dev`, headless Chrome via Playwright driving the real page): 4 human moves, 4 fly answers all from `connectome-flywire-v783` (columns 0, 4, 3, 3), ~3,050-3,280 neurons fired per move, ~3,000 lit in the view, zero console errors, chips land where the backend said. Placeholder mode re-checked the same way: unchanged, `brain_activity: null`.

- Figures: `docs/figures/m4_panel_replay.png` (t = 29.5 ms into the replay), `m4_panel_after.png`, `m4_app_connectome.png` (whole app), `m4_panel_placeholder.png` (for comparison).
- README: "What is real and what is a placeholder" table rewritten for both models, results so far, brain setup, API field, test count.
- Tests: 85 pass (new: FLY_MODEL selection, placeholder `brain_activity` null, full `/move` through the real brain checked against the atlas). Frontend: `tsc` and `eslint` clean.
- No clip: the end-to-end run was in a headless browser, so nothing was on screen. Best footage is Ryan playing it himself (`FLY_MODEL=connectome`).

## 2026-12-08 23:15 · M5: the shuffled-wiring control

- `brain/shuffle.py`: degree-preserving shuffle (seed 783). Every connection keeps its sender, synapse count and sign (sign comes from the sender's neurotransmitter); only its target is reshuffled, so every neuron keeps exactly its number of inputs and outputs. Self-loops and duplicate pairs repaired. Result: 0 bad edges, **only 0.6% of real connections survive by chance**.
- **Bug caught by my own check:** the first repair step swapped targets with random "partner" edges that could repeat or overlap the bad set, so some targets were copied and others lost, and in-degrees changed. Fixed by re-dealing targets *within* one set of distinct edges. Now verified: in- and out-degrees identical to the real brain.
- Same input neurons, readout groups and simulation as the real fly (chosen on the real wiring); only the readout baselines are re-measured on the shuffled brain, so it isn't penalised for a different "normal" activity level.
- **The real wiring routes the picture to the output far better** (same 15 boards):

| | real | shuffled |
|---|---|---|
| central-brain neurons active | 1,483 | 669 |
| descending neurons active | 188 | 46 |
| spikes reaching descending neurons | 877 | 117 (7.5x fewer) |
| board signal, whole brain | 6.2 | 3.2 |
| board signal at descending neurons | 3.9 | 3.6 |

- Selectable in the app as `FLY_MODEL=connectome-shuffled`; the panel labels it "Control brain" and says what was scrambled (my first version would have claimed it was "wired exactly as in FlyWire"; fixed before shipping).

## 2026-12-09 00:31 · M5 results: 100-game tournaments (`python -m brain.tournament`)

Three brain match-ups ran in parallel (~20-28 min each; ~4-6 s per game). Every game has its own seed; the subject moves first in half. CIs: Wilson 95%. p: two-sided Fisher exact on wins.

| match-up (subject first) | W / D / L | win 95% CI | wins moving 1st / 2nd | wins by vertical / horizontal / diagonal | repeats own previous column |
|---|---|---|---|---|---|
| heuristic bot vs random | 100 / 0 / 0 | 96-100% | 50/50, 50/50 | 57 / 40 / 3 | 55% |
| **real fly brain vs random** | **70 / 0 / 30** | **60-78%** | 35/50, 35/50 | **50** / 7 / 13 | **39%** |
| shuffled brain vs random | 57 / 0 / 43 | 47-66% | 33/50, 24/50 | 54 / 1 / 2 | 42% |
| column-habit-only vs random | 55 / 0 / 45 | 45-64% | 34/50, 21/50 | 32 / 16 / 7 | 18% |
| random vs random | 51 / 0 / 49 | 41-61% | 29/50, 22/50 | 16 / 21 / 14 | 12% |
| **real fly brain vs heuristic bot** | **0 / 0 / 100** | 0-4% | 0/50, 0/50 | n/a | 40% |

- **Surprise: the untrained real fly beats random play 70% of the time** (vs 51% for a random player, p = 0.009), even though M3 showed no tactical skill.
- **Why, part 1: it's not just its column preference.** New control `habit-vs-random`: a player that picks columns with exactly the fly's tournament frequencies (29% centre, 18% column 0, ...) but never looks at the board. It wins only 55% (fly vs habit p = 0.04).
- **Why, part 2: it builds towers.** 50 of its 70 wins are vertical. It replays the column of its own previous move 39% of the time (random 12%, habit 18%). A random opponent rarely blocks a tower. So it does react to the board, to its own pieces specifically, but that's a reflex, not strategy.
- **The tower habit is shared by the shuffled brain** (42% repeats, 54/57 wins vertical). So it most likely comes from how the board is fed in and read out (own pieces in a column change that column's input), not from the real wiring.
- **Real vs shuffled: 70 vs 57 wins, p = 0.078.** The real wiring looks better, but 100 games per side can't settle it. ~300 per side would.
- **Against a competent opponent it never wins:** 0/100 vs the heuristic bot (games last 9.2 moves on average: the bot blocks towers and wins fast).
- Heuristic bot note: it went 100/100 here, but it's a one-ply lookahead and random play can fork it (it loses game 1 moving second in the unit test).
- Figure: `docs/figures/m5_tournament.png`. Raw games: `docs/results/m5_*.json` (every move of every game). Summary: `docs/results/m5_summary.json`.

## 2026-12-09 00:35 · M5: clips, including one that failed

- **Failed:** I played the fly in a visible Chrome window while OBS recorded (23:25). The window opened *behind* Cursor (macOS doesn't raise a script-launched window), so OBS captured 97 s of the editor, with Ryan's account email in the sidebar. Not usable: `2026-12-08_23-25-46-claude-plays-the-real-fly-brain.mkv`.
- **Fix:** record the page itself with Playwright's video capture (1920x1080, clean, no desktop or personal info), converted to MP4. Two more failures on the way: Playwright needed its own 1 MB ffmpeg build, and clicks timed out while the three tournaments saturated the CPU / video capture throttled frames (Playwright's "element is stable" check never settled; the page layout was verified stable, so I click after confirming the button is enabled).
- `2026-12-09_00-35-35-claude-vs-real-fly-brain-game.mp4` (2 min): Claude vs the real fly, Claude wins in 6. Claude's moves come from a simple rule (win if possible, block if needed, else prefer the centre), not hand-picked.
- `2026-12-09_00-39-56-claude-vs-shuffled-brain-game.mp4` (31 s): same vs the shuffled brain, which never blocks the centre tower and loses in 4. The panel shows "Control brain" and 56 motor spikes vs ~800 for the real fly.

## 2026-12-09 19:05 · M6 design: why not the mushroom body (yet)

- The plan's learning site is Kenyon cell → MBON. Measured under our board input: **0 of 5,177 Kenyon cells fire on any of 100 positions** (MBONs ~7 active, DANs ~5). The visual projection neurons we drive don't reach the mushroom body, so a KC→MBON rule would have nothing to learn from.
- Chosen with Ryan (option A): learn on the **existing synapses onto the 270 readout descending neurons**, 140,413 connections (89,371 excitatory, 51,042 inhibitory). Honest framing: this is output-layer learning on real wiring, not a known fly learning site. Mushroom-body route (option B: a second input that reaches the KCs) is a stretch goal.
- Rule: three-factor. Eligibility = pre spikes × post spikes per 150 ms decision, signed by the softmax policy gradient (+(1-p) for the chosen column's group, -p for the others), discounted 0.85 per move before the game's end, gated by (reward - running mean). Strength factor per connection in [0, 4] × the synapse count; sign never flips. Code: `backend/brain/learning.py`.
- Sanity checks: rewriting the original weights reproduces the original spikes exactly; weight writes persist across runs (`BrainSim.set_weights` rewrites the stored initial state, because every run starts with `restore`). Sensitivity: +10% on one group's excitatory inputs moves that group's z by +1.75.

## 2026-12-09 19:37 · M6 pilots, including a bug that faked learning

- **Bug:** my first training loop never switched turns. When the fly moved first it played *every* piece and "won" in 4; when second, it never moved. Both pilots (η 0.05 and 0.15) showed exactly 50% training wins regardless of settings, which is how I caught it. Results discarded; regression test added (`test_training_game_alternates_turns`).
- First fix to the rule: normalising each update by the single most-eligible synapse made learning timid (only 4,540 synapses moved >1% in 60 games; spike-count products are heavy-tailed). Now normalised by the 99th percentile, steps clipped at η. Exploration temperature 0.5 → 0.3.
- **Corrected pilots, 100 training games each vs random**, then a greedy 100-game evaluation on the M5 game seeds (untrained: 70/100):
  - η 0.05: **79/100**; 21,378 synapses changed >1%, 119 silenced.
  - η 0.15: 77/100; 27,422 changed, 248 silenced.
  - The 20-game checkpoints during the pilots dipped (16 → 13); the 100-game evaluation shows that was noise. Training-game win rate (with exploration) reached 96% for η 0.05.
- Going with η 0.05 for the main runs: 600 games, real and shuffled in parallel, checkpoints every 100 games on 50 M5-seed games.

## 2026-12-09 20:40 · Repo cleanup while M6 trains (no behaviour change)

Commands in earlier entries used the old module paths; they moved:

| old | new |
|---|---|
| `python -m brain.benchmark` | `python -m brain.experiments.benchmark` |
| `python -m brain.encoding_eval …` | `python -m brain.experiments.encoding_eval …` |
| `python -m brain.decoding build/eval/first` | `python -m brain.experiments.decoding_eval build/eval/first` |
| `python -m brain.tournament …` | `python -m brain.experiments.tournament …` |
| `brain/learning.py` (M6) | `brain/plasticity.py` (rule, used by the app) + `brain/experiments/training.py` (trainer, CLI) |
| `brain/decoder_*.json`, `brain/atlas_v783_10k.json`, `brain/trained/` | `brain/assets/` |
| `models/placeholder.py` (types + selection) | `models/base.py`, `models/registry.py` |

- `brain/` is now the runtime library only; experiments, figures and stats live in `brain/experiments/`. Shared paths (`RESULTS_DIR`, `FIGURES_DIR`, `ASSETS_DIR`, `OUTPUT_DIR`) are defined once in `brain/data.py`; figure styling is shared helpers in `plots.py`.
- Checks: 94 tests pass; `ruff check .` (pyflakes rules) clean, after removing unused imports and one unused variable; every module imports; the regenerated M5 figure is pixel-identical to the committed one.
- The app now loads trained weights from `brain/assets/trained/weights_real_main.npz` directly (no copy step).

## 2026-12-09 21:40 · M6 results: 600 training games each, real vs shuffled

Training: 600 games vs random per brain (η 0.05, γ 0.85, τ 0.3), run in parallel 19:40-21:30 (paused ~25 min while the Mac slept; `caffeinate` from then on). Checkpoints every 100 games on 50 M5-seed games; final verdict on the full 100 M5 games, app readout (argmax, no exploration).

| brain | untrained (M5) | trained, 600 games | p (Fisher) | synapses changed >1% | silenced | at 4× |
|---|---|---|---|---|---|---|
| real FlyWire wiring | 70/100 | **76/100** (CI 67-83%) | 0.43 | 32,736 of 140,413 | 428 | 50 |
| shuffled wiring | 57/100 | **85/100** (CI 77-91%) | 2e-5 | 3,006 of 140,413 | 47 | 26 |
| real, trained, vs heuristic bot | 0/100 | **0/100** | | | | |

- **Learning works, but mostly on the scrambled brain.** Shuffled: 57 → 85, highly significant, by changing only ~3,000 synapses. Real: 70 → 76, within noise (the 100-game pilot reached 79, also n.s.). Trained shuffled vs trained real: 85 vs 76, p = 0.15.
- Checkpoint curve (50 games): real 36, 37, 40, 39, 37, 37, 37; shuffled 30, 43, 44, 41, 44, 45, 43. The shuffled brain jumps within 100 games and plateaus; the real brain never moves much.
- Interpretation (hypothesis, not tested yet): the trainable synapses sit at the output, so they learn to read whatever arrives. The shuffled brain's readout input is weak and mostly noise, so a few thousand re-weighted synapses make a big difference. The real brain's readout is dominated by strong, structured board-driven input (877 vs 117 DN spikes per move in M5) and a built-in tower habit, which this rule shifts but doesn't override. Against random play both end near the ceiling of a tower strategy (~80-85%).
- Still loses every game to the one-ply bot: nothing in the training signal against random play rewards blocking.
- Bug found while wrapping up: my module split left two `__main__` blocks in `training.py`, so every CLI command ran twice (harmless but slow; the final evals were stopped after their first pass). Fixed.
- Figure: `docs/figures/m6_learning_main.png`. Weights: `backend/brain/assets/trained/weights_{real,shuffled}_main.npz`; snapshots every 100 games kept locally for filming.

## 2026-12-09 23:12 · M6 final: tougher opponent, tactics test, verdict

**Moving first vs second** (600-game brain, 50 M5-seed games each): moving first 35 → **44**/50, moving second 35 → **32**/50. Training only helped when the fly moves first. In the app the human always moves first, so the trained fly doesn't play better there; 8 recorded app games agreed (untrained won 3/4, trained 1/4 vs a seeded random "casual player").

**Tougher-opponent curriculum** (continuing from the 600-game brains): 200 games vs `mixed:0.3` (heuristic move with p = 0.3, else random), then 200 vs `mixed:0.6`. New trainer options: `--init`, `--eval-opponent`, `--game-offset` (distinct training seeds per stage). Checkpoints vs `mixed:0.5` (50 games): real 24, 24, 24 | 24, 25, 25; shuffled flat at 22. Weights did move (real: 11,990 synapses changed >1% in stage 1, 3,759 in stage 2), so the rule ran; play didn't improve.

**Final tests, real brain** (100 M5 games; tactics = the same 50 + 50 positions as M3, seeds 4/5):

| real brain | vs random | vs heuristic bot | takes a win (chance ≈ 9/50) | blocks (chance ≈ 9/50) |
|---|---|---|---|---|
| untrained | 70 | 0 | 6/50 | 14/50 |
| 600 games vs random | 76 | 0 | 7/50 | 8/50 |
| + 400 vs tougher opponent | 79 | 0 | 7/50 | 7/50 |

- No version is significantly better than untrained vs random (79 vs 70: p ≈ 0.19). Blocking fell 14 → 7 (p ≈ 0.14, n.s., now below chance). Never beats the bot.
- **Verdict:** reward learning on the output synapses sharpened the fly's tower habit (helps vs random, mostly when moving first) and taught no tactics. The scrambled brain gained far more from the same rule (57 → 85) because its readout started from weak noise. The real wiring gave the fly instincts, not a learning advantage.
- App: `FLY_MODEL=connectome-trained` serves the 600-game brain (`weights_real_main.npz`); its notes and the panel text state the results above. `FLY_TRAINED_WEIGHTS=<npz>` serves any other saved brain (used for filming).
- Footage (rendered from data, `brain/experiments/footage.py`): learning-curve animation, one-move spike replay, real-vs-scrambled side by side, learned-change map. Learned changes were mostly *weakening*: total strength onto the readout 1,195,889 → 1,191,364 synapse-equivalents.
- Not done: the mushroom-body route (KCs silent under our input). Left as future work.
