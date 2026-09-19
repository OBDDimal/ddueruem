from os import makedirs, path

import config as CONFIG
from util.plugins import Install, Installable, VenvDependency

from bdd.apis import OxiDD as OxiDD_API
from bdd.apis.oxidd import STUB


class OxiDDPy(OxiDD_API, Installable):
    """Installable wrapper around OxiDD's python bindings (bdd.apis.OxiDD),
    owning the isolated venv the bindings live in. Not a BDD_Compiler plugin
    and not registered as one: it doesn't implement _compile/extract_meta/
    format_dddmp and isn't meant to be exposed as a `bdd` CLI compiler -
    it exists purely so the API class can be installed/checked (e.g. from
    tests) the same way other Installable APIs are."""

    @classmethod
    def build(cls):
        return True

    @classmethod
    def get_installable(cls):
        # VenvDependency expects its parent dir to already exist (other
        # Installables usually get this for free via a preceding
        # GitDependency/ArchiveDependency)
        makedirs(path.join(CONFIG.CACHE_DIR, STUB), exist_ok=True)

        return Install(
            stub=STUB,
            full="OxiDD (python bindings)",
            dependencies=[
                VenvDependency(parent=STUB, install=["oxidd"]),
            ],
            cls=cls,
        )
