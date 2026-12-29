import re
import shutil
from os import makedirs, path, remove
from tempfile import NamedTemporaryFile, TemporaryDirectory

from climplicit import command
from frameworks import Dimagic

import config as CONFIG
from util.cli import cli
from util.plugins import Executable, Install, Installable, ToolDependency
from util.runner import via_subprocess

from .compiler import BDD_Compiler

STUB = "oxidd"
EXE_NAME = "oxidd-cli"


class OxiDD(BDD_Compiler, Installable, Executable):

    @classmethod
    def plain(cls, args):

        exe_path = path.join(CONFIG.TOOLS_DIR, STUB, EXE_NAME)
        return via_subprocess(f"{exe_path} {args}", rc = None, debug = True)

    @classmethod
    def format_dddmp(cls, file):
        pass

    @classmethod
    def supports_balanced_construction(cls):
        return True

    # -----------------------------------------------------------------------------
    # --best: replaces the --pre, --svo and compile stages of the build pipeline

    @classmethod
    def best_pre(cls, cnf, **kwargs):
        cnf.sanitize_variable_names()

        return cnf

    @classmethod
    def best_svo(cls, file_in, threads=1, timeout_dimagic=None, **kwargs):
        """Runs Dimagic, its output supersedes the DIMACS file"""

        with NamedTemporaryFile(suffix=".nnf", delete=False) as file_nnf:
            pass

        try:
            call = Dimagic.run(
                file_in,
                file_out=file_nnf.name,
                cmd=f"-p -o -v remince -c remince --threads {threads}",
                for_oxidd=True,
                timeout=timeout_dimagic,
            )

            if call.timed_out:
                raise TimeoutError(f"Dimagic timed out after {timeout_dimagic}s")
        except BaseException:
            remove(file_nnf.name)
            raise

        return file_nnf.name

    @classmethod
    def best_compile(cls, file_in, file_out=None, **kwargs):
        return cls._compile(file_in, file_out, **{**kwargs, "balanced": True})

    # -----------------------------------------------------------------------------

    @classmethod
    @command(
        desc="CLI tool to build BDDs with OxiDD",
        descs={
            "balanced": "Process orders balanced",
            "complement_edges": "Build and export with complement edges",
            "timeout_dimagic": "Timeout in s for Dimagic, only used with --best",
            "timeout_oxidd": "Timeout in s for the OxiDD run itself",
            "threads": "Threads for Dimagic, only used with --best",
        },
        ignores=["file_in", "file_out"],
        hides=["soft"],  # not supported, accepted so that compile() can warn
    )
    def _compile(
        cls,
        file_in,
        file_out=None,
        balanced=False,
        complement_edges=False,
        timeout_dimagic: int = None,
        timeout_oxidd: int = None,
        soft=False,
        threads = 1,
        **kwargs,
    ):

        exe_path = path.join(CONFIG.TOOLS_DIR, STUB, EXE_NAME)

        if balanced:
            gbs = "balanced"
        else:
            gbs = "left-deep"

        cmd = f'{exe_path} {file_in}{f" -e {file_out} --dddmp-ascii" if file_out else ""} -t {"bcdd" if complement_edges else "bdd"} --gate-build-scheme {gbs} --threads 1 -p --read-var-order --durations-as-secs'

        call = via_subprocess(cmd, timeout=timeout_oxidd)

        if call.timed_out:
            raise TimeoutError(f"OxiDD timed out after {timeout_oxidd}s")

        return call

    @classmethod
    def extract_meta(cls, call, file_out):
        m = re.search(r"\s+nodes:\s+(?P<size>\d+)", call.stdout)

        size = int(m["size"]) - 1 if m else None

        time_pre = call.times.get("time_pre")

        m_export = re.search(
            r"exported decision diagram \([^)]+\) in (?P<time>\d+\.\d+)\s+s", call.stdout
        )
        
        time_export = (
            float(m_export["time"]) if m_export else None
        )

        # times reported by oxidd stdout are not accurate!
        time_kc = call.times["time"]

        return dict(time_pre=time_pre, time_kc=time_kc, time_export=time_export, size=size)

    @classmethod
    def build(cls):

        cli.subsay("Installing Dimagic")
        Dimagic.install()

        exe_dir = path.join(CONFIG.TOOLS_DIR, STUB)
        makedirs(exe_dir, exist_ok=True)

        with TemporaryDirectory() as workdir:

            via_subprocess(f"cargo install oxidd-cli@0.5.0 --root {workdir}")
            shutil.copy2(path.join(workdir, "bin", "oxidd-cli"), exe_dir)

    @classmethod
    def check(cls):

        if not Dimagic.check():
            return False

        exe_path = path.join(CONFIG.TOOLS_DIR, STUB, EXE_NAME)
        return path.exists(exe_path)

    @classmethod
    def get_installable(cls):
        return Install(
            stub="oxidd",
            full="OxiDD",
            dependencies=[
                ToolDependency("cargo"),
            ],
            cls=cls,
        )


BDD_Compiler.register_plugin(OxiDD)
