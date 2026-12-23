import config as CONFIG
import pytest
from frameworks import Dimagic
from svo.heuristics import Mince, ReMince
from svo.heuristics.misc import Random


@pytest.fixture(autouse=True)
def reset_seed():
    yield
    CONFIG.set_seed(None)


def test_set_seed_makes_random_svo_reproducible():
    CONFIG.set_seed(1)
    first = Random.run([[1, 2]], 50)

    CONFIG.set_seed(1)
    assert Random.run([[1, 2]], 50) == first

    CONFIG.set_seed(2)
    assert Random.run([[1, 2]], 50) != first


def test_seed_or():
    assert CONFIG.seed_or(42) == 42

    CONFIG.set_seed(7)
    assert CONFIG.seed_or(42) == 7

    CONFIG.set_seed(0)
    assert CONFIG.seed_or(42) == 0


@pytest.mark.parametrize("heuristic", [Mince, ReMince])
def test_dimagic_heuristics_use_global_seed(monkeypatch, heuristic):
    cmds = []
    monkeypatch.setattr(Dimagic, "run", lambda cnf, cmd=None, **kw: cmds.append(cmd))

    heuristic.run([[1, 2]], 2)
    assert "--seed" not in cmds[-1]

    CONFIG.set_seed(7)
    heuristic.run([[1, 2]], 2)
    assert "--seed 7" in cmds[-1]

    # an explicit seed still wins
    heuristic.run([[1, 2]], 2, seed=3)
    assert "--seed 3" in cmds[-1]
