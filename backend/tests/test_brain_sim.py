"""Tests for the whole-brain simulator on tiny hand-built networks.

Skipped when the brain dependencies (requirements-brain.txt) are not installed.
The full FlyWire network is exercised by ``python -m brain.experiments.benchmark``, not here.
"""

import numpy as np
import pytest

pytest.importorskip("brian2")

from brain import data  # noqa: E402
from brain.sim import BrainSim  # noqa: E402


@pytest.fixture(scope="module")
def chain():
    # input 0 -> 1 strongly excitatory (40 synapses = 11 mV kick), 0 -> 2 inhibitory
    return BrainSim(3, np.array([0, 0]), np.array([1, 2]), np.array([40.0, -40.0]),
                    input_idx=[0], duration_ms=100, mode="runtime", seed=1)


def test_no_input_no_spikes(chain):
    assert chain.run(0.0).n_spikes == 0


def test_driven_input_spikes_and_propagates(chain):
    counts = chain.run(300.0).counts(3)
    assert counts[0] > 10  # Poisson-driven input fires near the input rate
    assert counts[1] >= 1  # excitation crosses the synapse
    assert counts[2] == 0  # inhibition never drives a spike


def test_runs_are_independent(chain):
    """State is restored between runs: a silent run after a driven one stays silent."""
    chain.run(300.0)
    assert chain.run(0.0).n_spikes == 0


def test_spike_times_within_window(chain):
    res = chain.run(300.0)
    assert res.spike_t_ms.min() >= 0 and res.spike_t_ms.max() < 100


@pytest.mark.skipif(not data.CONNECTIVITY.exists(), reason="FlyWire data not downloaded")
def test_connectome_loads_v783():
    conn = data.load_connectome()
    assert conn.n_neurons == 138_639
    assert conn.n_connections == 15_091_983
    assert conn.pre.max() < conn.n_neurons and conn.post.max() < conn.n_neurons
    assert len(conn.index_of(data.SHIU_SUGAR_GRNS)) == 20  # one v630 ID is gone in v783
