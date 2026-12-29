"""Contains code related to the UVL well-formedness and type checker mech-uvl"""

import shlex
import shutil
from os import makedirs, path

import config as CONFIG
from util.exceptions import UnexpectedStatuscodeException
from util.plugins import GitDependency, Executable, Install, Installable, ToolDependency
from util.runner import via_subprocess

STUB = "mech-uvl"
URL = "https://github.com/mech-uvl/mech-uvl"
COMMIT = "723ef00"

EXE_PATH = path.join(CONFIG.TOOLS_DIR, STUB, STUB)

PHASES = ["core", "levels", "typing", "all"]
ATTRIBUTE_INTROS = ["declared-only", "local", "local-scoped", "global"]


class MECHUVL(Installable, Executable):
    """Wraps mech-uvl (https://github.com/mech-uvl/mech-uvl), with support for:
    * Installing mech-uvl [Installable]
    * Checking a UVL model [run]
    """

    @classmethod
    def plain(cls, args):

        return via_subprocess(
            f"{EXE_PATH} {args}",
            debug = True,
            rc = None
        )


    @classmethod
    def run(
        cls,
        file_in,
        phase="all",
        attribute_intro=None,
        typed_feature_as_bool=None,
        undef_constraint_as=None,
        short_circuit=None,
    ):
        """
        Checks file_in (and its imports) with "mech-uvl check" and returns a dict:
        "error" is a flag, "message" is the first error (or "").

        phase selects the checks, the other parameters select the semantic variant,
        None keeps the default of mech-uvl.
        """

        if not path.isfile(file_in):
            raise FileNotFoundError(file_in)

        # mech-uvl also exits with 1 for bad options, which must not count as model error
        if phase not in PHASES:
            raise ValueError(f"phase must be one of {PHASES}")

        if attribute_intro not in [None, *ATTRIBUTE_INTROS]:
            raise ValueError(f"attribute_intro must be one of {ATTRIBUTE_INTROS}")

        options = ["--phase", phase]

        if attribute_intro is not None:
            options += ["--attribute-intro", attribute_intro]

        if typed_feature_as_bool is not None:
            options.append(f"--{'' if typed_feature_as_bool else 'no-'}typed-feature-as-bool")

        if undef_constraint_as is not None:
            options.append(f"--undef-constraint-as-{str(bool(undef_constraint_as)).lower()}")

        if short_circuit is not None:
            options.append(f"--{'' if short_circuit else 'no-'}short-circuit")

        # not copied elsewhere, as imports are resolved relative to file_in
        call = via_subprocess(
            shlex.join([EXE_PATH, "check", *options, path.abspath(file_in)]), rc=None
        )

        # anything else is a crash
        if call.returncode not in [0, 1]:
            raise UnexpectedStatuscodeException(
                f"mech-uvl exited with {call.returncode}\n{call.stderr}"
            )

        message = (call.stderr or "").strip().removeprefix("error: ")

        # "check" does not say where parsing failed, "parse" does
        if message == "could not parse the root model":
            parse = via_subprocess(shlex.join([EXE_PATH, "parse", path.abspath(file_in)]), rc=None)

            if parse.returncode == 1:
                message = (parse.stderr or "").strip().removeprefix("error: ")

        return dict(error=call.returncode == 1, message=message)

    @classmethod
    def build(cls):
        """
        Implements build from Installable, builds mechuvl after all dependencies have been procured
        """

        source_dir = path.join(CONFIG.CACHE_DIR, STUB)
        tool_dir = path.join(CONFIG.TOOLS_DIR, STUB)

        via_subprocess("git submodule update --init --recursive", cwd = source_dir)
        via_subprocess("dotnet publish src/tool/MechUvl.Tool.csproj -c Release -r linux-x64 --self-contained true -p:PublishSingleFile=true -o ./dist", cwd = source_dir)

        makedirs(tool_dir, exist_ok = True)
        shutil.copy2(path.join(source_dir, "dist", "mech-uvl"), tool_dir)



    @classmethod
    def check(cls):
        """Implements check from Installable, tests if mechuvl is installed correctly"""

        if not path.exists(EXE_PATH):
            return False

        call = via_subprocess(EXE_PATH, rc = 0)

        return call.stdout.startswith("mech-uvl tool")

    @classmethod
    def get_installable(cls):
        """Generates the install package for mechuvl"""

        return Install(
            stub=STUB,
            dependencies=[
                GitDependency(target=f"{STUB}", url=URL, commit=COMMIT),
                ToolDependency("dotnet"),
                ToolDependency("dafny")
            ],
            cls=cls,
        )
