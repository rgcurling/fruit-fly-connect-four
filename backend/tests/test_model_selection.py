"""FLY_MODEL selection (M4) and the additive ``brain_activity`` response field."""

import pytest
from fastapi.testclient import TestClient

import models.registry as mp
from game.logic import create_board, drop_piece, HUMAN


@pytest.fixture
def fresh_model(monkeypatch):
    """Reset the process-wide model so each test picks it from the env var."""
    monkeypatch.setattr(mp, "_MODEL", None)
    yield monkeypatch
    mp._MODEL = None


def test_default_is_placeholder(fresh_model):
    fresh_model.delenv("FLY_MODEL", raising=False)
    assert mp.get_fly_model().name == "placeholder-heuristic"


def test_unknown_model_rejected(fresh_model):
    fresh_model.setenv("FLY_MODEL", "housefly")
    with pytest.raises(ValueError):
        mp.get_fly_model()


def test_trained_model_is_selectable_without_building(fresh_model):
    pytest.importorskip("numpy")
    fresh_model.setenv("FLY_MODEL", "connectome-trained")
    m = mp.get_fly_model()  # cheap: the brain (and its learned weights) load lazily
    assert m.name == "connectome-trained-flywire-v783" and m.variant == "real" and m.trained


def test_shuffled_model_is_selectable_without_building(fresh_model):
    pytest.importorskip("numpy")
    fresh_model.setenv("FLY_MODEL", "connectome-shuffled")
    m = mp.get_fly_model()  # cheap: the brain builds lazily
    assert m.name == "connectome-shuffled-flywire-v783" and m.variant == "shuffled"


def test_placeholder_move_has_no_brain_activity(fresh_model):
    fresh_model.delenv("FLY_MODEL", raising=False)
    from main import app
    body = TestClient(app).post("/move", json={"board": create_board()}).json()
    assert body["brain_activity"] is None
    assert body["model"] == "placeholder-heuristic"


# --- end to end on the real brain (slow; needs brian2 + FlyWire data) ---------

brain_data = pytest.importorskip("brain.data")


@pytest.mark.skipif(not brain_data.CONNECTIVITY.exists(), reason="FlyWire data not downloaded")
def test_connectome_move_end_to_end(fresh_model):
    pytest.importorskip("brian2")
    import json
    from main import app

    fresh_model.setenv("FLY_MODEL", "connectome")
    board = drop_piece(create_board(), 3, HUMAN)
    with TestClient(app) as client:  # runs the lifespan (model choice + warm-up)
        health = client.get("/health").json()
        assert health["model"] == "connectome-flywire-v783"
        r = client.post("/move", json={"board": board})
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "connectome-flywire-v783"
    ba = body["brain_activity"]
    atlas = json.loads((brain_data.REPO_ROOT / "frontend/public/brain/atlas.json").read_text())
    assert ba["atlas"] == atlas["id"]
    n = len(atlas["x"])
    assert ba["neurons"] and all(0 <= i < n for i in ba["neurons"] + ba["driven"])
    assert len(ba["neurons"]) == len(ba["spike_counts"]) == len(ba["first_spike_ms"]) == len(ba["last_spike_ms"])
    assert all(0 <= f <= l < ba["sim_time_ms"] for f, l in zip(ba["first_spike_ms"], ba["last_spike_ms"]))
    assert sum(ba["spike_counts"]) <= body["activity"]["spikes"]
    assert len(ba["driven"]) > 0
