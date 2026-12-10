"""Leaky integrate-and-fire whole-brain simulation (Brian2).

Neuron and synapse model, constants and input scheme follow Shiu et al. 2024
(``model.py`` in github.com/philshiu/Drosophila_brain_model, MIT). Differences,
all aimed at a fast repeated decision loop rather than a one-off experiment:

* The network is built **once** and reused. The reference code rebuilds the
  whole brain for every trial.
* Stimulated neurons are driven by one ``PoissonGroup`` (one Poisson source per
  input neuron, connected 1:1, kick of ``w_syn * f_poi`` = 68.75 mV onto ``v``)
  instead of one ``PoissonInput`` object per neuron. Statistically the same
  input; the rates are a variable, so a new stimulus needs no rebuild or
  recompile (runtime mode: assign; C++ standalone: ``run_args``).
* Reset is ``v = v_rst; g = 0`` (the reference also writes ``w = 0``, which is
  not a neuron variable).

Brian2 is imported lazily so the API process never pays for it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

# Shiu et al. 2024 default_params (units: mV, ms, Hz)
PARAMS = {
    "v_0": -52.0,  # resting potential
    "v_rst": -52.0,  # reset potential
    "v_th": -45.0,  # spike threshold
    "t_mbr": 20.0,  # membrane time constant
    "tau": 5.0,  # synaptic time constant
    "t_rfc": 2.2,  # refractory period
    "t_dly": 1.8,  # synaptic delay
    "w_syn": 0.275,  # mV per synapse
    "r_poi": 150.0,  # default input rate
    "f_poi": 250,  # Poisson kick = w_syn * f_poi (enough to force a spike)
}

EQS = """
dv/dt = (v_0 - v + g) / t_mbr : volt (unless refractory)
dg/dt = -g / tau              : volt (unless refractory)
rfc                           : second
"""


@dataclass
class SimResult:
    spike_i: np.ndarray  # neuron index per spike
    spike_t_ms: np.ndarray  # spike time per spike
    duration_ms: float
    wall_s: float  # wall-clock for this run only (excludes setup)

    def counts(self, n_neurons: int) -> np.ndarray:
        return np.bincount(self.spike_i, minlength=n_neurons)

    @property
    def n_spikes(self) -> int:
        return int(len(self.spike_i))

    @property
    def n_active(self) -> int:
        return int(len(np.unique(self.spike_i)))


class BrainSim:
    """A built whole-brain network that can be run repeatedly with new input rates.

    Args:
        n_neurons, pre, post, weight: the graph (signed synapse counts).
        input_idx: neurons that may receive Poisson drive. Fixed at build time;
            per-run rates select which are actually on (0 Hz = off).
        duration_ms: simulated time per run (fixed at build time in standalone).
        mode: "runtime" (Brian2 + Cython) or "standalone" (generated C++ binary).
        build_dir: where standalone code is generated and compiled.
    """

    def __init__(
        self,
        n_neurons: int,
        pre: np.ndarray,
        post: np.ndarray,
        weight: np.ndarray,
        input_idx: Sequence[int],
        duration_ms: float = 150.0,
        mode: str = "runtime",
        build_dir: Optional[Path] = None,
        seed: Optional[int] = 0,
        dt_ms: float = 0.1,
        input_refractory_ms: float = 0.0,
    ) -> None:
        import brian2 as b2
        from brian2 import Hz, ms, mV

        if mode not in ("runtime", "standalone"):
            raise ValueError(f"mode must be runtime or standalone, got {mode!r}")
        self.b2 = b2
        self.mode = mode
        self.n_neurons = int(n_neurons)
        self.input_idx = np.asarray(input_idx, dtype=np.int32)
        self.duration_ms = float(duration_ms)
        self.timings: dict = {}

        t0 = time.perf_counter()
        if mode == "standalone":
            build_dir = Path(build_dir or "brain_standalone")
            b2.set_device("cpp_standalone", directory=str(build_dir), build_on_run=False)
        else:
            b2.set_device("runtime")
            b2.prefs.codegen.target = "cython"
        b2.defaultclock.dt = dt_ms * ms
        if seed is not None:
            b2.seed(seed)

        p = PARAMS
        ns = {
            "v_0": p["v_0"] * mV, "v_rst": p["v_rst"] * mV, "v_th": p["v_th"] * mV,
            "t_mbr": p["t_mbr"] * ms, "tau": p["tau"] * ms,
        }
        neu = b2.NeuronGroup(
            self.n_neurons, EQS, method="linear", threshold="v > v_th",
            reset="v = v_rst; g = 0*mV", refractory="rfc", namespace=ns, name="neurons",
        )
        neu.v = p["v_0"] * mV
        neu.g = 0 * mV
        # The reference sets refractory 0 for driven neurons (input_refractory_ms=0).
        # Assigned as a full array because indexed assignment with an index array
        # crashes in Brian2 2.11 cpp_standalone (variableview_set_with_index_array).
        rfc = np.full(self.n_neurons, p["t_rfc"])
        rfc[self.input_idx] = input_refractory_ms
        neu.rfc = rfc * ms

        syn = b2.Synapses(neu, neu, "w : volt", on_pre="g += w",
                          delay=p["t_dly"] * ms, name="synapses")
        syn.connect(i=np.asarray(pre, dtype=np.int32), j=np.asarray(post, dtype=np.int32))
        syn.w = np.asarray(weight, dtype=np.float64) * p["w_syn"] * mV

        poi = b2.PoissonGroup(len(self.input_idx), rates=0 * Hz, name="inputs")
        inp = b2.Synapses(poi, neu, on_pre="v_post += w_poi", name="input_synapses",
                          namespace={"w_poi": p["w_syn"] * p["f_poi"] * mV})
        inp.connect(i=np.arange(len(self.input_idx)), j=self.input_idx)

        mon = b2.SpikeMonitor(neu, name="spikes")
        self.net = b2.Network(neu, syn, poi, inp, mon)
        self.neu, self.syn, self.poi, self.mon = neu, syn, poi, mon
        self.timings["construct_s"] = time.perf_counter() - t0

        if mode == "standalone":
            t1 = time.perf_counter()
            self.net.run(self.duration_ms * ms)
            b2.device.build(run=False, directory=str(build_dir))
            self.timings["codegen_compile_s"] = time.perf_counter() - t1
        else:
            self.net.store("init")

    def set_weights(self, idx: np.ndarray, weight: np.ndarray) -> None:
        """Overwrite the weights (signed synapse-count units) of connections ``idx``.

        Runtime mode only. Every run starts with ``restore("init")``, which would
        undo a plain assignment, so the new weights are written into the stored
        initial state itself.
        """
        from brian2 import mV

        if self.mode != "runtime":
            raise RuntimeError("set_weights needs runtime mode")
        self.net.restore("init")
        self.syn.w[np.asarray(idx, dtype=np.int64)] = np.asarray(weight, dtype=np.float64) * PARAMS["w_syn"] * mV
        self.net.store("init")

    def get_weights(self, idx: np.ndarray) -> np.ndarray:
        from brian2 import mV
        return np.asarray(self.syn.w[np.asarray(idx, dtype=np.int64)] / mV) / PARAMS["w_syn"]

    def run(self, rates_hz: Sequence[float] | float, seed: Optional[int] = None) -> SimResult:
        """Simulate ``duration_ms`` with the given Poisson rate per input neuron.

        ``seed`` (runtime mode) makes the Poisson input, and so the whole run,
        reproducible: same rates + same seed = identical spikes.
        """
        from brian2 import Hz, ms

        rate_values = np.broadcast_to(np.asarray(rates_hz, dtype=float), (len(self.input_idx),)).copy()
        t0 = time.perf_counter()
        if self.mode == "standalone":
            self.b2.device.run(run_args={self.poi.rates: rate_values * Hz})
        else:
            self.net.restore("init")
            if seed is not None:
                self.b2.seed(seed)
            self.poi.rates = rate_values * Hz
            self.net.run(self.duration_ms * ms)
        spike_i = np.asarray(self.mon.i[:], dtype=np.int32)
        spike_t = np.asarray(self.mon.t[:] / ms, dtype=float)
        return SimResult(spike_i, spike_t, self.duration_ms, time.perf_counter() - t0)
