import itertools
import re
import shutil
from copy import deepcopy
from os import makedirs, path
from tempfile import NamedTemporaryFile

from formats import CNF, ensure_CNF2File

import config as CONFIG
from util.plugins import Executable, GitDependency, Install, Installable, ToolDependency
from util.runner import via_subprocess

STUB = "cnf2xnf"
FULL = ""

URL = "https://github.com/arminbiere/cnf2xnf"


class cnf2xnf(Installable, Executable):
    # -----------------------------------------------------------------------------
    # Installable #
    # -----------------------------------------------------------------------------

    @classmethod
    def run(cls, file_in, file_out=None, preserve_equivalence=True, flags=None):
        pass

    @classmethod
    def plain(cls, args):

        path_exe = path.join(CONFIG.TOOLS_DIR, STUB, STUB)
        return via_subprocess(f"{path_exe} {args}", debug=True, rc=None)

    @classmethod
    def identify_xors(cls, cnf):
        """Recovers XORs encoded in CNF, returning a CNF whose .xors hold them
        and whose .clauses only hold what remains. Known alternative groups are
        kept."""

        if not isinstance(cnf, CNF):
            cnf = CNF(from_file=cnf)

        alternative_groups = cnf.alternative_groups

        result = cls._identify_xors(cnf.expanded())

        # cnf2xnf keeps the variables but reports its own variable count and
        # drops the names
        result.nv = cnf.nv
        result.comments = list(cnf.comments)

        if alternative_groups:
            # cnf2xnf only sees the expanded formula, so drop the pairwise
            # clauses of the groups again
            consumed = {
                (-x, -y)
                for group in alternative_groups
                for x, y in itertools.combinations(sorted(group), 2)
            }

            result.clauses = [
                c for c in result.clauses if tuple(sorted(c, key=abs)) not in consumed
            ]
            result.alternative_groups = [list(g) for g in alternative_groups]

        return result

    @classmethod
    @ensure_CNF2File
    def _identify_xors(cls, file_in):
        path_exe = path.join(CONFIG.TOOLS_DIR, STUB, STUB)

        file_in = path.abspath(file_in)

        with NamedTemporaryFile() as file:
            file_tmp = file.name
            via_subprocess(f"{path_exe} {file_in} {file_tmp} --no-eliminate")

            return CNF(from_file=file_tmp)

    @classmethod
    def build(cls):
        """
        Implements build from Installable, as PMC is provided as a binary we just copy PMC and set the permissions
        """

        build_path = path.join(CONFIG.CACHE_DIR, STUB)

        via_subprocess("./configure", cwd=build_path)
        via_subprocess("make", cwd=build_path)

        dir_exe = path.join(CONFIG.TOOLS_DIR, STUB)

        makedirs(dir_exe, exist_ok=True)

        shutil.copy2(path.join(build_path, "cnf2xnf"), dir_exe)

    @classmethod
    def check(cls):
        """Implements check from Installable, tests if PMC is installed correctly"""

        path_exe = path.join(CONFIG.TOOLS_DIR, STUB, STUB)

        if not path.exists(path_exe):
            return False

        call = via_subprocess(f"{path_exe} --help")

        return "usage: cnf2xnf" in call.stdout

    @classmethod
    def get_installable(cls):
        """Generates the install package for PMC"""

        return Install(
            stub=STUB,
            full=FULL,
            dependencies=[
                ToolDependency("make"),
                GitDependency(target=f"{STUB}", url=URL, commit=None),
            ],
            cls=cls,
        )
