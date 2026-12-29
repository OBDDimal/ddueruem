"""Contains code related to the UVL syntax checker and fixer UVL Sentinel"""

import shutil
from contextlib import suppress
from os import makedirs, path, remove
from tempfile import TemporaryDirectory

import config as CONFIG
from util.plugins import Executable, GitDependency, Install, Installable, VenvDependency
from util.runner import via_subprocess

STUB = "uvl-sentinel"
FULL = "UVL Sentinel"

URL = "https://github.com/diverso-lab/uvl-sentinel"
COMMIT = "1a47eec"

# data shipped with the repository, removed during installation
SHIPPED_DIRS = ["dataset", "corrected_dataset"]
SHIPPED_FILES = ["summary.txt", "syntactic_analysis_report.txt"]


class UVLSENTINEL(Installable, Executable):
    """Wraps UVL Sentinel (https://github.com/diverso-lab/uvl-sentinel), with support for:
    * Installing UVL Sentinel [Installable]
    * Checking and fixing the syntax of a UVL model [run]
    """

    @classmethod
    def plain(cls, args):
        """
        Runs one of the UVL Sentinel scripts in the repository directory, e.g. "main.py".
        The scripts use hardcoded paths: they read models from dataset/dataset_{1..20}/.
        """

        exe_dir = path.join(CONFIG.CACHE_DIR, STUB)
        venv_path = path.join(exe_dir, ".venv", "bin", "python")

        return via_subprocess(f"{venv_path} {args}", cwd=exe_dir, debug=True, rc=None)

    @classmethod
    def run(cls, file_in, fix=False, file_fix=None):
        """
        Checks the syntax of file_in with UVL Sentinel and returns its report as a dict:
        "warning" and "error" are flags, "message" is the first syntax error (or "").

        With fix, fix.py attempts to correct file_in and the attempt is written to file_fix.
        "fix" is file_fix, or None if fix.py did not produce an attempt.
        """

        if fix and file_fix is None:
            raise ValueError("file_fix is required to store the fix attempt")

        exe_dir = path.join(CONFIG.CACHE_DIR, STUB)
        venv_path = path.join(exe_dir, ".venv", "bin", "python")

        # the scripts read and write relative to the working directory
        with TemporaryDirectory() as td:

            dataset_dir = path.join(td, "dataset", "dataset_1")
            makedirs(dataset_dir)

            # a fixed name, as the report is separated by whitespace
            shutil.copy(file_in, path.join(dataset_dir, "model.uvl"))

            via_subprocess(f"{venv_path} {path.join(exe_dir, 'main.py')}", cwd=td)

            with open(path.join(td, "syntactic_analysis_report.txt"), encoding="utf-8") as file:
                _header, row = file.read().split("\n", 1)

            _dataset, _name, _path, warning, error, *message = row.split(maxsplit=5)

            report = dict(
                warning=warning == "True",
                error=error == "True",
                message=message[0].strip() if message else "",
            )

            if fix:
                via_subprocess(f"{venv_path} {path.join(exe_dir, 'fix.py')}", cwd=td)

                # fix.py writes to corrected_dataset/, mirroring dataset/
                file_fixed = path.join(td, "corrected_dataset", "corrected_dataset_1", "model.uvl")

                report["fix"] = None

                if path.exists(file_fixed):
                    report["fix"] = shutil.copy(file_fixed, file_fix)

        return report

    # ------------------------------------------------------------------------------------------- #
    # Installable #
    # -----------------------------------------------------------------------------
    # #

    @classmethod
    def build(cls):
        """
        Implements build from Installable, removes the data shipped with UVL Sentinel
        """

        exe_dir = path.join(CONFIG.CACHE_DIR, STUB)

        for name in SHIPPED_DIRS:
            shutil.rmtree(path.join(exe_dir, name), ignore_errors=True)

        for name in SHIPPED_FILES:
            with suppress(FileNotFoundError):
                remove(path.join(exe_dir, name))

        return True

    @classmethod
    def check(cls):
        """Implements check from Installable, tests if UVL Sentinel is installed correctly"""

        exe_dir = path.join(CONFIG.CACHE_DIR, STUB)
        venv_path = path.join(exe_dir, ".venv", "bin", "python")

        if not path.exists(venv_path):
            return False

        if any(path.exists(path.join(exe_dir, name)) for name in SHIPPED_DIRS):
            return False

        call = via_subprocess(f'{venv_path} -c "import uvl.UVLCustomLexer"', cwd=exe_dir, rc=None)

        return call.returncode == 0

    @classmethod
    def get_installable(cls):
        """Generates the install package for UVL Sentinel"""

        return Install(
            stub=STUB,
            full=FULL,
            dependencies=[
                GitDependency(target=STUB, url=URL, commit=COMMIT),
                # the parser shipped with the repository was generated with ANTLR 4.13.1
                VenvDependency(parent=STUB, install=["antlr4-python3-runtime==4.13.1"]),
            ],
            cls=cls,
        )
