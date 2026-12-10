"""Milestone experiments: each module is a CLI that writes docs/results/ and docs/figures/.

    benchmark.py      M1  simulation speed + raster plots
    encoding_eval.py  M2  how to show the board to the brain
    decoding_eval.py  M3  build the descending-neuron readout; evaluate moves
    tournament.py     M5  100-game match-ups, shuffled-wiring control
    training.py       M6  reward learning on the synapses onto the readout
    plots.py              every figure
    positions.py          random test positions
    stats.py              Wilson intervals, Fisher exact test

Run from ``backend/``: ``python -m brain.experiments.<module> --help``.
"""
