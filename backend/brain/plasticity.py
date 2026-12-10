"""M6: the learnable synapses and the reward rule (three-factor plasticity).

Training lives in ``brain.experiments.training``; this module is what the app
needs to load and apply learned weights.

What changes, exactly
---------------------
Only the **existing FlyWire synapses onto the 270 readout descending neurons**
(every connection whose postsynaptic neuron is in one of the 7 readout groups;
140,413 connections on the real brain). Nothing is added or removed; each
connection keeps its sign (Dale's law: the sign comes from the presynaptic
neuron's transmitter). Its *strength* is multiplied by a learned factor
``scale`` in [0, SCALE_MAX] (1 = the connectome's synapse count). Everything
else -- the other ~14.95M connections, the encoder, the readout groups and
their baselines -- stays fixed.

The rule (three factors, as dopamine-gated plasticity is usually modelled)
------------------------------------------------------------------------
For each move the fly makes, a connection i -> j becomes *eligible* in
proportion to how much both sides fired in that 150 ms decision:
``pre_spikes_i * post_spikes_j``. That coincidence is signed by whether j's
group was the column chosen: +(1 - p) for the chosen column's group, -p for
every other legal column's group, where p is the probability the fly gave that
column (softmax over the readout z-scores). This is the policy-gradient
(REINFORCE) direction for a softmax readout, so the rule climbs expected reward.

After the game, a reward arrives: +1 win, -1 loss, 0 draw, minus a running
average of recent rewards (so "as usual" teaches nothing). Each move's
eligibility is discounted by GAMMA per move before the end, summed, and
``scale`` moves by ``eta * (reward - baseline)`` along it (normalised so the
top 1% most-eligible connections move by eta per game, the rest proportionally,
clipped at eta; inhibitory connections
move the opposite way, so "help the chosen column" means "inhibit it less").

During training the fly samples its move from the softmax (exploration);
evaluation games use the normal argmax readout, exactly as in the app and M5.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

import numpy as np

from brain import data

SCALE_MAX = 4.0
TRAINED_DIR = data.ASSETS_DIR / "trained"


APP_TAG = "main"  # the training run FLY_MODEL=connectome-trained loads


def weights_file(variant: str, tag: str = APP_TAG) -> Path:
    return TRAINED_DIR / f"weights_{variant}_{tag}.npz"


class Plasticity:
    """The learnable synapses: every connection onto a readout neuron."""

    def __init__(self, conn: data.Connectome, decoder) -> None:
        self.idx = np.flatnonzero(np.isin(conn.post, decoder.neurons))
        self.pre = conn.pre[self.idx].astype(np.int64)
        self.post = conn.post[self.idx].astype(np.int64)
        self.w0 = conn.weight[self.idx].astype(np.float64)
        self.sign = np.sign(self.w0)
        group_of = np.full(conn.n_neurons, -1, dtype=np.int64)
        for g, members in enumerate(decoder.groups):
            group_of[members] = g
        self.group = group_of[self.post]
        self.inv_sd = 1.0 / np.maximum(decoder.sd, 1e-9)
        self.scale = np.ones(len(self.idx))
        self.version = conn.version

    def weights(self) -> np.ndarray:
        return self.w0 * self.scale

    def eligibility(self, counts: np.ndarray, legal: List[int], chosen: int, p: np.ndarray) -> np.ndarray:
        adv = np.zeros(7)
        adv[legal] = -p[legal]
        adv[chosen] += 1.0
        coincidence = counts[self.pre].astype(np.float64) * counts[self.post]
        return coincidence * (adv * self.inv_sd)[self.group] * self.sign

    def update(self, direction: np.ndarray, advantage: float, eta: float) -> float:
        a = np.abs(direction)
        nz = a[a > 0]
        if nz.size == 0 or advantage == 0:
            return 0.0
        # Coincidence counts are heavy-tailed; scale so the top 1% of eligible
        # connections take a full step (clipped at eta) and the rest proportionally.
        ref = np.percentile(nz, 99)
        step = np.clip(eta * advantage * direction / ref, -eta, eta)
        self.scale = np.clip(self.scale + step, 0.0, SCALE_MAX)
        return float(np.abs(step).max())

    # --- persistence -------------------------------------------------------
    def save(self, path: Path, meta: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, idx=self.idx.astype(np.int32), scale=self.scale.astype(np.float32),
                            version=self.version, meta=json.dumps(meta))

    def load(self, path: Path) -> dict:
        f = np.load(path)
        if str(f["version"]) != self.version or not np.array_equal(f["idx"], self.idx):
            raise ValueError(f"{path.name} was trained on a different connectome or readout")
        self.scale = f["scale"].astype(np.float64)
        return json.loads(str(f["meta"]))


def softmax(z: np.ndarray, legal: List[int], tau: float) -> np.ndarray:
    p = np.zeros(7)
    x = z[legal] / tau
    e = np.exp(x - x.max())
    p[legal] = e / e.sum()
    return p


def scale_stats(pl: Plasticity) -> dict:
    s = pl.scale
    changed = np.abs(s - 1) > 0.01
    exc = pl.sign > 0
    return {"connections": int(len(s)), "changed_gt_1pct": int(changed.sum()),
            "strengthened_gt_1pct": int((s > 1.01).sum()), "weakened_gt_1pct": int((s < 0.99).sum()),
            "silenced": int((s == 0).sum()), "at_max": int((s >= SCALE_MAX).sum()),
            "excitatory": int(exc.sum()), "inhibitory": int((~exc).sum()),
            "mean_scale": float(s.mean()),
            "synapses_before": float(np.abs(pl.w0).sum()), "synapses_after": float(np.abs(pl.weights()).sum())}
