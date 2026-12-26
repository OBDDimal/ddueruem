import os
import re
import shutil
from os import chmod, makedirs, path
from tempfile import NamedTemporaryFile, TemporaryDirectory

import config as CONFIG
from frameworks import D4
from util.plugins import (
    Executable,
    GitDependency,
    Install,
    Installable,
    ToolDependency,
)
from util.runner import via_subprocess

from ..counter import Counter

# Paper/Code: https://github.com/ShuangyuLyu/FastFMC
# FastFMC is a fork of ddnnife, with an alternative approach to reusing the d-DNNF for model counting.
# Pipeline: coprocessor (preprocessing) -> d4 (compilation) -> FastFMC (counting)

STUB = "fastfmc"
FULL = "FastFMC"

EXE_NAME = "FastFMC"
EXE_PP_NAME = "coprocessor"

URL = "https://github.com/ShuangyuLyu/FastFMC"

REP_COUNT = re.compile(r"Ddnnf overall count:\s*(?P<count>\d+)")
REP_COUNT_FEATURES = re.compile(r"(?P<feature>\d+),(?P<count>\d+)")

# coprocessor exit codes for SAT/UNSAT results of the preprocessing
RC_PP_SAT = 10
RC_PP_UNSAT = 20


class FastFMC(Counter, Installable, Executable):

    @classmethod
    def plain(cls, args):
        exe = path.join(CONFIG.TOOLS_DIR, STUB, EXE_NAME)
        via_subprocess(f"{exe} {args}", debug=True, rc=None)

    @classmethod
    def run_fastfmc(cls, file_in, cmd=None, total_features=None, **kwargs):
        """
        Executes FastFMC (in a temporary working directory, as it writes its results there).

        CNFs are preprocessed with coprocessor and compiled with d4 first (like in ddnnife).
        A d-DNNF (.nnf) is passed on directly, d4-style ones need :total_features:.
        Returns the call, with the contents of written .csv files in call.files.
        """

        file_in = path.abspath(file_in)

        with TemporaryDirectory() as tmpdir:

            call_pp = call_kc = None

            if not file_in.endswith(".nnf"):
                total_features = D4.total_features(file_in)

                file_red = path.join(tmpdir, "reduced.cnf")
                file_tmp = path.join(tmpdir, "ddnnf.nnf")

                exe_pp = path.join(CONFIG.TOOLS_DIR, STUB, EXE_PP_NAME)
                call_pp = via_subprocess(
                    f"{exe_pp} -enabled_cp3 -up -subsimp -no-bve -no-bce -no-dense "
                    f"-dimacs={file_red} {file_in}",
                    rc=None,
                    cwd=tmpdir,
                )

                if call_pp.returncode == RC_PP_UNSAT:
                    return call_pp

                if call_pp.returncode not in (0, RC_PP_SAT):
                    raise RuntimeError(
                        f"Preprocessing with coprocessor failed ({call_pp.returncode}):\n{call_pp.stderr}"
                    )

                call_kc = D4.cnf2ddnnf(file_red, file_nnf=file_tmp, **kwargs)
            else:
                file_tmp = file_in

            exe = path.join(CONFIG.TOOLS_DIR, STUB, EXE_NAME)
            call = via_subprocess(
                f"{exe} {file_tmp}"
                f'{f" -t {total_features}" if total_features is not None else ""}'
                f'{f" {cmd}" if cmd is not None else ""}',
                cwd=tmpdir,
                **kwargs,
            )

            call.files = {
                name: open(path.join(tmpdir, name), encoding="utf-8").read()
                for name in os.listdir(tmpdir)
                if name.endswith(".csv")
            }

        if call_pp:
            call.times["time_pp"] = call_pp.times["time"]
        if call_kc:
            call.times["time_kc"] = call_kc.times["time"]

        return call

    # Counting

    @classmethod
    def _count(cls, file_in, **kwargs):
        call = cls.run_fastfmc(file_in, **kwargs)

        if call.returncode == RC_PP_UNSAT:
            return 0

        if m := REP_COUNT.search(call.stdout):
            return int(m["count"])

    @classmethod
    def _cardinalities(cls, file_in, **kwargs):
        call = cls.run_fastfmc(file_in, cmd="count-features out", **kwargs)

        if call.returncode == RC_PP_UNSAT:
            return {i: 0 for i in range(1, D4.total_features(file_in) + 1)}

        counts = {}

        for line in call.files["out-features.csv"].splitlines():
            if m := REP_COUNT_FEATURES.match(line.strip()):
                counts[int(m["feature"])] = int(m["count"])

        return counts

    @classmethod
    def build(cls):
        """
        Implements build from Installable, builds FastFMC after all dependencies have been procured
        """

        D4.install()

        src_dir = path.join(CONFIG.CACHE_DIR, STUB)
        exe_dir = path.join(CONFIG.TOOLS_DIR, STUB)

        makedirs(exe_dir, exist_ok=True)

        # std=gnu17: the GMP bundled with gmp-mpfr-sys does not configure with C23 (default of recent gcc)
        via_subprocess(
            f"cargo build --release --bin {EXE_NAME}",
            cwd=path.join(src_dir, "FastFMC", "FastFMC"),
            env={**os.environ, "CC": "gcc -std=gnu17"},
        )

        shutil.copy2(
            path.join(src_dir, "FastFMC", "FastFMC", "target", "release", EXE_NAME),
            exe_dir,
        )
        shutil.copy2(path.join(src_dir, "FastFMC", "tools", EXE_PP_NAME), exe_dir)

        for name in (EXE_NAME, EXE_PP_NAME):
            chmod(path.join(exe_dir, name), 0o0777)

    @classmethod
    def check(cls):
        """Implements check from Installable, tests if FastFMC is installed correctly"""

        exe = path.join(CONFIG.TOOLS_DIR, STUB, EXE_NAME)
        exe_pp = path.join(CONFIG.TOOLS_DIR, STUB, EXE_PP_NAME)

        if not (path.exists(exe) and path.exists(exe_pp)):
            return False

        call = via_subprocess(exe, rc=None)

        return "Usage:" in (call.stderr or "") + (call.stdout or "") and D4.check()

    @classmethod
    def get_installable(cls):
        """Generates the install package for FastFMC"""

        return Install(
            stub=STUB,
            full=FULL,
            dependencies=[
                ToolDependency("cargo"),
                ToolDependency("gcc"),
                ToolDependency("make"),
                ToolDependency("m4"),
                GitDependency(target=STUB, url=URL),
            ],
            cls=cls,
        )


Counter.register_plugin(FastFMC)
