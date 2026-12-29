import shutil
import tempfile
from os import makedirs, path

import config as CONFIG
from formats import CNF, ensure_CNF2File
from util.plugins import Executable, GitDependency, Install, Installable, ToolDependency
from util.runner import via_subprocess

STUB = "flowcutter"
FULL = "FlowCutter"

URL = "https://github.com/kit-algo/flow-cutter-pace17"

EXE_PATH = path.join(CONFIG.TOOLS_DIR, STUB, "flow_cutter_pace17")


class FLOWCUTTER(Installable, Executable):

    @classmethod
    def plain(cls, args):

        return via_subprocess(
            f"{EXE_PATH} {args}",
            debug = True,
            rc = None
        )

    @staticmethod
    def _dimacs_to_gr(dimacs_path, gr_path):
        """Write the PACE-format primal graph of the CNF at *dimacs_path* to
        *gr_path*: one vertex per variable, an edge between any two
        variables that co-occur in some clause.
        """

        cnf = CNF(from_file=dimacs_path).expanded()
        n = cnf.nv

        edges = set()
        for clause in cnf.clauses:
            variables = sorted({abs(literal) for literal in clause})
            for i in range(len(variables)):
                for j in range(i + 1, len(variables)):
                    edges.add((variables[i], variables[j]))

        with open(gr_path, "w") as f:
            f.write(f"p tw {n} {len(edges)}\n")
            for u, v in sorted(edges):
                f.write(f"{u} {v}\n")

    @classmethod
    @ensure_CNF2File
    def compute_treewidth(cls, dimacs_path, timeout = None, seed = None):
        """Compute a heuristic treewidth upper bound for the CNF at
        *dimacs_path* by running FlowCutter on its primal graph. Returns the
        best-found treewidth as an int, or None if no decomposition was
        produced. Parses the 's td <bags> <width+1> <n>' header line of the
        PACE output.
        """

        with tempfile.TemporaryDirectory() as tmpdir:
            gr_path = path.join(tmpdir, "graph.gr")
            cls._dimacs_to_gr(dimacs_path, gr_path)
            args = f"-s {seed} {gr_path}" if seed is not None else gr_path

            call = via_subprocess(
                f"{EXE_PATH} {args}",
                rc = None,
                timeout = timeout,
            )

        out = call.stdout or ""
        for line in out.splitlines():
            if line.startswith("s td"):
                # "s td <num_bags> <width+1> <n>" - field 3 is width+1.
                return int(line.split()[3]) - 1

        return None


    @classmethod
    def build(cls):
        """
        Implements build from Installable, builds FlowCutter after all dependencies have been procured
        """

        source_dir = path.join(CONFIG.CACHE_DIR, STUB)

        via_subprocess("./build.sh", cwd = source_dir)

        tool_dir = path.join(CONFIG.TOOLS_DIR, STUB)

        makedirs(tool_dir, exist_ok = True)
        shutil.copy2(path.join(source_dir, "flow_cutter_pace17"), tool_dir)

    @classmethod
    def check(cls):
        """Implements check from Installable, tests if FlowCutter is installed correctly"""

        return path.exists(EXE_PATH)

    @classmethod
    def get_installable(cls):
        """Generates the install package for FlowCutter"""

        return Install(
            stub=STUB,
            full=FULL,
            dependencies=[
                ToolDependency("g++"),
                GitDependency(target=f"{STUB}", url=URL),
            ],
            cls=cls,
        )
