import importlib.util
import random
import sys
from os import makedirs, path

_util_spec = importlib.util.find_spec("util")
_util_locations = list(_util_spec.submodule_search_locations or []) if _util_spec else []
_anchor_dir = path.abspath(_util_locations[0]) if _util_locations else path.dirname(path.abspath(__file__))
_parent_dir = path.dirname(_anchor_dir)

if "site-packages" in _parent_dir.split(path.sep) or "dist-packages" in _parent_dir.split(path.sep):
    _base_dir = sys.prefix
else:
    _base_dir = _parent_dir

WORKING_DIR = path.join(_base_dir, "_cache")
CACHE_DIR = path.join(WORKING_DIR, "cache")
RESULTS_DIR = path.join(WORKING_DIR, "out")
TOOLS_DIR = path.join(WORKING_DIR, "tools")

makedirs(WORKING_DIR, exist_ok=True)
makedirs(CACHE_DIR, exist_ok=True)
makedirs(RESULTS_DIR, exist_ok=True)
makedirs(TOOLS_DIR, exist_ok=True)

# -----------------------------------------------------------------------------
# Randomness
#
# Everything random in ddueruem (variable orderings, sampling, tools that take
# a seed) draws from `rng` or falls back to `SEED`, so that a single set_seed()
# makes a run reproducible.

SEED = None
rng = random.Random()


def set_seed(seed):
    """Seeds all randomness. None makes it non-deterministic again."""

    global SEED

    SEED = seed
    rng.seed(seed)
    random.seed(seed)


def seed_or(default):
    """The global seed, or default if none was set"""

    return default if SEED is None else SEED
