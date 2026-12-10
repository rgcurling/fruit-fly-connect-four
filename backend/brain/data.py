"""Load the FlyWire v783 connectome and neuron annotations.

Files are not committed. By default they live in ``<repo>/external`` (see
``docs/BUILD_LOG.md`` for provenance); override with ``FLYWIRE_DATA_DIR``.

    external/Drosophila_brain_model/Completeness_783.csv     neuron list (row order = sim index)
    external/Drosophila_brain_model/Connectivity_783.parquet signed synapse counts
    external/flywire_annotations/Supplemental_file1_neuron_annotations.tsv
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
BRAIN_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BRAIN_DIR / "assets"          # committed: decoders, display atlas IDs, trained weights
OUTPUT_DIR = BRAIN_DIR / "output"          # gitignored scratch: spike dumps, C++ builds, logs
RESULTS_DIR = REPO_ROOT / "docs" / "results"  # committed experiment results (JSON)
FIGURES_DIR = REPO_ROOT / "docs" / "figures"  # committed figures
DATA_DIR = Path(os.getenv("FLYWIRE_DATA_DIR", REPO_ROOT / "external"))

COMPLETENESS = DATA_DIR / "Drosophila_brain_model" / "Completeness_783.csv"
CONNECTIVITY = DATA_DIR / "Drosophila_brain_model" / "Connectivity_783.parquet"
ANNOTATIONS = DATA_DIR / "flywire_annotations" / "Supplemental_file1_neuron_annotations.tsv"

FLYWIRE_VERSION = "v783"

# The 21 right-side sugar GRNs stimulated in Shiu et al. (v630 IDs, from the
# repo's example.ipynb). 20 of them keep the same root ID in v783.
SHIU_SUGAR_GRNS = [
    720575940624963786, 720575940630233916, 720575940637568838, 720575940638202345,
    720575940617000768, 720575940630797113, 720575940632889389, 720575940621754367,
    720575940621502051, 720575940640649691, 720575940639332736, 720575940616885538,
    720575940639198653, 720575940620900446, 720575940617937543, 720575940632425919,
    720575940633143833, 720575940612670570, 720575940628853239, 720575940629176663,
    720575940611875570,
]
MN9 = 720575940660219265  # proboscis motor neuron; the paper's readout for sugar


@dataclass(frozen=True)
class Connectome:
    """Neuron list plus a signed, weighted edge list in simulation-index space."""

    root_ids: np.ndarray  # int64, index i -> FlyWire root ID
    pre: np.ndarray  # int32 presynaptic index per connection
    post: np.ndarray  # int32 postsynaptic index per connection
    weight: np.ndarray  # signed synapse count (+ excitatory, - inhibitory)
    version: str = FLYWIRE_VERSION

    @property
    def n_neurons(self) -> int:
        return len(self.root_ids)

    @property
    def n_connections(self) -> int:
        return len(self.pre)

    def index_of(self, root_ids) -> np.ndarray:
        lookup = pd.Index(self.root_ids)
        idx = lookup.get_indexer(list(root_ids))
        return idx[idx >= 0].astype(np.int32)


@lru_cache(maxsize=1)
def load_connectome() -> Connectome:
    comp = pd.read_csv(COMPLETENESS, index_col=0)
    con = pd.read_parquet(
        CONNECTIVITY,
        columns=["Presynaptic_Index", "Postsynaptic_Index", "Excitatory x Connectivity"],
    )
    return Connectome(
        root_ids=comp.index.to_numpy(dtype=np.int64),
        pre=con["Presynaptic_Index"].to_numpy(dtype=np.int32),
        post=con["Postsynaptic_Index"].to_numpy(dtype=np.int32),
        weight=con["Excitatory x Connectivity"].to_numpy(dtype=np.float64),
    )


@lru_cache(maxsize=1)
def load_annotations() -> pd.DataFrame:
    """Annotation table indexed by root ID (super_class, cell_class, cell_type, side, soma_*)."""
    cols = ["root_id", "super_class", "cell_class", "cell_sub_class", "cell_type",
            "hemibrain_type", "side", "flow", "top_nt", "soma_x", "soma_y", "soma_z"]
    ann = pd.read_csv(ANNOTATIONS, sep="\t", usecols=cols, low_memory=False)
    return ann.drop_duplicates("root_id").set_index("root_id")


VOXEL_NM = np.array([4.0, 4.0, 40.0])  # FlyWire position voxel size (x, y, z)


@lru_cache(maxsize=1)
def load_positions() -> pd.DataFrame:
    """One representative point per neuron (``pos_x/y/z``, voxels; x VOXEL_NM for nm).

    Always present, unlike ``soma_*`` (photoreceptors, for one, have no soma in the volume).
    """
    pos = pd.read_csv(ANNOTATIONS, sep="\t", usecols=["root_id", "pos_x", "pos_y", "pos_z"],
                      low_memory=False)
    return pos.drop_duplicates("root_id").set_index("root_id")


def label(ann: pd.DataFrame, root_id: int) -> str:
    """Human-readable name: cell type if known, else class, else super class."""
    if root_id not in ann.index:
        return "unannotated"
    row = ann.loc[root_id]
    for key in ("cell_type", "hemibrain_type", "cell_sub_class", "cell_class", "super_class"):
        val = row.get(key)
        if isinstance(val, str) and val:
            return val
    return "unannotated"
