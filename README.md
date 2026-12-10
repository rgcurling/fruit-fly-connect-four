# Connect Four vs. a Fruit Fly

> Can you outsmart a fruit fly's brain?

A playable Connect Four game against a fruit fly, with a live panel showing the
fly's brain activity while it decides.

**Read this first:** the fly can run on different "brains", chosen with the
`FLY_MODEL` environment variable on the backend:

- `FLY_MODEL=connectome`: every move is a 150 ms spiking simulation of the
  **whole adult fruit-fly brain** (138,639 neurons, 15.1M connections, FlyWire
  v783, model of Shiu et al. 2024). The neuron counts, spikes and the brain view
  are real outputs of that simulation. The wiring is fixed and untrained: the fly
  does not know the rules, and plays accordingly (see *Results*).
- `FLY_MODEL=connectome-trained`: the same brain after 600 practice games, with
  the strengths of the real synapses onto its decision neurons adjusted by a
  reward rule. It learned a habit, not tactics (see *Results*).
- `FLY_MODEL=connectome-shuffled`: a control brain with the same neurons but
  randomly rewired connections.
- `FLY_MODEL=placeholder` (the default): a hand-written heuristic with synthetic
  activity numbers, kept for comparison. The UI says so.

In both cases the fly's body animation is authored, not driven by neurons.
The build is documented step by step, failures included, in
[docs/BUILD_LOG.md](docs/BUILD_LOG.md); the plan is in
[docs/CONNECTOME_PLAN.md](docs/CONNECTOME_PLAN.md).

![The game mid-turn: the fly is thinking and the connectome panel is lit up](docs/screenshot.png)

---

## What the MVP does today

- A real-time 3D scene: the board stands in a grass field, chips fall into
  their slots under gravity, and a FlyBody-derived fruit fly waits across the
  board. Drag to orbit, click a column to drop.
- Full Connect Four: 6x7 board, human plays yellow and moves first, the fly
  plays red.
- Win detection in all four directions, draw detection, full-column rejection,
  and a restart flow with session counters for human wins, fly wins and draws.
- The fly's move comes from the Python backend over HTTP. The frontend never
  decides the fly's move.
- A turn runs: your chip drops, the game checks for a terminal state, the status
  becomes "FLY IS THINKING", the brain panel plays a staged activation, the
  backend answers, the fly carries one red chip to the chosen column, releases
  it into the board, returns to rest, and control returns to you. Input is
  blocked for the whole fly turn.
- The right-hand panel shows the fly's brain. With the connectome model it is
  10,000 real FlyWire neurons at their real positions, replaying the move's
  actual 150 ms of spikes 16x slower: board-stimulated visual neurons in green,
  then the central brain, then the descending neurons that chose the column in
  red. With the placeholder it is a synthetic, scripted point cloud (labelled
  as such).
- After each fly move the panel lists what the fly thought of every column,
  taken straight from the score vector the API returns.
- Keyboard and screen-reader support: a 3D canvas cannot be tabbed through, so
  the status bar carries real buttons for columns 1 to 7 and they are the
  supported keyboard path. Status changes are announced through an `aria-live`
  region, full columns are disabled, and focus rings are visible throughout.
- If the browser cannot provide a WebGL context the game falls back to a flat
  CSS board rather than showing a dead panel.

## What is real and what is a placeholder

| Piece | `FLY_MODEL=connectome` | `FLY_MODEL=placeholder` (default) |
|---|---|---|
| Fly policy | Whole-brain leaky integrate-and-fire simulation of the FlyWire v783 connectome (fixed weights; `connectome-trained` adjusts only the synapses onto the readout). Board -> visual projection neurons (LC/LPLC) -> 150 ms -> 7 groups of descending neurons -> column | Hand-written heuristic in `backend/game/bot.py` |
| `neurons_fired`, `spikes`, `motor_spikes`, `sim_time_ms` | Counted from the simulation (`motor_spikes` = spikes in the 7 readout groups) | Deterministic synthetic values derived from the board |
| Brain visualisation | 10,000 of the 138,639 real neurons at their FlyWire positions (front view), replaying the actual spikes 16x slower. The 10,000 over-sample neurons that usually fire | Original synthetic point cloud, fly-brain-shaped |
| Column scores | sigmoid of each readout group's activity relative to its baseline | Normalised heuristic scores |
| Fly body animation | Authored | Authored |

`connectome-shuffled` runs the same pipeline on a degree-preserving shuffle of
the wiring (every neuron keeps its number of connections; who connects to whom
is randomised). `connectome-trained` changes only the strengths of the 140,413
existing synapses onto the 270 readout neurons (sign kept, none added).

### Results (details and every number in the build log)

**Untrained (M3, M5)**

- 0 illegal moves in 200 random positions; ~0.5 s per move on an Apple M3.
- The board really drives the choice: with only the random seed changed, the fly
  repeats its move 50% of the time (15% by chance).
- No tactical skill: it takes an available win 12% of the time and blocks a
  threatened loss 28% of the time, both near chance.
- Yet it **beats a random player 70/100** (random vs random: 51), mostly by
  stacking towers: 50 of its 70 wins are vertical. It **loses 100/100** to the
  heuristic bot.
- The real wiring routes the board to the readout ~7.5x more strongly than the
  shuffled control (877 vs 117 readout spikes per move); the shuffled brain wins
  57/100 vs random (real vs shuffled p = 0.08, not settled).

**Trained (M6)**: reward-modulated three-factor rule (pre x post coincidence x
game outcome, softmax policy gradient) on the synapses onto the readout.

| 100-game tests | untrained | after training |
|---|---|---|
| real wiring vs random | 70 | 76 (600 games), 79 (+400 vs a tougher opponent); neither significant |
| shuffled wiring vs random | 57 | **85** (p = 2e-5) |
| real wiring vs heuristic bot | 0 | 0 |
| real wiring blocks a threat (50 positions) | 14 | 7 (below chance) |

- Training helped the real brain only when it moves first (35 -> 44 of 50), not
  second (35 -> 32). In the app the human moves first.
- **Verdict:** the rule sharpened a habit and taught no tactics. The scrambled
  brain learned more because its readout started from weak noise; the real
  wiring gave the fly instincts, not a learning advantage.
- Not tried: learning in the mushroom body, the fly's own learning centre. Its
  Kenyon cells stay silent under our visual input (0 of 5,177 fire).

### How the placeholder bot plays

In priority order:

1. If the fly can win immediately, it takes the win.
2. If the human can win next move, it blocks.
3. It heavily avoids any move that hands the human a win directly on top of it.
4. Everything else is scored with a windowed positional heuristic (own threes
   and twos up, opponent threes down) plus a pull toward the centre column.
5. Ties are broken uniformly at random, so repeated games differ.

It beats a random opponent 200 games out of 200, which is roughly the level this
milestone wants: good enough that beating it feels earned, simple enough that no
one mistakes it for a neural model.

---

## Architecture

```
frontend/                     Next.js 16 + React 19 + TypeScript + Tailwind v4
  app/
    layout.tsx                Fonts, metadata, dark theme shell
    page.tsx                  Composes the panels, holds the health probe
    globals.css               Design tokens, keyframes, reduced-motion rules
  components/
    TopNav.tsx                Title, About/Method/Data notes, PLAY / NEW GAME
    GamePanel.tsx             Scene host, status badge, winner banner, score
    GameScene.tsx             Loads the 3D scene, falls back without WebGL
    ConnectFourBoard.tsx      Flat CSS board, used only as that fallback
    FruitFly.tsx              Stylised fruit fly in SVG, for the same fallback
    BrainActivityPanel.tsx    Title, LIVE/IDLE, legend, stats, column scores
    ConnectomeCanvas.tsx      The animated point cloud (canvas 2D)
    StatusBar.tsx             State, instruction, accessible column buttons
    scene/
      Scene.tsx               Canvas, lights, fog, orbit controls
      CameraRig.tsx           Frames the board at any aspect ratio
      Board3D.tsx             Extruded frame with 42 holes punched through
      Chips.tsx               Falling chips with a settle bounce
      ColumnPicker.tsx        Pointer targets, hover ghost, drag/click split
      Grass.tsx               Instanced grass field, one draw call
      constants.ts            Shared board geometry and fly column anchors
    FlyActor/
      FlyActor.tsx            Embodied fly body and carried piece ownership
      FlyBodyModel.tsx        Loads the FlyBody-derived GLB and wing pivots
      useFlyAnimation.ts      Body state machine and frame-by-frame motion
      flyStates.ts            Fly phases and future motor request shape
  lib/
    types.ts                  Board and API types; mirrors the backend schema
    game.ts                   Client-side mirror of the rules, for instant UI
    api.ts                    The only place that talks to the backend
    status.ts                 Status labels, hints and announcements
    motion.ts                 prefers-reduced-motion hook for scene motion
    useConnectFour.ts         Turn flow: drop, evaluate, fly turn, terminal state

tools/
  flybody/
    convert_flybody.py        One-time FlyBody OBJ/XML to GLB converter
    source_manifest.json      Source files, modifications and omissions
    README.md                 Reproducible conversion notes

backend/                      Python 3.13 + FastAPI
  main.py                     Routes and request/response schemas only
  game/
    logic.py                  Canonical rules. No framework imports.
    bot.py                    The placeholder heuristic policy
  models/
    base.py                   FlyModel protocol, PolicyOutput, ActivityTrace
    placeholder.py            Heuristic policy with synthetic activity
    connectome.py             ConnectomeFlyModel: the real brain behind the seam
    registry.py               FLY_MODEL env var -> model
  brain/                      Whole-brain simulation (heavy deps: requirements-brain.txt)
    data.py                   FlyWire v783 graph + annotations loader, shared paths
    sim.py                    Brian2 LIF network, built once, rerun per move
    encoding.py               Board -> input neurons (and the encoders that failed)
    decoding.py               Descending-neuron readout -> column
    policy.py                 The full loop, thread-safe
    plasticity.py             M6: the learnable synapses and the reward rule
    shuffle.py                Degree-preserving rewiring (the control brain)
    atlas.py                  The 10,000-neuron display atlas for the frontend
    assets/                   Decoders, atlas IDs, trained weights (committed)
    experiments/              One CLI per milestone (M1-M6) + figures and stats
  tests/                      Rules, bot, API, models and the brain
```

Two rules keep this tidy:

- **Game logic never imports FastAPI.** `backend/game/logic.py` is plain Python
  and is what the tests exercise.
- **The frontend only ever calls `requestFlyMove`.** Swapping the model behind
  `/move` requires no frontend change at all.

The frontend keeps its own copy of the rules in `lib/game.ts` so hover previews,
chip landings and win highlighting are instant. The backend is the authority and
its test-suite is what pins the rules down.

### Embodied Fly

The game policy selects a Connect Four move, and a FlyBody-derived anatomical
fly visualization executes the corresponding embodied animation. The body layer
receives only the chosen column today:

```
Connect Four board
      ↓
Fly decision model
      ↓
chosen column
      ├── live neural visualization
      └── FlyBody-derived embodied animation
             ↓
          piece drop
```

The frontend keeps these systems separate:

- **Brain / decision:** the backend returns `column = 0..6`, score telemetry and
  activity (simulated or synthetic, depending on `FLY_MODEL`) through the
  existing `/move` contract.
- **Body / animation:** `FlyActor` turns that column into
  `idle -> thinking -> pickup -> travel -> hover -> release -> return`.
- **Game:** Connect Four rules and board state remain authoritative in the
  existing game layer.

To avoid duplicate red pieces, the fly's move is first stored as a pending move.
The board does not render that chip while the fly is carrying it. At the release
frame, `FlyActor` calls `commitFlyMove()`, the carried chip disappears, and the
real board chip starts the existing drop animation from the same height.

This is authored animation, not connectome motor control. The current body
motion is not generated by FlyBody physics, FlyWire neurons, biological motor
neurons or a real fly motor system. Future work can replace `playFlyMove(column)`
with a richer request such as `{ column, neuralActivity, motorState, confidence }`
without rewriting the scene.

#### FlyBody asset pipeline

The visible fly body is derived from
[TuragaLab/flybody](https://github.com/TuragaLab/flybody), an
anatomically-detailed MuJoCo model of the adult *Drosophila melanogaster* from
the Turaga Lab at HHMI Janelia Research Campus with Google DeepMind. The source
repository is Apache 2.0 and cites the associated DeepMind / Janelia work,
“Whole-body physics simulation of fruit fly locomotion.”

Only browser visualization assets are checked in. The converter uses
`flybody/fruitfly/assets/fruitfly.xml` for the kinematic tree, geom transforms,
materials and mesh scale, plus the visual OBJ meshes in
`flybody/fruitfly/assets/*.obj`. Those assets include recognizable head,
compound eyes, thorax, abdomen, wings and legs as separate anatomical meshes in
the MuJoCo model.

```
FlyBody fruitfly.xml + visual OBJ meshes
        ↓
tools/flybody/convert_flybody.py
        ↓
frontend/public/models/flybody.glb
        ↓
Three.js / React Three Fiber FlyActor
```

The conversion bakes the default pose, skips MuJoCo collision volumes, groups
meshes by material, decimates the geometry, converts from MuJoCo Z-up to glTF
Y-up, recenters and scales the model, maps flat MuJoCo materials to glTF PBR
materials, and splits the wings into hinge-relative nodes for animation. The
browser does not load MuJoCo, TensorFlow, Acme, FlyBody Python code or any
physics runtime.

The checked-in result is `frontend/public/models/flybody.glb`: one 874 KB GLB
with 48,289 output faces, 8 materials, and three logical nodes (`body`,
`wing_left`, `wing_right`). The source checkout is not vendored; rerun
`tools/flybody/convert_flybody.py` against a local FlyBody clone to reproduce
the asset. The upstream license and notice of modification ship beside the
model in `frontend/public/models/LICENSE-flybody.txt`.

### The seam for the real model

`backend/models/base.py` defines the contract:

```python
class FlyModel(Protocol):
    def predict(self, board, player=FLY) -> PolicyOutput: ...
```

`PolicyOutput` carries the chosen column, a 7-wide score vector, and an
`ActivityTrace`. To promote a trained model, implement that one method and return
it from `get_fly_model()`. Nothing else moves.

### API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness, plus which policy is loaded |
| `POST` | `/new-game` | A fresh empty board |
| `POST` | `/move` | The fly's move for a position |
| `GET` | `/docs` | Interactive OpenAPI docs |

`POST /move` request:

```json
{ "board": [[0,0,0,0,0,0,0], "... 6 rows total, row 0 is the top ..."] }
```

Response (placeholder model):

```json
{
  "column": 3,
  "scores": [0.08, 0.30, 0.52, 0.98, 0.52, 0.30, 0.08],
  "activity": {
    "neurons_fired": 1875,
    "spikes": 7392,
    "motor_spikes": 454,
    "sim_time_ms": 185
  },
  "model": "placeholder-heuristic",
  "notes": "Placeholder heuristic policy. Activity telemetry is synthetic ...",
  "brain_activity": null
}
```

API 0.2.0 added one optional field, `brain_activity`, and changed nothing else.
For the connectome model it lists which neurons of the display atlas
(`frontend/public/brain/atlas.json`) fired, with spike counts and first/last
spike times, plus which ones the board stimulated. `model` and `notes` always
say exactly what produced the move.

Board values are `0` empty, `1` human, `-1` fly. Malformed boards (wrong shape,
unknown values, pieces floating above a gap) return `422`; a finished game
returns `409`.

---

## Local setup

Requires Python 3.11+ and Node 18.18+. Two terminals.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Check it: `curl localhost:8000/health`

#### The real brain (optional)

```bash
pip install -r requirements-brain.txt      # Brian2 etc.; needs Xcode command line tools on macOS
# data (~135 MB, not committed) goes in <repo>/external/, see docs/BUILD_LOG.md (M1):
#   external/Drosophila_brain_model/  (github.com/philshiu/Drosophila_brain_model, v783 files)
#   external/flywire_annotations/Supplemental_file1_neuron_annotations.tsv
FLY_MODEL=connectome uvicorn main:app --port 8000           # or connectome-trained / connectome-shuffled
```

The brain builds in the background at startup (a few seconds; the first run ever
also compiles Brian2's Cython code, ~15 s). `/health` reports which model is loaded.
`connectome-trained` loads `backend/brain/assets/trained/weights_real_main.npz`
(committed); `FLY_TRAINED_WEIGHTS=<path.npz>` serves another saved brain. A full
brain process uses ~2.5 GB of RAM.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

The 3D scene uses `three`, `@react-three/fiber` and `@react-three/drei`. They
are the only runtime dependencies beyond Next and React, and the scene chunk is
loaded on demand so the rest of the page does not wait on it.

If the backend runs somewhere other than `http://localhost:8000`, set
`NEXT_PUBLIC_API_URL` in `frontend/.env.local`, and set `CORS_ORIGINS` on the
backend if the frontend is not on `http://localhost:3000`.

### Commands

| Where | Command | What |
|---|---|---|
| `backend/` | `pytest` | Run the test-suite |
| `backend/` | `uvicorn main:app --reload --port 8000` | Dev server (placeholder fly) |
| `backend/` | `FLY_MODEL=connectome uvicorn main:app --port 8000` | Dev server (real brain) |
| `backend/` | `FLY_MODEL=connectome-trained uvicorn main:app --port 8000` | Dev server (trained brain) |
| `backend/` | `python -m brain.experiments.benchmark` | M1 simulation benchmark |
| `backend/` | `python -m brain.experiments.decoding_eval eval` | M3 move evaluation |
| `backend/` | `python -m brain.experiments.tournament report` | M5 tournament table + figure |
| `backend/` | `python -m brain.experiments.training report` | M6 learning-curve figure |
| `backend/` | `ruff check .` | Lint (dev dependency) |
| `frontend/` | `npm run dev` | Dev server |
| `frontend/` | `npm run build` | Production build |
| `frontend/` | `npm run lint` | ESLint |
| `frontend/` | `npx tsc --noEmit` | Type check |

## Tests

```bash
cd backend && pytest
```

The original 45 tests cover: horizontal, vertical and both diagonal wins;
full-column rejection; legal-move detection; draw detection on an
exhaustively-searched full board; board validation; the bot always returning a
legal move across 40 random playouts; the bot taking an immediate win; the bot
blocking an immediate human win; the score vector's shape and range; and the
API's success, validation and conflict paths. The brain tests cover the
simulator on hand-built networks, the encoders (state separation, exact mirror
symmetry), the decoder, the shuffle and tournament statistics, the M6
plasticity rule (sign kept, bounds, only readout inputs change, turn order in
training games), `FLY_MODEL` selection, and a full `/move` through the real
brain. Tests that need Brian2 or the FlyWire data skip cleanly without them.

---

## Roadmap

> Original roadmap from the placeholder release. Items 1-3 are now done in a
> different form than sketched here (a spiking whole-brain simulation instead of a
> trained connectivity-masked network); the live plan is
> [docs/CONNECTOME_PLAN.md](docs/CONNECTOME_PLAN.md).

**1. Replace the heuristic with a connectome-derived model.** Load a
*Drosophila* connectome, derive a sparse connectivity mask, and train a policy
whose weights are only allowed to be non-zero where the fly has a synapse.
Implement `FlyModel.predict` and return real per-column scores.

**2. Report real activity.** Replace `synthesize_activity` with counts taken
from the forward pass, so `neurons_fired`, `spikes`, `motor_spikes` and
`sim_time_ms` mean something. Drive the visualisation from a real activation
vector rather than a scripted wave.

**3. Draw the real topology.** Project actual neuron coordinates into the
canvas so the point cloud is the fly's brain rather than an evocation of it.
The regions, colours and staging are already in place to receive them.

**4. Comparison study.** (Done in part: real vs degree-matched shuffled wiring,
untrained and trained, M5-M6.) Train three opponents on the same task and the same
budget, then measure them against each other:

- real fly topology,
- randomised topology with matched degree distribution,
- a conventional dense network.

The question is whether the fly's wiring is merely sparse or actually useful.

**5. Lesion mode.** Let the player disable regions of the connectome mid-game
and watch the fly get worse, with the activity panel showing the dead tissue.
This is the feature the whole architecture is aiming at, and it only means
something once the topology is real.

## Honesty policy

If a number on screen is synthetic, the UI says so. The claim "connectome-
inspired" in the header is doing real work, and the panel underneath spells out
what is and is not running. Please keep it that way as the model lands.

## Credits and data

- **Connectome:** FlyWire, public release v783. Dorkenwald et al., *Neuronal
  wiring diagram of an adult brain*, Nature 2024
  ([doi:10.1038/s41586-024-07558-y](https://doi.org/10.1038/s41586-024-07558-y));
  synapses: Buhmann et al. 2021; neurotransmitters: Eckstein et al. 2024.
- **Annotations** (cell types, positions): Schlegel et al., Nature 2024
  ([doi:10.1038/s41586-024-07686-5](https://doi.org/10.1038/s41586-024-07686-5));
  visual cell types: Matsliah et al., Nature 2024
  ([doi:10.1038/s41586-024-07981-1](https://doi.org/10.1038/s41586-024-07981-1)),
  via [flyconnectome/flywire_annotations](https://github.com/flyconnectome/flywire_annotations).
- **Brain model:** Shiu et al., *A Drosophila computational brain model reveals
  sensorimotor processing*, Nature 2024;
  [philshiu/Drosophila_brain_model](https://github.com/philshiu/Drosophila_brain_model)
  (MIT), simulated with [Brian2](https://briansimulator.org).
- **Fly body model:** geometry derived from
  [TuragaLab/flybody](https://github.com/TuragaLab/flybody) (Turaga Lab, HHMI
  Janelia, with Google DeepMind), Apache 2.0, modified for the browser; see
  `frontend/public/models/LICENSE-flybody.txt`.

**Data licence, unresolved:** FlyWire's citation guidelines
(flywire.ai/guidelines) state that its public release data is CC BY-NC 4.0
(non-commercial), while the Zenodo record of the v783 connectivity files
(doi:10.5281/zenodo.10676866) lists CC BY 4.0. No FlyWire data is committed to
this repository (it is downloaded into `external/`), except derived files: neuron
IDs and positions for the display atlas and the readout/trained-weight files
under `backend/brain/assets/`. Check the terms with FlyWire before commercial use.

## License

Code: MIT. See [LICENSE](LICENSE). Data and third-party models: see *Credits and
data* above.
